"""R1 — carimbo do médico ilegível na origem ou no destino.

Suposição conservadora: o carimbo só passa se ``legivel`` for exatamente
verdadeiro. ``false`` e ``null`` (não lido) são erro.
"""

from __future__ import annotations

from typing import Any

from src.modelos import CalculoTrecho, FichaRemocao, ReferenciaSesab
from src.regras.comum import erro

_LOCAIS = (
    ("carimbo_medico_origem", "Carimbo do médico na origem", "origem"),
    ("carimbo_medico_destino", "Carimbo do médico no destino", "destino"),
)


def regra_r1(
    ficha: FichaRemocao,
    rotas: list[CalculoTrecho],
    referencia: ReferenciaSesab | None,
    config: dict[str, Any],
) -> list:
    del rotas, referencia, config
    erros = []
    for atributo, campo, local in _LOCAIS:
        carimbo = getattr(ficha, atributo)
        if carimbo.legivel is True:
            continue
        if carimbo.legivel is False:
            problema = f"O carimbo do médico na {local} está ilegível."
        else:
            problema = (
                f"Não foi possível confirmar que o carimbo do médico na {local} está legível."
            )
        erros.append(
            erro(
                "R1",
                campo,
                problema,
                "Peça um carimbo legível do médico, com nome e registro, ou refaça a leitura "
                "do campo. Carimbo ilegível ou não confirmado é glosa.",
            )
        )
    return erros
