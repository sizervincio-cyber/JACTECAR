"""Achados do Red Team sobre o Command Center, o coletor e a atualização em segundo plano."""
import copy
import http.client
import io
import json
from pathlib import Path

import pytest

from app.servidor import atualizacao, paginas
from painel import licitacoes as lic

PAINEL = Path("saida/inteligencia_jac.html")
precisa = pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")


@pytest.fixture(scope="module")
def nav():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as p:
        fixo = Path("/opt/pw-browsers/chromium")
        b = p.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        yield b
        b.close()


@pytest.fixture()
def abrir(nav):
    abertas = []

    def f(hash_="", guardado=None, arquivo=PAINEL, **ctx):
        c = nav.new_context(**{"viewport": {"width": 1280, "height": 900}, **ctx})
        p = c.new_page()
        p.erros = []
        p.on("pageerror", lambda e: p.erros.append(str(e)))
        for k, v in (guardado or {}).items():
            p.add_init_script(f"localStorage.setItem({json.dumps(k)},{json.dumps(v)})")
        p.goto(Path(arquivo).resolve().as_uri() + hash_)
        abertas.append((c, p))
        return p
    yield f
    for c, p in abertas:
        assert p.erros == []
        c.close()


def ir(p, nome):
    p.evaluate("n=>{aba=ABAS.indexOf(n);render()}", nome)


def dados():
    return json.loads(PAINEL.read_text(encoding="utf-8").split("const D=", 1)[1].split(";\n", 1)[0])


# 1. privacidade
@precisa
def test_tipo_de_proprietario_nao_identifica_cliente_alheio(tmp_path):
    d = dados()
    d["raizes"] = [f"{k:08d}" for k in range(len(d["clientes"]))]
    html = paginas.painel(copy.deepcopy(d), {"papel": "vendedor", "carteira": "rua", "nome": "x"}, set())
    v = json.loads(html.split("const D=", 1)[1].split(";\n", 1)[0])
    assert not [t for t in v["dims"]["tipo"] if t.startswith("PARCEIRO")]
    donos = {}
    for antes, depois in zip(d["linhas"], v["linhas"]):
        assert 0 <= depois[5] < len(v["dims"]["tipo"])
        if antes[10] >= 0:
            donos.setdefault(depois[5], set()).add(antes[10])
    assert min(len(x) for x in donos.values()) >= 5
    # locadora segue separada: o filtro "Excluir locadoras" depende disso
    loc_a, loc_d = d["dims"]["tipo"].index("LOCADORA"), v["dims"]["tipo"].index("LOCADORA")
    assert sum(r[5] == loc_a for r in d["linhas"]) == sum(r[5] == loc_d for r in v["linhas"])


# 2 e 8. coletor
def resposta(corpo):
    return lambda req, timeout: io.BytesIO(corpo)


@pytest.mark.parametrize("corpo", [b'{"message":"manutencao"}', b"[]", b"null"])
def test_resposta_estranha_do_portal_conta_como_falha(corpo):
    s = lic.coletar("2027-03-31", abrir=resposta(corpo), pausa=0, tentativas=1)
    assert len(s["falhas"]) == len(lic.MODALIDADES)


def test_404_e_conexao_cortada_contam_como_falha():
    def nao_achou(req, timeout):
        raise lic.urllib.error.HTTPError(req.full_url, 404, "x", {}, None)

    def cortou(req, timeout):
        raise http.client.IncompleteRead(b"")
    for f in (nao_achou, cortou):
        assert len(lic.coletar("2027-03-31", abrir=f, pausa=0, tentativas=1)["falhas"]) == len(lic.MODALIDADES)
    assert lic.coletar("2027-03-31", abrir=resposta(b""), pausa=0, tentativas=1)["falhas"] == []  # 204: nada aberto


