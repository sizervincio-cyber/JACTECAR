"""Base 100% fictícia para a homologação e para os testes. Não lê nenhuma planilha: tudo sai de uma semente fixa.

As empresas, compras, telefones e editais não existem. As marcas concorrentes são "MARCA A" a "MARCA F" de propósito:
número inventado não pode ser atribuído a uma marca real numa página pública.
"""
import json
import random
from pathlib import Path

import pandas as pd

from painel import gerar_painel as g
from painel import produtos

PASTA = Path(__file__).parent
RAIZ = PASTA.parent
g.TERRITORIO = PASTA / "territorio_demo.txt"
CLIENTES, AVISO = 900, "DADOS SIMULADOS"

# (faixa, tração, modelos, preço base, peso)
FAIXAS = [
    ("01 - Van", "4x2", ["FURGAO S1", "FURGAO S2", "FURGAO S2 AMB"], 260, 20), ("02 - Chassi até 3,9 t", "4x2", ["LEVE S3"], 240, 9),
    ("03 - Chassi 4 a 7,4 t", "4x2", ["LEVE S6"], 290, 5), ("05 - 7,5 a 9,5 Ton", "4x2", ["MEDIO S9", "MEDIO S9 PLUS"], 380, 19),
    ("06 - 9,6 a 11,5 Ton", "4x2", ["MEDIO S11", "MEDIO S11 LX"], 420, 14), ("07 - 11,6 a 13,5 Ton", "4x2", ["MEDIO S13"], 470, 7),
    ("08 - 13,6 a 15,9 Ton", "4x2", ["MEDIO S15"], 500, 4), ("09 - 16 Ton On-Road", "4x2", ["PESADO S17"], 560, 9),
    ("10 - 23 Ton On-Road", "6x2", ["PESADO S24"], 650, 8), ("11 - 26 Ton Off-Road", "6x4", ["PESADO S26 OFF"], 780, 3),
    ("15 - Cavalo mecânico", "6x4", ["TRATOR S45"], 900, 2),
]
MARCAS = ["MARCA A", "MARCA B", "MARCA C", "MARCA D", "MARCA E", "MARCA F"]
# (nome, CNAE, descrição, vertical, peso)
RAMOS = [
    ("TRANSPORTADORA", "4930202", "Transporte rodoviário de carga", "Transporte e Logística", 24), ("DISTRIBUIDORA", "4639701", "Comércio atacadista de alimentos", "Alimentos", 12),
    ("CONSTRUTORA", "4120400", "Construção de edifícios", "Construção e Mineração", 9), ("LATICINIOS", "1052000", "Fabricação de laticínios", "Alimentos", 8),
    ("MATERIAIS", "4744099", "Varejo de materiais de construção", "Varejo", 9), ("SUPERMERCADO", "4711302", "Supermercado", "Varejo", 7),
    ("METALURGICA", "2542000", "Fabricação de artigos de serralheria", "Indústria", 7), ("MOVEIS", "4754701", "Varejo de móveis", "Varejo", 6),
    ("AGROPECUARIA", "1066000", "Fabricação de alimentos para animais", "Agro", 5), ("MINERACAO", "0810006", "Extração de areia", "Construção e Mineração", 4),
    ("AMBIENTAL", "3811400", "Coleta de resíduos", "Coleta", 3), ("LOCADORA", "7711000", "Locação de automóveis sem condutor", "Locação de Veículos", 4),
    ("SERVICOS", "8211300", "Serviços de escritório", "Serviços / Outros", 4),
]


def cidades():
    return json.loads((PASTA / "municipios.json").read_text(encoding="utf-8"))


def _cadastro(tipo_nome, cnae, desc, vertical, cidade, i, publico=False, ativa=True):
    return {"status_http": 200, "vertical": vertical, "porte": "DEMAIS" if i % 3 else "MICRO EMPRESA", "situacao": "ATIVA" if ativa else "BAIXADA",
            "ativa": ativa, "eh_publico": publico, "capital_social": 1000 * (i % 90 + 10), "cnae_principal": cnae, "cnae_desc": desc, "uf": "MG",
            "municipio": cidade, "bairro": "BAIRRO SIMULADO", "cep": "00000-000", "telefone": "(31) 0000-0000",
            "socios": [f"SOCIO SIMULADO {i}"], "perfil_urbano": cnae.startswith(("4639", "4711", "3811"))}


