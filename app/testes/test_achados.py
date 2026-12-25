"""Um teste por achado do Red Team (docs/engineering/RED_TEAM_REPORT.md)."""
import re
from pathlib import Path

import pytest

from app.servidor import regras

PAINEL = Path("saida/inteligencia_jac.html")
com_painel = pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")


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


def tela(pg, aba, escopo="area"):
    return pg.evaluate(f"()=>{{F.escopo='{escopo}';aba={aba};render();return document.querySelector('.app').innerText}}")


@com_painel
def test_1_mesa_so_traz_cliente_de_rua(pg):
    unidades = pg.evaluate("""()=>{F.escopo='area';aba=0;render();return [...document.querySelectorAll('#corpo button.visita')]
      .map(b=>{const k=+b.dataset.dos;return D.linhas.filter(r=>r[CLI]===k&&oferta(r,'ambas')[0]).length})}""")
    assert unidades and max(unidades) < regras.GRANDE_CONTA


@com_painel
def test_2_base_cortada_nao_compara_anos(pg):
    texto = tela(pg, 4)
    assert "não comparável" in texto and not re.search(r"2026 x 2025\s*[+-]\d", texto)


@com_painel
def test_3_cenario_usa_so_o_mercado_de_rua(pg):
    texto = tela(pg, 4)
    rua, cenario = pg.evaluate("""()=>{const u=filtrar(true).filter(r=>alvo_(r)&&r[DIA]>D.meta.refDia-365);
      return [u.filter(r=>publico(r)==='rua').length, Math.round(u.filter(r=>publico(r)==='rua').length*meta/100)]}""")
    assert f"{cenario}\nunidades JAC por ano no mercado de rua" in texto
    mesa = tela(pg, 0)
    assert "corporativo" in mesa and "licitação" in mesa


@com_painel
def test_4_manchete_separa_diesel_de_eletrico_sem_ambulancia(pg):
    texto = tela(pg, 0)
    assert "só com elétrico" in texto and "piso" not in texto
    assert pg.evaluate("""()=>D.linhas.filter(r=>/\\bAMB\\b|AMBUL/i.test(D.dims.modelo[r[MOD]])
      &&D.dims.seg[r[SEG]].startsWith('01')&&oferta(r,'ambas')[0]).length""") == 0


@com_painel
def test_5_sem_percentual_por_marca_com_base_cortada(pg):
    celulas = pg.evaluate("""()=>{F.escopo='';aba=4;render();const t=[...document.querySelectorAll('#corpo table')][0];
      return [...t.querySelectorAll('tbody tr')].map(r=>r.cells[r.cells.length-1].innerText)}""")
    assert celulas and not any("%" in c for c in celulas)


def test_6_concorrente_lider_nao_exclui_venda_de_fabrica():
    assert "r[CANAL]!==iFab" not in Path("painel/template.html").read_text(encoding="utf-8")


@com_painel
def test_7_lista_da_area_so_tem_cidade_da_area(pg):
    fora = pg.evaluate("""()=>{F.escopo='area';return listaAlvos(filtrar())
      .filter(l=>!D.area[D.dims.mun.indexOf(l[11])]).length}""")
    assert fora == 0


def test_8_fonte_mensal_conta_um_evento_por_mes():
    base = regras.Base({"meta": {"refDia": 800}, "dims": {"canal": ["NÃO INFORMADO"]}})
    # DIA = dias desde 01/01/2022: dia 1 de cada mês de 2022
    dias = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    linhas = [[d, 2022, m + 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0] for m, d in enumerate(dias)]
    assert base.perfil(linhas)["ev"] == 12


@com_painel
def test_9_cobertura_nao_conta_sede_fora_de_mg(pg):
    contados, esperado = pg.evaluate("""()=>[D.meta.comMun,
      D.meta.outras-D.linhas.filter(r=>['SEDE FORA DE MG','NÃO INFORMADO'].includes(D.dims.mun[r[MUN]])).length]""")
    assert contados == esperado
