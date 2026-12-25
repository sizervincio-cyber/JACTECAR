#!/usr/bin/env python3
"""Enriquece a base de emplacamentos JAC sem depender de novos arquivos do fornecedor.

CNPJ: por padrão usa os Dados Abertos da Receita, baixados e casados localmente.

Fontes públicas utilizadas (sem chave de API, apenas biblioteca padrão + pandas/openpyxl):
  1. BrasilAPI (Receita Federal) — CNPJ de 14 dígitos:
     situação cadastral, porte, capital social, natureza jurídica, CNAE principal/secundários,
     vertical econômica, perfil urbano/elétrico, endereço da filial (resolve D8), telefone e sócios.
  2. IBGE (Localidades + SIDRA + Malhas v3) — Municípios de MG e Território Tecar:
     código IBGE, região imediata/intermediária, população (Censo 2022), PIB municipal por setor
     (agro, indústria, serviços), centróide (lat/lon) e distância Haversine até a sede da Tecar.

Uso típico:
  python painel/enriquecer_base.py \\
      --planilhas base_detalhada.xlsx \\
      --territorio painel/territorio_tecar.txt \\
      --saida saida/enriquecimento

  # Apenas municípios IBGE (rápido, ~15s):
  python painel/enriquecer_base.py --somente-ibge --territorio painel/territorio_tecar.txt

  # Teste rápido com os primeiros 30 CNPJs:
  python painel/enriquecer_base.py --planilhas base_detalhada.xlsx --limite-cnpj 30

Privacidade (LGPD):
  CPF e pessoas físicas são descartados antes de qualquer consulta externa.
  Nomes de sócios passam por filtro contra documentos/telefones.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import pandas as pd

ABA_DETALHADA = "Planilha2"
USER_AGENT = "JAC-Tecar-Market-Intel/1.0 (+uso-interno-enriquecimento)"

# Coordenadas padrão da sede Tecar (Belo Horizonte / Contagem - MG). Sobrescreva com --sede-lat / --sede-lon.
SEDE_LAT_PADRAO = -19.9167
SEDE_LON_PADRAO = -43.9345

# Prefixos CNAE com forte perfil de rota urbana e retorno à base (candidatos a E-JT / E-JV)
CNAE_URBANO = (
    "4930201",  # transporte rodoviário de carga municipal
    "3811", "3812",  # coleta de resíduos
    "4635", "1122",  # bebidas
    "4639", "4691", "4711", "4637",  # alimentos, atacado e supermercados
    "5310", "5320",  # correios e entregas rápidas
    "4644", "4771",  # distribuição farmacêutica / drogarias
    "4712", "4721", "4722", "4723", "4724",  # varejo urbano de alimentação
)

# Regras de classificação em verticais comerciais (ordem de prioridade)
REGRAS_VERTICAL = [
    ("Setor Público", ("84",)),
    ("Locação de Veículos", ("7711", "7719", "7739")),
    ("Coleta e Saneamento", ("3811", "3812", "3821", "3822", "3701", "3702", "3600")),
    ("Transporte e Logística", ("4930", "4921", "4922", "5211", "5212", "5250", "5310", "5320")),
    ("Alimentos e Bebidas", ("10", "11", "4631", "4632", "4633", "4634", "4635", "4637", "4639", "4691", "4711", "4721", "4722", "4723", "4724")),
    ("Agronegócio", ("01", "02", "03", "4621", "4622", "4623", "4683")),
    ("Construção e Mineração", ("05", "06", "07", "08", "09", "23", "41", "42", "43", "4671", "4672", "4673", "4674", "4679")),
    ("Varejo e E-commerce", ("47", "464", "465", "466")),
    ("Indústria", ("13", "14", "15", "16", "17", "18", "19", "20", "21", "22", "24", "25", "26", "27", "28", "29", "30", "31", "32", "33")),
]


def limpa(texto: Any) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def chave_mun(texto: Any) -> str:
    norm = unicodedata.normalize("NFKD", limpa(texto)).encode("ascii", "ignore").decode("ascii").upper()
    return re.sub(r"[^A-Z0-9]+", " ", norm).strip()


def com_documento(texto: str) -> bool:
    """Detecta sequência de 7+ dígitos (CPF, CNPJ ou telefone) em nomes para proteção LGPD."""
    return any(len(re.sub(r"\D", "", x)) >= 7 for x in re.findall(r"\d(?:[ .\-/]?\d)*", texto or ""))


def cnpj_valido(doc: Any) -> str | None:
    """Valida e normaliza CNPJ completo de 14 dígitos (com dígitos verificadores)."""
    if doc is None or (isinstance(doc, float) and math.isnan(doc)):
        return None
    if isinstance(doc, float):
        doc = int(doc)
    digitos = re.sub(r"\D", "", str(doc))
    if not digitos or len(digitos) > 14:
        return None
    c = digitos.zfill(14)
    if len(set(c)) == 1:
        return None

    def dv(base: str, pesos: list[int]) -> str:
        resto = sum(int(d) * p for d, p in zip(base, pesos)) % 11
        return "0" if resto < 2 else str(11 - resto)

    d1 = dv(c[:12], [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    d2 = dv(c[:12] + d1, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    return c if c[12:] == d1 + d2 else None


def eh_pessoa_fisica(tipo: Any, nome: Any) -> bool:
    t = unicodedata.normalize("NFKD", str(tipo or "")).encode("ascii", "ignore").decode("ascii").upper()
    return "FIS" in t or t in ("", "NAO INFORMADO", "NAN", "NONE") or pd.isna(nome) or com_documento(str(nome))


def normalizar_cnae(codigo: Any) -> str:
    if codigo is None or (isinstance(codigo, float) and math.isnan(codigo)):
        return ""
    d = re.sub(r"\D", "", str(int(codigo)) if isinstance(codigo, float) else str(codigo))
    return d.zfill(7) if d else ""


def classificar_vertical(cnae_principal: str, cnaes_sec: list[str], natureza: str = "") -> str:
    nat_up = limpa(natureza).upper()
    if any(k in nat_up for k in ("MUNICIPIO", "ESTADO", "UNIAO", "ORGAO PUBLICO", "AUTARQUIA", "FUNDO PUBLICO")):
        return "Setor Público"
    for codigo in [cnae_principal, *cnaes_sec]:
        if not codigo:
            continue
        for vertical, prefixos in REGRAS_VERTICAL:
            if codigo.startswith(prefixos):
                return vertical
    return "Serviços / Outros"


def perfil_urbano(cnae_principal: str, cnaes_sec: list[str]) -> bool:
    for codigo in [cnae_principal, *cnaes_sec]:
        if codigo and codigo.startswith(CNAE_URBANO):
            return True
    return False


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def http_json(url: str, timeout: int = 20, tentativas: int = 3, delay_base: float = 1.0) -> tuple[int, Any]:
    """GET JSON com retry/backoff para HTTP 429 e 5xx."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for tentativa in range(tentativas):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, None
            if e.code in (429, 500, 502, 503, 504) and tentativa + 1 < tentativas:
                time.sleep(delay_base * (2 ** tentativa))
                continue
            return e.code, None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            if tentativa + 1 < tentativas:
                time.sleep(delay_base * (2 ** tentativa))
                continue
            return 0, None
    return 0, None


