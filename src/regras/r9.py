"""R9 — consistência geral da ficha.

Confere campos obrigatórios, hodômetro que não diminui ao longo dos seis
pontos, horários em ordem cronológica, rasuras e campos de leitura incerta.
Rasura não informada (null) também é erro: não se presume que a ficha está limpa.
"""

from __future__ import annotations

from typing import Any

from src.modelos import PONTOS, CalculoTrecho, FichaRemocao, ReferenciaSesab
from src.regras.comum import erro
from src.tempo import parse_data_hora
from src.texto import fmt_km, texto_preenchido

_OBRIGATORIOS = (
    ("paciente", "Paciente"),
    ("idade", "Idade"),
    ("unidade_origem", "Unidade de origem"),
    ("unidade_destino", "Unidade de destino"),
    ("viatura", "Viatura"),
    ("equipe", "Equipe"),
)


def regra_r9(
    ficha: FichaRemocao,
    rotas: list[CalculoTrecho],
    referencia: ReferenciaSesab | None,
    config: dict[str, Any],
) -> list:
    del rotas, referencia, config
    erros = []
    for atributo, rotulo in _OBRIGATORIOS:
        if not texto_preenchido(getattr(ficha, atributo)):
            erros.append(
                erro(
                    "R9",
                    rotulo,
                    f"O campo {rotulo.lower()} está vazio.",
                    f"Preencha {rotulo.lower()} com o valor que consta na ficha.",
                )
            )
    if not ficha.datas:
        erros.append(
            erro(
                "R9",
                "Datas da ficha",
                "A ficha não tem nenhuma data informada.",
                "Informe ao menos uma data completa no formato dd/mm/aaaa.",
            )
        )
    for chave, rotulo in PONTOS:
        ponto = getattr(ficha, chave)
        if not texto_preenchido(ponto.horario):
            erros.append(
                erro(
                    "R9",
                    f"Horário de {rotulo}",
                    f"O horário de {rotulo.lower()} está vazio.",
                    "Preencha o horário no formato dd/mm/aaaa HH:MM.",
                )
            )
        if ponto.km is None:
            erros.append(
                erro(
                    "R9",
                    f"Hodômetro de {rotulo}",
                    f"O hodômetro de {rotulo.lower()} está vazio.",
                    "Preencha o KM do hodômetro deste ponto.",
                )
            )

    km_anterior: float | None = None
    rotulo_anterior: str | None = None
    for chave, rotulo in PONTOS:
        km = getattr(ficha, chave).km
        if km is None:
            continue
        if km_anterior is not None and km < km_anterior:
            erros.append(
                erro(
                    "R9",
                    "Hodômetro",
                    f"O hodômetro diminui de {rotulo_anterior} ({fmt_km(km_anterior)}) "
                    f"para {rotulo} ({fmt_km(km)}).",
                    "O hodômetro precisa ser igual ou maior a cada ponto, da saída da base "
                    "até a chegada de volta. Corrija o valor invertido.",
                )
            )
        km_anterior = km
        rotulo_anterior = rotulo

    instante_anterior = None
    rotulo_tempo = None
    for chave, rotulo in PONTOS:
        instante = parse_data_hora(getattr(ficha, chave).horario)
        if instante is None:
            continue
        if instante_anterior is not None and instante < instante_anterior:
            erros.append(
                erro(
                    "R9",
                    "Ordem dos horários",
                    f"O horário de {rotulo} ({instante.strftime('%d/%m/%Y %H:%M')}) é anterior "
                    f"ao de {rotulo_tempo} ({instante_anterior.strftime('%d/%m/%Y %H:%M')}).",
                    "Coloque os horários em ordem cronológica. Na virada de meia-noite, "
                    "use a data do dia seguinte.",
                )
            )
        instante_anterior = instante
        rotulo_tempo = rotulo

    if ficha.rasuras_sinalizadas is True:
        erros.append(
            erro(
                "R9",
                "Rasuras",
                "A ficha tem rasuras sinalizadas.",
                "Rasura na ficha de remoção é apontada para glosa. Refaça o preenchimento "
                "sem rasura ou registre o motivo formal exigido pela SESAB.",
            )
        )
    elif ficha.rasuras_sinalizadas is None:
        erros.append(
            erro(
                "R9",
                "Rasuras",
                "Não foi informado se a ficha tem rasuras.",
                "Marque Sim ou Não depois de olhar a ficha. A ausência dessa informação "
                "é tratada como erro.",
            )
        )

    for campo in ficha.campos_incertos:
        if not texto_preenchido(campo):
            continue
        erros.append(
            erro(
                "R9",
                campo,
                f"O campo «{campo}» ficou com leitura incerta ou ilegível.",
                "Confira o valor na ficha. Se estiver correto, retire o campo da lista "
                "de campos incertos. Se continuar ilegível, a ficha segue com glosa potencial.",
            )
        )
    return erros
