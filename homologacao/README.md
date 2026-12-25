# Homologação

Site público com dados 100% simulados: https://sizervincio-cyber.github.io/JACTECAR/

O sistema de verdade roda num banco temporário, gera a página de cada perfil e a API é trocada por um mock
(`api_falsa.js`). Não há servidor, senha nem rede: a página bloqueia qualquer conexão. Registros ficam no navegador.

```bash
pip install -r app/requirements-dev.txt
python -m homologacao.construir     # gera site/
python -m homologacao.seguranca     # trava de publicação
python -m pytest app/testes -q
```

Rode numa cópia limpa: se `saida/` tiver a base real, a construção para.

## O que a homologação não valida
Trocar o responsável em Áreas fica salvo, mas não refaz a carteira dos vendedores: no sistema real, refaz.
Login, sessão, PostgreSQL, coleta de editais ao vivo e importação da planilha. Os testes de API cobrem login e permissão no fluxo.
