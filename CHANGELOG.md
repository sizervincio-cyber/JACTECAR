# Histórico de alterações

## 5.3.0 (25/12/2026)
- Cliente 360: tela de busca por nome ou CNPJ e ficha única com nota explicada, próxima compra estimada, responsável, relacionamento, compras, proposta e cadastro.
- Situação comercial calculada pelos registros: sem contato, contatado, visitado, proposta em aberto, ganho ou perdido.
- Órgão público mostra na ficha os próprios editais abertos, ligados pelo CNPJ.
- Visitas e compras na mesma linha do tempo.
- A nota do cliente é a mesma em qualquer Linha JAC: o filtro escolhe quem aparece, a oferta e as unidades.
- Queda de rede não faz mais um registro gravado parecer falha.
- Arquivo de áreas parcial mantém o vendedor das cidades que não estão nele. O painel em arquivo lê CSV do Excel em português.

## 5.2.0 (25/12/2026)
- Trava de qualidade na carga: planilha com erro é recusada, com todos os motivos de uma vez e sem alterar a base atual.
- Avisos da última carga na tela Governança.
- Carga mais antiga ou com queda de registros acima de 20% exige `--forcar`.
- `--conferir` avalia a planilha e compara com a carga atual, sem gravar.
- A base detalhada é conferida antes de juntar com a exportação nacional: data em texto não troca mais dia por mês.
- Exportação nacional com mais de 5% de linhas descartadas, sem linhas de MG ou repetida é recusada.
- Arquivo de áreas é conferido antes de gravar; vendedor desconhecido recusa a carga.
- Carga sem nenhum cliente alvo é recusada, mesmo com `--forcar`.

## 5.1.0 (25/12/2026)
- Homologação contínua no GitHub Pages, com dados simulados, visão por perfil e mock da API.
- Faixa com versão, data, horário e commit.
- Trava de publicação contra dado real, credencial e arquivo privado.
- Lista de cidades, grupos de revendas e referência de modelos saíram do código e viraram arquivos privados.

## 5.0.0 (24/12/2026)
- Consórcios públicos na carteira de Licitações; consórcios financeiros seguem fora.

## 4.0.0 (24/12/2026)
- Segmentação de clientes por atividade econômica, com filtro em todas as telas.
- Correção manual do segmento com motivo, autor e histórico.

## 3.0.0
- Command Center: Control Tower, Inteligência Geo, Simulador TCO, Teste em campo, Briefing e Governança.
- Licitações do PNCP, atualizadas ao abrir o sistema.