def test_coleta_parcial_conserva_os_editais_ainda_abertos(tmp_path):
    arq = tmp_path / "l.json"
    ed = lambda n, fim: {"link": n, "encerra": fim, "orgao": n}
    arq.write_text(json.dumps({"coletado": "2026-01-01", "uf": "MG", "falhas": [], "editais": [ed("a", "2999-01-01T09:00:00"), ed("velho", "2001-01-01T09:00:00")]}))
    lic.gravar({"coletado": "2026-01-02", "uf": "MG", "falhas": ["6"], "editais": [ed("b", "2999-01-02T09:00:00")]}, arq)
    assert [e["link"] for e in json.loads(arq.read_text())["editais"]] == ["a", "b"]
    lic.gravar({"coletado": "2026-01-03", "uf": "MG", "falhas": [], "editais": [ed("b", "2999-01-02T09:00:00")]}, arq)
    assert [e["link"] for e in json.loads(arq.read_text())["editais"]] == ["b"]


@pytest.mark.parametrize("texto", ["[]", "null", "5", '{"coletado":1}'])
@precisa
def test_arquivo_de_licitacoes_estragado_nao_derruba_a_pagina(tmp_path, monkeypatch, texto):
    arq = tmp_path / "saida" / "licitacoes.json"
    arq.parent.mkdir()
    arq.write_text(texto)
    a = atualizacao.Atualizador(arq, coletar=lambda ate: {"coletado": "x", "uf": "MG", "falhas": ["1"], "editais": []})
    assert a.ao_abrir() is True
    (tmp_path / "painel").symlink_to(Path("painel").resolve())
    monkeypatch.setattr(paginas, "RAIZ", tmp_path)
    d = dados()
    html = paginas.painel({**d, "raizes": []}, {"papel": "gestor", "carteira": None, "nome": "x"}, None)
    assert "LIC=/*LICIT*/null" in html.replace(" ", "")


@pytest.mark.parametrize("objeto,tipo", [
    ("Aquisição de van zero km para transporte escolar", "Compra"),
    ("Aquisição de caminhão zero km com garantia e manutenção inclusa", "Compra"),
    ("Aquisição de caminhão novo, não sendo aceitos usados", "Compra"),
    ("Aquisição de peças para caminhão zero km", None),
    ("Contratação de serviço de manutenção de caminhões", None),
])
def test_compra_de_veiculo_novo_nao_se_perde_por_palavra_acessoria(objeto, tipo):
    assert lic.classificar(objeto) == tipo


def test_vidro_eletrico_nao_faz_o_veiculo_eletrico():
    corpo = lambda o: json.dumps({"data": [{"numeroControlePNCP": "1", "objetoCompra": o, "unidadeOrgao": {"ufSigla": "MG"}, "orgaoEntidade": {}}]}).encode()
    e = lambda o: lic.coletar("2027-03-31", abrir=resposta(corpo(o)), pausa=0)["editais"][0]["eletrico"]
    assert e("Aquisição de caminhão com vidros elétricos e direção elétrica") is False
    assert e("Aquisição de caminhão elétrico com vidros elétricos") is True


# 3. teste para o TCO
@precisa
def test_levar_ao_tco_nao_mistura_veiculos(abrir):
    t = {"rota": "r", "a": {"modelo": "N 9170", "energia": "diesel", "km": 100, "gasto": 20, "preco": 6}, "b": {"modelo": "Y", "energia": "diesel", "km": 100, "gasto": 25, "preco": 7}}
    tco = {"a": {"modelo": "E-JT 9.5", "energia": "eletrico", "preco": 500000, "consumo": .6}, "b": {"modelo": "X", "energia": "diesel", "preco": 300000, "consumo": 5}, "c": {"km": 3000, "meses": 60, "kwh": .9}}
    p = abrir(guardado={"jac_testes": json.dumps([t]), "jac_tco": json.dumps(tco)})
    ir(p, "Teste em campo")
    p.click("[data-teste-tco]")
    v = p.evaluate("TCO")
    assert v["a"].get("modelo", "") == "" and "preco" not in v["a"] and v["a"]["consumo"] == 5
    assert v["b"]["modelo"] == "Y" and "preco" not in v["b"] and "diesel" not in v["c"]
    assert "preços diferentes" in p.inner_text("#tco2-res")


