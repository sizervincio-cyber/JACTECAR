"""Segunda rodada do Red Team: esperado calculado fora do painel, nunca pela função testada."""
import copy
import json
from pathlib import Path

import pytest

from app.servidor import paginas, regras

PAINEL = Path("saida/inteligencia_jac.html")
pytestmark = pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")


def dados_do_painel():
    texto = PAINEL.read_text(encoding="utf-8")
    return json.loads(texto.split("const D=", 1)[1].split(";\n", 1)[0])


@pytest.fixture(scope="module")
def nav():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as p:
        fixo = Path("/opt/pw-browsers/chromium")
        b = p.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        yield b
        b.close()


@pytest.fixture(scope="module")
def pg(nav):
    pagina = nav.new_page()
    pagina.goto(PAINEL.resolve().as_uri())
    return pagina


def js(pg, codigo):
    pg.goto(PAINEL.resolve().as_uri() + "#escopo=mg")
    pg.reload()
    return pg.evaluate(codigo)


PRACAS = """()=>{aba=2;render();return {kpi:document.querySelector('#kpis').textContent.match(/Cenário 1,5%(\\d+)/)[1],
  linhas:Object.fromEntries(tabelas.pracas.linhas.map(l=>[l[0],[l[2],l[3]]]))}}"""


@pytest.mark.parametrize("periodo", ["ytd", "t1", "m1"])
def test_periodo_nao_muda_colunas_de_12_meses_nem_meta(pg, periodo):
    base = js(pg, PRACAS)
    com = js(pg, f"()=>{{F.periodo='{periodo}';return ({PRACAS})()}}")
    assert com["linhas"] and com["kpi"] == base["kpi"]
    assert all(v == base["linhas"][cidade] for cidade, v in com["linhas"].items())
    assert sum(v[1] for v in com["linhas"].values()) == sum(v[1] for v in base["linhas"].values())


def test_publico_do_painel_igual_ao_do_servidor(pg):
    painel = {int(k): v for k, v in js(pg, "()=>Object.fromEntries(publicoClientes())").items()}
    assert painel == regras.publicos(dados_do_painel())


def test_regra_de_nome_classifica_locadora_e_orgao():
    assert regras.segmento("JURIDICA", None, 1, "Alfa Locacao de Veiculos") == "corporativo"
    assert regras.segmento("JURIDICA", None, 1, "Prefeitura Municipal de Teste") == "licitacao"
    assert regras.segmento("JURIDICA", None, 1, "Padaria Teste") == "rua"


@pytest.mark.parametrize("modelo,fica_fora", [
    ("MASTER L1H1RRAMB", True), ("MASTER BF AMB4", True), ("M.BENZ 416SF UNIVIDAAMB", True),
    ("M NIKS AMBULANCI", True), ("DAILY NVA AMB", True), ("MASTER FURGAO L3", False), ("KANGOO CAMBUI", False)])
def test_ambulancia_com_nome_colado(modelo, fica_fora):
    assert bool(regras.AMBULANCIA.search(modelo)) is fica_fora


def test_vendedor_ve_o_mesmo_cenario_e_divisao_da_gestao(nav, tmp_path):
    cheio = dados_do_painel()
    cheio["raizes"] = [f"{k:08d}" for k in range(len(cheio["clientes"]))]
    meus = set(cheio["raizes"][::9])
    lidos = {}
    for nome, visiveis, carteira in [("gestao", None, None), ("rua", meus, "rua"), ("licitacao", meus, "licitacao")]:
        usuario = {"papel": "vendedor" if visiveis else "diretor", "carteira": carteira, "nome": nome}
        arq = tmp_path / f"{nome}.html"
        arq.write_text(paginas.painel(copy.deepcopy(cheio), usuario, visiveis), encoding="utf-8")
        p = nav.new_page()
        p.goto(arq.as_uri())
        lidos[nome] = p.evaluate("""()=>{F.escopo='';aba=4;render();const c=document.querySelector('#kpis').textContent.match(/Cenário 1,5%(\\d+)/)[1];
          aba=0;render();return c+' '+document.querySelector('.manchete').textContent.match(/Por público: [^.]*(\\.\\d{3}[^.]*)*/)[0]}""")
        p.close()
    assert lidos["rua"] == lidos["gestao"] and lidos["licitacao"] == lidos["gestao"]


