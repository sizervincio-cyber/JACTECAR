"""As regras em Python têm de dar o mesmo resultado que o JavaScript do painel, cliente a cliente."""
import json
import re
from pathlib import Path

import pytest

from app.servidor import regras

PAINEL = Path("saida/inteligencia_jac.html")


@pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")
def test_mesma_lista_que_o_painel():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as p:
        fixo = Path("/opt/pw-browsers/chromium")
        b = p.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        pg = b.new_page()
        pg.goto(PAINEL.resolve().as_uri())
        dados, lista = pg.evaluate("()=>{F.escopo='';return [D, listaAlvos(filtrar())]}")
        b.close()
    esperado = {l[15]: (l[1], l[2], l[3], l[4], l[5], l[8], l[9], l[10], l[11], l[16]) for l in lista}
    obtido = {a["k"]: (a["score"], a["faixa"], a["acao"], a["oferta"], a["unidades"],
                       a["velhas"], a["ciclo"], a["dias"], a["cidade"],
                       " · ".join(a["sinais"])) for a in regras.Base(dados).alvos()}
    assert obtido.keys() == esperado.keys()
    diferentes = {k: (esperado[k], obtido[k]) for k in esperado if esperado[k] != obtido[k]}
    assert not diferentes, f"{len(diferentes)} diferentes: {list(diferentes.items())[:3]}"


@pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")
def test_filtro_diesel_nao_diz_que_a_jac_nao_tem_van():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as p:
        fixo = Path("/opt/pw-browsers/chromium")
        b = p.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        pg = b.new_page()
        pg.goto(PAINEL.resolve().as_uri())
        texto = pg.evaluate("()=>{linha='diesel';aba=5;render();return document.querySelector('#corpo').innerText}")
        b.close()
    van = next(l for l in texto.splitlines() if l.startswith("01 - Van"))
    assert "só elétrico: E-JV" in van


@pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")
def test_nenhuma_tela_mostra_concessionaria():
    """Análise por concessionária não faz parte do produto."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as p:
        fixo = Path("/opt/pw-browsers/chromium")
        b = p.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        pg = b.new_page()
        pg.goto(PAINEL.resolve().as_uri())
        achados = pg.evaluate("""()=>{const nomes=D.dims.conc.filter(n=>n!=="Não informado"), ruins=[];
          for(const e of ['area','']){F.escopo=e;for(let i=0;i<ABAS.length;i++){aba=i;render();
            const t=document.body.innerText+[...document.querySelectorAll('option,td')].map(o=>o.textContent).join('|');
            const n=nomes.find(n=>t.includes(n));if(n||[...document.querySelectorAll('h2,h3,th,label,legend')].some(o=>/concession/i.test((o.tagName==='LABEL'?o.firstChild:o).textContent)))ruins.push(ABAS[i]+': '+(n||'palavra'))}}
          return [...new Set(ruins)]}""")
        b.close()
    assert achados == []


def test_sem_alerta_de_conta_orfa():
    """Sinal retirado do produto."""
    arquivos = [*Path("app/servidor").rglob("*.py"), *Path("app/servidor/estatico").glob("*.js"),
                *Path("app/web/src").rglob("*.vue"), Path("painel/template.html")]
    assert [str(a) for a in arquivos if re.search(r"[óo]rf[ãa]", a.read_text(encoding="utf-8"), re.I)] == []
