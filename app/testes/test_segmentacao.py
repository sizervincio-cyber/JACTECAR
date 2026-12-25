"""Segmentação de clientes por atividade econômica, com correção manual e histórico."""
import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.servidor import banco, importar, paginas, regras
from painel import segmentos

from .conftest import dados_exemplo

PAINEL = Path("saida/inteligencia_jac.html")
precisa = pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")


def dados():
    return json.loads(PAINEL.read_text(encoding="utf-8").split("const D=", 1)[1].split(";\n", 1)[0])


@pytest.fixture(scope="module")
def nav():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as p:
        fixo = Path("/opt/pw-browsers/chromium")
        b = p.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        yield b
        b.close()


@pytest.fixture()
def pg(nav):
    p = nav.new_page(viewport={"width": 1280, "height": 900})
    erros = []
    p.on("pageerror", lambda e: erros.append(str(e)))
    p.goto(PAINEL.resolve().as_uri())
    p.evaluate("()=>{aba=ABAS.indexOf('Segmentação');render()}")
    yield p
    assert erros == []
    p.close()


@pytest.mark.parametrize("cnae,esperado", [
    ("4930202", "Transporte de cargas"), ("4929902", "Transporte de passageiros"), ("5229002", "Reboque e socorro"),
    ("7711000", "Locação de veículos"), ("7719599", "Locação de veículos"), ("7732201", "Locação de máquinas e equipamentos"),
    ("4313400", "Construção e obras"), ("7112000", "Construção e obras"), ("0810006", "Mineração, concreto e pedras"),
    ("2330305", "Mineração, concreto e pedras"), ("4744099", "Material de construção"), ("4711302", "Supermercados e varejo de alimentos"),
    ("4633801", "Atacado e distribuição"), ("1052000", "Indústria de alimentos e bebidas"), ("1066000", "Agronegócio"),
    ("4683400", "Agronegócio"), ("0151201", "Agronegócio"), ("3101200", "Outras indústrias"), ("4754701", "Outros varejos"),
    ("4784900", "Combustíveis, gás e produtos perigosos"), ("4731800", "Combustíveis, gás e produtos perigosos"), ("8411600", "Órgãos públicos"),
    ("3811400", "Resíduos e saneamento"), ("4687703", "Resíduos e saneamento"), ("4511101", "Veículos, peças e oficinas"),
    ("8621601", "Saúde"), ("6550200", "Saúde"), ("4930203", "Combustíveis, gás e produtos perigosos"), ("3511501", "Energia e telecom"), ("6462000", "Serviços e outros"), ("", "Sem cadastro"), (None, "Sem cadastro"),
])
def test_atividade_vira_segmento(cnae, esperado):
    assert segmentos.classificar(cnae) == esperado and esperado in segmentos.SEGMENTOS


def test_orgao_publico_vale_mais_que_a_atividade():
    assert segmentos.classificar("8610101", publico=True) == "Órgãos públicos"


@precisa
def test_todo_cliente_da_base_tem_segmento_do_catalogo():
    d = dados()
    assert d["segCli"] == list(segmentos.SEGMENTOS)
    assert len(d["clientesInfo"]) == len(d["clientes"])
    assert {(i or {}).get("ativ", "Sem cadastro") for i in d["clientesInfo"]} <= set(segmentos.SEGMENTOS)


@precisa
def test_tabela_fecha_com_calculo_independente(pg):
    d = dados()
    ref = d["meta"]["refDia"]
    alvo = pg.evaluate("D.linhas.map(r=>alvo_(r)?1:0)")
    esperado = {}
    for r, a in zip(d["linhas"], alvo):
        if a and r[10] >= 0 and d["area"][r[6]] and r[0] > ref - 365:
            s = (d["clientesInfo"][r[10]] or {}).get("ativ", "Sem cadastro")
            x = esperado.setdefault(s, [set(), 0])
            x[0].add(r[10])
            x[1] += 1
    tela = pg.evaluate("tabelas.segm.linhas.map(l=>[l[0],l[1],l[2],l[3]])")
    assert {t[0]: (t[1], t[2]) for t in tela} == {k: (len(v[0]), v[1]) for k, v in esperado.items()}
    assert all(t[3] <= t[2] for t in tela)