# 4. busca e ano
@precisa
def test_busca_e_ano_nao_mudam_a_lista_de_visitas(abrir):
    p = abrir()
    visitas = "()=>[...document.querySelectorAll('#corpo [data-dos]')].map(b=>b.dataset.dos).slice(0,5)"
    for tela in ("Control Tower", "Mesa de Ataque"):
        ir(p, tela)
        base = p.evaluate(visitas)
        p.evaluate("()=>{busca='zzzz';F.ano=2022;render()}")
        assert p.evaluate(visitas) == base and len(base) == 5
        p.evaluate("()=>{busca='';F.ano='';render()}")
    p.evaluate("()=>{busca='zzzz'}")
    ir(p, "Alvos de conquista")
    assert p.evaluate("tabelas.alvos?tabelas.alvos.linhas.length:0") == 0


# 5. armazenamento local
@precisa
@pytest.mark.parametrize("tco", ["{}", "5", "null", '{"a":{},"b":{}}', '{"a":5,"b":[],"c":"x"}', '{"a":{"preco":"\\"><img src=x onerror=window.furo=1>","energia":"x"},"b":{},"c":{}}'])
@pytest.mark.parametrize("testes", ["[{}]", '"abc"', '[{"a":{},"b":{}}]'])
def test_guardado_estragado_volta_ao_padrao(abrir, tco, testes):
    p = abrir(guardado={"jac_tco": tco, "jac_testes": testes})
    ir(p, "Simulador TCO")
    assert p.locator("#tco2").count() == 1
    ir(p, "Teste em campo")
    assert p.locator("#campo-teste").count() == 1 and p.evaluate("TESTES.length") == 0
    assert p.evaluate("window.furo") is None and p.locator("#corpo img").count() == 0


# 6. teclado
@precisa
def test_foco_continua_no_mesmo_controle(abrir):
    p = abrir()
    for alvo in ("[data-s=ano]", "#mais-filtros", "[data-grupo=Simulação]", "#abas [title=Praças]"):
        p.focus(alvo)
        if alvo == "[data-s=ano]":
            p.select_option(alvo, index=1)
        else:
            p.keyboard.press("Enter")
        assert p.evaluate("a=>document.activeElement===document.querySelector(a)", alvo), alvo
    ir(p, "Simulador TCO")
    p.focus("[name='a.modelo']")
    p.select_option("[name='a.modelo']", index=2)
    assert p.evaluate("document.activeElement.name") == "a.modelo"


@precisa
def test_menu_do_celular_recebe_foco_e_fecha(abrir):
    p = abrir(viewport={"width": 390, "height": 800})
    aberto = "document.querySelector('#abas').classList.contains('aberto')"
    p.focus("#mais")
    p.keyboard.press("Enter")
    assert p.evaluate(aberto) and p.evaluate("!!document.activeElement.closest('.folha-nav')")
    p.keyboard.press("Escape")
    assert not p.evaluate(aberto) and p.evaluate("document.activeElement.id") == "mais"
    p.click("#mais")
    p.mouse.click(200, 40)
    assert not p.evaluate(aberto)


# 7. impressão
@precisa
def test_impressao_no_tema_escuro_sai_legivel(abrir):
    p = abrir()
    ir(p, "Briefing")
    p.evaluate("document.documentElement.dataset.theme='dark'")
    p.emulate_media(media="print", color_scheme="dark")
    cor = p.evaluate("getComputedStyle(document.querySelector('#briefing')).color")
    assert sum(int(x) for x in cor[4:-1].split(",")) < 150