# ---------------------------------------------------------------------------
# 1. Extração e enriquecimento de CNPJs (BrasilAPI / Receita Federal)
# ---------------------------------------------------------------------------

def extrair_cnpjs_planilhas(caminhos: list[str]) -> list[str]:
    """Extrai CNPJs PJ únicos (14 dígitos válidos) das planilhas detalhadas ou nacionais."""
    cnpjs: set[str] = set()
    for arq in caminhos:
        p = Path(arq)
        if not p.exists():
            print(f"Aviso: arquivo não encontrado: {arq}", file=sys.stderr)
            continue
        xl = pd.ExcelFile(p)
        if ABA_DETALHADA in xl.sheet_names:
            df = pd.read_excel(
                p,
                sheet_name=ABA_DETALHADA,
                usecols=lambda c: c in {"C_CPFCNPJPROPRIETARIO", "C_TIPOCNPJPROPRIETARIO", "C_NOMEPROPRIETARIO"},
                dtype=str,
            )
            col_doc, col_tipo, col_nome = "C_CPFCNPJPROPRIETARIO", "C_TIPOCNPJPROPRIETARIO", "C_NOMEPROPRIETARIO"
        else:
            df = pd.read_excel(
                p,
                usecols=lambda c: c in {"C_CPFCNPJPROPRIETARIO", "Tipo", "Cliente"},
                dtype=str,
            )
            col_doc, col_tipo, col_nome = "C_CPFCNPJPROPRIETARIO", "Tipo", "Cliente"

        if col_doc not in df.columns:
            continue
        tipos = df[col_tipo] if col_tipo in df.columns else ["JURIDICA"] * len(df)
        nomes = df[col_nome] if col_nome in df.columns else [""] * len(df)
        for doc, tipo, nome in zip(df[col_doc], tipos, nomes):
            if eh_pessoa_fisica(tipo, nome):
                continue
            c = cnpj_valido(doc)
            if c:
                cnpjs.add(c)
    return sorted(cnpjs)


