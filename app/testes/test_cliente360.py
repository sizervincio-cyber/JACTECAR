"""Cliente 360: uma ficha só com nota, compras, relacionamento e proposta, respeitando a carteira de cada perfil."""
import json
from pathlib import Path

import pytest

from app.servidor import banco, usuarios

PAINEL, SITE = Path("saida/inteligencia_jac.html"), Path("site")
com_painel = pytest.mark.skipif(not PAINEL.exists(), reason="painel não gerado")
com_site = pytest.mark.skipif(not (SITE / "index.html").exists(), reason="rode python -m homologacao.construir")
PERFIS = {"index": None, "vendedor-a": "Vendedor A", "vendedor-b": "Vendedor B", "licitacoes": "Vendedor Licitações", "corporativo": "Vendedor Corporativo"}


# ---------- servidor ----------
def test_ficha_diz_quem_e_o_responsavel_e_acompanha_a_troca(entrar, motor):
    dir_, ids = entrar("dir"), {}
    for v in dir_.get("/api/territorio").json()["vendedores"]:
        ids[v["nome"]] = v["id"]
    ficha = lambda: dir_.get("/api/clientes/00000000").json()
    cidade = ficha()["cidade"]
    for nome in ("Ana", "Beto"):
        assert dir_.put("/api/territorio", json={"cidade": cidade, "vendedor_id": ids[nome]}).status_code == 200
        assert ficha()["responsavel"] == nome
    dir_.put("/api/territorio", json={"cidade": cidade, "vendedor_id": None})
    assert ficha()["responsavel"] is None


def test_carteira_especial_tem_o_vendedor_dela(entrar, motor):
    from sqlalchemy import update
    with motor.begin() as c:
        c.execute(update(banco.clientes).where(banco.clientes.c.raiz == "00000001").values(segmento="corporativo"))
    d = entrar("dir")
    assert d.get("/api/clientes/00000001").json()["responsavel"] is None
    usuarios.criar(motor, "corp", "vendedor", "Corp", "senha-do-corp", carteira="corporativo")
    assert d.get("/api/clientes/00000001").json()["responsavel"] == "Corp"


# ---------- telas ----------
@pytest.fixture(scope="module")
def nav():
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as pw:
        fixo = Path("/opt/pw-browsers/chromium")
        b = pw.chromium.launch(executable_path=str(fixo) if fixo.exists() else None)
        yield b
        b.close()


def abrir(nav, arq, largura=1280):
    ctx = nav.new_context(viewport={"width": largura, "height": 900})
    p = ctx.new_page()
    p.erros = []
    p.on("pageerror", lambda e: p.erros.append(str(e)))
    p.goto(Path(arq).resolve().as_uri())
    return p


@com_painel
def test_busca_acha_sem_acento_e_abre_a_ficha(nav):
    p = abrir(nav, PAINEL)
    p.evaluate("()=>{F.escopo='';aba=ABAS.indexOf('Cliente 360');render()}")
    k, nome = p.evaluate("()=>{const l=tabelas.clientes.linhas;const x=l[Math.floor(l.length/2)];return [x[x.length-1],x[0]]}")
    p.evaluate("k=>{D.clientes[k]='AÇÚCAR ÚNICO TESTE'}", k)
    p.fill("#busca", "acucar unico")
    p.wait_for_function("()=>tabelas.clientes.linhas.length===1")
    assert p.evaluate("document.activeElement.id") == "busca"
    p.click("#corpo [data-dos]")
    assert "AÇÚCAR ÚNICO TESTE" in p.inner_text("#dossie h2")
    assert p.erros == []


