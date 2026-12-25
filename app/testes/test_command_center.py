"""Command Center: menu por decisão, Control Tower, Geo, TCO, Teste em campo, Briefing e Governança."""
import copy
import json
from collections import Counter
from pathlib import Path

import pytest

from app.servidor import paginas

PAINEL = Path("saida/inteligencia_jac.html")
pytestmark = pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")
NOVAS = ["Control Tower", "Inteligência Geo", "Simulador TCO", "Teste em campo", "Briefing", "Governança"]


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
    p.erros = []
    p.on("pageerror", lambda e: p.erros.append(str(e)))
    p.goto(PAINEL.resolve().as_uri())
    yield p
    assert p.erros == []
    p.close()


def dados():
    return json.loads(PAINEL.read_text(encoding="utf-8").split("const D=", 1)[1].split(";\n", 1)[0])


def ir(pg, nome):
    pg.evaluate("n=>{aba=ABAS.indexOf(n);render()}", nome)


def test_abre_na_control_tower_e_o_menu_tem_cada_tela_uma_vez(pg):
    assert pg.evaluate("ABAS[aba]") == "Control Tower"
    botoes = pg.evaluate("[...document.querySelectorAll('#abas [data-aba]')].map(b=>ABAS[b.dataset.aba])")
    assert sorted(botoes) == sorted(pg.evaluate("ABAS"))
    grupos = pg.evaluate("[...document.querySelectorAll('#abas .grupo-nav')].map(b=>b.dataset.grupo)")
    assert grupos == ["Decisão", "Clientes", "Carteira", "Simulação", "Produto", "Diagnóstico", "Gestão"]


def test_grupo_recolhe_e_reabre(pg):
    pg.click("#abas .grupo-nav[data-grupo='Simulação']")
    assert not pg.is_visible("#abas [title='Simulador TCO']")
    pg.click("#abas .grupo-nav[data-grupo='Simulação']")
    assert pg.is_visible("#abas [title='Simulador TCO']")


def test_torre_soma_por_publico_igual_a_demanda(pg):
    r = pg.evaluate("()=>{const s=serieMensal(24);return {n:s.length,ultimos:s.slice(-12).reduce((t,m)=>t+m.rua+m.corporativo+m.licitacao+m.fora,0),fim:[s[23].ano,s[23].mes]}}")
    d = dados()
    ref, area = d["meta"], d["area"]
    esperado = pg.evaluate("()=>D.linhas.filter(r=>D.area[r[MUN]]&&oferta(r)[0]&&(r[ANO]*12+r[MES])>(2026*12+9-12)&&(r[ANO]*12+r[MES])<=2026*12+9).length")
    assert r["n"] == 24 and r["fim"] == [ref["refAno"], ref["refMD"][0]] and r["ultimos"] == esperado and any(area)


def test_atencao_leva_ao_modulo_com_o_filtro(pg):
    assert pg.locator(".alerta-ct").count() >= 4
    for destino in pg.evaluate("[...document.querySelectorAll('.alerta-ct [data-vai]')].map(b=>b.dataset.vai)"):
        assert destino in pg.evaluate("ABAS")
    pg.click(".alerta-ct [data-vai='Mesa de Ataque']")
    assert pg.evaluate("ABAS[aba]") == "Mesa de Ataque"


def test_cada_indicador_abre_a_propria_origem(pg):
    total = pg.locator("#kpis [data-kpi]").count()
    assert total == 6
    for i in range(total):
        pg.click(f"#kpis [data-kpi='{i}']")
        texto = pg.inner_text("#origem")
        assert all(t in texto for t in ("Fórmula", "Fonte", "Fica de fora", "Filtros ativos"))
        pg.click("#fecha-origem")


