"""Carrega os pacotes de exemplo (ficha, referência e rotas)."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from src.config import RAIZ

PASTA = RAIZ / "exemplos"


@lru_cache(maxsize=8)
def carregar_pacote(nome: str) -> dict[str, Any]:
    caminho = PASTA / nome
    return json.loads(caminho.read_text(encoding="utf-8"))


def pacote_para_auditoria(pacote: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any] | None]:
    return pacote["ficha"], pacote.get("rotas") or [], pacote.get("referencia")