def test_mapa_de_calor_celula_a_celula_e_respeita_filtro(pg):
    tela, esperado = js(pg, """()=>{F.seg=D.linhas.find(alvo_)[SEG];aba=ABAS.indexOf('Evolução e compradores');render();
      const t=document.querySelector('#corpo .calor table');
      const tela=[...t.tBodies[0].rows].map(r=>[...r.cells].slice(0,13).map(c=>c.innerText.replace(/\\D/g,'')));
      const esp=[2022,2023,2024,2025,2026].map(a=>[String(a),...Array.from({length:12},(_,m)=>a===2026&&m>8?'':
        String(D.linhas.filter(r=>r[SEG]==F.seg&&r[ANO]===a&&r[MES]===m+1&&oferta(r)[0]).length))]);
      return [tela,esp]}""")
    assert tela == esperado


def test_sazonalidade_da_tela_so_soma_anos_completos(pg):
    tela, completos = js(pg, """()=>{aba=ABAS.indexOf('Evolução e compradores');render();
      const t=document.querySelectorAll('#corpo .calor table')[1];
      return [[...t.tBodies[0].rows].reduce((s,r)=>s+Number(r.cells[13].innerText.replace(/\\D/g,'')),0),
        D.linhas.filter(r=>r[ANO]<2026&&alvo_(r)).length]}""")
    assert tela == completos


def test_abc_respeita_os_cortes_50_e_80(pg):
    curvas = js(pg, "()=>curvaABC(filtrar().filter(alvo_)).map(x=>[x.curva,x.unidades])")
    total, antes = sum(u for _, u in curvas), 0
    for curva, unidades in curvas:
        assert curva == ("A" if antes < total * .5 else "B" if antes < total * .8 else "C")
        antes += unidades


def test_evolucao_avisa_que_ignora_ano_e_periodo(pg):
    texto = js(pg, "()=>{F.ano=2024;aba=ABAS.indexOf('Evolução e compradores');render();return document.querySelector('#corpo').innerText}")
    assert "ignoram os filtros de Ano e Período" in texto


SOMAS = """()=>{const s=(t,i)=>tabelas[t].linhas.reduce((a,l)=>a+l[i],0);
  aba=2;render();const r={cidades:tabelas.pracas.linhas.length,u12:s('pracas',2),meta:s('pracas',3)};
  aba=4;render();r.marcas=s('marcas',3);aba=6;render();r.conc=s('conc',4);
  r.mapa=dadosMapa().reduce((a,x)=>a+x.u12,0);return r}"""


@pytest.mark.parametrize("filtro", ["F.periodo='m1'", "F.ano=2022;F.periodo='m1'", "F.ano=2023;F.periodo='m2'", "F.escopo='area';F.ano=2022;F.periodo='m1'"])
def test_ano_e_periodo_nao_tiram_cidade_nem_marca_dos_12_meses(pg, filtro):
    escopo = "F.escopo='area';" if "area" in filtro else ""
    base = js(pg, f"()=>{{{escopo}return ({SOMAS})()}}")
    com = js(pg, f"()=>{{{filtro};return ({SOMAS})()}}")
    assert {k: com[k] for k in ("u12", "meta", "marcas", "conc", "mapa")} == {k: base[k] for k in ("u12", "meta", "marcas", "conc", "mapa")}


def test_mapa_com_municipio_escolhido_mostra_os_demais(pg):
    todos, um = js(pg, "()=>{const c=()=>dadosMapa().filter(x=>x.u12).length;const a=c();F.mun=String(D.linhas.find(alvo_)[MUN]);return [a,c()]}")
    assert um == todos