def test_geo_concentracao_confere_com_calculo_independente(pg):
    ir(pg, "Inteligência Geo")
    tela = pg.evaluate("tabelas.geo.linhas.map(l=>[l[0],l[1],l[2],l[3]])")
    linhas = pg.evaluate("D.linhas.filter(r=>D.area[r[MUN]]&&oferta(r)[0]&&r[DIA]>D.meta.refDia-365).map(r=>[D.dims.mun[r[MUN]],r[CLI]])")
    por = {}
    for m, c in linhas:
        por.setdefault(m, []).append(c)
    assert len(tela) == len(por)
    for m, u, pj, peso in tela:
        conta = Counter(c for c in por[m] if c >= 0)
        assert u == len(por[m]) and pj == len(conta)
        assert peso == pytest.approx(100 * max(conta.values(), default=0) / u)


def test_geo_so_manda_fazer_rota_onde_ha_demanda_de_rua(pg):
    ir(pg, "Inteligência Geo")
    linhas = pg.evaluate("tabelas.geo.linhas.map(l=>[l[0],l[1],l[5],l[7]])")
    rua = pg.evaluate("()=>{const o={};for(const r of ultimos12())if(alvo_(r)&&publico(r)==='rua'){const m=D.dims.mun[r[MUN]];o[m]=(o[m]||0)+1}return o}")
    for m, total, de_rua, como in linhas:
        assert de_rua == rua.get(m, 0)
        assert (como == "Rota de visitas") == (de_rua >= 10)
        assert (como == "Conta a conta") == (total >= 10 and de_rua < 10)


def tco_python(preco, entrada, taxa, prazo, meses, km, consumo, energia, manut, pneus, seguro, imposto, revenda):
    p = preco * (1 - entrada / 100)
    i, saldo, juros = taxa / 100, p, 0.0
    pmt = p / prazo if i == 0 else p * i / (1 - (1 + i) ** -prazo)
    for _ in range(min(prazo, meses)):
        j = saldo * i
        juros += j
        saldo -= pmt - j
    return preco + juros + km * meses * (energia + manut + pneus) + (preco * seguro / 100 + imposto) * meses / 12 - preco * revenda / 100 + 0 * consumo


@pytest.mark.parametrize("prazo,meses", [(48, 60), (60, 36), (60, 60)])
def test_tco_bate_com_a_conta_mes_a_mes(pg, prazo, meses):
    js = """([prazo,meses])=>tcoCalc({energia:'diesel',preco:400000,consumo:5,manut:.3,pneus:.1,seguro:4,imposto:6000,revenda:50},
      {km:5000,meses,diesel:6,kwh:.9,entrada:20,taxa:1.5,prazo})"""
    r = pg.evaluate(js, [prazo, meses])
    assert r["faltam"] == []
    assert r["total"] == pytest.approx(tco_python(400000, 20, 1.5, prazo, meses, 5000, 5, 6 / 5, .3, .1, 4, 6000, 50), rel=1e-9)
    assert r["porKm"] == pytest.approx(r["total"] / (5000 * meses))
    assert sum(r["partes"].values()) == pytest.approx(r["total"])


def test_tco_nao_inventa_numero_que_falta(pg):
    ir(pg, "Simulador TCO")
    assert "Preencha" in pg.inner_text("#tco2-res") and "R$" not in pg.inner_text("#tco2-res")
    valores = pg.evaluate("[...document.querySelectorAll('#tco2 input[type=number]')].filter(i=>i.value!=='').map(i=>i.name)")
    assert valores == ["c.meses"]


def test_tco_ponto_de_equilibrio_iguala_os_totais(pg):
    r = pg.evaluate("""()=>{const c={km:4000,meses:60,diesel:6,kwh:.9};const a={energia:'eletrico',preco:500000,consumo:.6},b={energia:'diesel',preco:350000,consumo:5};
      const k=tcoEquilibrio(a,b,c);return [k,tcoCalc(a,{...c,km:k}).total,tcoCalc(b,{...c,km:k}).total]}""")
    assert r[0] > 0 and r[1] == pytest.approx(r[2])
    assert pg.evaluate("tcoEquilibrio({energia:'diesel',preco:1,consumo:5},{energia:'diesel',preco:2,consumo:5},{km:1,meses:1,diesel:6})") is None