@precisa
def test_clique_no_segmento_filtra_as_outras_telas(pg):
    nome, unidades = pg.evaluate("[tabelas.segm.linhas[0][0],tabelas.segm.linhas[0][2]]")
    pg.click("#corpo [data-f=ativ]")
    assert nome in pg.inner_text("#chips")
    pg.evaluate("()=>{aba=ABAS.indexOf('Control Tower');render()}")
    assert pg.evaluate("ultimos12().filter(alvo_).length") > 0
    pg.evaluate("()=>{aba=ABAS.indexOf('Alvos de conquista');render()}")
    segs = pg.evaluate("[...new Set(tabelas.alvos.linhas.map(l=>l[tabelas.alvos.cab.findIndex(c=>c[0]==='Segmento do cliente')]))]")
    assert len(segs) == 1 and pg.evaluate("h=>location.hash.includes('ativ=')", 0)


@precisa
@pytest.mark.parametrize("largura", [360, 768, 1280, 1920])
def test_tela_cabe(pg, largura):
    pg.set_viewport_size({"width": largura, "height": 900})
    pg.evaluate("render()")
    assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not any(x in pg.inner_text("#corpo") for x in ("undefined", "NaN", "[object"))


# ---------- correção no sistema ----------
def corrigir(c, raiz, segmento="Construção e obras", motivo="visita confirmou"):
    return c.put(f"/api/clientes/{raiz}/segmento", json={"segmento": segmento, "motivo": motivo})


def test_correcao_guarda_historico_e_volta_ao_automatico(entrar, motor):
    c = entrar("dir")
    assert c.get("/api/clientes/00000000/segmento").json() == {"corrigido": None, "historico": []}
    assert corrigir(c, "00000000").status_code == 200
    assert corrigir(c, "00000000", "Agronegócio", "mudou de ramo").status_code == 200
    r = c.get("/api/clientes/00000000/segmento").json()
    assert r["corrigido"] == "Agronegócio" and [h["segmento"] for h in r["historico"]] == ["Agronegócio", "Construção e obras"]
    assert r["historico"][0]["autor"] == "Dir" and r["historico"][0]["motivo"] == "mudou de ramo"
    assert corrigir(c, "00000000", None, "engano").status_code == 200
    r = c.get("/api/clientes/00000000/segmento").json()
    assert r["corrigido"] is None and len(r["historico"]) == 3


def test_correcao_exige_segmento_do_catalogo_e_motivo(entrar):
    c = entrar("dir")
    assert corrigir(c, "00000000", "Inventado").status_code == 422
    assert corrigir(c, "00000000", motivo="  ").status_code == 422
    assert corrigir(c, "99999999").status_code == 404


def test_vendedor_so_corrige_a_propria_carteira(entrar, motor):
    ana = entrar("ana")
    minhas = {x["raiz"] for x in ana.get("/api/carteira").json()["itens"]}
    alheias = {f"{k:08d}" for k in range(4)} - minhas
    assert minhas and alheias
    assert corrigir(ana, min(minhas)).status_code == 200
    for r in alheias:
        assert corrigir(ana, r).status_code == 404 and ana.get(f"/api/clientes/{r}/segmento").status_code == 404
    with motor.connect() as c:
        assert c.scalar(select(func.count()).select_from(banco.correcoes)) == 1


def test_correcao_sobrevive_a_nova_carga(entrar, motor):
    c = entrar("dir")
    corrigir(c, "00000001")
    importar.gravar(motor, dados_exemplo())
    assert c.get("/api/clientes/00000001/segmento").json()["corrigido"] == "Construção e obras"


