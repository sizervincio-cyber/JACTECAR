# Estado do projeto

**Versão:** 5.3.0 | **Atualizado:** 25/12/2026 | **Homologação:** https://sizervincio-cyber.github.io/JACTECAR/

## O que é
Inteligência de mercado para caminhões, vans e utilitários JAC na concessionária Tecar: onde está a demanda, quem visitar e com qual modelo.

## Arquitetura
```mermaid
flowchart LR
  P[Planilhas privadas] --> G[painel/gerar_painel.py]
  S[homologacao/simular.py] --> G
  G --> H[Painel em arquivo]
  G --> I[app/servidor/importar.py] --> B[(Banco)]
  B --> A[app/servidor/api.py] --> T[painel/template.html + sistema.js]
  A --> C[homologacao/construir.py] --> W[GitHub Pages]
  M[api_falsa.js] --> W
```

## Ciclo
```mermaid
flowchart LR
  Planejar --> Desenvolver --> Testar --> Revisar --> Publicar --> Validar --> Evoluir --> Planejar
```
1. Escolha no `BACKLOG.md` uma tarefa sem dependência pendente.
2. Escreva o teste, veja falhar, implemente.
3. Red Team: revisão por um agente que não escreveu o código. Blue Team corrige, com um teste por achado.
4. Envie para a branch de homologação. O fluxo roda testes, Red Team automatizado e trava de publicação. Se algo falhar, nada é publicado.

A revisão por agente acontece no desenvolvimento. O fluxo repete como teste os defeitos que ela já encontrou.

## Situação
- Pronto: Cliente 360, trava de qualidade na carga, Command Center, segmentação, licitações, carteiras, funil, áreas, homologação.
- Publicação automática ativa. O ambiente `github-pages` do GitHub aceita a branch de homologação.
- Próximas tarefas: ver `BACKLOG.md`.
- Produção: sem alteração. Nenhum script deste repositório publica na VPS.

## Arquivos privados
Não estão no Git e são necessários para gerar a base real: `painel/territorio_tecar.txt`, `painel/referencia_modelos.csv`, `painel/grupos_concessionarias.json`, `painel/infojac.json` (argumentação comercial), `app/servidor/piloto.py`, as planilhas e `saida/`.

## Limites conhecidos
- A base é tratada como parcial: nenhuma tela mostra participação oficial de mercado.
- Na homologação, login, PostgreSQL e coleta ao vivo não são exercitados.
