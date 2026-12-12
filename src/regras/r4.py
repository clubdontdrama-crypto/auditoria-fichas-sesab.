"""R4 — paciente, idade, origem e destino idênticos à referência da SESAB.

A comparação ignora apenas acentos, caixa e espaços repetidos. "67" e
"67 anos", hífen, abreviação e artigo diferente são erro. Sem referência
anexada ou cadastrada, os quatro campos são apontados.
"""

from __future__ import annotations

from typing import Any

from src.modelos import CalculoTrecho, FichaRemocao, ReferenciaSesab
from src.regras.comum import erro
from src.texto import textos_identicos

_CAMPOS = (
    ("paciente", "Nome do paciente"),
    ("idade", "Idade"),
    ("unidade_origem", "Unidade de origem"),
    ("unidade_destino", "Unidade de destino"),
)


def _lado_a_lado(ficha_texto: str | None, sesab_texto: str | None) -> str:
    esquerda = ficha_texto if ficha_texto else "«vazio»"
    direita = sesab_texto if sesab_texto else "«vazio»"
    return f"Na ficha: «{esquerda}». Na SESAB: «{direita}»."


def regra_r4(
    ficha: FichaRemocao,
    rotas: list[CalculoTrecho],
    referencia: ReferenciaSesab | None,
    config: dict[str, Any],
) -> list:
    del rotas, config
    erros = []
    if referencia is None:
        for _campo, rotulo in _CAMPOS:
            erros.append(
                erro(
                    "R4",
                    rotulo,
                    "Não há referência da SESAB para comparar este campo.",
                    "Anexe a ficha da SESAB ou selecione uma referência já cadastrada "
                    "antes de auditar.",
                )
            )
        return erros
    for campo, rotulo in _CAMPOS:
        valor_ficha = getattr(ficha, campo)
        valor_sesab = getattr(referencia, campo)
        if textos_identicos(valor_ficha, valor_sesab):
            continue
        erros.append(
            erro(
                "R4",
                rotulo,
                "O valor da ficha não é idêntico ao da SESAB. "
                + _lado_a_lado(valor_ficha, valor_sesab),
                "Corrija a ficha ou a referência para que os textos coincidam. "
                "Acentos, maiúsculas e espaços duplos são ignorados; qualquer outra "
                "diferença (abreviação, hífen, palavra a mais) é glosa.",
            )
        )
    return erros