@precisa
def test_painel_aplica_a_correcao_sem_revelar_cliente_alheio():
    def monta(visiveis):
        d = dados()
        d["raizes"] = [f"{k:08d}" for k in range(len(d["clientes"]))]
        u = {"papel": "gestor" if visiveis is None else "vendedor", "carteira": "rua", "nome": "x"}
        html = paginas.painel(d, u, visiveis, correcoes={"00000000": "Agronegócio", "00000001": "Agronegócio"})
        return json.loads(html.split("const D=", 1)[1].split(";\n", 1)[0])["clientesInfo"]
    g = monta(None)
    assert g[0]["ativ"] == g[1]["ativ"] == "Agronegócio" and g[0]["ativManual"] is True and sum("ativManual" in (i or {}) for i in g) == 2
    v = monta({"00000000"})
    assert v[0]["ativ"] == "Agronegócio" and v[1] is None


def test_pagina_do_sistema_ja_abre_com_a_correcao(entrar, motor):
    d = dados_exemplo()
    d["painel"] = {**{k: v for k, v in d.items() if k not in ("_raizes", "area")}, "area": [True, True],
                   "clientesInfo": [{"ativa": True, "ativ": "Serviços e outros"}] * 4}
    importar.gravar(motor, d)
    c = entrar("dir")
    corrigir(c, "00000002")
    info = json.loads(c.get("/").text.split("const D=", 1)[1].split(";\n", 1)[0])["clientesInfo"]
    assert [i["ativ"] for i in info] == ["Serviços e outros"] * 2 + ["Construção e obras", "Serviços e outros"]


# ---------- achados da revisão independente ----------
@pytest.mark.parametrize("cnae,esperado", [
    ("6440900", "Bancos e arrendamento"), ("3600602", "Transporte de cargas"), ("5221400", "Construção e obras"),
    ("4684299", "Combustíveis, gás e produtos perigosos"), ("2092401", "Combustíveis, gás e produtos perigosos"),
])
def test_atividades_de_peso_no_segmento_certo(cnae, esperado):
    assert segmentos.classificar(cnae) == esperado


def test_voltar_ao_automatico_sem_correcao_nao_suja_o_historico(entrar):
    c = entrar("dir")
    assert corrigir(c, "00000000", None, "x").status_code == 422
    assert c.get("/api/clientes/00000000/segmento").json()["historico"] == []


@precisa
def test_vendedor_e_avisado_que_o_filtro_conta_so_a_carteira(nav, tmp_path):
    d = dados()
    d["raizes"] = [f"{k:08d}" for k in range(len(d["clientes"]))]
    arq = tmp_path / "v.html"
    arq.write_text(paginas.painel(d, {"papel": "vendedor", "carteira": "rua", "nome": "x"}, set(d["raizes"][::9])), encoding="utf-8")
    p = nav.new_page()
    p.goto(arq.as_uri())
    aviso = "só os clientes da sua carteira"
    for tela in ("Control Tower", "Share por segmento", "Concorrência", "Oportunidade JAC", "Briefing"):
        p.evaluate("n=>{F.ativ='';aba=ABAS.indexOf(n);render()}", tela)
        assert aviso not in p.inner_text("#corpo")
        p.evaluate("()=>{F.ativ='Transporte de cargas';render()}")
        assert aviso in p.inner_text("#corpo"), tela
    p.close()


@precisa
def test_cliente_corrigido_sem_cadastro_abre_dossie_limpo(pg):
    k = pg.evaluate("()=>{const k=listaAlvos(filtrar(true))[0][15];D.clientesInfo[k]={ativa:true,ativ:'Agronegócio',ativManual:true};abrirDossie(k);return k}")
    texto = pg.inner_text("#dossie")
    assert "undefined" not in texto and "agronegócio" in pg.input_value("#msg")
    pg.evaluate("k=>{D.clientesInfo[k].ativ='Serviços e outros';abrirDossie(k)}", k)
    assert "outros" not in pg.input_value("#msg")