def parse_brasilapi_cnpj(cnpj: str, raw: dict[str, Any]) -> dict[str, Any]:
    """Normaliza a resposta da BrasilAPI para o formato compacto consumido pelo painel."""
    cnae_p = normalizar_cnae(raw.get("cnae_fiscal"))
    cnae_desc = limpa(raw.get("cnae_fiscal_descricao"))
    sec_raw = raw.get("cnaes_secundarios") or []
    cnaes_sec = [normalizar_cnae(item.get("codigo")) for item in sec_raw if isinstance(item, dict) and item.get("codigo")]
    cnaes_sec = [c for c in cnaes_sec if c]

    natureza = limpa(raw.get("natureza_juridica"))
    situacao = limpa(raw.get("descricao_situacao_cadastral") or raw.get("situacao_cadastral")).upper() or "DESCONHECIDA"
    vertical = classificar_vertical(cnae_p, cnaes_sec, natureza)

    socios: list[str] = []
    for s in (raw.get("qsa") or [])[:5]:
        nome_s = limpa(s.get("nome_socio"))
        if nome_s and not com_documento(nome_s):
            socios.append(nome_s.title())

    tel = limpa(raw.get("ddd_telefone_1") or raw.get("ddd_telefone_2"))
    tel_dig = re.sub(r"\D", "", tel)
    tel_fmt = f"({tel_dig[:2]}) {tel_dig[2:]}" if len(tel_dig) >= 10 else ""

    return {
        "cnpj": cnpj,
        "raiz": cnpj[:8],
        "razao_social": limpa(raw.get("razao_social")),
        "nome_fantasia": limpa(raw.get("nome_fantasia")),
        "situacao": situacao,
        "ativa": situacao == "ATIVA",
        "porte": limpa(raw.get("porte") or raw.get("descricao_porte")).upper(),
        "capital_social": float(raw.get("capital_social") or 0),
        "natureza_juridica": natureza,
        "eh_publico": vertical == "Setor Público",
        "cnae_principal": cnae_p,
        "cnae_desc": cnae_desc,
        "cnaes_secundarios": cnaes_sec[:10],
        "vertical": vertical,
        "perfil_urbano": perfil_urbano(cnae_p, cnaes_sec),
        "uf": limpa(raw.get("uf")).upper(),
        "municipio": limpa(raw.get("municipio")).upper(),
        "bairro": limpa(raw.get("bairro")).title(),
        "cep": re.sub(r"\D", "", str(raw.get("cep") or "")).zfill(8) if raw.get("cep") else "",
        "telefone": tel_fmt,
        "email": limpa(raw.get("email")).lower(),
        "socios": socios,
        "fonte": "brasilapi",
        "status_http": 200,
    }