def test_teste_em_campo_calcula_avisa_e_leva_ao_tco(pg):
    ir(pg, "Teste em campo")
    for campo, valor in {"rota": "<img src=x onerror=alert(1)>", "a.modelo": "E-JT 9.5", "b.modelo": "Atual", "a.km": "100", "b.km": "120",
                         "a.gasto": "50", "b.gasto": "24", "a.preco": "1", "b.preco": "6", "a.carga": "3000", "b.carga": "3000"}.items():
        alvo = f"#campo-teste [name='{campo}']"
        pg.fill(alvo, valor)
    pg.select_option("#campo-teste [name='a.energia']", "eletrico")
    texto = pg.inner_text("#teste-res")
    assert "0,50 kWh/km" in texto and "5,00 km/l" in texto and "não é comparável" in texto
    pg.click("#salva-teste")
    assert pg.locator("#corpo img").count() == 0 and "<img" in pg.inner_text("#corpo")
    pg.click("[data-teste-tco]")
    assert pg.evaluate("ABAS[aba]") == "Simulador TCO"
    assert pg.input_value("#tco2 [name='a.consumo']") == "0.5" and pg.input_value("#tco2 [name='b.consumo']") == "5"


def test_briefing_usa_o_ultimo_mes_da_base(pg):
    ir(pg, "Briefing")
    texto = pg.inner_text("#briefing")
    esperado = pg.evaluate("D.linhas.filter(r=>D.area[r[MUN]]&&oferta(r)[0]&&r[ANO]===2026&&r[MES]===9).length")
    assert "setembro de 2026" in texto and f"{esperado} " in texto and "Cuidados" in texto


def test_governanca_mostra_lacunas_sem_esconder(pg):
    ir(pg, "Governança")
    texto = pg.inner_text("#corpo")
    assert "Faturamento" in texto and "Estoque" in texto and "falta fonte" in texto.lower() and "0 emplacamentos JAC" in texto
    tela = pg.evaluate("[...document.querySelectorAll('#cobertura tbody tr')].map(r=>[r.cells[0].innerText,Number(r.cells[r.cells.length-1].innerText.replace(/\\D/g,''))])")
    d = dados()
    assert dict(tela) == {d["dims"]["marca"][k]: v for k, v in Counter(r[12] for r in d["linhas"]).items()}


def test_vendedor_comeca_na_mesa_e_nao_ve_concentracao_de_terceiros(nav, tmp_path):
    d = dados()
    d["raizes"] = [f"{k:08d}" for k in range(len(d["clientes"]))]
    meus = set(d["raizes"][::9])
    arq = tmp_path / "v.html"
    arq.write_text(paginas.painel(copy.deepcopy(d), {"papel": "vendedor", "carteira": "rua", "nome": "x"}, meus), encoding="utf-8")
    p = nav.new_page()
    p.goto(arq.as_uri())
    assert p.evaluate("ABAS[aba]") == "Mesa de Ataque"
    p.evaluate("()=>{aba=ABAS.indexOf('Inteligência Geo');render()}")
    assert "só na visão da gestão" in p.inner_text("#corpo") and p.evaluate("tabelas.geo.cab.length") == 6
    p.close()


@pytest.mark.parametrize("largura", [360, 768, 1280, 1920])
def test_todas_as_telas_cabem_e_nao_mostram_lixo(pg, largura):
    pg.set_viewport_size({"width": largura, "height": 900})
    ruins = pg.evaluate(r"""()=>ABAS.map((n,i)=>{aba=i;render();const c=document.querySelector('#corpo');
      return [n,document.documentElement.scrollWidth-innerWidth,/undefined|NaN|\[object|Infinity/.test(c.innerText),c.innerText.length]}).filter(x=>x[1]>0||x[2]||x[3]<40)""")
    assert ruins == []


def test_menu_do_celular_abre_todos_os_grupos(pg):
    pg.set_viewport_size({"width": 390, "height": 800})
    assert pg.locator("#abas > button:visible").count() == 5
    pg.click("#mais")
    assert pg.is_visible("#abas [title='Governança']")
    pg.click("#abas .folha-nav [title='Simulador TCO']")
    assert pg.evaluate("ABAS[aba]") == "Simulador TCO" and not pg.is_visible("#abas .folha-nav")
