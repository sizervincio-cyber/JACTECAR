"""Monta a tela do sistema a partir do mesmo modelo do painel em arquivo."""
import json
import re
from pathlib import Path

from painel import produtos

from . import regras

RAIZ = Path(__file__).resolve().parents[2]
ESTATICO = Path(__file__).parent / "estatico"
CSP_PAINEL = ("default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
              "img-src data:; connect-src 'self'; form-action 'self'; frame-ancestors 'none'")
CLI, TIPO = 10, 5
MINIMO = 5  # empresas por tipo de proprietário para o tipo aparecer ao vendedor
# cliente alheio vira um código negativo que diz só o público, para meta e divisão saírem iguais às da gestão
ANONIMO = {"rua": -2, "corporativo": -3, "licitacao": -4, "fora": -5}

_MOLDE = """<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>JAC Inteligência de Mercado</title><link rel="stylesheet" href="/estatico/entrada.css"><main>{}</main></html>"""
ENTRADA = _MOLDE.format("""<form id="f"><h1>JAC Inteligência de Mercado</h1>
<label>Login<input id="login" autocomplete="username" autocapitalize="none" required></label>
<label>Senha<input id="senha" type="password" autocomplete="current-password" required></label>
<p id="erro" role="alert"></p><button>Entrar</button></form><script src="/estatico/entrada.js"></script>""")
SEM_CARGA = _MOLDE.format("<h1>Nenhuma base carregada</h1><p>Peça ao administrador para importar a planilha.</p>")


def _js(valor):
    return json.dumps(valor, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _esconder_tipo_raro(dados, donos):
    """Tipo de proprietário com poucas empresas, ou com nome de empresa, revelaria quem é o cliente alheio."""
    tipos, empresas = dados["dims"]["tipo"], {}
    for r, dono in zip(dados["linhas"], donos):
        if dono >= 0:
            empresas.setdefault(r[TIPO], set()).add(dono)
    if "JURIDICA" not in tipos:
        tipos = [*tipos, "JURIDICA"]
    comum = tipos.index("JURIDICA")
    raros = {t for t, c in empresas.items() if t != comum and (len(c) < MINIMO or tipos[t].startswith("PARCEIRO"))}
    trocar = lambda r: comum if r[TIPO] in raros and r[CLI] < 0 else r[TIPO]
    usados = sorted({trocar(r) for r in dados["linhas"]})
    novo = {t: k for k, t in enumerate(usados)}
    dados["linhas"] = [[*r[:TIPO], novo[trocar(r)], *r[TIPO + 1:]] for r in dados["linhas"]]
    dados["dims"]["tipo"] = [tipos[t] for t in usados]


def painel(dados, usuario, visiveis, atualizando=False, correcoes=None):
    """visiveis=None: gestão vê tudo. Vendedor recebe o mercado inteiro, mas só a identidade dos seus clientes."""
    if usuario["papel"] == "vendedor" and usuario["carteira"] != "rua":
        dados["carteiraEspecial"] = True
    if correcoes:  # antes de esconder os clientes alheios
        infos = dados.get("clientesInfo") or [None] * len(dados["clientes"])
        dados["clientesInfo"] = [{**(i or {"ativa": True}), "ativAuto": (i or {}).get("ativ"), "ativ": correcoes[r], "ativManual": True}
                                 if r in correcoes else i for r, i in zip(dados["raizes"], infos)]
    if visiveis is not None:
        meus = {k for k, r in enumerate(dados["raizes"]) if r in visiveis}
        donos = [r[CLI] for r in dados["linhas"]]
        publico = regras.publicos(dados)  # antes de apagar nomes e cadastro
        dados["clientes"] = [n if k in meus else "" for k, n in enumerate(dados["clientes"])]
        dados["clientesInfo"] = [i if k in meus else None for k, i in enumerate(dados.get("clientesInfo") or [])]
        dados["raizes"] = [r if k in meus else "" for k, r in enumerate(dados["raizes"])]
        dados["linhas"] = [r if r[CLI] < 0 or r[CLI] in meus else [*r[:CLI], ANONIMO[publico[r[CLI]]], *r[CLI + 1:]] for r in dados["linhas"]]
        _esconder_tipo_raro(dados, donos)
    html = (RAIZ / "painel" / "template.html").read_text(encoding="utf-8")
    html = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>\n?', "", html)
    info = produtos.infojac()
    html = html.replace("/*INFOJAC*/null", _js(info))
    coleta = RAIZ / "saida" / "licitacoes.json"
    try:
        licit = json.loads(coleta.read_text(encoding="utf-8"))
        if isinstance(licit, dict) and isinstance(licit.get("editais"), list) and isinstance(licit.get("falhas"), list):
            html = html.replace("/*LICIT*/null", _js({**licit, "atualizando": atualizando}))
    except (OSError, ValueError):
        pass  # sem coleta válida, a aba não aparece
    antes, depois = html.split("/*DADOS*/null", 1)
    # antes do painel: a tela inicial e a visão dependem do papel
    antes = antes.replace("</head>", f'<script>window.USUARIO={_js({"nome": usuario["nome"], "papel": usuario["papel"]})}</script></head>', 1)
    extra = ('<link rel="stylesheet" href="/estatico/sistema.css"><script src="/estatico/sistema.js"></script>\n</body>')
    return antes + _js(dados) + ";\n" + depois.lstrip(";").replace("</body>", extra)
