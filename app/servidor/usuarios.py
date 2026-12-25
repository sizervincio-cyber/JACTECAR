"""python -m app.servidor.usuarios <login> <papel> "<nome>" [carteira]

papel: diretor, gestor, vendedor. carteira do vendedor: rua (padrão), licitacao, corporativo. A senha aparece uma vez."""
import secrets
import sys

from sqlalchemy import delete, insert, select, update

from . import banco
from .regras import CARTEIRAS
from .seguranca import gerar_hash

PAPEIS = ("diretor", "gestor", "vendedor")


def criar(motor, login, papel, nome, senha=None, carteira="rua"):
    """Cria o usuário ou troca a senha de um existente, encerrando as sessões dele."""
    if papel not in PAPEIS:
        raise ValueError("papel deve ser " + ", ".join(PAPEIS))
    if carteira not in CARTEIRAS:
        raise ValueError("carteira deve ser " + ", ".join(CARTEIRAS))
    senha = senha or secrets.token_urlsafe(9)
    U = banco.usuarios
    with motor.begin() as c:
        uid = c.scalar(select(U.c.id).where(U.c.login == login))
        valores = dict(papel=papel, nome=nome, carteira=carteira, senha=gerar_hash(senha), ativo=True, falhas=0, bloqueado_ate=None)
        if uid:
            c.execute(update(U).where(U.c.id == uid).values(**valores))
            c.execute(delete(banco.sessoes).where(banco.sessoes.c.usuario_id == uid))
        else:
            c.execute(insert(U).values(login=login, **valores))
    return senha


if __name__ == "__main__":
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    print("Senha de", sys.argv[1], "(guarde agora):", criar(banco.conectar(), *sys.argv[1:4], carteira=(sys.argv[4:] or ["rua"])[0]))
