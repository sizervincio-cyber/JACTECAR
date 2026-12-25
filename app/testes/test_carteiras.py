from fastapi.testclient import TestClient

from app.servidor import api, banco, importar, regras, usuarios

from .conftest import dados_exemplo


def test_segmento_de_venda():
    assert regras.segmento("GOVERNO", None, 1) == "licitacao"
    assert regras.segmento("EMPRESA", {"ehPublico": True}, 50) == "licitacao"
    assert regras.segmento("LOCADORA", None, 1) == "corporativo"
    assert regras.segmento("EMPRESA", {"vertical": "Locação de Veículos"}, 1) == "corporativo"
    assert regras.segmento("EMPRESA", None, regras.GRANDE_CONTA) == "corporativo"
    assert regras.segmento("EMPRESA", None, regras.GRANDE_CONTA - 1) == "rua"


def test_quatro_vendedores_sem_sobreposicao(tmp_path):
    motor = banco.conectar(f"sqlite:///{tmp_path}/q.db")
    for login, carteira in [("lic", "licitacao"), ("a", "rua"), ("b", "rua"), ("corp", "corporativo")]:
        usuarios.criar(motor, login, "vendedor", login.upper(), "senha-" + login, carteira=carteira)
    dados = dados_exemplo(n=8)  # o cliente k tem k+2 unidades: só o 7 não chega a 10
    dados["clientesInfo"] = [{"ativa": True, "ehPublico": True}, {"ativa": True, "vertical": "Locação de Veículos"}] + [{"ativa": True}] * 6
    dados["linhas"] += [[900, 2025, 3, 0, 0, 0, 0, 0, 0, 0, 7, 0, 0]]  # cliente 7 vira grande conta (10 unidades)
    importar.gravar(motor, dados)
    importar.dividir_territorio(motor, None)

    carteiras = {}
    for login in ("lic", "a", "b", "corp"):
        c = TestClient(api.criar_app(motor), headers={"x-requisicao": "jac"})
        c.post("/api/entrar", json={"login": login, "senha": "senha-" + login})
        carteiras[login] = {x["raiz"] for x in c.get("/api/carteira").json()["itens"]}
        assert carteiras[login] >= {x["raiz"] for x in c.get("/api/mesa").json()["visitar"]} != set(), login
    assert carteiras["lic"] == {"00000000"}
    assert carteiras["corp"] == {"00000001", "00000007"}
    assert len(carteiras["a"] | carteiras["b"]) == 5 and not carteiras["a"] & carteiras["b"]