@com_painel
def test_numeros_da_ficha_batem_com_a_base_e_com_a_lista_de_alvos(nav):
    p = abrir(nav, PAINEL)
    d = json.loads(PAINEL.read_text(encoding="utf-8").split("const D=", 1)[1].split(";\n", 1)[0])
    alvos = p.evaluate("()=>{F.escopo='';return listaAlvos(D.linhas).filter((x,i)=>i%400===0).map(l=>[l[15],l[1],l[2],l[3]])}")
    assert alvos
    for k, nota, faixa, acao in alvos:
        # filtro ligado na tela não pode mudar a nota da ficha
        p.evaluate("k=>{linha='eletrico';F.escopo='area';F.ano='2024';abrirDossie(k)}", k)
        texto = p.inner_text("#dossie .d360-num")
        assert f"{nota:.1f}".replace(".", ",") in texto and faixa in texto and acao in p.inner_text("#dossie")
        assert p.evaluate("[linha,F.escopo,F.ano]") == ["eletrico", "area", "2024"]
        unidades = sum(r[10] == k for r in d["linhas"])
        assert p.inner_text("#dossie [data-n=unidades]").replace(".", "") == str(unidades)
        assert p.evaluate("()=>[...document.querySelectorAll('#d360-compras [data-q]')].reduce((t,e)=>t+ +e.dataset.q,0)") == unidades
        assert not [x for x in ("undefined", "NaN", "[object", "null") if x in p.inner_text("#dossie")]
    assert p.erros == []


@com_painel
def test_proxima_compra_so_aparece_com_historico(nav):
    p = abrir(nav, PAINEL)
    r = p.evaluate("""()=>{const g=[...grupo(D.linhas.filter(r=>r[CLI]>=0),CLI)].map(([k,v])=>[k,perfil(v).ev]);
      return [1,3].map(q=>{abrirDossie(g.find(x=>q===1?x[1]===1:x[1]>=3)[0]);return document.querySelector('#dossie [data-n=proxima]').textContent})}""")
    assert r[0] == "sem previsão" and r[1] != "sem previsão"


@com_painel
def test_cliente_que_nao_e_alvo_abre_e_explica(nav):
    p = abrir(nav, PAINEL)
    k = p.evaluate("()=>{const a=new Set(D.linhas.filter(r=>r[CLI]>=0&&alvo_(r)).map(r=>r[CLI]));return D.linhas.find(r=>r[CLI]>=0&&!a.has(r[CLI]))[CLI]}")
    p.evaluate("k=>abrirDossie(k)", k)
    assert "Fora da lista de alvos" in p.inner_text("#dossie") and p.erros == []


@com_painel
@pytest.mark.parametrize("largura", [360, 768, 1920])
def test_ficha_cabe_e_o_atalho_leva_a_secao(nav, largura):
    p = abrir(nav, PAINEL, largura)
    p.evaluate("()=>abrirDossie(listaAlvos(filtrar(true))[0][15])")
    assert p.evaluate("()=>{const d=document.querySelector('#dossie');return d.scrollWidth<=d.clientWidth&&d.getBoundingClientRect().width<=innerWidth}")
    botoes = p.query_selector_all("#dossie .d360-nav button")
    assert len(botoes) == 4
    for b in botoes:
        b.click()
        id_ = b.get_attribute("data-ir360")
        assert p.evaluate("id=>document.getElementById(id).contains(document.activeElement)", id_), id_
        assert p.evaluate("""id=>{const s=document.getElementById(id).getBoundingClientRect(),n=document.querySelector('.d360-nav').getBoundingClientRect();
          return s.top>=n.bottom-2&&s.top<innerHeight}""", id_), id_