def enriquecer_cnpjs(
    cnpjs: list[str],
    cache_path: Path,
    delay: float = 0.35,
    limite: int | None = None,
    reconsultar_erros: bool = False,
) -> dict[str, dict[str, Any]]:
    """Consulta BrasilAPI com cache incremental seguro contra interrupções."""
    cache: dict[str, dict[str, Any]] = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))

    pendentes = [
        c for c in cnpjs
        if c not in cache or (reconsultar_erros and cache[c].get("status_http") not in (200, 404))
    ]
    if limite is not None:
        pendentes = pendentes[:limite]

    print(f"CNPJs na base: {len(cnpjs)} | Já em cache: {len(cnpjs) - len(pendentes)} | A consultar agora: {len(pendentes)}")
    salvos_desde_ultimo = 0

    for idx, cnpj in enumerate(pendentes, 1):
        status, dados = http_json(f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}", timeout=20, tentativas=3, delay_base=1.5)
        if status == 200 and isinstance(dados, dict):
            cache[cnpj] = parse_brasilapi_cnpj(cnpj, dados)
        else:
            cache[cnpj] = {"cnpj": cnpj, "raiz": cnpj[:8], "status_http": status, "fonte": "brasilapi"}

        salvos_desde_ultimo += 1
        if salvos_desde_ultimo >= 25 or idx == len(pendentes):
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
            salvos_desde_ultimo = 0
            print(f"  [{idx}/{len(pendentes)}] cache salvo ({cache_path.name})")

        if idx < len(pendentes) and delay > 0:
            time.sleep(delay)

    return cache