def base():
    """Planilha detalhada, cadastro das empresas e cubo nacional, todos fictícios."""
    s = random.Random(20260930)
    mun = cidades()
    nomes, pesos = [v["municipio"].upper() for v in mun.values()], [v["populacao"] ** .8 for v in mun.values()]
    clientes, cadastro = [], {}

    def novo(nome, tipo, cidade, compras, ramo, publico=False, ativa=True, com_cadastro=True, novato=False):
        i = len(clientes) + 1
        cnpj = f"{90000000 + i:08d}000100"
        clientes.append((f"{nome} SIMULADA {i:04d}", tipo, cnpj, cidade, compras, novato))
        if com_cadastro:
            cadastro[cnpj] = _cadastro(nome, *ramo, cidade, i, publico, ativa)

    for _ in range(CLIENTES):
        r = s.choices(RAMOS, [x[4] for x in RAMOS])[0]
        loc = r[0] == "LOCADORA"
        compras = min(60, 1 + int(s.paretovariate(1.3 if not loc else .8)))
        novo(r[0], "LOCADORA" if loc and s.random() < .7 else "JURIDICA", s.choices(nomes, pesos)[0], compras, r[1:4],
             ativa=s.random() > .02, com_cadastro=s.random() > .01, novato=s.random() < .1)
    orgao = ("8411600", "Administração pública em geral", "Setor Público")
    for c in nomes[:60]:
        novo("PREFEITURA", "GOVERNO", c, s.randint(1, 9), orgao, publico=True)
    for c in nomes[:9]:
        novo("CONSORCIO INTERMUNICIPAL", "CONSÓRCIO", c, s.randint(1, 5), ("8660700", "Apoio à gestão de saúde", "Setor Público"), publico=True)
    novo("CONSORCIO INTERMUNICIPAL DE SAUDE", "CONSÓRCIO", nomes[0], 3, ("8690999", "Atenção à saúde", "Serviços / Outros"))
    novo("ADMINISTRADORA DE CONSORCIO", "CONSÓRCIO", nomes[0], 2, ("6619399", "Auxiliar financeiro", "Serviços / Outros"))
    for tipo, n in (("BANCO", 6), ("CONCESSIONÁRIA", 8), ("MONTADORA", 2)):
        for _ in range(n):
            novo(tipo.replace("Á", "A"), tipo, nomes[0], s.randint(3, 25), ("6440900", "Arrendamento mercantil", "Serviços / Outros"))

    linhas, inicio, fim = [], pd.Timestamp("2022-01-04"), pd.Timestamp("2026-09-30")
    dias = (fim - inicio).days

    def compra(nome, tipo, doc, cidade, dia, faixa, marca):
        f = FAIXAS[faixa]
        data = inicio + pd.Timedelta(days=int(dia))
        mensal = s.random() < .3 or tipo == "GOVERNO" and s.random() < .2
        linhas.append({
            "CHASSI": f"SIMULADO{len(linhas):09d}", "PREÇO": None if s.random() < .05 else f[3] * 1000 + 1000 * s.randint(-30, 40),
            "DATA_COMPLETA": data.replace(day=1) if mensal and data.replace(day=1) >= inicio else data, "TRAÇÃO": f[1],
            "REDE/MONTADORA": "NÃO INFORMADO" if mensal else s.choice(["CONCESSIONÁRIO"] * 5 + ["FÁBRICA"]),
            "MODELO": s.choice(f[2]), "MARCA_COMPLETA": MARCAS[marca], "SEGMENTAÇÃO_1": f[0],
            "RAZAO_SOCIAL": None if mensal else f"REVENDA SIMULADA {marca * 2 + s.randint(1, 2):02d}", "CNPJ_RAZAO SOCIAL": None,
            "MUNICIPIO": cidade, "C_CPFCNPJPROPRIETARIO": doc, "C_TIPOCNPJPROPRIETARIO": tipo, "C_NOMEPROPRIETARIO": nome,
            "CNAE": cadastro.get(doc, {}).get("cnae_principal")})

    for nome, tipo, doc, cidade, compras, novato in clientes:
        casa, marca = s.choices(range(len(FAIXAS)), [f[4] for f in FAIXAS])[0], s.choices(range(6), [30, 24, 18, 12, 9, 7])[0]
        if "LOCADORA" in nome:
            casa = 0
        eventos = max(1, min(compras, s.randint(1, 6)))
        quando = [s.randint(dias - 300 if novato else 0, dias) for _ in range(eventos)]
        for j in range(compras):
            faixa = casa if s.random() < .75 else s.choices(range(len(FAIXAS)), [f[4] for f in FAIXAS])[0]
            compra(nome, tipo, doc, cidade, min(dias, quando[j % eventos] + s.randint(0, 6)), faixa, marca if s.random() < .7 else s.randrange(6))
    for i in range(350):  # pessoa física: sem nome nem documento
        compra("PESSOA SIMULADA", "FISICA", None, s.choices(nomes, pesos)[0], s.randint(0, dias), s.choices(range(len(FAIXAS)), [f[4] for f in FAIXAS])[0], s.randrange(6))
    compra(*clientes[0][:4], dias, 3, 0)
    linhas[-1].update({"DATA_COMPLETA": fim, "REDE/MONTADORA": "CONCESSIONÁRIO"})  # fixa a data de referência

    ufs = ["BA", "ES", "GO", "MG", "PR", "RJ", "RS", "SC", "SP"]
    cubo = [[a, m, u, b, f, s.randint(1, 40) * (3 if ufs[u] == "SP" else 1)] for a in range(2020, 2027) for m in range(1, 13 if a < 2026 else 10)
            for u in range(len(ufs)) for b in range(6) for f in range(len(FAIXAS)) if s.random() < .25]
    df = pd.DataFrame(linhas)
    mens = int((df["REDE/MONTADORA"] == "NÃO INFORMADO").sum())
    extra = {"brasil": {"uf": ufs, "marca": MARCAS, "seg": [f[0] for f in FAIXAS], "linhas": cubo, "ini": "01/2020", "fim": "09/2026"},
             "cortado": True, "outras": mens, "comMun": mens}
    return df, cadastro, extra