@com_site
@pytest.mark.parametrize("pagina,vendedor", PERFIS.items())
def test_ficha_por_perfil_registra_e_mostra_a_situacao(nav, pagina, vendedor):
    p = abrir(nav, SITE / f"{pagina}.html")
    p.evaluate("()=>{F.escopo='';aba=ABAS.indexOf('Cliente 360');render()}")
    nomes = p.evaluate("tabelas.clientes.linhas.map(l=>l[0])")
    assert nomes and all(nomes)
    assert len(nomes) == p.evaluate("D.clientes.filter(Boolean).length")
    k = p.evaluate("D.raizes.indexOf(MOCK.clientes[0].raiz)")
    p.evaluate("k=>abrirDossie(k)", k)
    p.locator("#d360-rel .sis-situacao").wait_for()
    situacao = lambda: p.inner_text("#d360-rel .sis-situacao")
    assert "Sem contato" in situacao()
    resp = p.inner_text("#dossie [data-n=responsavel]")
    assert resp == vendedor if vendedor else resp.startswith("Vendedor")
    for largura in (1280, 390, 360):
        p.set_viewport_size({"width": largura, "height": 900})
        assert p.evaluate("()=>[...document.querySelectorAll('.d360-num div')].filter(e=>e.scrollWidth>e.clientWidth+1||[...e.children].some(c=>c.getBoundingClientRect().right>e.getBoundingClientRect().right)).map(e=>e.innerText)") == [], largura
    for tipo, motivo, esperado in [("visita", "", "Visitado"), ("proposta", "", "Proposta em aberto"), ("contato", "", "Proposta em aberto"),
                                   ("perda", "Preço", "Perdido"), ("contato", "", "Contatado"), ("ganho", "", "Ganho")]:
        p.select_option("#d360-rel [name=tipo]", tipo)
        p.select_option("#d360-rel [name=motivo]", motivo)
        p.click("#d360-rel form .sis-primario")
        p.wait_for_function("t=>document.querySelector('#d360-rel .sis-situacao').textContent.includes(t)", arg=esperado, timeout=3000)
    linha = p.locator("#d360-rel .sis-linha li").all_inner_texts()
    assert "Ganho" in linha[0] and any("Compra" in x for x in linha)  # registros e compras na mesma linha do tempo
    assert p.erros == []
    p.context.close()


@com_site
def test_troca_de_area_muda_o_responsavel_na_ficha(nav):
    p = abrir(nav, SITE / "index.html")
    r = p.evaluate("""async()=>{const c=MOCK.clientes.find(x=>x.segmento==='rua'), v=MOCK.territorio.vendedores, ler=async()=>(await (await fetch('/api/clientes/'+c.raiz)).json()).responsavel;
      const antes=await ler(), outro=v.find(x=>x.nome!==antes);
      await fetch('/api/territorio',{method:'PUT',body:JSON.stringify({cidade:c.cidade,vendedor_id:outro.id})});return [antes,outro.nome,await ler()]}""")
    assert r[0] and r[1] == r[2]
    p.context.close()


@com_site
def test_cliente_fora_da_area_explica_por_que_nao_registra(nav):
    p = abrir(nav, SITE / "index.html")
    p.evaluate("()=>{const m=new Set(MOCK.clientes.map(c=>c.raiz));abrirDossie(D.raizes.findIndex(r=>r&&!m.has(r)))}")
    p.get_by_text("não guarda visita").wait_for()
    assert p.locator("#d360-rel form.sis-form").count() == 0 and p.erros == []
    p.context.close()


@com_site
def test_orgao_publico_mostra_os_proprios_editais_abertos(nav):
    p = abrir(nav, SITE / "licitacoes.html")
    r = p.evaluate("""()=>{const o=[];for(const e of LIC.editais){const k=D.raizes.indexOf(e.raiz);if(k<0)continue;abrirDossie(k);
      o.push([D.clientes[k]===e.orgao,document.querySelectorAll('#d360-editais li').length,document.querySelector('#d360-editais').textContent.includes(e.objeto)])}
      const usados=new Set(LIC.editais.map(e=>e.raiz)),outro=D.raizes.findIndex(x=>x&&!usados.has(x));abrirDossie(outro);return [o,!!document.querySelector('#d360-editais')]}""")
    assert r[0] and all(x == [True, 1, True] for x in r[0]) and r[1] is False
    # coleta antiga, sem o campo: vale o CNPJ do link; edital encerrado não aparece
    r = p.evaluate("""()=>{const e=LIC.editais.find(e=>D.raizes.includes(e.raiz)),k=D.raizes.indexOf(e.raiz),tem=()=>{abrirDossie(k);return !!document.querySelector('#d360-editais')};
      e.link='https://pncp.gov.br/app/editais/'+e.raiz+'0001'+'00/2026/1';delete e.raiz;const a=tem();e.encerra='2020-01-01';return [a,tem()]}""")
    assert r == [True, False] and p.erros == []
    p.context.close()