@precisa
def test_foco_volta_ao_cliente_ao_fechar_o_dossie(pg):
    alvo = "#corpo [data-dos]"
    pg.focus(alvo)
    pg.keyboard.press("Enter")
    pg.evaluate("render()")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(100)
    assert pg.evaluate("a=>document.activeElement===document.querySelector(a)", alvo)


@precisa
def test_lista_de_conferencia_so_traz_quem_pode_ser_corrigido(pg):
    pg.evaluate("()=>{F.escopo='';window.USUARIO={papel:'gestor'};render()}")
    publicos, area = pg.evaluate("""()=>[tabelas.segrev.linhas.map(l=>publicoClientes().get(l[4])),
      tabelas.segrev.linhas.map(l=>D.area[maisComum(D.linhas.filter(r=>r[CLI]===l[4]).map(r=>r[MUN]))])]""")
    assert publicos and "fora" not in publicos and all(area)


@precisa
def test_manchete_com_filtro_e_peso_do_maior(pg):
    pg.evaluate("()=>{F.ativ='Transporte de cargas';render()}")
    assert "lidera" not in pg.inner_text(".manchete h2") and "Transporte de cargas:" in pg.inner_text(".manchete h2")
    assert "ativ=Transporte" in pg.evaluate("decodeURIComponent(location.hash)")
    pg.evaluate("()=>{F.ativ='';render()}")
    i = pg.evaluate("tabelas.segm.cab.findIndex(c=>c[0]==='Peso do maior')")
    for nome, peso in pg.evaluate("i=>tabelas.segm.linhas.map(l=>[l[0],l[i]])", i):
        certo = pg.evaluate("""s=>{const v=ultimos12().filter(r=>alvo_(r)&&r[CLI]>=0&&segCli(r[CLI])===s),q={};for(const r of v)q[r[CLI]]=(q[r[CLI]]||0)+1;return 100*Math.max(...Object.values(q))/v.length}""", nome)
        assert peso == pytest.approx(certo)


# ---------- consórcio público compra por edital; o financeiro segue fora ----------
@precisa
def test_consorcio_publico_vai_para_licitacoes(pg):
    d = dados()
    tipo = d["dims"]["tipo"].index("CONSÓRCIO")
    ks = {r[regras.CLI] for r in d["linhas"] if r[regras.TIPO] == tipo and r[regras.CLI] >= 0}
    orgaos = {k for k in ks if (d["clientesInfo"][k] or {}).get("ehPublico") or "INTERMUNICIPAL" in d["clientes"][k]}
    p = regras.publicos(d)
    assert len(orgaos) == 10 and ks - orgaos and {p[k] for k in orgaos} == {"licitacao"}
    assert {p[k] for k in ks - orgaos} == {"fora"}
    tela = dict(pg.evaluate("[...publicoClientes()]"))
    assert {k: tela[k] for k in ks} == {k: p[k] for k in ks}


@precisa
def test_consorcio_publico_com_oferta_entra_na_lista_de_alvos(pg):
    d = dados()
    lista = {a["k"] for a in regras.Base(d).alvos()}
    pg.evaluate("()=>{F.escopo='';render()}")
    tela = set(pg.evaluate("listaAlvos(filtrar(true)).map(l=>l[15])"))
    p, base = regras.publicos(d), regras.Base(d)
    tipo = d["dims"]["tipo"].index("CONSÓRCIO")
    com_oferta = {r[regras.CLI] for r in d["linhas"] if r[regras.TIPO] == tipo and r[regras.CLI] >= 0 and base.oferta(r)[0]
                  and p[r[regras.CLI]] == "licitacao" and d["clientesInfo"][r[regras.CLI]]["ativa"]}
    assert com_oferta and com_oferta <= lista and com_oferta <= tela
