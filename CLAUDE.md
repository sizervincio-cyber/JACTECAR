# Regras para qualquer agente

Leia nesta ordem: `PROJECT_STATE.md`, `BACKLOG.md`, `DECISIONS.md`.

- Este repositório é PÚBLICO. Nunca envie planilha, nome de cliente, CNPJ, telefone, lista de cidades do contrato, volume real, senha ou token. Rode `python -m homologacao.seguranca` antes de cada envio; na máquina com a base real, acrescente `--reais saida/inteligencia_jac.html`. A trava do fluxo só roda depois do envio: a que protege o repositório é a local. Instale com `cp homologacao/pre-push .git/hooks/`.
- Não documente aqui projetos privados nem números comerciais.
- Sistema da JAC: concorrentes em pé de igualdade, sem foco em nenhuma marca. Na homologação, marcas são fictícias.
- Produção (VPS): não alterar sem autorização expressa.
- Trabalhe só na branch de homologação. Teste primeiro, depois código, depois a suíte inteira.
- Regras de negócio existem em dois lugares: `painel/template.html` e `app/servidor/regras.py`. Mude os dois; `test_paridade.py` confere.
- Textos em pt-BR claro, sem travessão. Telas de 360 a 1920 px.
- Ao terminar: atualize `VERSION`, `CHANGELOG.md`, `PROJECT_STATE.md` e `BACKLOG.md`.