# ---------- achados da revisão independente ----------
def ficha_do_primeiro(nav, pagina="vendedor-a"):
    p = abrir(nav, SITE / f"{pagina}.html")
    p.evaluate("()=>abrirDossie(D.raizes.indexOf(MOCK.clientes[0].raiz))")
    p.wait_for_function("()=>document.querySelector('.sis-situacao').textContent.includes('Sem contato')")
    return p


@com_painel
@pytest.mark.parametrize("linha", ["diesel", "eletrico"])
def test_nota_e_a_mesma_com_qualquer_linha_jac(nav, linha):
    p = abrir(nav, PAINEL)
    r = p.evaluate("""l=>{F.escopo='';linha='ambas';const a=new Map(listaAlvos(D.linhas).map(x=>[x[15],x]));linha=l;const b=listaAlvos(filtrar(true));
      return [b.length,b.filter(x=>{const y=a.get(x[15]);return !y||[1,2,3].some(i=>x[i]!==y[i])}).length]}""", linha)
    assert r[0] > 0 and r[1] == 0, r
    p.context.close()


@com_painel
def test_ultima_compra_oferta_e_municipio_da_ficha_sao_coerentes(nav):
    p = abrir(nav, PAINEL)
    r = p.evaluate("""()=>{F.escopo='';aba=ABAS.indexOf('Cliente 360');render();const mun=new Map(tabelas.clientes.linhas.map(l=>[l[7],l[1]]));
      const m=mesAno(D.meta.refDia).split('/').reverse().join(''),o=[];
      for(const l of listaAlvos(D.linhas).slice(0,400)){const k=l[15];abrirDossie(k);const d=document.querySelector('#dossie'),t=s=>d.querySelector(s).textContent;
        const ult=Math.max(...D.linhas.filter(r=>r[CLI]===k).map(r=>r[DIA])),px=t('[data-n=proxima]').split('/').reverse().join(''),nota=t('[data-n=proxima]')==='sem previsão'?'':d.querySelector('[data-n=proxima]').parentElement.textContent;
        if(t('[data-n=ultima]')!==mesAno(ult))o.push(['ultima',k]);
        if(ofertaDossie!==l[4])o.push(['oferta',k]);
        if(!t('.dcab').includes(mun.get(k)+' ·'))o.push(['municipio',k]);
        if(nota&&nota.includes('já passou')!==px<m)o.push(['passou',k]);
        if(/a cada 1 meses/.test(nota))o.push(['1 meses',k])}
      return o.slice(0,8)}""")
    assert r == []
    p.context.close()


@com_site
def test_trocar_o_modelo_nao_apaga_o_que_esta_sendo_digitado(nav):
    p = ficha_do_primeiro(nav)
    k = p.evaluate("()=>D.raizes.findIndex((x,k)=>MOCK.clientes.some(c=>c.raiz===x)&&ofertas(k).length>1)")
    p.evaluate("k=>abrirDossie(k)", k)
    p.fill("#d360-rel [name=nota]", "ligar na terça")
    alvo = p.evaluate("()=>[...document.querySelector('#oferta-dossie').options].map(o=>o.value).find(v=>v!==ofertaDossie)")
    p.select_option("#oferta-dossie", alvo)
    assert p.input_value("#d360-rel [name=nota]") == "ligar na terça" and p.input_value("#oferta-dossie") == alvo
    assert p.locator("#d360-rel").count() == 1 and p.locator(".d360-nav button").count() == 5
    assert p.evaluate("document.activeElement.id") == "oferta-dossie" and p.erros == []
    p.context.close()


