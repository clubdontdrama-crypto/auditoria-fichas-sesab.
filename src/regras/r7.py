"""R7 — o tempo do BDV não pode passar do tempo estimado pelo Maps.

Tempo a menos é aceito. Tempo a mais é glosa, a menos que haja texto de
intercorrência. A virada de meia-noite só entra na conta quando as duas
datas completas estão corretas e em ordem.
"""

from __future__ import annotations

from typing import Any

from src.modelos import TRECHOS, CalculoTrecho, FichaRemocao, ReferenciaSesab
from src.regras.comum import calculo_do_trecho, erro, minutos_de_referencia
from src.tempo import minutos_entre
from src.texto import fmt_minutos, texto_preenchido


def regra_r7(
    ficha: FichaRemocao,
    rotas: list[CalculoTrecho],
    referencia: ReferenciaSesab | None,
    config: dict[str, Any],
) -> list:
    del referencia
    tolerancia = float(config.get("tolerancia_minutos_mais", 0))
    erros = []
    for chave, rotulo, saida_nome, chegada_nome, atributo_just in TRECHOS:
        saida = getattr(ficha, saida_nome)
        chegada = getattr(ficha, chegada_nome)
        justificativa = getattr(ficha, atributo_just)
        minutos = minutos_entre(saida.horario, chegada.horario)
        if minutos is None:
            erros.append(
                erro(
                    "R7",
                    "Horário do BDV",
                    f"Não foi possível calcular o tempo do trecho {rotulo} "
                    "porque a saída ou a chegada não está em dd/mm/aaaa HH:MM.",
                    "Preencha os dois horários completos. A virada de meia-noite deve usar "
                    "a data do dia seguinte, por exemplo 26/03/2026 23:50 e 27/03/2026 00:10.",
                    trecho=rotulo,
                )
            )
            continue
        if minutos < 0:
            erros.append(
                erro(
                    "R7",
                    "Horário do BDV",
                    f"No trecho {rotulo}, a chegada ({chegada.horario}) é anterior à saída "
                    f"({saida.horario}).",
                    "Corrija a ordem dos horários. Se a viagem passou da meia-noite, "
                    "a chegada precisa estar com a data do dia seguinte.",
                    trecho=rotulo,
                )
            )
            continue
        referencia_min = minutos_de_referencia(calculo_do_trecho(rotas, chave), justificativa)
        if referencia_min is None:
            erros.append(
                erro(
                    "R7",
                    "Minutos do Google Maps",
                    f"Não há tempo do Maps para comparar com os {fmt_minutos(minutos)} minutos "
                    f"do BDV em {rotulo}.",
                    "Calcule a rota ou informe os minutos do Maps no modo manual.",
                    trecho=rotulo,
                )
            )
            continue
        limite = referencia_min + tolerancia
        if minutos <= limite + 1e-9:
            continue
        if texto_preenchido(justificativa.tempo_intercorrencia):
            continue
        excesso = minutos - referencia_min
        erros.append(
            erro(
                "R7",
                "Tempo do trecho",
                f"No trecho {rotulo}, o BDV levou {fmt_minutos(minutos)} minutos "
                f"(saída {saida.horario}, chegada {chegada.horario}) e o Maps estima "
                f"{fmt_minutos(referencia_min)} minutos. Há {fmt_minutos(excesso)} minutos a mais.",
                "Tempo a menos que o Maps é aceito. Tempo a mais precisa de justificativa de "
                "intercorrência, por exemplo: tempo excedido no trajeto da base à origem "
                "devido ao trânsito intenso na avenida paralela.",
                trecho=rotulo,
            )
        )
    return erros