# 9. TCO
@precisa
def test_tco_igual_nao_declara_vencedor(abrir):
    p = abrir()
    v = {"energia": "diesel", "preco": 400000, "consumo": 5}
    texto = p.evaluate("([a,b,c])=>{TCO={a,b,c};return tcoResultado()}", [v, v, {"km": 3000, "meses": 60, "diesel": 6}])
    assert "mais barato" not in texto and "mesmo custo" in texto
    texto = p.evaluate("([a,b,c])=>{TCO={a,b,c};return tcoResultado()}", [{**v, "preco": 390000}, {**v, "consumo": 5.0001}, {"km": 3000, "meses": 60, "diesel": 6}])
    assert "custam o mesmo rodando" not in texto
    r = p.evaluate("([a,c])=>tcoCalc(a,c).partes['Compra menos revenda']", [{**v, "revenda": 150}, {"km": 3000, "meses": 60, "diesel": 6}])
    assert r == 0


# 10. URL
@precisa
@pytest.mark.parametrize("ruim", ["mun=99999", "periodo=5", "jac=5", "ader=3", "ano=1999", "loc=0", "tipo=77", "conc=9999", "canal=99"])
def test_filtro_invalido_na_url_e_ignorado(abrir, ruim):
    p = abrir("#" + ruim)
    assert p.locator("#chips button").count() == 0 and "0 veículos" not in p.inner_text(".manchete h2")
    assert p.evaluate("k=>F[k]", ruim.split("=")[0]) == ""


@precisa
def test_url_guarda_a_tela_pelo_nome_e_espera_as_telas_do_sistema(abrir, tmp_path):
    p = abrir()
    ir(p, "Briefing")
    q = abrir(p.evaluate("location.hash"))
    assert q.evaluate("ABAS[aba]") == "Briefing"
    assert abrir("#aba=4").evaluate("ABAS[aba]") == "Oportunidade JAC"
    d = dados()
    d["raizes"] = [""] * len(d["clientes"])
    html = paginas.painel(d, {"papel": "gestor", "carteira": None, "nome": "x"}, None)
    html = html.replace('<script src="/estatico/sistema.js">', "<script>" + Path("app/servidor/estatico/sistema.js").read_text(encoding="utf-8").replace("</", "<\\/"))
    arq = tmp_path / "s.html"
    arq.write_text(html, encoding="utf-8")
    s = abrir("#aba=Funil", arquivo=arq)
    assert s.evaluate("ABAS[aba]") == "Funil"


# 11. relógio
@precisa
def test_edital_do_dia_conta_igual_em_todas_as_telas_e_some_quando_encerra(abrir):
    p = abrir(timezone_id="America/Sao_Paulo")
    p.clock.install(time="2026-12-31T00:30:00Z")  # 21h30 do dia 30 em São Paulo
    p.reload()
    p.evaluate("""()=>{LIC.editais=['2026-12-30T08:00:00','2026-12-30T23:00:00','2026-12-31T08:00:00'].map((e,i)=>({encerra:e,municipio:'M'+i,objeto:'o',orgao:'g',tipo:'Compra',valor:1,link:''}))}""")
    ir(p, "Licitações")
    assert p.evaluate("tabelas.licit.linhas.map(l=>l[1])") == ["M1", "M2"]
    assert p.evaluate("editaisAte(15).map(e=>e.municipio)") == ["M1", "M2"]


# 12. rótulo de carteira
@precisa
def test_vendedor_ve_que_a_contagem_de_clientes_e_da_carteira(abrir, tmp_path):
    d = dados()
    d["raizes"] = [f"{k:08d}" for k in range(len(d["clientes"]))]
    arq = tmp_path / "v.html"
    arq.write_text(paginas.painel(d, {"papel": "vendedor", "carteira": "rua", "nome": "x"}, set(d["raizes"][::9])), encoding="utf-8")
    p = abrir(arquivo=arq)
    p.erros.clear()
    ir(p, "Concorrência")
    assert "Clientes da sua carteira" in p.evaluate("tabelas.conc.cab.map(c=>c[0])")
    ir(p, "Inteligência Geo")
    assert "clientes alvo" not in p.evaluate("document.querySelector('svg.mapa').innerHTML") and "da sua carteira" in p.inner_text("#medida")


@precisa
def test_salvar_teste_incompleto_avisa(abrir):
    p = abrir()
    ir(p, "Teste em campo")
    p.click("#salva-teste")
    assert "Preencha" in p.inner_text("#teste-aviso")
