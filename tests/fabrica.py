"""Atalhos para montar uma ficha que passa e ver quais regras disparam."""

from __future__ import annotations

import copy

from src.auditoria import executar_auditoria
from src.config import PADRAO
from src.exemplos import carregar_pacote


def pacote_ok() -> dict:
    return copy.deepcopy(carregar_pacote("ficha_correta.json"))


def config_teste() -> dict:
    config = copy.deepcopy(PADRAO)
    config["pbkdf2_iteracoes"] = 1000
    return config


def resultado(pacote: dict, config: dict | None = None) -> dict:
    config = config or config_teste()
    return executar_auditoria(pacote["ficha"], pacote["rotas"], pacote.get("referencia"), config)


def codigos(pacote: dict, config: dict | None = None) -> set[str]:
    return {erro["regra"] for erro in resultado(pacote, config)["erros"]}
