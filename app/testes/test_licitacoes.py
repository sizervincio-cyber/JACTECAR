"""Coletor de licitações (PNCP) sem rede, e a tela que mostra o resultado."""
import io
import json
import urllib.parse
from pathlib import Path

import pytest

from painel import licitacoes as lic

PAINEL = Path("saida/inteligencia_jac.html")


def compra(seq, objeto, encerra="2027-01-20T09:00:00", uf="MG"):
    return {"numeroControlePNCP": f"x-{seq}", "objetoCompra": objeto, "dataEncerramentoProposta": encerra,
            "valorTotalEstimado": 1000.0, "anoCompra": 2026, "sequencialCompra": seq, "modalidadeNome": "Pregão - Eletrônico",
            "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": "Órgão de Teste"},
            "unidadeOrgao": {"municipioNome": "Belo Horizonte", "ufSigla": uf}}


@pytest.mark.parametrize("objeto,tipo", [
    ("Aquisição de caminhão toco com carroceria", "Compra"),
    ("Aquisição de veículo tipo furgão 0 km", "Compra"),
    ("Locação de caminhão basculante", "Locação"),
    ("Registro de preços para aquisição de van de passageiros", "Compra"),
    ("Aquisição de peças para caminhão", None),
    ("Serviço de manutenção de veículos e caminhões", None),
    ("Aquisição de pneus para vans", None),
    ("Aquisição de material de escritório", None),
    ("Aquisição de ambulância tipo furgão", None),
])
def test_classifica_pelo_objeto(objeto, tipo):
    assert lic.classificar(objeto) == tipo


def test_coleta_pagina_filtra_e_monta_o_link():
    pedidos = []

    def abrir(req, timeout):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(req.full_url).query))
        pedidos.append(q)
        dados = []
        if q["codigoModalidadeContratacao"] == "6":
            dados = [compra(1, "Aquisição de caminhão")] if q["pagina"] == "1" else [compra(2, "Aquisição de van elétrica"), compra(1, "Aquisição de caminhão")]
        return io.BytesIO(json.dumps({"data": dados, "paginasRestantes": int(q["pagina"] == "1" and bool(dados))}).encode())

    saida = lic.coletar("2027-03-31", abrir=abrir, pausa=0)
    assert [x["link"] for x in saida["editais"]] == ["https://pncp.gov.br/app/editais/00000000000000/2026/1",
                                                     "https://pncp.gov.br/app/editais/00000000000000/2026/2"]
    assert saida["editais"][1]["eletrico"] is True and saida["falhas"] == []
    assert all(q["uf"] == "MG" and q["dataFinal"] == "20270331" for q in pedidos)


def test_falha_de_uma_modalidade_fica_registrada():
    def abrir(req, timeout):
        raise OSError("sem rede")

    saida = lic.coletar("2027-03-31", abrir=abrir, pausa=0, tentativas=1)
    assert saida["editais"] == [] and len(saida["falhas"]) == len(lic.MODALIDADES)


def test_nada_coletado_nao_apaga_o_arquivo_anterior(tmp_path):
    arq = tmp_path / "l.json"
    arq.write_text("anterior")
    with pytest.raises(SystemExit):
        lic.gravar({"editais": [], "falhas": ["6"]}, arq)
    assert arq.read_text() == "anterior"


@pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")
def test_tela_lista_o_edital_e_so_aceita_link_do_pncp(tmp_path):
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    dados = {"coletado": "2026-12-24", "uf": "MG", "falhas": [], "editais": [
        {"orgao": "Órgão <img src=x onerror=alert(1)>", "municipio": "Belo Horizonte", "objeto": "Aquisição de caminhão", "tipo": "Compra",
         "eletrico": False, "encerra": "2027-01-20T09:00:00", "valor": 1000, "modalidade": "Pregão", "link": "javascript:alert(1)"},
        {"orgao": "Prefeitura", "municipio": "Betim", "objeto": "Locação de van", "tipo": "Locação", "eletrico": False,
         "encerra": "2027-02-01T09:00:00", "valor": None, "modalidade": "Pregão", "link": "https://pncp.gov.br/app/editais/1/2026/2"}]}
    texto = PAINEL.read_text(encoding="utf-8")
    marca = texto[texto.index("const LIC="):].split(";\n", 1)[0]
    arq = tmp_path / "p.html"
    arq.write_text(texto.replace(marca, "const LIC=" + json.dumps(dados).replace("<", "\\u003c"), 1), encoding="utf-8")
    with sync_playwright() as p:
        fixo = Path("/opt/pw-browsers/chromium")
        b = p.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        pg = b.new_page(viewport={"width": 390, "height": 800})
        pg.goto(arq.as_uri())
        r = pg.evaluate("""()=>{aba=ABAS.indexOf('Licitações');render();const c=document.querySelector('#corpo');c.querySelectorAll('[data-ver]').forEach(b=>b.click());
          return {t:c.innerText,links:[...c.querySelectorAll('a')].map(a=>a.href),img:c.querySelectorAll('img').length,
          sobra:document.documentElement.scrollWidth-innerWidth}}""")
        b.close()
    assert "Betim" in r["t"] and "não informado" in r["t"] and r["img"] == 0 and r["sobra"] <= 1
    assert r["links"] == ["https://pncp.gov.br/app/editais/1/2026/2"]


@pytest.mark.parametrize("objeto,tipo", [
    ("Compactadora e ensacadora de silagem, nova e montada, com chassi de 1 ou 2 eixos", None),
    ("Aquisição de veículo automotor seminovo ou usado, tipo utilitário esportivo (SUV)", None),
    ("Aquisição de uma viatura nova utilitário tipo SUV", None),
    ("Fornecimento de produtos de limpeza e demais utilitários", None),
    ("Contratação de serviços contínuos de transporte de passageiros em veículos tipo VAN", None),
    ("Contratação de empresa especializada para transporte de materiais com utilização de caminhão", None),
    ("Locação de máquinas pesadas e caminhões, com operador ou motorista", None),
    ("Serviços de patrulhas mecanizadas compostas por caminhões", None),
    ("Aquisição de veículos de passeio, vans de passageiros, ambulâncias simples remoção e pick-ups", "Compra"),
    ("Aquisição de caminhão para transporte de materiais da prefeitura", "Compra"),
    ("Aquisição de veículo utilitário tipo furgão, zero quilômetro", "Compra"),
    ("Registro de preços para aquisição de veículos automotores utilitários", "Compra"),
    ("Aquisição de ambulância tipo A Furgão, destinada à Secretaria de Saúde", None),
])
def test_objetos_reais_do_pncp(objeto, tipo):
    assert lic.classificar(objeto) == tipo
