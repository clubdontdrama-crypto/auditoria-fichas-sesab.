"""R3 — datas completas no formato dd/mm/aaaa.

Ano com dois dígitos, dia ou mês sem o zero e data inexistente (31/02)
são erro. A mesma conferência vale para a data de cada horário do BDV.
"""

from __future__ import annotations

from typing import Any

from src.modelos import PONTOS, CalculoTrecho, FichaRemocao, ReferenciaSesab
from src.regras.comum import erro
from src.tempo import diagnostico_data, diagnostico_data_hora


def regra_r3(
    ficha: FichaRemocao,
    rotas: list[CalculoTrecho],
    referencia: ReferenciaSesab | None,
    config: dict[str, Any],
) -> list:
    del rotas, referencia, config
    erros = []
    if not ficha.datas:
        erros.append(
            erro(
                "R3",
                "Datas da ficha",
                "Nenhuma data foi informada na ficha.",
                "Escreva cada data da ficha no formato dd/mm/aaaa, por exemplo 26/03/2026.",
            )
        )
    for indice, data in enumerate(ficha.datas, start=1):
        problema = diagnostico_data(data)
        if problema:
            erros.append(
                erro(
                    "R3",
                    f"Datas da ficha (item {indice})",
                    f"A data «{data}» está inválida: {problema}.",
                    "Reescreva a data completa, com dia e mês de dois dígitos e ano de quatro "
                    "dígitos. Exemplo aceito: 26/03/2026.",
                )
            )
    for chave, rotulo in PONTOS:
        horario = getattr(ficha, chave).horario
        problema = diagnostico_data_hora(horario)
        if problema:
            exibido = horario if horario else "vazio"
            erros.append(
                erro(
                    "R3",
                    f"Horário de {rotulo}",
                    f"O horário «{exibido}» está inválido: {problema}.",
                    "Escreva data e hora no formato dd/mm/aaaa HH:MM, por exemplo 26/03/2026 08:00.",
                    trecho="—",
                )
            )
    return erros