def editais():
    s, saida = random.Random(7), []
    for i, v in enumerate(list(cidades().values())[:14]):
        ele = i % 6 == 2
        n = CLIENTES + i + 1  # a prefeitura desta cidade em base(): o edital aparece na ficha dela
        saida.append({"orgao": f"PREFEITURA SIMULADA {n:04d}", "raiz": f"{90000000 + n:08d}", "municipio": v["municipio"],
                      "objeto": f"[EDITAL SIMULADO] {'Aquisição de van elétrica' if ele else 'Aquisição de caminhão leve com carroceria' if i % 3 else 'Locação de caminhão'} para a prefeitura",
                      "tipo": "Compra" if ele or i % 3 else "Locação", "eletrico": ele, "encerra": f"2099-{i % 12 + 1:02d}-{s.randint(1, 28):02d}T09:00:00",
                      "valor": 1000.0 * s.randint(180, 900), "modalidade": "Pregão - Eletrônico", "link": "https://pncp.gov.br/app/editais"})
    return {"coletado": "2026-09-30", "uf": "MG", "falhas": [], "editais": saida}


def dados():
    """Mesmo caminho da carga real: devolve o que `importar.gravar` recebe."""
    df, cadastro, extra = base()
    avisos = g.conferir(df, extra, conferir_cnpj=False)  # CNPJ fictício não tem dígito verificador
    d = g.montar(df, cadastro, cidades())
    d["meta"]["qualidade"] = avisos
    tela = dict(d)
    g.completar(tela, extra)
    tela.pop("_raizes")
    d["meta"], d["painel"] = tela["meta"], tela
    area = g.territorio()
    d["area"] = {m for m in d["dims"]["mun"] if g.chave_mun(m) in area}
    return d


def _js(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


PRIVADOS = ("territorio_tecar.txt", "referencia_modelos.csv", "grupos_concessionarias.json", "infojac.json")


def exigir_copia_limpa():
    """Nunca mistura simulação com a máquina que tem a base real."""
    marcas = {"inteligencia_jac.html": AVISO, "licitacoes.json": "[EDITAL SIMULADO]"}
    pasta = RAIZ / "saida"
    reais = [f"painel/{n}" for n in PRIVADOS if (RAIZ / "painel" / n).exists()]
    for p in pasta.iterdir() if pasta.exists() else []:
        if p.name not in marcas or marcas[p.name] not in p.read_text(encoding="utf-8", errors="replace"):
            reais.append(f"saida/{p.name}")
    if reais:
        raise SystemExit(f"Há arquivos privados ou reais aqui ({', '.join(reais[:4])}). Rode em uma cópia limpa do repositório.")


def gravar_saida(d):
    """Grava em saida/ o painel em arquivo e os editais que os testes e o sistema leem."""
    exigir_copia_limpa()
    alvo = RAIZ / "saida" / "inteligencia_jac.html"
    alvo.parent.mkdir(exist_ok=True)
    (RAIZ / "saida" / "licitacoes.json").write_text(json.dumps(editais(), ensure_ascii=False), encoding="utf-8")
    html = (RAIZ / "painel" / "template.html").read_text(encoding="utf-8")
    html = html.replace("/*INFOJAC*/null", _js(produtos.infojac()))
    html = html.replace("/*LICIT*/null", _js(editais())).replace("/*DADOS*/null", _js(d["painel"]))
    alvo.write_text(html.replace("</body>", f"<!-- {AVISO} --></body>"), encoding="utf-8")
    return alvo


if __name__ == "__main__":
    d = dados()
    print(gravar_saida(d), d["meta"]["total"], "registros,", len(d["clientes"]), "empresas fictícias")
