"""Autenticação dos TARMs com PBKDF2-HMAC-SHA256.

O hash e o sal ficam no banco. A senha em claro só existe na memória
durante o login ou a troca, e não é escrita em log.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

LOGIN_RE = re.compile(r"^[a-z0-9._]{3,40}$")
SENHA_INICIAL = "admin123"
LOGIN_INICIAL = "admin"
NOME_INICIAL = "Administrador TARM"
SENHA_MINIMA = 8


def gerar_hash(senha: str, iteracoes: int, sal: bytes | None = None) -> tuple[str, str]:
    """Devolve ``(sal em hexadecimal, hash em hexadecimal)``."""

    if iteracoes < 1:
        raise ValueError("O número de iterações do hash precisa ser positivo.")
    sal_bytes = sal if sal is not None else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal_bytes, iteracoes)
    return sal_bytes.hex(), digest.hex()


def conferir_senha(senha: str, sal_hex: str, hash_hex: str, iteracoes: int) -> bool:
    """Compara a senha em tempo constante."""

    sal = bytes.fromhex(sal_hex)
    digest = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal, iteracoes)
    return hmac.compare_digest(digest.hex(), hash_hex)


def validar_login(login: str) -> str:
    """Normaliza o login e recusa caracteres fora do padrão."""

    texto = (login or "").strip().lower()
    if not LOGIN_RE.match(texto):
        raise ValueError(
            "O login deve ter de 3 a 40 caracteres: letras minúsculas, números, ponto ou _."
        )
    return texto


def validar_nome_completo(nome: str) -> str:
    """Exige nome e sobrenome, como pedido para identificar o TARM."""

    texto = " ".join((nome or "").split())
    partes = texto.split(" ")
    if len(partes) < 2 or any(len(parte) < 2 for parte in partes):
        raise ValueError("Informe o nome completo do TARM, com nome e sobrenome.")
    return texto


def validar_senha(senha: str) -> None:
    if senha is None or len(senha) < SENHA_MINIMA:
        raise ValueError(f"A senha precisa ter pelo menos {SENHA_MINIMA} caracteres.")
