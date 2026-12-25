"""Homologação pública: só dados simulados, mock identificado, perfis isolados e telas sem estouro."""
import json
import re
from pathlib import Path

import pytest

from homologacao import seguranca

SITE = Path("site")
precisa = pytest.mark.skipif(not (SITE / "index.html").exists(), reason="rode python -m homologacao.construir")
PAGINAS = ["index", "vendedor-a", "vendedor-b", "licitacoes", "corporativo"]


def dados(p):
    return json.loads((SITE / f"{p}.html").read_text(encoding="utf-8").split("const D=", 1)[1].split(";\n", 1)[0])


@pytest.fixture(scope="module")
def nav():
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as pw:
        fixo = Path("/opt/pw-browsers/chromium")
        b = pw.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        yield b
        b.close()


@precisa
def test_site_passa_na_trava_de_publicacao():
    assert seguranca.site() == []


@pytest.mark.parametrize("texto", ["12.345." + "678/0001-90", "(31) 9" + "8765-4321", "ghp_" + "a" * 36, "pessoa@" + "empresa.com.br",
                                   "203.0." + "113.7", "postgresql://jac:" + "segredo@host/b"])
def test_trava_reconhece_dado_sensivel(tmp_path, monkeypatch, texto):
    monkeypatch.setattr(seguranca, "RAIZ", tmp_path)
    (tmp_path / "x.md").write_text("contato " + texto)
    assert seguranca.verificar(["x.md"])


@pytest.mark.parametrize("nome", ["base.xlsx", "saida/x.json", "painel/territorio_tecar.txt", ".env", "docs/engineering/X.md", "base.pdf", "dump.sql", "painel/infojac.json"])
def test_trava_recusa_arquivo_privado(tmp_path, monkeypatch, nome):
    monkeypatch.setattr(seguranca, "RAIZ", tmp_path)
    (tmp_path / nome).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / nome).write_text("")
    assert seguranca.verificar([nome])


def test_sem_os_arquivos_privados_a_carga_real_para(monkeypatch, tmp_path):
    from painel import gerar_painel as g
    monkeypatch.setattr(g, "TERRITORIO", tmp_path / "territorio_tecar.txt")
    with pytest.raises(SystemExit, match="territorio_tecar"):
        g.territorio()


@precisa
def test_vendedor_nao_recebe_cliente_alheio():
    a, b = ({r for r in dados(p)["raizes"] if r} for p in ("vendedor-a", "vendedor-b"))
    assert a and b and not a & b
    for p in PAGINAS[1:]:
        d = dados(p)
        assert all(bool(r) == bool(n) for r, n in zip(d["raizes"], d["clientes"]))


@precisa
@pytest.mark.parametrize("pagina", PAGINAS)
def test_todas_as_telas_abrem_sem_erro_nem_estouro(nav, pagina):
    p = nav.new_page()
    erros, rede = [], []
    p.on("pageerror", lambda e: erros.append(str(e)))
    p.on("console", lambda m: erros.append(m.text) if m.type == "error" else None)
    p.on("request", lambda r: rede.append(r.url) if not r.url.startswith("file:") else None)
    p.goto((SITE / f"{pagina}.html").resolve().as_uri())
    texto = p.inner_text("#hml")
    assert "DADOS SIMULADOS" in texto and re.search(r"Versão \d+\.\d+\.\d+ · \d\d/\d\d/\d{4} \d\d:\d\d · commit \w+", texto)
    for largura in (360, 390, 768, 1280, 1920):
        p.set_viewport_size({"width": largura, "height": 850})
        for i in range(p.evaluate("ABAS.length")):
            p.evaluate("i=>{aba=i;render()}", i)
            sobra = p.evaluate("document.documentElement.scrollWidth-innerWidth")
            assert sobra <= 0, (p.evaluate("ABAS[aba]"), largura, sobra)
    p.wait_for_timeout(100)
    assert "undefined" not in p.inner_text("#corpo") and erros == [] and rede == []
    p.close()


@precisa
def test_registro_e_correcao_no_mock_sobrevivem_a_recarga(nav):
    ctx = nav.new_context(viewport={"width": 390, "height": 850})
    p = ctx.new_page()
    url = (SITE / "vendedor-a.html").resolve().as_uri()
    p.goto(url)
    k = p.evaluate("D.raizes.indexOf(MOCK.clientes[0].raiz)")
    p.evaluate("k=>abrirDossie(k)", k)
    p.select_option(".sis-registro [name=tipo]", "proposta")
    p.click(".sis-registro button")
    p.get_by_text("Registrado.").wait_for()
    p.click(".sis-segmento summary")
    p.select_option(".sis-segmento select", "Energia e telecom")
    p.fill(".sis-segmento [name=motivo]", "teste")
    p.click(".sis-segmento button")
    p.get_by_text("Segmento salvo.").wait_for()
    p.goto(url)
    assert p.evaluate("k=>segCli(k)", k) == "Energia e telecom"
    p.evaluate("()=>{aba=ABAS.indexOf('Funil');render()}")
    p.locator(".sis-passos").wait_for()
    assert re.search(r"Propostas\s*1\b", p.inner_text(".sis-passos"))
    p.click("#hml-zerar")
    p.wait_for_function("() => typeof segCli === 'function' && !localStorage.getItem('jac-homologacao-v1')")
    assert p.evaluate("k=>segCli(k)", k) != "Energia e telecom"
    ctx.close()


def test_simulacao_recusa_pasta_com_arquivo_real(tmp_path, monkeypatch):
    from homologacao import simular
    monkeypatch.setattr(simular, "RAIZ", tmp_path)
    simular.exigir_copia_limpa()
    (tmp_path / "saida").mkdir()
    (tmp_path / "saida" / "licitacoes.json").write_text("{}")
    with pytest.raises(SystemExit, match="licitacoes"):
        simular.exigir_copia_limpa()


@precisa
def test_mock_valida_como_a_api_e_aguenta_registro_corrompido(nav):
    p = nav.new_page()
    erros = []
    p.on("pageerror", lambda e: erros.append(str(e)))
    url = (SITE / "index.html").resolve().as_uri()
    p.goto(url)
    status = p.evaluate("""async()=>{const r='/api/clientes/'+MOCK.clientes[0].raiz,s=[];
      for(const [rota,metodo,corpo] of [[r+'/segmento','PUT',{segmento:'Inventado',motivo:'x'}],[r+'/segmento','PUT',{segmento:null,motivo:null}],
        [r+'/atividades','POST',{tipo:'visita',nota:'x'.repeat(1001)}],['/api/clientes/1','GET']])
        s.push((await fetch(rota,{method:metodo,body:corpo&&JSON.stringify(corpo)})).status);return s}""")
    assert status == [422, 422, 422, 404]
    p.evaluate("localStorage.setItem('jac-homologacao-v1','{\"atividades\":[null],\"correcoes\":[null],\"territorio\":[]}')")
    p.goto(url)
    p.evaluate("()=>{aba=ABAS.indexOf('Agenda');render()}")
    p.locator(".sis-cartao").first.wait_for()
    assert erros == []
    p.close()
