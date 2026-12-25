"""Esquema e conexão. PostgreSQL em produção (DATABASE_URL); SQLite para rodar na máquina."""
import os
from pathlib import Path

from sqlalchemy import (Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, MetaData, String, Table, Text,
                        create_engine, func, inspect)

md = MetaData()

usuarios = Table("usuarios", md,
    Column("id", Integer, primary_key=True), Column("login", String(60), unique=True, nullable=False),
    Column("nome", String(120), nullable=False), Column("papel", String(12), nullable=False),
    Column("senha", String(200), nullable=False), Column("carteira", String(12), nullable=False, default="rua"),
    Column("ativo", Boolean, nullable=False, default=True),
    Column("falhas", Integer, nullable=False, default=0), Column("bloqueado_ate", DateTime))
sessoes = Table("sessoes", md,
    Column("token_hash", String(64), primary_key=True), Column("usuario_id", ForeignKey("usuarios.id"), nullable=False),
    Column("expira", DateTime, nullable=False))
territorio = Table("territorio", md,
    Column("cidade", String(80), primary_key=True), Column("vendedor_id", ForeignKey("usuarios.id")))
clientes = Table("clientes", md,
    Column("raiz", String(8), primary_key=True), Column("nome", String(200), nullable=False),
    Column("cidade", String(80), nullable=False, index=True), Column("na_area", Boolean, nullable=False),
    Column("score", Float, nullable=False), Column("faixa", String(2), nullable=False), Column("acao", String(30), nullable=False),
    Column("oferta", String(30), nullable=False), Column("unidades", Integer, nullable=False),
    Column("ciclo", String(30), nullable=False), Column("dias", Integer, nullable=False), Column("tipo", String(40)),
    Column("segmento", String(12), nullable=False, index=True), Column("sinais", JSON, nullable=False), Column("cadastro", JSON), Column("frota", JSON, nullable=False),
    Column("na_carga", Boolean, nullable=False, default=True))
atividades = Table("atividades", md,
    Column("id", Integer, primary_key=True), Column("raiz", ForeignKey("clientes.raiz"), nullable=False, index=True),
    Column("usuario_id", ForeignKey("usuarios.id"), nullable=False), Column("tipo", String(12), nullable=False),
    Column("motivo", String(120)), Column("nota", Text), Column("quando", DateTime, nullable=False, server_default=func.now()))
# só inclusão: a linha mais nova vale; segmento nulo volta ao automático
correcoes = Table("correcoes", md,
    Column("id", Integer, primary_key=True), Column("raiz", ForeignKey("clientes.raiz"), nullable=False, index=True),
    Column("usuario_id", ForeignKey("usuarios.id"), nullable=False), Column("segmento", String(60)),
    Column("motivo", String(200), nullable=False), Column("quando", DateTime, nullable=False, server_default=func.now()))
acessos = Table("acessos", md,
    Column("id", Integer, primary_key=True), Column("usuario_id", ForeignKey("usuarios.id"), nullable=False),
    Column("acao", String(40), nullable=False), Column("alvo", String(40)),
    Column("quando", DateTime, nullable=False, server_default=func.now()))
painel = Table("painel", md,
    Column("id", Integer, primary_key=True), Column("dados", Text, nullable=False))
cargas = Table("cargas", md,
    Column("id", Integer, primary_key=True), Column("referencia", String(10), nullable=False),
    Column("registros", Integer, nullable=False), Column("clientes", Integer, nullable=False),
    Column("quando", DateTime, nullable=False, server_default=func.now()))


def existente():
    """Banco já criado, só para leitura; None se ainda não houver."""
    url = os.environ.get("DATABASE_URL", "sqlite:///saida/sistema.db")
    if url.startswith("sqlite:///") and not Path(url.removeprefix("sqlite:///")).exists():
        return None
    motor = create_engine(url, future=True)
    return motor if inspect(motor).has_table("cargas") else None


def conectar(url=None):
    url = url or os.environ.get("DATABASE_URL", "sqlite:///saida/sistema.db")
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    motor = create_engine(url, future=True)
    md.create_all(motor)
    return motor
