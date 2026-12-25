"""Monta o site de homologação em site/: o sistema de verdade, por perfil, com dados fictícios e API simulada.

    python -m homologacao.construir

O HTML de cada perfil sai do próprio servidor (login, carteira e anonimização reais), num banco temporário.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["LICITACOES_AUTO"] = "0"
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.servidor import api, banco, importar, usuarios  # noqa: E402

from . import simular  # noqa: E402

RAIZ, PASTA = simular.RAIZ, simular.PASTA
SITE = RAIZ / "site"
REPO = "https://github.com/" + os.environ.get("GITHUB_REPOSITORY", "sizervincio-cyber/JACTECAR")
# página, login, papel, carteira, nome
PERFIS = [("index", "gestor", "gestor", "rua", "Gestor"), ("vendedor-a", "vendedora", "vendedor", "rua", "Vendedor A"),
          ("vendedor-b", "vendedorb", "vendedor", "rua", "Vendedor B"), ("licitacoes", "licitacoes", "vendedor", "licitacao", "Vendedor Licitações"),
          ("corporativo", "corporativo", "vendedor", "corporativo", "Vendedor Corporativo")]
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
       "connect-src 'none'; form-action 'none'; base-uri 'none'")


def versao():
    git = lambda *a: subprocess.run(["git", *a], cwd=RAIZ, capture_output=True, text=True).stdout.strip()
    commit = os.environ.get("GITHUB_SHA") or git("rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        commit = ""
    return {"versao": (RAIZ / "VERSION").read_text().strip(), "publicado": datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M"),
            "fuso": "horário de Brasília", "commit": commit, "dados": simular.AVISO}


def faixa(v, pagina):
    c = f'<a href="{REPO}/commit/{v["commit"]}" target="_blank" rel="noopener">{v["commit"][:7]}</a>' if v["commit"] else "local"
    perfis = "".join(f'<option value="{p}.html"{" selected" if p == pagina else ""}>{escape(n)}</option>' for p, *_, n in PERFIS)
    return (f'<div id="hml"><p><b>Homologação · {v["dados"]}</b></p>'
            f'<label>Ver como <select id="hml-perfil">{perfis}</select></label>'
            f'<button type="button" id="hml-zerar" title="Registros ficam só neste aparelho">Apagar meus registros</button>'
            f'<p id="hml-versao">Versão {escape(v["versao"])} · {v["publicado"]} · commit {c}</p></div>')


def pagina(html, v, nome, mock):
    est = RAIZ / "app" / "servidor" / "estatico"
    js = lambda t: t.replace("</script", "<\\/script")
    inj = [
        ("<head>", f'<head>\n<meta http-equiv="Content-Security-Policy" content="{CSP}">\n<meta name="robots" content="noindex,nofollow">\n<meta name="referrer" content="no-referrer">'),
        ('<link rel="stylesheet" href="/estatico/sistema.css">', f"<style>{(est / 'sistema.css').read_text(encoding='utf-8')}{(PASTA / 'faixa.css').read_text(encoding='utf-8')}</style>"),
        ('<script src="/estatico/sistema.js"></script>',
         f"<script>window.MOCK={simular._js(mock)}</script><script>{js((PASTA / 'api_falsa.js').read_text(encoding='utf-8'))}\naplicarCorrecoes(D)</script>"
         f"<script>{js((est / 'sistema.js').read_text(encoding='utf-8'))}</script>"),
    ]
    for a, b in inj:
        if html.count(a) != 1:
            raise SystemExit(f"modelo mudou: {a} aparece {html.count(a)} vezes")
        html = html.replace(a, b)
    return re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + faixa(v, nome), html, count=1)


def construir():
    simular.exigir_copia_limpa()
    d = simular.dados()
    simular.gravar_saida(d)
    v = versao()
    shutil.rmtree(SITE, ignore_errors=True)
    SITE.mkdir()
    with tempfile.TemporaryDirectory() as t:
        motor = banco.conectar(f"sqlite:///{t}/h.db")
        for _, login, papel, carteira, nome in PERFIS:
            usuarios.criar(motor, login, papel, nome, "homologacao-" + login, carteira=carteira)
        importar.gravar(motor, d)
        importar.dividir_territorio(motor, None)
        app = api.criar_app(motor)
        for pag, login, papel, carteira, nome in PERFIS:
            c = TestClient(app, headers={"x-requisicao": "jac"})
            assert c.post("/api/entrar", json={"login": login, "senha": "homologacao-" + login}).status_code == 200
            html = c.get("/").text
            raizes = set(json.loads(html.split("const D=", 1)[1].split(";\n", 1)[0])["raizes"]) - {""}
            C = banco.clientes.c
            with motor.connect() as cx:
                linhas = cx.execute(select(C.raiz, C.nome, C.cidade, C.score, C.faixa, C.acao, C.oferta, C.unidades, C.ciclo, C.segmento)
                                    .where(C.na_carga, C.na_area, C.raiz.in_(raizes)).order_by(C.score.desc(), C.unidades.desc())).mappings().all()
                linhas = [{**x, "responsavel": api.responsavel(cx, x)} for x in linhas]
            mock = {"usuario": {"nome": nome, "papel": papel}, "clientes": linhas,
                    "segmentos": d["segCli"], "territorio": c.get("/api/territorio").json() if papel != "vendedor" else None}
            (SITE / f"{pag}.html").write_text(pagina(html, v, pag, mock), encoding="utf-8")
        motor.dispose()
    (SITE / "versao.json").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    (SITE / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    (SITE / ".nojekyll").touch()
    print(json.dumps(v, ensure_ascii=False), *(f"{p.name}:{p.stat().st_size // 1024}KB" for p in sorted(SITE.iterdir())))


if __name__ == "__main__":
    construir()
