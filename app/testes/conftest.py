"""Base sintética pequena: nenhum dado real nos testes de permissão."""
import os

os.environ.setdefault("LICITACOES_AUTO", "0")  # teste não acessa a rede

import pytest
from fastapi.testclient import TestClient

from app.servidor import api, banco, importar, usuarios


def dados_exemplo(n=4):
    linhas = []
    for k in range(n):
        for i in range(k + 2):
            # DIA, ANO, MES, CONC, CANAL, TIPO, MUN, MOD, SEG, TRA, CLI, PRECO, MARCA
            linhas.append([1000 - 200 * i, 2025, 3, 0, 0, 0, k % 2, 0, 0, 0, k, 0, 0])
    return {
        "meta": {"refDia": 1100, "ref": "30/09/2026", "total": len(linhas), "cortado": True},
        "dims": {"conc": ["Loja A"], "tipo": ["EMPRESA"], "mun": ["CIDADE UM", "CIDADE DOIS"], "modelo": ["CARRO X"],
                 "seg": ["05 - 7,5 a 9,5 Ton"], "tracao": ["4x2"], "marca": ["OUTRA"]},
        "linhas": linhas, "clientes": [f"EMPRESA {k}" for k in range(n)], "_raizes": [f"{k:08d}" for k in range(n)],
        "clientesInfo": [], "area": {"CIDADE UM", "CIDADE DOIS"},
    }


@pytest.fixture
def motor(tmp_path):
    url = os.environ.get("TEST_DATABASE_URL")  # use um banco só de teste: as tabelas são apagadas
    m = banco.conectar(url or f"sqlite:///{tmp_path}/t.db")
    if url:
        banco.md.drop_all(m)
        banco.md.create_all(m)
    for login, papel in [("dir", "diretor"), ("ana", "vendedor"), ("beto", "vendedor")]:
        usuarios.criar(m, login, papel, login.title(), "senha-" + login)
    importar.gravar(m, dados_exemplo())
    importar.dividir_territorio(m, None)
    return m


@pytest.fixture
def entrar(motor):
    def _entrar(login):
        c = TestClient(api.criar_app(motor), headers={"x-requisicao": "jac"})
        assert c.post("/api/entrar", json={"login": login, "senha": "senha-" + login}).status_code == 200
        return c
    return _entrar
