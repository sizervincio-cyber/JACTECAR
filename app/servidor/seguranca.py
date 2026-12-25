"""Senhas (scrypt) e sessões revogáveis. Só o hash do token fica no banco."""
import hashlib
import hmac
import secrets


def gerar_hash(senha: str) -> str:
    sal = secrets.token_bytes(16)
    return sal.hex() + "$" + hashlib.scrypt(senha.encode(), salt=sal, n=2**14, r=8, p=1).hex()


def confere(senha: str, guardado: str) -> bool:
    sal, h = guardado.split("$")
    return hmac.compare_digest(hashlib.scrypt(senha.encode(), salt=bytes.fromhex(sal), n=2**14, r=8, p=1).hex(), h)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