def exportar_csvs_cnpj(cache: dict[str, dict[str, Any]], pasta_saida: Path) -> None:
    """Exporta CSV enriquecido completo e CSV legado cnpj;uf;municipio."""
    pasta_saida.mkdir(parents=True, exist_ok=True)
    validos = [v for v in cache.values() if v.get("status_http") == 200]

    # 1. CSV completo de clientes enriquecidos
    campos = [
        "cnpj", "raiz", "razao_social", "nome_fantasia", "situacao", "ativa", "porte",
        "capital_social", "vertical", "perfil_urbano", "cnae_principal", "cnae_desc",
        "uf", "municipio", "bairro", "cep", "telefone", "email", "socios",
    ]
    with (pasta_saida / "cnpj_enriquecido.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";")
        w.writeheader()
        for row in sorted(validos, key=lambda x: x["cnpj"]):
            out = {k: row.get(k, "") for k in campos}
            out["socios"] = " | ".join(row.get("socios") or [])
            w.writerow(out)

    # 2. CSV compatível com o formato cnpj;uf;municipio do gerar_painel.py
    with (pasta_saida / "receita_municipios.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["cnpj", "uf", "municipio"])
        for row in sorted(validos, key=lambda x: x["cnpj"]):
            if row.get("uf") and row.get("municipio"):
                w.writerow([row["cnpj"], row["uf"], row["municipio"]])


# ---------------------------------------------------------------------------
# 1b. Mesma informação a partir dos Dados Abertos da Receita, casada localmente (nada é enviado)
# ---------------------------------------------------------------------------

# Compartilhamento público da Receita Federal (o "usuário" é o código do link, sem senha)
RECEITA_URL = "https://arquivos.receitafederal.gov.br/public.php/webdav/{mes}/"
RECEITA_LINK = "YggdBLfdninEJX9:"
SITUACOES = {"01": "NULA", "02": "ATIVA", "2": "ATIVA", "03": "SUSPENSA", "04": "INAPTA", "08": "BAIXADA"}
PORTES = {"01": "MICRO EMPRESA", "03": "EMPRESA DE PEQUENO PORTE", "05": "DEMAIS"}
NATUREZA_PF = {"2135"}  # empresário individual: telefone e sócio seriam dados de pessoa física


def receita_local(cnpjs: list[str], cache_path: Path, mes: str) -> dict[str, dict[str, Any]]:
    alvo = set(cnpjs)
    raizes = {c[:8].encode() for c in alvo}
    tmp = cache_path.parent / "receita_tmp"
    tmp.mkdir(parents=True, exist_ok=True)

    def baixar(nome: str) -> Path:
        p = tmp / nome
        subprocess.run(["curl", "-sSf", "--retry", "5", "--retry-all-errors", "-C", "-", "-u", RECEITA_LINK,
                        "-o", str(p), RECEITA_URL.format(mes=mes) + nome], check=True)
        return p

    def registros(p: Path, filtrar: bool = True):
        with zipfile.ZipFile(p) as z, z.open(z.namelist()[0]) as f:
            for linha in f:
                if not filtrar or linha[1:9] in raizes:
                    yield next(csv.reader([linha.decode("latin-1")], delimiter=";"))

    def partes(prefixo: str):
        with ThreadPoolExecutor(4) as pool:
            for fut in as_completed([pool.submit(baixar, f"{prefixo}{i}.zip") for i in range(10)]):
                p = fut.result()
                yield from registros(p)
                p.unlink()
                print(f"  {p.name} processado")

    def tabela(nome: str) -> dict[str, str]:
        return {r[0]: r[1] for r in registros(baixar(f"{nome}.zip"), filtrar=False)}

    municipios, cnaes, naturezas = tabela("Municipios"), tabela("Cnaes"), tabela("Naturezas")

    estab: dict[str, list[str]] = {}
    matriz: dict[str, list[str]] = {}
    for r in partes("Estabelecimentos"):
        c = r[0] + r[1] + r[2]
        if c in alvo:
            estab[c] = r
        if r[3] == "1":
            matriz[r[0]] = r
    empresas = {r[0]: r for r in partes("Empresas")}
    socios: dict[str, list[str]] = {}
    for r in partes("Socios"):
        nome = limpa(r[2])
        lista = socios.setdefault(r[0], [])
        if nome and len(lista) < 5 and not com_documento(nome):
            lista.append(nome.title())

    cache: dict[str, dict[str, Any]] = {}
    for c in sorted(alvo):
        e = estab.get(c) or matriz.get(c[:8])
        if not e:
            cache[c] = {"cnpj": c, "raiz": c[:8], "status_http": 404, "fonte": "receita"}
            continue
        emp = empresas.get(c[:8])
        natureza = emp[2] if emp else ""
        individual = natureza in NATUREZA_PF
        principal = normalizar_cnae(e[11])
        secund = [normalizar_cnae(x) for x in e[12].split(",") if x]
        vertical = classificar_vertical(principal, secund, "ORGAO PUBLICO" if natureza.startswith("1") else "")
        tel = re.sub(r"\D", "", e[21] + e[22])
        cache[c] = {
            "cnpj": c, "raiz": c[:8], "status_http": 200, "fonte": f"receita {mes}",
            "situacao": SITUACOES.get(e[5], "DESCONHECIDA"), "ativa": e[5] in ("02", "2"),
            "porte": PORTES.get(emp[5], "") if emp else "",
            "capital_social": float(emp[4].replace(",", ".") or 0) if emp else 0.0,
            "natureza_juridica": naturezas.get(natureza, ""), "eh_publico": vertical == "Setor Público",
            "cnae_principal": principal, "cnae_desc": cnaes.get(e[11], ""), "cnaes_secundarios": secund[:10],
            "vertical": vertical, "perfil_urbano": perfil_urbano(principal, secund),
            "uf": e[19], "municipio": municipios.get(e[20], ""), "bairro": limpa(e[17]).title(),
            "cep": re.sub(r"\D", "", e[18]),
            "telefone": f"({tel[:2]}) {tel[2:]}" if len(tel) >= 10 and not individual else "",
            "socios": [] if individual else socios.get(c[:8], []),
        }
    cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    return cache


# ---------------------------------------------------------------------------
# 2. Enriquecimento de Municípios de MG / Território Tecar (IBGE)
# ---------------------------------------------------------------------------

def extrair_centroide_geojson(geo: dict[str, Any]) -> tuple[float | None, float | None]:
    """Calcula ponto central (média do bounding box) da geometria GeoJSON da malha IBGE."""
    coords: list[tuple[float, float]] = []

    def coletar(obj: Any) -> None:
        if isinstance(obj, list):
            if len(obj) == 2 and all(isinstance(x, (int, float)) for x in obj):
                coords.append((float(obj[1]), float(obj[0])))  # (lat, lon)
            else:
                for item in obj:
                    coletar(item)

    if isinstance(geo, dict):
        if "features" in geo:
            for feat in geo["features"]:
                coletar(feat.get("geometry", {}).get("coordinates"))
        elif "coordinates" in geo:
            coletar(geo["coordinates"])

    if not coords:
        return None, None
    lats = [c[0] for c in coords]
    lons = [c[1] for c in coords]
    return round((min(lats) + max(lats)) / 2, 5), round((min(lons) + max(lons)) / 2, 5)


def buscar_sidra_mg(tabela: str, variaveis: str) -> dict[str, dict[str, float]]:
    """Consulta agregados do IBGE (SIDRA) para todos os municípios de MG [N6[N3[31]]]."""
    url = (
        f"https://servicodados.ibge.gov.br/api/v3/agregados/{tabela}/periodos/last%201"
        f"/variaveis/{variaveis}?localidades=N6[N3[31]]"
    )
    status, dados = http_json(url, timeout=30, tentativas=3, delay_base=1.5)
    resultado: dict[str, dict[str, float]] = {}
    if status != 200 or not isinstance(dados, list):
        return resultado

    for var_obj in dados:
        var_id = str(var_obj.get("id", ""))
        for res in var_obj.get("resultados") or []:
            for serie in res.get("series") or []:
                cod_ibge = str(serie.get("localidade", {}).get("id", ""))
                vals = serie.get("serie") or {}
                if not cod_ibge or not vals:
                    continue
                val_str = next(iter(vals.values()))
                try:
                    num = float(str(val_str).replace(",", "."))
                except ValueError:
                    continue
                resultado.setdefault(cod_ibge, {})[var_id] = num
    return resultado


def enriquecer_municipios_ibge(
    territorio_path: Path | None,
    cache_path: Path,
    sede_lat: float = SEDE_LAT_PADRAO,
    sede_lon: float = SEDE_LON_PADRAO,
    delay: float = 0.12,
) -> dict[str, dict[str, Any]]:
    """Enriquece todos os municípios de MG com Localidades + População + PIB + Distância Tecar."""
    cache: dict[str, dict[str, Any]] = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))

    territorio_set: set[str] = set()
    if territorio_path and territorio_path.exists():
        territorio_set = {
            chave_mun(linha)
            for linha in territorio_path.read_text(encoding="utf-8").splitlines()
            if linha.strip() and not linha.strip().startswith("#")
        }

    print("Consultando localidades de MG no IBGE...")
    st_loc, locs = http_json("https://servicodados.ibge.gov.br/api/v1/localidades/estados/MG/municipios", timeout=25)
    if st_loc != 200 or not isinstance(locs, list):
        sys.exit(f"Falha ao consultar API de Localidades IBGE (HTTP {st_loc}).")

    print("Consultando População (Censo 2022 - SIDRA 4714) e PIB Municipal (SIDRA 5938)...")
    pop_map = buscar_sidra_mg("4714", "93")
    # 37=PIB total (mil R$), 513=VAB Agropecuária, 517=VAB Indústria, 525=VAB Serviços (mil R$)
    pib_map = buscar_sidra_mg("5938", "37|513|517|525")

    alvos_centroide = []
    for item in locs:
        cod = str(item["id"])
        nome = limpa(item["nome"])
        chave = chave_mun(nome)
        no_territorio = chave in territorio_set if territorio_set else True

        reg_imed = ((item.get("regiao-imediata") or {}).get("nome")) or ""
        reg_inter = (((item.get("regiao-imediata") or {}).get("regiao-intermediaria") or {}).get("nome")) or ""
        micro = ((item.get("microrregiao") or {}).get("nome")) or ""

        p_info = pop_map.get(cod, {})
        pib_info = pib_map.get(cod, {})

        registro = cache.get(chave, {})
        registro.update({
            "chave": chave,
            "ibge": cod,
            "municipio": nome,
            "uf": "MG",
            "area_tecar": no_territorio,
            "regiao_imediata": limpa(reg_imed),
            "regiao_intermediaria": limpa(reg_inter),
            "microrregiao": limpa(micro),
            "populacao": int(round(p_info["93"])) if "93" in p_info else registro.get("populacao"),
            # PIB em mil reais na tabela 5938 -> armazena em mil reais
            "pib_mil": round(pib_info["37"], 1) if "37" in pib_info else registro.get("pib_mil"),
            "pib_agro_mil": round(pib_info["513"], 1) if "513" in pib_info else registro.get("pib_agro_mil"),
            "pib_ind_mil": round(pib_info["517"], 1) if "517" in pib_info else registro.get("pib_ind_mil"),
            "pib_serv_mil": round(pib_info["525"], 1) if "525" in pib_info else registro.get("pib_serv_mil"),
        })
        cache[chave] = registro

        # Busca centróide apenas para os municípios do Território Tecar (ou todos se não houver arquivo)
        if no_territorio and (registro.get("lat") is None or registro.get("lon") is None):
            alvos_centroide.append((chave, cod))

    print(f"Buscando centróides/distâncias para {len(alvos_centroide)} município(s) do território...")
    for idx, (chave, cod) in enumerate(alvos_centroide, 1):
        url = f"https://servicodados.ibge.gov.br/api/v3/malhas/municipios/{cod}?formato=application/vnd.geo+json&qualidade=minima"
        st, geo = http_json(url, timeout=20, tentativas=2, delay_base=0.8)
        if st == 200 and isinstance(geo, dict):
            lat, lon = extrair_centroide_geojson(geo)
            if lat is not None and lon is not None:
                cache[chave]["lat"] = lat
                cache[chave]["lon"] = lon
                cache[chave]["dist_sede_km"] = haversine_km(sede_lat, sede_lon, lat, lon)
        if idx % 30 == 0 or idx == len(alvos_centroide):
            print(f"  [{idx}/{len(alvos_centroide)}] malhas IBGE processadas")
        if delay > 0 and idx < len(alvos_centroide):
            time.sleep(delay)

    # Recalcula distância para itens já em cache se o usuário mudou --sede-lat/--sede-lon
    for reg in cache.values():
        if reg.get("lat") is not None and reg.get("lon") is not None:
            reg["dist_sede_km"] = haversine_km(sede_lat, sede_lon, float(reg["lat"]), float(reg["lon"]))

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

    if territorio_set:
        encontrados = sum(1 for c in territorio_set if c in cache)
        faltantes = sorted(territorio_set - set(cache))
        print(f"Território Tecar coberto no IBGE: {encontrados}/{len(territorio_set)} municípios.")
        if faltantes:
            print(f"Aviso: municípios do território não casados no IBGE: {faltantes}")

    return cache