@com_site
def test_registro_gravado_nao_vira_falha_quando_a_releitura_cai(nav):
    p = ficha_do_primeiro(nav)
    p.evaluate("()=>{window._f=window.fetch;window.fetch=(r,o={})=>(o.method||'GET')==='GET'?Promise.reject(new TypeError('Failed to fetch')):_f(r,o)}")
    p.fill("#d360-rel [name=nota]", "visita feita")
    p.click("#d360-rel form .sis-primario")
    p.wait_for_function("()=>document.querySelector('.sis-aviso').textContent.startsWith('Registrado')", timeout=3000)
    assert "histórico" in p.inner_text(".sis-aviso") and p.input_value("#d360-rel [name=nota]") == ""
    p.evaluate("()=>{window.fetch=()=>Promise.reject(new TypeError('Failed to fetch'))}")
    p.fill("#d360-rel [name=nota]", "segunda")
    p.click("#d360-rel form .sis-primario")
    p.wait_for_function("()=>document.querySelector('.sis-aviso').textContent.includes('Sem resposta')", timeout=3000)
    assert p.input_value("#d360-rel [name=nota]") == "segunda"
    p.context.close()


@com_site
def test_ficha_sem_rede_mostra_as_compras_e_nao_culpa_a_carteira(nav):
    p = ficha_do_primeiro(nav)
    p.evaluate("()=>{window.fetch=()=>Promise.reject(new TypeError('Failed to fetch'));abrirDossie(dossieK)}")
    p.wait_for_function("()=>document.querySelector('.sis-situacao').textContent.includes('Sem conexão')&&document.querySelector('.sis-segmento')", timeout=3000)
    assert p.locator(".sis-linha li").count() > 0 and p.inner_text("[data-n=responsavel]") == "não carregado"
    assert "carteira" not in p.inner_text(".sis-segmento") and p.locator("#d360-rel form").count() == 1
    p.context.close()


@com_site
def test_resposta_atrasada_de_um_cliente_nao_muda_a_ficha_do_outro(nav):
    p = ficha_do_primeiro(nav, "index")
    r = p.evaluate("""async()=>{const f=window.fetch,A=D.raizes.findIndex((x,i)=>x&&D.linhas.some(l=>l[CLI]===i)&&!MOCK.clientes.some(c=>c.raiz===x)),B=D.raizes.indexOf(MOCK.clientes[0].raiz);
      window.fetch=async(r,o)=>{if(String(r).includes(D.raizes[A]))await new Promise(z=>setTimeout(z,400));return f(r,o)};
      abrirDossie(A);abrirDossie(B);const t=()=>document.querySelector('[data-n=responsavel]').textContent;
      await new Promise(z=>setTimeout(z,150));const a=t();await new Promise(z=>setTimeout(z,600));return [a,t()]}""")
    assert r[0] == r[1] and r[0].startswith("Vendedor"), r
    p.context.close()


@com_site
def test_corrigir_o_segmento_atualiza_o_cabecalho(nav):
    p = ficha_do_primeiro(nav)
    novo = p.evaluate("()=>D.segCli.find(x=>x!==segCli(dossieK))")
    p.click(".sis-segmento summary")
    p.select_option(".sis-segmento [name=segmento]", novo)
    p.fill(".sis-segmento [name=motivo]", "teste")
    p.click(".sis-segmento .sis-primario")
    p.wait_for_function("()=>document.querySelector('.sis-segmento [role=status]').textContent.includes('salvo')")
    assert novo in p.inner_text("#dossie .dcab")
    p.context.close()


