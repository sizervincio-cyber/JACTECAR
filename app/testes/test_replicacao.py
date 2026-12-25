"""Período, evolução mensal, sazonalidade e curva ABC de compradores."""
from pathlib import Path

import pytest

PAINEL = Path("saida/inteligencia_jac.html")
pytestmark = pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")


@pytest.fixture(scope="module")
def pg():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as p:
        fixo = Path("/opt/pw-browsers/chromium")
        b = p.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        pagina = b.new_page()
        pagina.goto(PAINEL.resolve().as_uri())
        yield pagina
        b.close()


def js(pg, codigo):
    pg.goto(PAINEL.resolve().as_uri() + "#escopo=mg")
    pg.reload()
    return pg.evaluate(codigo)


@pytest.mark.parametrize("periodo,regra", [
    ("ltm", "r[DIA]>D.meta.refDia-365"),
    ("ytd", "r[ANO]===D.meta.refAno&&noTrecho(r)"),
    ("mtd", "r[ANO]===D.meta.refAno&&r[MES]===D.meta.refMD[0]&&noTrecho(r)"),
    ("t1", "r[MES]<=3"),
    ("m7", "r[MES]===7"),
])
def test_periodo_recorta_exatamente_o_trecho(pg, periodo, regra):
    obtido, esperado, total = js(pg, f"()=>{{F.periodo='{periodo}';return [filtrar().length,D.linhas.filter(r=>{regra}).length,D.linhas.length]}}")
    assert obtido == esperado and 0 < obtido < total


def test_periodo_fica_no_endereco_e_volta(pg):
    pg.goto(PAINEL.resolve().as_uri() + "#periodo=ltm")
    pg.reload()
    assert pg.evaluate("()=>F.periodo") == "ltm"
    assert pg.evaluate("()=>document.querySelector('[data-s=periodo]').value") == "ltm"


def test_evolucao_mensal_fecha_com_a_base(pg):
    telas, base = js(pg, """()=>{aba=ABAS.indexOf('Evolução e compradores');render();
      const t=[...document.querySelectorAll('#corpo table')][0];
      const telas=[...t.querySelectorAll('tbody tr')].map(r=>[r.cells[0].innerText.trim(),r.cells[r.cells.length-1].innerText.replace(/\\D/g,'')]);
      const base=[...grupo(D.linhas.filter(alvo_),ANO)].map(([a,v])=>[String(a),String(v.length)]);
      return [telas.sort(),base.sort()]}""")
    assert telas == base


def test_curva_abc_acumula_e_fecha(pg):
    r = js(pg, """()=>{const c=curvaABC(filtrar().filter(alvo_));
      return {soma:c.reduce((t,x)=>t+x.unidades,0),base:filtrar().filter(r=>alvo_(r)&&r[CLI]>=0).length,
        ordem:c.every((x,i)=>!i||x.unidades<=c[i-1].unidades),curvas:c.map(x=>x.curva).join(''),fim:c[c.length-1].acumulado}}""")
    assert r["soma"] == r["base"] and r["ordem"] and round(r["fim"]) == 100
    assert r["curvas"] == "".join(sorted(r["curvas"])) and set(r["curvas"]) == {"A", "B", "C"}


def test_sazonalidade_usa_so_anos_completos(pg):
    anos, ref = js(pg, "()=>[anosCompletos(),D.meta.refAno]")
    assert anos and ref not in anos


@pytest.mark.parametrize("largura", [360, 1280])
def test_tela_nova_sem_rolagem_horizontal(pg, largura):
    pg.set_viewport_size({"width": largura, "height": 800})
    sobra = js(pg, "()=>{aba=ABAS.indexOf('Evolução e compradores');render();return document.documentElement.scrollWidth-innerWidth}")
    pg.set_viewport_size({"width": 1280, "height": 720})
    assert sobra <= 1


def test_mapa_de_calor_mantem_os_meses_no_celular(pg):
    pg.set_viewport_size({"width": 390, "height": 800})
    visiveis = js(pg, """()=>{aba=ABAS.indexOf('Evolução e compradores');render();
      const l=document.querySelector('#corpo .calor tbody tr');
      return [...l.cells].filter(c=>c.offsetParent!==null&&c.getBoundingClientRect().height>0).length+':'+
        new Set([...l.cells].map(c=>Math.round(c.getBoundingClientRect().top))).size}""")
    pg.set_viewport_size({"width": 1280, "height": 720})
    assert visiveis == "14:1"
