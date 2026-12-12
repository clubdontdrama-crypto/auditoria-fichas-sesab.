"""R2 — carimbo de outro profissional no campo do médico.

A exceção só vale quando ``email_autorizacao_sesab`` é exatamente verdadeiro.
``null`` não conta como autorização. Se não der para saber de quem é o
carimbo, o apontamento é feito (comportamento conservador).
"""

from __future__ import annotations

from typing import Any

from src.modelos import CalculoTrecho, FichaRemocao, ReferenciaSesab
from src.regras.comum import erro

_LOCAIS = (
    ("carimbo_medico_origem", "Carimbo do médico na origem", "origem"),
    ("carimbo_medico_destino", "Carimbo do médico no destino", "destino"),
)


def regra_r2(
    ficha: FichaRemocao,
    rotas: list[CalculoTrecho],
    referencia: ReferenciaSesab | None,
    config: dict[str, Any],
) -> list:
    del rotas, referencia, config
    if ficha.email_autorizacao_sesab is True:
        return []
    erros = []
    for atributo, campo, local in _LOCAIS:
        carimbo = getattr(ficha, atributo)
        if carimbo.outro_profissional is False:
            continue
        if carimbo.outro_profissional is True:
            problema = (
                f"O campo do médico na {local} tem carimbo de outro profissional de saúde, "
                "sem e-mail da SESAB autorizando."
            )
        else:
            problema = (
                f"Não foi possível confirmar que o carimbo na {local} é do médico "
                "e não há e-mail da SESAB autorizando."
            )
        erros.append(
            erro(
                "R2",
                campo,
                problema,
                "Substitua pelo carimbo do médico ou anexe o e-mail da SESAB que autoriza "
                "o outro profissional e marque esse e-mail como presente.",
            )
        )
    return erros
