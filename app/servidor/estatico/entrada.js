document.getElementById('f').addEventListener('submit', async (e) => {
  e.preventDefault()
  const erro = document.getElementById('erro')
  erro.textContent = ''
  try {
    const r = await fetch('/api/entrar', { method: 'POST', headers: { 'content-type': 'application/json', 'x-requisicao': 'jac' },
      body: JSON.stringify({ login: document.getElementById('login').value, senha: document.getElementById('senha').value }) })
    if (r.ok) return location.reload()
    erro.textContent = (await r.json()).detail || 'Não foi possível entrar.'
  } catch { erro.textContent = 'Sem conexão com o servidor.' }
})
