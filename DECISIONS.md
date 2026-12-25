# Decisões

| Data | Decisão | Motivo |
|---|---|---|
| 25/12/2026 | Cliente 360 substitui o dossiê, em vez de virar tela paralela | Uma ficha só: ninguém compara dois lugares |
| 25/12/2026 | Nota da ficha ignora os filtros da tela | A mesma empresa não pode ter duas notas |
| 25/12/2026 | Data em texto recusa a planilha | Converter pode trocar dia e mês sem ninguém notar |
| 25/12/2026 | `--forcar` não ignora erro da planilha | Ele só aceita carga menor ou mais antiga |
| 25/12/2026 | Homologação usa dados sintéticos, não anonimizados | Data, cidade e modelo de uma compra real permitem reconhecer o comprador |
| 25/12/2026 | Marcas fictícias na homologação | Número inventado não pode ser atribuído a marca real numa página pública |
| 25/12/2026 | As páginas saem do servidor real, com API trocada por mock | Homologar o mesmo código que irá para produção |
| 25/12/2026 | Lista de cidades, grupos de revendas e referência de modelos ficam fora do Git | Repositório público |
| 25/12/2026 | Sem a lista de cidades a carga real para; sem os outros arquivos privados, avisa | Evitar que a área fictícia entre numa carga real. Só `homologacao/simular.py` usa a fictícia |
| 25/12/2026 | Argumentação comercial e roteiro do piloto ficam privados | O site público mostra exemplos no lugar |
| 24/12/2026 | Consórcio público vai para Licitações | Compra por edital |
| 24/12/2026 | Corrigir o segmento não muda a carteira | Segmento é ramo de atividade; carteira é quem atende |
| 24/12/2026 | Grande conta: 10 unidades ou mais | Decisão da Tecar |
| 24/12/2026 | Quatro vendedores: Licitações, A, B e Corporativo | Decisão da Tecar |
| 24/12/2026 | Participação sempre "na base observada" | A base é parcial, não é o mercado oficial |
| 24/12/2026 | Painel em arquivo único, sem CDN | Abre sem internet e sem dependência externa |
