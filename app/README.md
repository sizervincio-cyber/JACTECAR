# Sistema de Inteligência JAC (MVP)

Login por perfil, carteira por vendedor, dossiê, registro de visita, funil e divisão de cidades.

## Rodar no computador (Python 3.11 ou mais novo)

Todos os comandos partem da pasta principal do projeto. A versão de celular já vem compilada em `app/web/dist`.

1. Instalar: `pip install -r app/requirements.txt`
2. Carregar a base: `python -m app.servidor.importar "base_mg.xlsx,base_nacional.xlsx,saida/municipios_cnpj.csv"`
   - Para o município e o dossiê completos, mantenha `saida/municipios_cnpj.csv` e `saida/enriquecimento/`.
   - Divisão própria de cidades: `--areas areas.csv` (colunas `municipio;vendedor`, com o nome do usuário; cadastre os vendedores antes). Cidade repetida ou vendedor desconhecido recusa a carga.
   - Para só avaliar a planilha, sem gravar: acrescente `--conferir`. Os limites ficam em `painel/qualidade.py`.
3. Criar usuários (a senha aparece uma única vez):
   `python -m app.servidor.usuarios diretor diretor "Nome"`
   `python -m app.servidor.usuarios gestor gestor "Nome"`
   `python -m app.servidor.usuarios licitacoes vendedor "Vendedor Licitações" licitacao`
   `python -m app.servidor.usuarios vendedora vendedor "Vendedor A"`
   `python -m app.servidor.usuarios vendedorb vendedor "Vendedor B"`
   `python -m app.servidor.usuarios corporativo vendedor "Vendedor Corporativo" corporativo`
4. Depois de criar os vendedores, rode o passo 2 de novo para dividir as cidades.
5. Iniciar: `python -m uvicorn app.servidor.api:criar_app --factory --port 8000` e abrir http://127.0.0.1:8000

Esqueceu a senha: repita o passo 3 com o mesmo login.

## Carteiras

Licitações: órgãos públicos. Corporativo: locadoras e empresas com 10 ou mais unidades (`GRANDE_CONTA` em `app/servidor/regras.py`).
A e B: demais empresas, divididas por cidade.

## Antes de publicar na internet

- PostgreSQL em `DATABASE_URL` (ex.: `postgresql+psycopg://usuario:senha@host/banco`). Testado com o 16.
- HTTPS obrigatório e `COOKIE_SEGURO=1`.
- Backup diário do banco.
- Responsável pelos dados pessoais (LGPD): o banco tem telefone cadastral e nome de sócios.

## Telas

A tela do sistema é o próprio painel (todas as telas do PRD) mais Agenda, Funil, Áreas e o registro dentro do dossiê.
Vendedor recebe o mercado inteiro, mas nome, cadastro e telefone só dos próprios clientes. `/campo/` é uma versão enxuta para celular.

## Ainda não tem

Importação pela tela, agenda com data, metas, troca de senha pelo próprio usuário e tela de usuários.

## Testes

`pip install pytest httpx playwright` e `python -m pytest app/testes`.
Para recompilar a tela: `cd app/web && npm install && npm run build`.
