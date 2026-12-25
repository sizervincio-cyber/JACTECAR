import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.servidor import api, banco, importar

from .conftest import dados_exemplo


def raizes(cliente):
    return {x["raiz"] for x in cliente.get("/api/carteira").json()["itens"]}


def test_sem_login_nao_le_nada(motor):
    c = TestClient(api.criar_app(motor))
    for rota in ("/api/eu", "/api/mesa", "/api/carteira", "/api/clientes/00000000", "/api/funil", "/api/territorio"):
        assert c.get(rota).status_code == 401, rota


def test_vendedores_nao_se_enxergam(entrar):
    ana, beto, gestao = entrar("ana"), entrar("beto"), entrar("dir")
    a, b = raizes(ana), raizes(beto)
    assert a and b and not a & b
    assert raizes(gestao) == a | b
    alheio = next(iter(b))
    assert ana.get(f"/api/clientes/{alheio}").status_code == 404
    assert ana.post(f"/api/clientes/{alheio}/atividades", json={"tipo": "visita"}).status_code == 404
    assert ana.get("/api/territorio").status_code == 403


def test_funil_conta_clientes_e_exige_motivo_de_perda(entrar):
    ana, gestao = entrar("ana"), entrar("dir")
    r = next(iter(raizes(ana)))
    assert ana.post(f"/api/clientes/{r}/atividades", json={"tipo": "perda"}).status_code == 422
    for _ in range(2):
        ana.post(f"/api/clientes/{r}/atividades", json={"tipo": "visita"})
    ana.post(f"/api/clientes/{r}/atividades", json={"tipo": "perda", "motivo": "preço"})
    f = gestao.get("/api/funil").json()
    assert f["etapas"]["visita"] == 1 and f["etapas"]["perda"] == 1
    assert f["motivos"] == [["preço", 1]]
    assert entrar("beto").get("/api/funil").json()["etapas"]["visita"] == 0


def test_visitado_sai_das_cinco_da_semana(entrar):
    ana = entrar("ana")
    primeiro = ana.get("/api/mesa").json()["visitar"][0]["raiz"]
    ana.post(f"/api/clientes/{primeiro}/atividades", json={"tipo": "visita"})
    assert primeiro not in {x["raiz"] for x in ana.get("/api/mesa").json()["visitar"]}


def test_sair_revoga_a_sessao(entrar):
    c = entrar("ana")
    token = c.cookies["sessao"]
    c.post("/api/sair")
    c.cookies.set("sessao", token)
    assert c.get("/api/eu").status_code == 401


def test_cinco_senhas_erradas_bloqueiam(motor):
    c = TestClient(api.criar_app(motor), headers={"x-requisicao": "jac"})
    for _ in range(5):
        assert c.post("/api/entrar", json={"login": "ana", "senha": "errada"}).status_code == 401
    assert c.post("/api/entrar", json={"login": "ana", "senha": "senha-ana"}).status_code == 429


def test_envio_de_outro_site_e_recusado(entrar):
    c = entrar("ana")
    del c.headers["x-requisicao"]
    assert c.post("/api/sair").status_code == 403


def test_recarga_preserva_historico(motor, entrar):
    gestao = entrar("dir")
    gestao.post("/api/clientes/00000000/atividades", json={"tipo": "visita"})
    novos = dados_exemplo()
    novos["linhas"] = [r for r in novos["linhas"] if r[10] != 0]  # o cliente 0 sai da base
    importar.gravar(motor, novos, forcar=True)
    assert "00000000" not in raizes(gestao)
    with motor.connect() as c:
        assert c.execute(select(banco.atividades.c.raiz)).scalars().all() == ["00000000"]


def test_carga_que_encolhe_demais_e_recusada(motor):
    d = dados_exemplo(n=1)
    d["meta"]["total"] = 14  # mesmo número de registros: a queda é só de clientes
    with pytest.raises(ValueError, match="clientes"):
        importar.gravar(motor, d)
    importar.gravar(motor, dados_exemplo(n=1), forcar=True)


def test_roda_em_pasta_recem_descompactada(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    banco.conectar()
    assert (tmp_path / "saida" / "sistema.db").exists()
