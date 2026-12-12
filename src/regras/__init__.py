"""Registro central das regras R1 a R9.

Para incluir uma regra nova, escreva a função com a mesma assinatura e
acrescente a tupla em ``REGISTRO``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.modelos import CalculoTrecho, ErroAuditoria, FichaRemocao, ReferenciaSesab
from src.regras.r1 import regra_r1
from src.regras.r2 import regra_r2
from src.regras.r3 import regra_r3
from src.regras.r4 import regra_r4
from src.regras.r5 import regra_r5
from src.regras.r6 import regra_r6
from src.regras.r7 import regra_r7
from src.regras.r8 import regra_r8
from src.regras.r9 import regra_r9

Regra = Callable[
    [FichaRemocao, list[CalculoTrecho], ReferenciaSesab | None, dict[str, Any]],
    list[ErroAuditoria],
]

REGISTRO: tuple[tuple[str, Regra], ...] = (
    ("R1", regra_r1),
    ("R2", regra_r2),
    ("R3", regra_r3),
    ("R4", regra_r4),
    ("R5", regra_r5),
    ("R6", regra_r6),
    ("R7", regra_r7),
    ("R8", regra_r8),
    ("R9", regra_r9),
)


def auditar(
    ficha: FichaRemocao,
    rotas: list[CalculoTrecho],
    referencia: ReferenciaSesab | None,
    config: dict[str, Any],
) -> list[ErroAuditoria]:
    """Executa R1–R9 e devolve todos os apontamentos, sem interromper no primeiro."""

    erros: list[ErroAuditoria] = []
    for _codigo, funcao in REGISTRO:
        erros.extend(funcao(ficha, rotas, referencia, config))
    return erros
