# Pendências

Grafo de tarefas: só comece uma tarefa quando todas as de "Depende de" estiverem prontas. Tarefas sem dependência entre si podem ir para agentes em paralelo.

| Id | Tarefa | Depende de | Pronto quando | Estado |
|---|---|---|---|---|
| H1 | Site de homologação com dados simulados | | suíte e trava passam numa cópia limpa | feito |
| H2 | Publicação automática no GitHub Pages | H1 | URL abre com o commit atual | feito |
| Q1 | Trava de qualidade na carga | | carga ruim é recusada com motivo | feito |
| Q1b | Arquivo de áreas (`--areas`): manter o vendedor das cidades fora do arquivo, comparar só com cidades que têm cliente de rua, ler cp1252 no painel em arquivo | Q1 | importar com áreas parciais não deixa cidade sem dono | feito |
| Q2 | Linhagem do número na tela | Q1 | cada KPI mostra fonte e data | a fazer |
| C1 | Cliente 360 | Q1 | ficha única testada por perfil | feito |
| C1b | Registro com identificador único | C1 | resposta perdida na rede não duplica a visita ao tentar de novo | a fazer |
| O1 | Tela de usuários e troca de senha | | teste de permissão por papel | a fazer |
| O2 | Agenda com data e metas | O1 | visita futura aparece no dia | a fazer |
| O3 | Filtros com mais de uma opção | | filtros salvos na URL | a fazer |
| O4 | Pesos da nota configuráveis pela gestão | O1 | painel e servidor iguais | a fazer |
| G1 | Faturamento | planilha da Tecar | total confere com a planilha | bloqueada |
| G2 | Estoque | planilha da Tecar | total confere com a planilha | bloqueada |
| G3 | Preços e comparativo | tabela de preços JAC | preço com fonte e data | bloqueada |
| P1 | Produção na VPS | autorização, O1 | ensaio com cópia de segurança | bloqueada |
| T1 | Leitor de tela e axe | H1 | sem erro grave | a fazer |
| T2 | Suíte em PostgreSQL no fluxo | H2 | testes de API passam | a fazer |
