"""O sistema abre as telas do painel, mas cada perfil só recebe os próprios clientes."""
import json

from fastapi.testclient import TestClient

from app.servidor import api, importar, usuarios

from .conftest import dados_exemplo


def com_painel():
    d = dados_exemplo(n=8)
    d["painel"] = {"clientes": d["clientes"], "clientesInfo": [{"ativa": True, "tel": f"(31) 9000-000{k}"} for k in range(8)],
                   "linhas": d["linhas"], "dims": d["dims"], "meta": d["meta"]}
    return d


def dados_da_pagina(html):
    return json.loads(html.split("const D=", 1)[1].split(";\n", 1)[0])


def test_sem_login_aparece_so_a_entrada(motor):
    importar.gravar(motor, com_painel())
    r = TestClient(api.criar_app(motor)).get("/")
    assert r.status_code == 200 and "Senha" in r.text
    assert "EMPRESA" not in r.text and "const D=" not in r.text


def test_vendedor_recebe_o_mercado_sem_os_clientes_dos_outros(motor, entrar):
    importar.gravar(motor, com_painel())
    importar.dividir_territorio(motor, None)
    ana, gestao = entrar("ana"), entrar("dir")
    minhas = {x["raiz"] for x in ana.get("/api/carteira").json()["itens"]}

    d = dados_da_pagina(ana.get("/").text)
    nomes = {n for n in d["clientes"] if n}
    assert len(nomes) == len(minhas) < 8
    assert sum(1 for i in d["clientesInfo"] if i) == len(minhas)
    assert len(d["linhas"]) == len(com_painel()["linhas"])  # o mercado continua inteiro
    assert {r[10] for r in d["linhas"] if r[10] >= 0} == {k for k, n in enumerate(d["clientes"]) if n}
    assert {d["raizes"][k] for k, n in enumerate(d["clientes"]) if n} == minhas
    assert len({n for n in dados_da_pagina(gestao.get("/").text)["clientes"] if n}) == 8


def test_pagina_do_sistema_so_fala_com_o_proprio_servidor(motor, entrar):
    importar.gravar(motor, com_painel())
    r = entrar("dir").get("/")
    assert "connect-src 'self'" in r.headers["content-security-policy"]
    assert 'http-equiv="Content-Security-Policy"' not in r.text
    assert "/estatico/sistema.js" in r.text and r.headers["cache-control"] == "no-store"


def test_licitacao_e_corporativo_nao_tem_a_mesa_filtrada(motor, entrar):
    usuarios.criar(motor, "lic", "vendedor", "Lic", "senha-lic", carteira="licitacao")
    importar.gravar(motor, com_painel())
    assert dados_da_pagina(entrar("lic").get("/").text)["carteiraEspecial"] is True
    assert "carteiraEspecial" not in dados_da_pagina(entrar("ana").get("/").text)
