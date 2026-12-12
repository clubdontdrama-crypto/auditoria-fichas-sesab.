"""Criptografia em repouso dos PDFs e recortes. A chave não vai para o log."""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


def carregar_ou_criar_chave(pasta: Path) -> bytes:
    """Usa STORAGE_ENCRYPTION_KEY ou gera um arquivo local na pasta de dados."""

    ambiente = os.environ.get("STORAGE_ENCRYPTION_KEY", "").strip()
    if ambiente:
        return ambiente.encode("utf-8")
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "storage.key"
    if arquivo.is_file():
        return arquivo.read_bytes().strip()
    chave = Fernet.generate_key()
    arquivo.write_bytes(chave)
    return chave


def fernet_de(pasta: Path) -> Fernet:
    return Fernet(carregar_ou_criar_chave(pasta))


def cifrar(pasta: Path, conteudo: bytes) -> bytes:
    return fernet_de(pasta).encrypt(conteudo)


def decifrar(pasta: Path, conteudo: bytes) -> bytes:
    try:
        return fernet_de(pasta).decrypt(conteudo)
    except InvalidToken as exc:
        raise ValueError("Não foi possível abrir o arquivo cifrado.") from exc
