// MOCK DA HOMOLOGAÇÃO: responde no lugar do servidor. Nada sai do navegador; os registros ficam só neste aparelho.
;(() => {
  const B = window.MOCK, chave = 'jac-homologacao-v1', eu = B.usuario
  let e = { atividades: [], correcoes: [], territorio: {} }
  try { e = { ...e, ...JSON.parse(localStorage.getItem(chave) || '{}') } } catch (x) { /* começa do zero */ }
  for (const c of ['atividades', 'correcoes']) e[c] = Array.isArray(e[c]) ? e[c].filter((x) => x && typeof x.raiz === 'string' && typeof x.quando === 'string') : []
  if (!e.territorio || typeof e.territorio !== 'object' || Array.isArray(e.territorio)) e.territorio = {}
  const salvar = () => { try { localStorage.setItem(chave, JSON.stringify(e)) } catch (x) { /* navegação privada */ } }
  const erro = (status, detail) => { throw { status, detail } }
  const agora = () => new Date().toISOString().replace('Z', '')
  const desde = (dias) => new Date(Date.now() - dias * 864e5).toISOString()
  const TIPOS = ['contato', 'visita', 'proposta', 'ganho', 'perda'], minha = new Map(B.clientes.map((c) => [c.raiz, c]))
  const dono = (raiz) => minha.get(raiz) || erro(404, 'Cliente não encontrado na sua carteira.')
  const publico = ({ tipo, motivo, nota, segmento, quando, autor }) => ({ tipo, motivo, nota, segmento, quando, autor })
  const doCliente = (lista, raiz) => lista.filter((x) => x.raiz === raiz).reverse().map(publico)
  const contar = (l) => Object.fromEntries(TIPOS.map((t) => [t, new Set(l.filter((x) => x.tipo === t).map((x) => x.raiz)).size]))

  // correções já feitas neste aparelho valem para todos os perfis, como no servidor
  window.aplicarCorrecoes = (D) => {
    const ultima = new Map(e.correcoes.map((c) => [c.raiz, c.segmento]))
    ultima.forEach((seg, raiz) => {
      const k = raiz ? D.raizes.indexOf(raiz) : -1
      if (k < 0 || !seg || !D.segCli.includes(seg)) return
      const i = D.clientesInfo[k]
      D.clientesInfo[k] = { ...(i || { ativa: true }), ativAuto: i && i.ativ, ativ: seg, ativManual: true }
    })
  }

  function responder(rota, metodo, corpo) {
    const url = new URL(rota, 'https://mock.invalid'), p = url.pathname.replace('/api', '')
    const [, , raiz, sub] = p.split('/')
    if (p === '/mesa') {
      const corte = desde(30), recentes = new Set(e.atividades.filter((a) => a.quando > corte).map((a) => a.raiz))
      const livres = B.clientes.filter((c) => (eu.papel === 'vendedor' || c.segmento === 'rua') && !recentes.has(c.raiz))
      livres.sort((a, b) => (a.acao !== 'Visitar agora') - (b.acao !== 'Visitar agora'))
      return { total: B.clientes.length, fortes: B.clientes.filter((c) => c.faixa.startsWith('A')).length, visitar: livres.slice(0, 5) }
    }
    if (p === '/funil') {
      const l = e.atividades.filter((a) => a.quando >= desde(Number(url.searchParams.get('dias')) || 90) && (eu.papel !== 'vendedor' || a.autor === eu.nome))
      const m = {}; l.filter((a) => a.tipo === 'perda').forEach((a) => { m[a.motivo] = (m[a.motivo] || 0) + 1 })
      return { etapas: contar(l), motivos: Object.entries(m).sort((a, b) => b[1] - a[1]),
        vendedores: [...new Set(l.map((a) => a.autor))].map((nome) => ({ nome, ...contar(l.filter((a) => a.autor === nome)) })) }
    }
    if (p === '/territorio') {
      if (eu.papel === 'vendedor') erro(403, 'Só gestor e diretor.')
      if (metodo === 'PUT') { e.territorio[corpo.cidade] = corpo.vendedor_id; salvar(); return {} }
      return { vendedores: B.territorio.vendedores, cidades: B.territorio.cidades.map((c) => (c.cidade in e.territorio ? { ...c, vendedor_id: e.territorio[c.cidade] } : c)) }
    }
    if (p.startsWith('/clientes/')) {
      dono(raiz)
      if (sub === 'atividades') {
        if (!TIPOS.includes(corpo.tipo)) erro(422, 'Tipo inválido.')
        if ((corpo.nota || '').length > 1000 || (corpo.motivo || '').length > 120) erro(422, 'Texto longo demais.')
        if (corpo.tipo === 'perda' && !(corpo.motivo || '').trim()) erro(422, 'Informe o motivo da perda.')
        e.atividades.push({ raiz, tipo: corpo.tipo, motivo: corpo.motivo, nota: corpo.nota, quando: agora(), autor: eu.nome }); salvar(); return {}
      }
      if (sub === 'segmento') {
        const h = doCliente(e.correcoes, raiz), atual = h.length ? h[0].segmento : null
        if (metodo !== 'PUT') return { corrigido: atual, historico: h }
        if (corpo.segmento !== null && !B.segmentos.includes(corpo.segmento)) erro(422, 'Segmento fora da lista.')
        if (String(corpo.motivo || '').length > 200) erro(422, 'Texto longo demais.')
        if (!String(corpo.motivo || '').trim()) erro(422, 'Informe o motivo da correção.')
        if (corpo.segmento === atual) erro(422, 'O cliente já está neste segmento.')
        e.correcoes.push({ raiz, segmento: corpo.segmento, motivo: corpo.motivo.trim(), quando: agora(), autor: eu.nome }); salvar(); return {}
      }
      const c = minha.get(raiz), novo = c.segmento === 'rua' && c.cidade in e.territorio ? e.territorio[c.cidade] : undefined
      const v = novo && B.territorio && B.territorio.vendedores.find((x) => x.id === novo)
      return { historico: doCliente(e.atividades, raiz), responsavel: novo === undefined || !B.territorio ? c.responsavel : v ? v.nome : null }
    }
    return erro(404, 'Esta função depende do servidor e não existe na homologação.')
  }

  window.fetch = async (rota, op = {}) => {
    let status = 200, d
    try { d = responder(String(rota), op.method || 'GET', op.body ? JSON.parse(op.body) : undefined) } catch (x) {
      if (!x.status) throw x
      status = x.status; d = { detail: x.detail }
    }
    return new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
  }
  document.getElementById('hml-perfil').addEventListener('change', (ev) => { location.href = ev.target.value })
  document.addEventListener('click', (ev) => {
    if (!ev.target.closest('#hml-zerar')) return
    try { localStorage.removeItem(chave) } catch (x) { /* sem armazenamento */ }
    location.reload()
  })
})()