@com_painel
def test_proxima_compra_conta_da_ultima_compra(nav):
    """Data só com o mês fica no dia 1: a previsão parte dela, não do fim do mês."""
    p = abrir(nav, PAINEL)
    r = p.evaluate("""()=>{let vistos=0;const o=[];for(const [k,v] of grupo(D.linhas.filter(r=>r[CLI]>=0),CLI)){const p=perfil(v);if(p.ev<3)continue;vistos++;
      const e=p.eventos,med=mediana(e.slice(1).map((x,i)=>x.dia-e[i].dia)),c=proximaCompra(p);
      if(c[0]!==mesAno(Math.round(p.c[p.c.length-1][DIA]+med))||(p.ciclo==='No ritmo'&&c[1].includes('já passou')))o.push(k)}return [vistos,o.length]}""")
    assert r[0] > 0 and r[1] == 0, r
    p.context.close()


@com_site
def test_leitura_antiga_nao_desfaz_a_situacao_nova(nav):
    p = ficha_do_primeiro(nav)
    p.evaluate("""()=>{const f=window.fetch;let n=0;window.fetch=async(r,o={})=>{const x=await f(r,o);
      if(/clientes\\/\\d+$/.test(r)&&!n++)await new Promise(z=>setTimeout(z,900));return x};abrirDossie(dossieK)}""")
    p.click("#d360-rel form .sis-primario")
    p.wait_for_function("()=>document.querySelector('.sis-situacao').textContent.includes('Visitado')", timeout=3000)
    p.wait_for_timeout(1000)
    assert "Visitado" in p.inner_text(".sis-situacao")
    p.context.close()


@com_site
def test_segmento_gravado_nao_vira_falha_quando_a_releitura_cai(nav):
    p = ficha_do_primeiro(nav)
    novo = p.evaluate("()=>D.segCli.find(x=>x!==segCli(dossieK))")
    p.evaluate("()=>{const f=window.fetch;window.fetch=(r,o={})=>(o.method||'GET')==='GET'?Promise.reject(new TypeError('x')):f(r,o)}")
    p.click(".sis-segmento summary")
    p.select_option(".sis-segmento [name=segmento]", novo)
    p.fill(".sis-segmento [name=motivo]", "teste")
    p.click(".sis-segmento .sis-primario")
    p.wait_for_function("()=>document.querySelector('.sis-segmento [role=status]').textContent.includes('Segmento salvo')", timeout=3000)
    assert novo in p.inner_text("#dossie .dcab")
    p.context.close()


@com_site
def test_resposta_perdida_mostra_o_registro_e_nao_manda_repetir(nav):
    p = ficha_do_primeiro(nav)
    p.evaluate("()=>{const f=window.fetch;window.fetch=async(r,o={})=>{const x=await f(r,o);if(o.method==='POST')throw new TypeError('x');return x}}")
    p.click("#d360-rel form .sis-primario")
    p.wait_for_function("()=>document.querySelector('.sis-situacao').textContent.includes('Visitado')", timeout=3000)
    assert "Confira o histórico" in p.inner_text(".sis-aviso")
    p.context.close()


@com_site
def test_segmento_de_um_cliente_nao_aparece_na_ficha_do_outro(nav):
    p = ficha_do_primeiro(nav)
    r = p.evaluate("""async()=>{const A=dossieK,B=D.raizes.indexOf(MOCK.clientes[1].raiz),f=window.fetch,q=s=>document.querySelector(s);
      abrirDossie(B);const antes=[q('#dossie .dcab').textContent,q('#msg').value];abrirDossie(A);await new Promise(z=>setTimeout(z,150));
      window.fetch=async(r,o={})=>{const x=await f(r,o);if(o.method==='PUT')await new Promise(z=>setTimeout(z,300));return x};
      q('.sis-segmento [name=segmento]').value=D.segCli.find(x=>x!==segCli(A)&&x!==segCli(B));q('.sis-segmento [name=motivo]').value='teste';q('.sis-segmento form').requestSubmit();
      abrirDossie(B);await new Promise(z=>setTimeout(z,700));return JSON.stringify(antes)===JSON.stringify([q('#dossie .dcab').textContent,q('#msg').value])}""")
    assert r and p.erros == []
    p.context.close()
