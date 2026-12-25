# Inteligência de Mercado JAC

```bash
python painel/gerar_painel.py caminho/da/planilha.xlsx saida/inteligencia_jac.html
```

Gera um HTML que abre no navegador, sem internet. Requer `pandas` e `openpyxl`.

Com divisão de área: preencha a coluna `vendedor` de `areas_vendedores.csv` (salve como CSV UTF-8, separador `;`) e passe o arquivo como terceiro argumento.
Planilhas e HTML gerado têm dados comerciais e não entram no Git.
Estado do projeto: `PROJECT_STATE.md`. Homologação: `homologacao/README.md`.

## Base nacional e território

```
python painel/gerar_painel.py base_detalhada.xlsx,exportacao_nacional.xlsx saida/inteligencia_jac.html
```

- A exportação nacional alimenta Minas Gerais (no período da base detalhada) e a aba Visão Brasil.
- A Área Tecar vem de `painel/territorio_tecar.txt` (arquivo privado, fora do Git).
- A exportação nacional não tem município. Ele é estimado pelo CNPJ: primeiro pela base detalhada, depois por um CSV
  `cnpj;uf;municipio` (dados abertos da Receita Federal), passado na mesma lista de arquivos. O CSV tem dados de clientes e fica em `saida/`.

## Mapa

A aba Praças traz o mapa por município. Antes de gerar o painel, rode `python painel/baixar_malha.py` (dados públicos do IBGE). O botão "Baixar para QGIS" exporta um GeoJSON com os indicadores do filtro atual, sem dados de clientes. No QGIS: Camada, Adicionar camada vetorial.

## Enriquecimento com dados públicos

```bash
python painel/enriquecer_base.py --planilhas base_detalhada.xlsx,exportacao_nacional.xlsx
```

Padrão: Dados Abertos da Receita, baixados e casados localmente (nenhum CNPJ é enviado). Leva cerca de 1 hora e baixa uns 7 GB. Os caches ficam em `saida/enriquecimento/` e o gerador os usa automaticamente. `painel/referencia_modelos.csv` recebe PBT, preço FIPE e consumo dos modelos concorrentes, a preencher com fonte oficial.

O HTML passa a conter telefone cadastral e nome de sócios: distribua só para quem faz a abordagem comercial.
