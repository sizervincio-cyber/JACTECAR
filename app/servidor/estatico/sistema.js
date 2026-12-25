// Acrescenta ao painel o que só o sistema faz: agenda, registro de visita, funil e áreas (telas 9 a 11 do PRD).
;(() => {
  const gestao = window.USUARIO.papel !== 'vendedor'
  const br = (v) => Number(v).toLocaleString('pt-BR')

  async function api(rota, corpo, metodo = corpo === undefined ? 'GET' : 'POST') {
    const r = await fetch('/api' + rota, { method: metodo,
      headers: { 'x-requisicao': 'jac', ...(corpo ? { 'content-type': 'application/json' } : {}) },
      body: corpo ? JSON.stringify(corpo) : undefined }).catch(() => { throw new Error('Sem conexão. Tente de novo.') })
    if (r.status === 401) location.reload()
    const d = await r.json().catch(() => ({}))
    if (!r.ok) throw Object.assign(new Error(typeof d.detail === 'string' ? d.detail : 'Não foi possível concluir.'), { status: r.status })
    return d
  }

  // preenche o espaço da tela depois que o painel a desenhou
  function tela(id, carregar) {
    return () => {
      setTimeout(async () => {
        const alvo = document.getElementById(id)
        if (!alvo) return
        try { await carregar(alvo) } catch (e) { alvo.innerHTML = `<p class="alerta" role="alert">${esc(e.message)}</p>` }
      })
      return `<div id="${id}" class="sis-tela"><p class="mu">Carregando…</p></div>`
    }
  }

  const agenda = tela('sis-agenda', async (el) => {
    const d = await api('/mesa')
    const cartao = (c) => {
      const k = D.raizes.indexOf(c.raiz), tel = k >= 0 && D.clientesInfo?.[k]?.tel
      return `<article class="sis-cartao"><span class="sis-tag">${esc(c.acao)}</span><h3>${esc(c.nome)}</h3>
        <p class="mu">${esc(c.cidade)} · ${esc(c.oferta)} · ${br(c.unidades)} un. · ${esc(c.ciclo)}</p>
        <div class="sis-acoes"><button type="button" class="sis-primario" data-abrir="${k}">Registrar</button>
        ${tel ? `<a class="sis-botao" href="tel:${esc(tel.replace(/\D/g, ''))}">Ligar</a>` : ''}</div></article>`
    }
    el.innerHTML = `<h2>Minha semana</h2><p class="mu">${br(d.total)} clientes na carteira, ${br(d.fortes)} com prioridade A ou A+. Quem já teve registro nos últimos 30 dias sai da lista.</p>
      <div class="sis-grade">${d.visitar.map(cartao).join('') || '<p>Nenhum cliente para esta semana.</p>'}</div>`
  })

  let dias = 90
  const funil = tela('sis-funil', async (el) => {
    const [d, m] = await Promise.all([api('/funil?dias=' + dias), api('/mesa')])
    const passos = [['Alvos', m.total, 'na carteira'], ['Contatados', d.etapas.contato, 'dos alvos'], ['Visitas', d.etapas.visita, 'dos contatados'],
      ['Propostas', d.etapas.proposta, 'das visitas'], ['Ganhos', d.etapas.ganho, 'das propostas']]
    const taxa = (i) => (i && passos[i - 1][1] ? `${Math.round((100 * passos[i][1]) / passos[i - 1][1])}% ${passos[i][2]}` : passos[i][2])
    el.innerHTML = `<h2>Funil de conquista</h2><label class="sis-periodo mu">Período <select id="sis-dias">${[7, 30, 90, 365].map((n) => `<option value="${n}" ${n === dias ? 'selected' : ''}>${n} dias</option>`).join('')}</select></label>
      <div class="sis-passos">${passos.map(([nome, n], i) => `<div><span class="mu">${nome}</span><b>${br(n)}</b><small class="mu">${taxa(i)}</small></div>`).join('')}</div>
      <h3>Motivos de perda</h3>${d.motivos.length ? `<div class="tab"><table><thead><tr><th>Motivo</th><th>Casos</th></tr></thead><tbody>${d.motivos.map(([a, b]) => `<tr><td>${esc(a)}</td><td>${br(b)}</td></tr>`).join('')}</tbody></table></div>` : '<p class="mu">Nenhuma perda registrada no período.</p>'}
      ${gestao && d.vendedores.length ? `<h3>Por pessoa</h3><div class="tab"><table><thead><tr><th>Nome</th><th>Contatos</th><th>Visitas</th><th>Propostas</th><th>Ganhos</th><th>Perdas</th></tr></thead><tbody>${d.vendedores.map((v) => `<tr><td>${esc(v.nome)}</td><td>${v.contato}</td><td>${v.visita}</td><td>${v.proposta}</td><td>${v.ganho}</td><td>${v.perda}</td></tr>`).join('')}</tbody></table></div>` : ''}`
    el.querySelector('#sis-dias').addEventListener('change', (e) => { dias = Number(e.target.value); render() })
  })

  const territorio = tela('sis-areas', async (el) => {
    const d = await api('/territorio')
    el.innerHTML = `<h2>Divisão da área</h2><p class="mu">Só clientes de rua são divididos por cidade. Órgãos públicos ficam com Licitações; locadoras e grandes contas, com Corporativo.</p>
      <div class="tab"><table><thead><tr><th>Cidade</th><th>Clientes</th><th>Responsável</th></tr></thead><tbody>${d.cidades.map((c, i) => `<tr><td>${esc(c.cidade)}</td><td>${br(c.clientes)}</td><td><select data-i="${i}" aria-label="Responsável por ${esc(c.cidade)}"><option value="">Sem responsável</option>${d.vendedores.map((v) => `<option value="${v.id}" ${v.id === c.vendedor_id ? 'selected' : ''}>${esc(v.nome)}</option>`).join('')}</select></td></tr>`).join('')}</tbody></table></div><p id="sis-aviso" aria-live="polite"></p>`
    el.querySelectorAll('select[data-i]').forEach((s) => s.addEventListener('change', async () => {
      try { await api('/territorio', { cidade: d.cidades[s.dataset.i].cidade, vendedor_id: Number(s.value) || null }, 'PUT'); el.querySelector('#sis-aviso').textContent = 'Salvo.' }
      catch (e) { el.querySelector('#sis-aviso').textContent = e.message }
    }))
  })

  // situação comercial: vale o que aconteceu depois do último ganho ou perda
  function situacao(h) {
    if (!h.length) return ['Sem contato', null]
    if (h[0].tipo === 'ganho' || h[0].tipo === 'perda') return [h[0].tipo === 'ganho' ? 'Ganho' : `Perdido${h[0].motivo ? `: ${h[0].motivo}` : ''}`, h[0]]
    const fim = h.findIndex((x) => x.tipo === 'ganho' || x.tipo === 'perda'), ciclo = fim < 0 ? h : h.slice(0, fim)
    const passo = [['proposta', 'Proposta em aberto'], ['visita', 'Visitado'], ['contato', 'Contatado']].find(([t]) => ciclo.some((x) => x.tipo === t))
    return [passo[1], ciclo.find((x) => x.tipo === passo[0])]
  }
  const NOMES = { contato: 'Contato', visita: 'Visita', proposta: 'Proposta', ganho: 'Ganho', perda: 'Perda' }
  const data = (q) => new Date(q + 'Z').toLocaleDateString('pt-BR')
  // relacionamento: registros da equipe e compras da base na mesma linha do tempo
  function linhaDoTempo(k, s, registros) {
    const feitos = registros.map((h) => [Date.parse(h.quando + 'Z'), `<li class="sis-feito"><b>${data(h.quando)} · ${NOMES[h.tipo] || esc(h.tipo)}</b>${h.motivo ? ` (${esc(h.motivo)})` : ''} · ${esc(h.autor)}${h.nota ? `<br>${esc(h.nota)}` : ''}</li>`])
    const compras = compras360(k).slice(0, 12).map((e) => [Date.UTC(2022, 0, 1 + e.dia), `<li><b>${e.quando} · Compra</b> · ${br(e.q)} un. · ${esc(e.marca)}</li>`])
    s.querySelector('.sis-linha').innerHTML = [...feitos, ...compras].sort((a, b) => b[0] - a[0]).map((x) => x[1]).join('')
  }
  async function historico(k, raiz, s) {
    const vez = s.vez = (s.vez || 0) + 1, c = await api('/clientes/' + raiz).catch((e) => { if (vez === s.vez) throw e })
    if (!c || vez !== s.vez || !s.isConnected) return // só vale a leitura mais nova
    const dono = document.querySelector('#dossie [data-n=responsavel]')
    if (dono) dono.textContent = c.responsavel || 'Sem responsável'
    const [nome, ultimo] = situacao(c.historico)
    s.querySelector('.sis-situacao').innerHTML = `<span class="sis-tag">${esc(nome)}</span>${ultimo ? ` <span class="mu">${data(ultimo.quando)}, por ${esc(ultimo.autor)}</span>` : ''}`
    linhaDoTempo(k, s, c.historico)
  }
  // correção do segmento: vale para todos os perfis e guarda quem mudou e por quê
  async function segmento(k, raiz) {
    if (!D.segCli) return
    const dos = document.getElementById('dossie')
    let r = null, falha = null
    try { r = await api(`/clientes/${raiz}/segmento`) } catch (e) { falha = e }
    if (dossieK !== k) return // abriu outro cliente enquanto carregava
    dos.querySelectorAll('.sis-segmento').forEach((x) => x.remove())
    const colocar = (x) => dos.querySelector('#d360-empresa').append(x)
    if (!r) {
      const p = document.createElement('p')
      p.className = 'sis-segmento mu'
      p.textContent = ![403, 404].includes(falha.status) ? 'Correção de segmento indisponível agora. Feche e abra a ficha de novo.' : 'Segmento só pode ser corrigido em cliente alvo da área e da sua carteira.'
      return colocar(p)
    }
    const el = document.createElement('details')
    el.className = 'sis-segmento'
    const auto = D.clientesInfo?.[k]?.ativManual ? D.clientesInfo[k].ativAuto || 'Sem cadastro' : segCli(k)
    const desenha = () => {
      el.innerHTML = `<summary>Segmento do cliente: ${esc(segCli(k))}${r.corrigido ? ' (corrigido)' : ''}</summary>
        <form class="campos"><label>Segmento correto<select name="segmento"><option value="">Automático: ${esc(auto)}</option>${D.segCli.map((x) => `<option ${x === r.corrigido ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select></label>
        <label>Por que mudar (sem dado pessoal)<input name="motivo" required maxlength="200" autocomplete="off"></label><button class="sis-primario">Corrigir</button></form>
        <p role="status"></p><ul>${r.historico.map((h) => `<li>${new Date(h.quando + 'Z').toLocaleDateString('pt-BR')} · ${esc(h.segmento || 'Voltou ao automático')} · ${esc(h.autor)}: ${esc(h.motivo)}</li>`).join('')}</ul>`
    }
    desenha()
    el.addEventListener('submit', async (e) => {
      e.preventDefault()
      const v = Object.fromEntries(new FormData(e.target))
      try {
        await api(`/clientes/${raiz}/segmento`, { segmento: v.segmento || null, motivo: v.motivo }, 'PUT')
        D.clientesInfo ||= []
        D.clientesInfo[k] = { ...(D.clientesInfo[k] || { ativa: true }), ativ: v.segmento || auto, ativAuto: auto, ativManual: !!v.segmento }
        r = { ...r, corrigido: v.segmento || null }
        let texto = 'Segmento salvo.'
        try { r = await api(`/clientes/${raiz}/segmento`) } catch (e) { texto += ' Não foi possível atualizar o histórico agora.' }
        if (!el.isConnected) { render(); return } // já está em outro cliente
        desenha(); el.querySelector('p').textContent = texto
        const ficha_ = [...dos.querySelectorAll('dt')].find((x) => x.textContent === 'Segmento')
        if (ficha_) ficha_.nextElementSibling.textContent = segCli(k) + (v.segmento ? ' (corrigido)' : '')
        const topo = dos.querySelector('[data-n=segmento]')
        if (topo) topo.textContent = segCli(k)
        const msg = dos.querySelector('#msg'), f = ficha(ofertaDossie)
        if (msg && f) msg.value = roteiro(k, f)
        render(); el.querySelector('summary').focus()
      } catch (erro) { el.querySelector('p').textContent = erro.message }
    })
    colocar(el)
  }
  const original = abrirDossie
  abrirDossie = function (k, escolha) {
    const antes = document.getElementById('d360-rel')
    original(k, escolha)
    if (antes?.isConnected) return // só o modelo mudou
    const raiz = D.raizes[k], d = document.getElementById('dossie')
    if (!raiz) return
    const s = document.createElement('section')
    s.className = 'sis-registro'
    s.id = 'd360-rel'
    s.tabIndex = -1
    s.setAttribute('aria-label', 'Relacionamento')
    s.innerHTML = `<h3>Relacionamento</h3><p class="sis-situacao" aria-live="polite"><span class="mu">Carregando…</span></p>
      <form class="sis-form"><label>O que aconteceu<select name="tipo"><option value="contato">Contato</option><option value="visita" selected>Visita</option><option value="proposta">Proposta</option><option value="ganho">Ganho</option><option value="perda">Perda</option></select></label>
      <label>Motivo (se perda)<select name="motivo"><option value="">-</option>${['Preço', 'Crédito', 'Peças e pós-venda', 'Marca nova', 'Ficou com a marca atual', 'Sem compra prevista'].map((m) => `<option>${m}</option>`).join('')}</select></label>
      <label class="sis-largo">Observação (sem CPF ou dado pessoal)<input name="nota" maxlength="1000"></label><button class="sis-primario">Registrar</button></form><p class="sis-aviso" aria-live="polite"></p><ol class="sis-linha d360-lista"></ol>`
    d.querySelector('#d360-resumo').after(s)
    d.querySelector('.d360-nav button').insertAdjacentHTML('afterend', '<button type="button" data-ir360="d360-rel">Relacionamento</button>')
    const form = s.querySelector('form'), aviso = s.querySelector('.sis-aviso')
    form.addEventListener('submit', async (e) => {
      e.preventDefault()
      const v = Object.fromEntries(new FormData(form)), travar = (x) => { for (const c of form.elements) c.disabled = x }
      travar(true) // toque duplo não registra duas vezes
      try {
        await api(`/clientes/${raiz}/atividades`, { tipo: v.tipo, motivo: v.tipo === 'perda' ? v.motivo || null : null, nota: v.nota || null })
        form.reset(); aviso.textContent = 'Registrado.'
        // já está gravado: falha daqui em diante não pode parecer erro de registro
        await historico(k, raiz, s).catch(() => { aviso.textContent = 'Registrado. Não foi possível atualizar o histórico agora.' })
      } catch (erro) {
        if (erro.status) aviso.textContent = erro.message
        else { // pode ter gravado: mostra o histórico em vez de mandar repetir
          aviso.textContent = 'Sem resposta do servidor. Confira o histórico antes de registrar de novo.'
          await historico(k, raiz, s).catch(() => {})
        }
      } finally {
        travar(false)
        if (document.activeElement === document.body && s.isConnected) form.querySelector('button').focus()
      }
    })
    segmento(k, raiz)
    linhaDoTempo(k, s, []) // as compras já estão na tela mesmo sem rede
    historico(k, raiz, s).catch((erro) => {
      if (!s.isConnected) return // abriu outro cliente enquanto carregava
      if (erro.status !== 404) {
        s.querySelector('.sis-situacao').textContent = erro.message
        d.querySelector('[data-n=responsavel]').textContent = 'não carregado'
        return
      }
      form.remove(); s.querySelector('.sis-situacao').textContent = 'Este cliente está fora da lista de alvos da área. O sistema não guarda visita dele.'
      const dono = d.querySelector('[data-n=responsavel]'); if (dono) dono.textContent = 'Fora das carteiras'
    })
  }
  document.getElementById('dossie').addEventListener('close', () => { if (ABAS[aba] === 'Agenda') render() })
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-abrir]')
    if (b && Number(b.dataset.abrir) >= 0) abrirDossie(Number(b.dataset.abrir))
  })

  const novas = [['Agenda', agenda], ['Funil', funil], ...(gestao ? [['Áreas', territorio]] : [])]
  for (const [nome, f] of novas) {
    ABAS.push(nome); CURTOS.push(nome); TELAS_EXTRA.push(f)
    ICONES.push(ICONES[{ Agenda: 0, Funil: 4, 'Áreas': 2 }[nome]])
  }

  const barra = document.createElement('div')
  barra.className = 'sis-barra'
  barra.innerHTML = `<span>${esc(window.USUARIO.nome)}</span><button type="button">Sair</button>`
  barra.querySelector('button').addEventListener('click', async () => { await api('/sair', {}); location.reload() })
  document.getElementById('filtros').before(barra)

  // ao recarregar numa tela daqui, o painel ainda não a conhecia
  if (novas.some(([nome]) => nome === TELA_PEDIDA)) aba = ABAS.indexOf(TELA_PEDIDA)
  const desenhar = render
  render = function () { desenhar(); document.body.classList.toggle('sis-extra', aba >= ABAS.length - novas.length) }
  render()
})()