def exportar_csv_ibge(cache: dict[str, dict[str, Any]], pasta_saida: Path) -> None:
    pasta_saida.mkdir(parents=True, exist_ok=True)
    campos = [
        "ibge", "municipio", "uf", "area_tecar", "regiao_imediata", "regiao_intermediaria",
        "populacao", "pib_mil", "pib_agro_mil", "pib_ind_mil", "pib_serv_mil",
        "lat", "lon", "dist_sede_km",
    ]
    with (pasta_saida / "municipios_enriquecidos.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";")
        w.writeheader()
        for row in sorted(cache.values(), key=lambda x: (not x.get("area_tecar"), x.get("municipio", ""))):
            w.writerow({k: row.get(k, "") for k in campos})


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Enriquecimento público (BrasilAPI + IBGE) para o painel JAC.")
    parser.add_argument("--planilhas", help="Planilha(s) .xlsx separadas por vírgula para extrair CNPJs PJ.")
    parser.add_argument("--territorio", default="painel/territorio_tecar.txt", help="Lista de municípios do território.")
    parser.add_argument("--saida", default="saida/enriquecimento", help="Diretório de saída e caches incrementais.")
    parser.add_argument("--somente-ibge", action="store_true", help="Executa apenas o enriquecimento IBGE dos municípios.")
    parser.add_argument("--somente-cnpj", action="store_true", help="Executa apenas o enriquecimento de CNPJs via BrasilAPI.")
    parser.add_argument("--limite-cnpj", type=int, default=None, help="Limita quantos CNPJs novos consultar nesta execução.")
    parser.add_argument("--delay", type=float, default=0.35, help="Intervalo em segundos entre requisições BrasilAPI.")
    parser.add_argument("--reconsultar-erros", action="store_true", help="Tenta novamente CNPJs que falharam em execuções anteriores.")
    parser.add_argument("--sede-lat", type=float, default=SEDE_LAT_PADRAO, help="Latitude da sede Tecar (padrão: BH).")
    parser.add_argument("--sede-lon", type=float, default=SEDE_LON_PADRAO, help="Longitude da sede Tecar (padrão: BH).")
    parser.add_argument("--fonte", choices=["receita", "brasilapi"], default="receita",
                        help="receita (padrão): casa localmente, sem enviar nada. brasilapi: envia cada CNPJ ao serviço.")
    parser.add_argument("--mes-receita", default="2026-12", help="Pasta AAAA-MM dos Dados Abertos.")
    args = parser.parse_args()

    pasta_saida = Path(args.saida)
    pasta_saida.mkdir(parents=True, exist_ok=True)

    if not args.somente_cnpj:
        ibge_cache = enriquecer_municipios_ibge(
            territorio_path=Path(args.territorio) if args.territorio else None,
            cache_path=pasta_saida / "cache_ibge_mg.json",
            sede_lat=args.sede_lat,
            sede_lon=args.sede_lon,
        )
        exportar_csv_ibge(ibge_cache, pasta_saida)
        print(f"IBGE salvo em: {pasta_saida / 'cache_ibge_mg.json'} e municipios_enriquecidos.csv")

    if not args.somente_ibge:
        if not args.planilhas:
            sys.exit("Informe --planilhas <arquivo.xlsx> (ou use --somente-ibge).")
        lista_planilhas = [x.strip() for x in args.planilhas.split(",") if x.strip()]
        cnpjs = extrair_cnpjs_planilhas(lista_planilhas)
        cnpj_cache = receita_local(cnpjs, pasta_saida / "cache_cnpj.json", args.mes_receita) if args.fonte == "receita" else enriquecer_cnpjs(
            cnpjs=cnpjs,
            cache_path=pasta_saida / "cache_cnpj.json",
            delay=args.delay,
            limite=args.limite_cnpj,
            reconsultar_erros=args.reconsultar_erros,
        )
        exportar_csvs_cnpj(cnpj_cache, pasta_saida)
        ok = sum(1 for v in cnpj_cache.values() if v.get("status_http") == 200)
        print(f"CNPJs enriquecidos (HTTP 200): {ok}/{len(cnpj_cache)} — salvos em {pasta_saida}")


if __name__ == "__main__":
    main()