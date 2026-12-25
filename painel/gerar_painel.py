#!/usr/bin/env python3
"""Gera um painel HTML único (offline) a partir da planilha de emplacamentos,
integrando opcionalmente os caches de enriquecimento (BrasilAPI/CNPJ e IBGE).

Uso retrocompatível:
  python painel/gerar_painel.py <planilha.xlsx[,outra.xlsx]> [saida/painel.html] [areas.csv]

Uso com enriquecimento explícito:
  python painel/gerar_painel.py <planilha.xlsx[,outra.xlsx]> saida/inteligencia_jac.html \\
      --areas areas_vendedores.csv \\
      --cnpj-cache saida/enriquecimento/cache_cnpj.json \\
      --ibge-cache saida/enriquecimento/cache_ibge_mg.json

Se --cnpj-cache / --ibge-cache não forem passados, o script procura automaticamente em
`saida/enriquecimento/` quando os arquivos existirem.

Melhorias integradas nesta versão:
  - Resolve D8: usa o CNPJ completo (14 dígitos) no cache enriquecido para identificar o
    município real da filial antes de recorrer à raiz (8 dígitos).
  - Enriquece clientes PJ com vertical econômica, porte, situação cadastral (sinalizando
    inativas/baixadas), capital social, bairro/CEP, telefone cadastral e sócios (sem CPF).
  - Melhora a sinalização de perfil urbano/elétrico combinando CNAE da planilha + CNAEs
    principal e secundários da Receita Federal/BrasilAPI.
  - Enriquece municípios com código IBGE, região imediata, população, PIB por setor e
    distância em km até a sede da Tecar.

O HTML contém dados comerciais: não versionar. Placa, chassi, CPF e nome de
pessoa física NÃO são exportados.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

try:
    from painel import produtos, qualidade, segmentos  # dentro do sistema
except ImportError:
    import produtos  # rodando o arquivo direto
    import qualidade
    import segmentos  # rodando o arquivo direto

ABA = "Planilha2"
OBRIG = [
    "CHASSI", "PREÇO", "DATA_COMPLETA", "TRAÇÃO", "REDE/MONTADORA", "MODELO", "MARCA_COMPLETA",
    "SEGMENTAÇÃO_1", "RAZAO_SOCIAL", "CNPJ_RAZAO SOCIAL", "MUNICIPIO",
    "C_CPFCNPJPROPRIETARIO", "C_TIPOCNPJPROPRIETARIO", "C_NOMEPROPRIETARIO",
]

# Grupo econômico pela raiz do CNPJ. Confirmar com o negócio antes de usar em meta ou comissão.
# O arquivo é privado (fora do Git): {"raiz do CNPJ": "nome do grupo"}. Sem ele, vale o nome da planilha.
_grupos = Path(__file__).parent / "grupos_concessionarias.json"
GRUPOS = json.loads(_grupos.read_text(encoding="utf-8")) if _grupos.exists() else {}


TERRITORIO = Path(__file__).parent / "territorio_tecar.txt"  # privado; só homologacao/simular.py aponta para outro


def territorio() -> set[str]:
    """Cidades da Área Tecar."""
    if not TERRITORIO.exists():
        sys.exit(f"Falta painel/{TERRITORIO.name} (arquivo privado). Nada foi gerado.")
    return {chave_mun(x) for x in TERRITORIO.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")}


# Atividades (prefixo CNAE) com perfil de rota urbana e retorno à base: hipótese para elétrico.
CNAE_URBANO = (
    "4930201",  # carga rodoviária municipal
    "3811", "3812",  # coleta de resíduos
    "4635", "1122",  # bebidas
    "4639", "4691", "4711", "4637",  # atacado de alimentos e supermercados
    "5310", "5320",  # correio e entregas
    "4644", "4771",  # distribuição farmacêutica
)


def cnae(v: Any) -> str:
    if pd.isna(v):
        return ""
    d = re.sub(r"\D", "", str(int(v)) if isinstance(v, float) else str(v))
    return d.zfill(7) if d else ""


def cnpj14(doc: Any) -> str | None:
    """CNPJ completo (14 dígitos). Repõe zeros à esquerda perdidos pelo Excel."""
    if pd.isna(doc):
        return None
    if isinstance(doc, float):
        doc = int(doc)
    d = re.sub(r"\D", "", str(doc))
    return d.zfill(14) if d and len(d) <= 14 and int(d) else None


def raiz(doc: Any) -> str | None:
    """Raiz do CNPJ (8 dígitos)."""
    c = cnpj14(doc)
    return c[:8] if c else None


def limpa(t: Any) -> str:
    return re.sub(r"\s+", " ", str(t)).strip()


def nome_curto(t: Any) -> str:
    return re.sub(r"\s+(LTDA\.?|S\.?/?A\.?|EIRELI|ME|EPP)$", "", limpa(t).upper()).title()


def indexar(valores: list[Any]) -> tuple[list[Any], list[int]]:
    lista = sorted(set(valores))
    pos = {v: i for i, v in enumerate(lista)}
    return lista, [pos[v] for v in valores]


# grafias antigas na base -> nome oficial do IBGE
GRAFIAS = {"BRASOPOLIS": "BRAZOPOLIS", "GOUVEA": "GOUVEIA", "ITABIRINHA DE MANTENA": "ITABIRINHA", "QUELUZITA": "QUELUZITO", "PINGO DAGUA": "PINGO D AGUA"}


def chave_mun(t: Any) -> str:
    return re.sub(
        r"[^A-Z0-9]+", " ",
        unicodedata.normalize("NFKD", limpa(t)).encode("ascii", "ignore").decode().upper(),
    ).strip()


def carregar_json_opcional(caminho: Path | None) -> dict[str, Any]:
    if caminho and caminho.exists():
        return json.loads(caminho.read_text(encoding="utf-8"))
    return {}


def mapa(nomes, territorio, pasta):
    """Junta a malha do IBGE aos municípios da base. Sem os arquivos, o painel sai sem mapa."""
    malha, ibge = pasta / "malha_mg.json", pasta / "municipios_ibge.json"
    if not (malha.exists() and ibge.exists()):
        print("Mapa: malha não encontrada (rode painel/baixar_malha.py)")
        return None
    nome = {str(m["id"]): m["nome"] for m in json.loads(ibge.read_text(encoding="utf-8"))}
    indice = {chave_mun(m): i for i, m in enumerate(nomes)}
    saida = []
    for f in json.loads(malha.read_text(encoding="utf-8"))["features"]:
        cod, geo = str(f["properties"]["codarea"]), f["geometry"]
        poligonos = geo["coordinates"] if geo["type"] == "MultiPolygon" else [geo["coordinates"]]
        n = nome.get(cod, cod)
        saida.append({"cod": cod, "n": n, "i": indice.get(chave_mun(n), -1), "a": int(chave_mun(n) in territorio),
                      "p": [[[round(x, 3), round(y, 3)] for x, y in p[0]] for p in poligonos]})
    fora = sorted(set(indice) - {chave_mun(m["n"]) for m in saida})
    print(f"Mapa: {len(saida)} municípios; sem correspondência na malha: {len(fora)} {fora[:8]}")
    return saida


def segmento(marca: str, modelo: str, classe: str, tracao: str) -> str:
    """Segmento por PBT, deduzido do nome do modelo (a exportação nacional não traz PBT)."""
    m = limpa(modelo).upper()
    if classe == "VAN":
        return "01 - Van"
    if classe == "TRACTOR":
        return "15 - Cavalo mecânico"
    t = None
    if "EXPRESS" in m or "MASTER" in m or "DUCATO" in m:
        t = 3.5
    elif "DAILY" in m:
        g = re.search(r"DAILY (\d\d)", m)
        t = int(g[1]) / 10 if g else None
    elif "BENZ" in m or "M.BENZ" in m or "MB " in m:
        g = re.search(r"(?<!\d)([345])1[3-7]", m)
        t = {"3": 3.5, "4": 4.1, "5": 5.0}[g[1]] if g else None
    elif "TECTOR" in m:
        g = re.search(r"TECTOR (\d{1,2})-\d{3}", m) or re.search(r"TECTOR (\d{2})0E", m)
        t = int(g[1]) if g else None
    elif marca == "VOLKSWAGEN":
        g = re.search(r"(\d{1,2})\.\d{3}", m) or re.search(r"E DELIVERY (\d\d)", m)
        t = int(g[1]) if g else None
    elif "FOTON" in m:
        t = next((v for k, v in (("315", 3.5), ("715", 7), ("916", 9), ("1217", 12), ("1722", 17)) if k in m), None)
    pesado = {
        "6x4": "11 - 26 Ton Off-Road",
        "8x2": "12 - 29 Ton 8x2/8x4 (4th axle)",
        "8x4": "12 - 29 Ton 8x2/8x4 (4th axle)",
    }
    if tracao in pesado and (t is None or t >= 16):
        return pesado[tracao]
    if t is None:  # Volvo e outros sem PBT no nome: pela tração
        return {"4x2": "09 - 16 Ton On-Road", "6x2": "10 - 23 Ton On-Road"}.get(tracao, "99 - Não classificado")
    for limite, nome in (
        (3.9, "02 - Chassi até 3,9 t"), (7.4, "03 - Chassi 4 a 7,4 t"), (9.5, "05 - 7,5 a 9,5 Ton"),
        (11.5, "06 - 9,6 a 11,5 Ton"), (13.5, "07 - 11,6 a 13,5 Ton"), (15.9, "08 - 13,6 a 15,9 Ton"),
        (19, "09 - 16 Ton On-Road"),
    ):
        if t <= limite:
            return nome
    return "10 - 23 Ton On-Road"


OBRIG_NACIONAL = ["Data", "UF", "Marca", "Modelo", "Classificação", "Tração", "Chassi", "Preço", "Tipo", "C_CPFCNPJPROPRIETARIO", "Cliente"]


def abrir(arq: str, ler: Any) -> Any:
    """Abre o arquivo ou para com o motivo, sem repetir conteúdo dele na mensagem."""
    nome = Path(arq).name
    if not Path(arq).is_file():
        sys.exit(f"{nome}: arquivo não encontrado. Nada foi alterado.")
    try:
        return ler(arq)
    except Exception:
        sys.exit(f"{nome}: não foi possível abrir; o arquivo está corrompido ou não é do tipo esperado. Nada foi alterado.")


def nacional(arq: str) -> tuple[pd.DataFrame, bool]:
    df = abrir(arq, lambda a: pd.read_excel(a, dtype={"C_CPFCNPJPROPRIETARIO": str, "Chassi": str}))
    if faltam := [c for c in OBRIG_NACIONAL if c not in df.columns]:
        sys.exit(f"{Path(arq).name}: sem a aba {ABA} da base detalhada e sem estas colunas da exportação nacional: {faltam}. Nada foi alterado.")
    qualidade.limpar(df, [c for c in OBRIG_NACIONAL if c != "Data"])
    df["Chassi"] = df["Chassi"].map(qualidade.chassi)
    df["UF"] = df["UF"].map(qualidade.uf)
    cortado = bool(df["Data"].astype(str).str.contains("exceeded the allowed volume", case=False).any())
    df["Data"] = pd.to_datetime(df["Data"].where(df["Data"].map(lambda v: hasattr(v, "year"))), errors="coerce")
    lidas = len(df)
    df = df.dropna(subset=["Data", "UF", "Marca", "Modelo"])
    df = df[~(df["Chassi"].notna() & df["Chassi"].duplicated())].reset_index(drop=True)
    df["seg"] = [segmento(*x) for x in zip(df["Marca"], df["Modelo"], df["Classificação"], df["Tração"])]
    df.attrs["descartadas"] = lidas - len(df)
    if not lidas or df.attrs["descartadas"] / lidas > qualidade.DESCARTE_NACIONAL:
        sys.exit(qualidade.mensagem([f"{lidas - len(df)} de {lidas} linhas da exportação nacional seriam descartadas: "
                                     "sem data, com data em texto, sem UF válida (como MG), marca ou modelo, ou com chassi repetido"]))
    if not (df["UF"] == "MG").any():
        sys.exit(qualidade.mensagem(["a exportação nacional não tem nenhuma linha com UF igual a MG"]))
    return df, cortado


def cubo(df: pd.DataFrame) -> dict[str, Any]:
    g = df.assign(a=df["Data"].dt.year, m=df["Data"].dt.month).groupby(["a", "m", "UF", "Marca", "seg"]).size()
    dims = {k: sorted({i[p] for i in g.index}) for p, k in ((2, "uf"), (3, "marca"), (4, "seg"))}
    pos = {k: {v: i for i, v in enumerate(l)} for k, l in dims.items()}
    linhas = [[int(a), int(m), pos["uf"][u], pos["marca"][b], pos["seg"][s], int(q)] for (a, m, u, b, s), q in g.items()]
    return {**dims, "linhas": linhas, "ini": df["Data"].min().strftime("%m/%Y"), "fim": df["Data"].max().strftime("%m/%Y")}


def carregar(caminho: str, cnpj_cache: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any] | None]:
    partes, nac, receita = [], [], {}
    # Pré-popula mapa de municípios da filial a partir do cache BrasilAPI (CNPJ completo de 14 dígitos — resolve D8)
    for c14, info in cnpj_cache.items():
        if info.get("status_http") == 200 and info.get("uf") and info.get("municipio"):
            receita[c14] = (info["uf"], info["municipio"])

    for arq in caminho.split(","):
        arq = arq.strip()
        if not arq:
            continue
        if arq.lower().endswith(".csv"):
            t = abrir(arq, qualidade.csv).dropna()
            if faltam := [c for c in ("cnpj", "uf", "municipio") if c not in t.columns]:
                sys.exit(f"{Path(arq).name}: faltam as colunas {faltam}; use ponto e vírgula como separador. Nada foi alterado.")
            for c, u, m in zip(t["cnpj"], t["uf"], t["municipio"]):
                c_norm = cnpj14(c)
                if c_norm and c_norm not in receita:
                    receita[c_norm] = (limpa(u).upper(), limpa(m).upper())
            continue
        if ABA not in abrir(arq, lambda a: pd.ExcelFile(a).sheet_names):
            nac.append(arq)
            continue
        parte = pd.read_excel(arq, sheet_name=ABA, dtype={"CNPJ_RAZAO SOCIAL": str, "C_CPFCNPJPROPRIETARIO": str})
        faltam = [c for c in OBRIG if c not in parte.columns]
        if faltam:
            sys.exit(f"{arq}: cabeçalho obrigatório ausente: {faltam}")
        partes.append(parte)
    if not partes:
        sys.exit("Falta a base detalhada (aba Planilha2). Nada foi gerado.")
    if len(nac) > 1:
        sys.exit(f"Há mais de um arquivo sem a aba {ABA}: {', '.join(Path(n).name for n in nac)}. "
                 "Só a exportação nacional pode vir sem ela. Nada foi alterado.")
    df = pd.concat(partes, ignore_index=True)
    qualidade.limpar(df, ["CHASSI", "PREÇO", "DATA_COMPLETA", "MODELO", "MARCA_COMPLETA", "MUNICIPIO",
                          "C_CPFCNPJPROPRIETARIO", "C_TIPOCNPJPROPRIETARIO", "C_NOMEPROPRIETARIO"])
    df["CHASSI"] = df["CHASSI"].map(qualidade.chassi)
    df["MUNICIPIO"] = df["MUNICIPIO"].map(lambda m: GRAFIAS.get(chave_mun(m), m), na_action="ignore")
    extra = None
    if nac:
        # a detalhada é avaliada antes de juntar: a conversão de data abaixo esconderia texto e número de série
        if erros := qualidade.avaliar(df)["erros"]:
            sys.exit(qualidade.mensagem(erros))
        br, cortado = nacional(nac[0])
        df["DATA_COMPLETA"] = pd.to_datetime(df["DATA_COMPLETA"])
        conhecido_filial: dict[str, Counter] = {}
        conhecido_raiz: dict[str, Counter] = {}
        for d, m in zip(df["C_CPFCNPJPROPRIETARIO"], df["MUNICIPIO"]):
            if pd.notna(m):
                c14 = cnpj14(d)
                r8 = raiz(d)
                if c14:
                    conhecido_filial.setdefault(c14, Counter())[limpa(m)] += 1
                if r8:
                    conhecido_raiz.setdefault(r8, Counter())[limpa(m)] += 1
        conhecido_filial_top = {k: v.most_common(1)[0][0] for k, v in conhecido_filial.items()}
        conhecido_raiz_top = {k: v.most_common(1)[0][0] for k, v in conhecido_raiz.items()}

        mg = br[(br["UF"] == "MG") & br["Data"].between(df["DATA_COMPLETA"].min(), df["DATA_COMPLETA"].max())]
        sem_chassi = int(mg["Chassi"].isna().sum())
        mg = mg[mg["Chassi"].notna() & ~mg["Chassi"].isin(df["CHASSI"])]

        def cidade(doc: Any, tipo: Any) -> str | None:
            if "FIS" in str(tipo).upper().replace("Í", "I"):
                return None
            c14 = cnpj14(doc)
            if not c14:
                return None
            # 1º: filial exata (14 dígitos) na base detalhada
            if c14 in conhecido_filial_top:
                return conhecido_filial_top[c14]
            # 2º: filial exata (14 dígitos) no cache BrasilAPI / Receita Federal (resolve D8)
            uf, m = receita.get(c14, (None, None))
            if m:
                return limpa(m) if uf == "MG" else "SEDE FORA DE MG"
            # 3º: fallback pela raiz (8 dígitos) na base detalhada
            r8 = c14[:8]
            if r8 in conhecido_raiz_top:
                return conhecido_raiz_top[r8]
            return None

        mun = [cidade(d, t) for d, t in zip(mg["C_CPFCNPJPROPRIETARIO"], mg["Tipo"])]
        novo = pd.DataFrame({
            "CHASSI": mg["Chassi"], "PREÇO": pd.to_numeric(mg["Preço"], errors="coerce"), "DATA_COMPLETA": mg["Data"],
            "TRAÇÃO": mg["Tração"], "REDE/MONTADORA": "NÃO INFORMADO", "MODELO": mg["Modelo"],
            "MARCA_COMPLETA": mg["Marca"], "SEGMENTAÇÃO_1": mg["seg"], "MUNICIPIO": mun,
            "C_CPFCNPJPROPRIETARIO": mg["C_CPFCNPJPROPRIETARIO"], "C_TIPOCNPJPROPRIETARIO": mg["Tipo"],
            "C_NOMEPROPRIETARIO": mg["Cliente"],
        })
        extra = {
            "descartadas": br.attrs.get("descartadas", 0), "semChassi": sem_chassi,
            "brasil": cubo(br), "cortado": cortado, "outras": len(novo),
            "comMun": int(sum(m is not None and m != "SEDE FORA DE MG" for m in mun)),
        }
        df = pd.concat([df, novo], ignore_index=True)
    return df, extra


def conferir(df: pd.DataFrame, extra: dict[str, Any] | None, **opcoes: Any) -> dict[str, Any]:
    """Trava de qualidade: para com o motivo ou devolve os avisos, que vão para a tela Governança."""
    r = qualidade.avaliar(df, **opcoes)
    if r["erros"]:
        if any("sem município" in e for e in r["erros"]):
            r["erros"].append("para completar os municípios, informe também o CSV de municípios (municipios_cnpj.csv)")
        sys.exit(qualidade.mensagem(r["erros"]))
    # aprovada: preço vira número e modelo vazio ganha rótulo, para o cálculo não quebrar
    df["PREÇO"] = pd.to_numeric(df["PREÇO"], errors="coerce")
    df["MODELO"] = df["MODELO"].fillna("NÃO INFORMADO")
    if extra and not extra.get("outras", 1):
        r["avisos"].append("a exportação nacional não acrescentou nenhum registro de Minas no período da base detalhada")
    if extra and extra.get("semChassi"):
        r["avisos"].append(f"{extra['semChassi']} linhas de Minas na exportação nacional sem chassi: fora da base do estado")
    if extra and extra.get("descartadas"):
        r["avisos"].append(f"{extra['descartadas']} linhas da exportação nacional descartadas: sem data, UF, marca ou modelo, ou com chassi repetido")
    for a in r["avisos"]:
        print(f"Aviso de qualidade: {a}")
    return {"avisos": r["avisos"]}


def com_documento(nome: str) -> bool:
    return any(len(re.sub(r"\D", "", x)) >= 7 for x in re.findall(r"\d(?:[ .\-/]?\d)*", nome or ""))


def pessoa(tipo: Any, nome: Any) -> bool:
    t = unicodedata.normalize("NFKD", str(tipo)).encode("ascii", "ignore").decode().upper()
    return "FIS" in t or t == "NAO INFORMADO" or pd.isna(nome) or com_documento(str(nome))


def montar(df: pd.DataFrame, cnpj_cache: dict[str, Any], ibge_cache: dict[str, Any]) -> dict[str, Any]:
    # Concessionária faturadora (o "vendedor" disponível na base)
    raizes = df["CNPJ_RAZAO SOCIAL"].map(raiz)
    nomes: dict[str | None, Counter] = {}
    for r, n in zip(raizes, df["RAZAO_SOCIAL"]):
        if pd.notna(n):
            nomes.setdefault(r, Counter())[nome_curto(n)] += 1
    conc = [GRUPOS.get(r) or (nomes[r].most_common(1)[0][0] if r in nomes else "Não informado") for r in raizes]

    # Cliente: PJ pela raiz do CNPJ (mantendo mapeamento dos CNPJs completos de 14 dígitos da filial).
    tipos = df["C_TIPOCNPJPROPRIETARIO"].fillna("NÃO INFORMADO").map(limpa)
    chaves = [
        None if pessoa(t, n) else raiz(d)
        for t, d, n in zip(tipos, df["C_CPFCNPJPROPRIETARIO"], df["C_NOMEPROPRIETARIO"])
    ]
    cnpjs_linha = [
        None if pessoa(t, n) else cnpj14(d)
        for t, d, n in zip(tipos, df["C_CPFCNPJPROPRIETARIO"], df["C_NOMEPROPRIETARIO"])
    ]

    cont: dict[str, Counter] = {}
    filiais_por_raiz: dict[str, Counter] = {}
    for k, c14, n in zip(chaves, cnpjs_linha, df["C_NOMEPROPRIETARIO"]):
        if k:
            cont.setdefault(k, Counter())[limpa(n)] += 1
            if c14:
                filiais_por_raiz.setdefault(k, Counter())[c14] += 1

    raizes_ord = sorted(cont)
    ids = {k: i for i, k in enumerate(raizes_ord)}
    clientes = [cont[k].most_common(1)[0][0] for k in raizes_ord]

    # Atividade da planilha + enriquecimento BrasilAPI
    ativ: dict[str, Counter] = {}
    for k, c in zip(chaves, df["CNAE"] if "CNAE" in df else [None] * len(df)):
        if k and cnae(c):
            ativ.setdefault(k, Counter())[cnae(c)] += 1

    urbano: list[int] = []
    clientes_info: list[dict[str, Any] | None] = []
    enriq_ok = 0
    inativas = 0

    for k in raizes_ord:
        # Escolhe a filial (14 dígitos) mais frequente na base; prioriza alguma que exista no cache com HTTP 200
        candidatos = [c14 for c14, _ in filiais_por_raiz.get(k, Counter()).most_common()]
        info = next((cnpj_cache[c14] for c14 in candidatos if c14 in cnpj_cache and cnpj_cache[c14].get("status_http") == 200), None)

        urb_planilha = k in ativ and ativ[k].most_common(1)[0][0].startswith(CNAE_URBANO)
        urb_api = bool(info and info.get("perfil_urbano"))
        urbano.append(int(urb_planilha or urb_api))

        if info:
            enriq_ok += 1
            if not info.get("ativa", True):
                inativas += 1
            socios_limpos = [s for s in (info.get("socios") or []) if not com_documento(s)]
            clientes_info.append({
                "vertical": info.get("vertical") or "Serviços / Outros",
                "porte": info.get("porte") or "",
                "situacao": info.get("situacao") or "DESCONHECIDA",
                "ativa": bool(info.get("ativa", True)),
                "ehPublico": bool(info.get("eh_publico", False)),
                "capital": round(float(info.get("capital_social") or 0), 2),
                "cnae": info.get("cnae_principal") or "",
                "cnaeDesc": info.get("cnae_desc") or "",
                "ativ": segmentos.classificar(info.get("cnae_principal"), bool(info.get("eh_publico", False))),
                "uf": info.get("uf") or "",
                "munFilial": info.get("municipio") or "",
                "bairro": info.get("bairro") or "",
                "cep": info.get("cep") or "",
                "tel": info.get("telefone") or "",
                "socios": socios_limpos,
            })
        else:
            clientes_info.append(None)

    dims: dict[str, list[Any]] = {}
    cols: list[list[int]] = []
    for chave, serie in [
        ("conc", conc),
        ("canal", df["REDE/MONTADORA"].map(limpa)),
        ("tipo", tipos),
        ("mun", df["MUNICIPIO"].fillna("NÃO INFORMADO").map(limpa)),
        ("modelo", df["MODELO"].map(lambda m: re.sub(r"^[^/ ]+/", "", limpa(m)))),
        ("seg", df["SEGMENTAÇÃO_1"].map(limpa)),
        ("tracao", df["TRAÇÃO"].map(limpa)),
        ("marca", df["MARCA_COMPLETA"].fillna("NÃO INFORMADA").map(lambda m: limpa(m).upper())),
    ]:
        dims[chave], col = indexar(list(serie))
        cols.append(col)

    # Enriquecimento IBGE alinhado ao índice de dims["mun"]
    mun_info: list[dict[str, Any] | None] = []
    mun_enriq_ok = 0
    for m_nome in dims["mun"]:
        reg = ibge_cache.get(chave_mun(m_nome))
        if reg:
            mun_enriq_ok += 1
            mun_info.append({
                "ibge": reg.get("ibge"),
                "regiao": reg.get("regiao_imediata") or "",
                "pop": reg.get("populacao"),
                "pibMil": reg.get("pib_mil"),
                "pibAgro": reg.get("pib_agro_mil"),
                "pibInd": reg.get("pib_ind_mil"),
                "pibServ": reg.get("pib_serv_mil"),
                "distKm": reg.get("dist_sede_km"),
                "lat": reg.get("lat"),
                "lon": reg.get("lon"),
            })
        else:
            mun_info.append(None)

    datas = pd.to_datetime(df["DATA_COMPLETA"])
    base = pd.Timestamp("2022-01-01")
    preco = df["PREÇO"].round().astype("Int64")
    linhas = [
        [
            int((d - base).days), int(d.year), int(d.month), *[c[i] for c in cols[:-1]],
            ids.get(chaves[i], -1), None if pd.isna(preco[i]) else int(preco[i]), cols[-1][i],
        ]
        for i, d in enumerate(datas)
    ]

    repetidos = df["PREÇO"].value_counts()
    meta = {
        "total": len(df), "ini": datas.min().strftime("%d/%m/%Y"), "ref": datas.max().strftime("%d/%m/%Y"),
        "refDia": int((datas.max() - base).days), "refAno": int(datas.max().year),
        "refMD": [int(datas.max().month), int(datas.max().day)],
        "marcas": sorted(df["MARCA_COMPLETA"].dropna().unique().tolist()),
        "semDoc": int(df["C_CPFCNPJPROPRIETARIO"].isna().sum()),
        "pf": int((tipos == "FISICA").sum()),
        "precoRepetido": int(repetidos[repetidos >= 20].sum()),
        "enriquecimento": {
            "cnpjTotal": len(clientes),
            "cnpjEnriquecidos": enriq_ok,
            "cnpjInativos": inativas,
            "munTotal": len(dims["mun"]),
            "munEnriquecidos": mun_enriq_ok,
        },
    }
    return {
        "meta": meta,
        "dims": dims,
        "clientes": clientes,
        "_raizes": raizes_ord,  # chave estável para o sistema; não vai para o HTML
        "urbano": urbano,
        "clientesInfo": clientes_info,
        "segCli": list(segmentos.SEGMENTOS),
        "munInfo": mun_info,
        "linhas": linhas,
    }


def areas(caminho: str, municipios: list[str]) -> tuple[list[str], list[int]]:
    """Liga cada município a um vendedor. Devolve (nomes, índice por município)."""
    df = abrir(caminho, qualidade.csv).rename(columns=str.lower)
    if not {"municipio", "vendedor"} <= set(df.columns):
        sys.exit("areas.csv precisa das colunas municipio;vendedor")

    df = df.dropna(subset=["municipio", "vendedor"])
    mapa = {chave_mun(m): limpa(v) for m, v in zip(df["municipio"], df["vendedor"]) if limpa(v)}
    if len(mapa) < len(df):
        sys.exit("areas.csv com cidade repetida ou vendedor em branco; deixe uma linha por cidade. Nada foi gerado.")
    if not mapa:
        sys.exit("areas.csv sem nenhum vendedor preenchido. Nada foi gerado.")
    sobra = set(mapa) - {chave_mun(m) for m in municipios}
    if sobra:
        print(f"Aviso: {len(sobra)} município(s) do areas.csv não existem na base: {sorted(sobra)[:5]}")
    return indexar([mapa.get(chave_mun(m), "Sem vendedor") for m in municipios])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Gera o painel HTML offline de Inteligência JAC.")
    parser.add_argument("planilhas", help="Planilha(s) .xlsx (e opcional CSV da Receita) separadas por vírgula.")
    parser.add_argument("destino", nargs="?", default="saida/inteligencia_jac.html", help="Caminho do HTML de saída.")
    parser.add_argument("areas_pos", nargs="?", default=None, help="CSV opcional municipio;vendedor (posicional).")
    parser.add_argument("--areas", dest="areas_opt", default=None, help="CSV opcional municipio;vendedor.")
    parser.add_argument("--cnpj-cache", default=None, help="JSON de cache gerado por enriquecer_base.py.")
    parser.add_argument("--ibge-cache", default=None, help="JSON IBGE gerado por enriquecer_base.py.")
    return parser.parse_args()


def completar(dados: dict[str, Any], extra: dict[str, Any] | None, areas_path: str | None = None) -> None:
    """Acrescenta território, mapa, referência técnica, visão Brasil e áreas. Usado também pelo sistema."""
    cidades = territorio()
    dados["area"] = [int(chave_mun(m) in cidades) for m in dados["dims"]["mun"]]
    desenho = mapa(dados["dims"]["mun"], cidades, Path(__file__).parent)
    if desenho:
        dados["mapa"] = desenho
    ref = Path(__file__).parent / "referencia_modelos.csv"
    for privado in (ref, _grupos):
        if not privado.exists() and TERRITORIO.parent == ref.parent:
            print(f"Aviso: painel/{privado.name} não encontrado; a carga segue sem ele.")
    if ref.exists():
        t = pd.read_csv(ref, sep=";", dtype=str, encoding="utf-8-sig").fillna("")
        dados["ref"] = {r["modelo"]: {k: r[k] for k in ("potencia", "pbt_kg", "preco_fipe", "km_l", "fonte") if r.get(k)} for _, r in t.iterrows()}
    print(f"Território: {len(cidades)} municípios, {sum(dados['area'])} com registro na base")

    if extra:
        dados["brasil"] = extra.pop("brasil")
        dados["meta"].update(extra)
    if areas_path:
        dados["vend"], dados["munVend"] = areas(areas_path, dados["dims"]["mun"])


def main() -> None:
    args = parse_args()
    destino = Path(args.destino)
    areas_path = args.areas_opt or args.areas_pos

    # Auto-detecção dos caches em saida/enriquecimento/ quando não informados
    cnpj_cache_path = Path(args.cnpj_cache) if args.cnpj_cache else Path("saida/enriquecimento/cache_cnpj.json")
    ibge_cache_path = Path(args.ibge_cache) if args.ibge_cache else Path("saida/enriquecimento/cache_ibge_mg.json")
    cnpj_cache = carregar_json_opcional(cnpj_cache_path)
    ibge_cache = carregar_json_opcional(ibge_cache_path)

    try:
        df, extra = carregar(args.planilhas, cnpj_cache)
        df["MUNICIPIO"] = df["MUNICIPIO"].map(lambda m: GRAFIAS.get(chave_mun(m), m), na_action="ignore")
        avisos = conferir(df, extra)
        dados = montar(df, cnpj_cache, ibge_cache)
    except Exception as e:  # o texto do erro pode trazer conteúdo da planilha
        sys.exit(qualidade.inesperado(e))
    dados["meta"]["qualidade"] = avisos

    # Trava LGPD: falha imediatamente se sobrar documento pessoal em nome de cliente ou sócio
    if any(map(com_documento, dados["clientes"])):
        sys.exit("Há documento pessoal em nome de cliente. Nada foi gerado.")
    for info in dados["clientesInfo"]:
        if info and any(map(com_documento, info.get("socios") or [])):
            sys.exit("Há documento pessoal em nome de sócio. Nada foi gerado.")

    completar(dados, extra, areas_path)

    modelo = (Path(__file__).parent / "template.html").read_text(encoding="utf-8")
    dados.pop("_raizes", None)
    js = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    info = produtos.infojac()
    modelo = modelo.replace("/*INFOJAC*/null", json.dumps(info, ensure_ascii=False).replace("<", "\\u003c"))
    coleta = Path(__file__).resolve().parent.parent / "saida" / "licitacoes.json"
    if coleta.exists():
        modelo = modelo.replace("/*LICIT*/null", coleta.read_text(encoding="utf-8").replace("<", "\\u003c"))
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(modelo.replace("/*DADOS*/null", js), encoding="utf-8")

    enr = dados["meta"]["enriquecimento"]
    print(
        f"{destino}: {dados['meta']['total']} registros, {len(dados['clientes'])} clientes PJ "
        f"({enr['cnpjEnriquecidos']} enriquecidos, {enr['cnpjInativos']} inativos), "
        f"{enr['munEnriquecidos']}/{enr['munTotal']} municípios com IBGE, "
        f"ref. {dados['meta']['ref']}, {destino.stat().st_size / 1024:.0f} KB"
    )


if __name__ == "__main__":
    main()