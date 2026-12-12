"""R8 — permanência na origem e no destino até o limite configurado (padrão 30 min).

"Até 30 minutos" inclui os 30 exatos. Acima disso, a equipe médica ou de
enfermagem precisa escrever a justificativa. O sistema não julga o mérito
do texto; só exige que ele exista.
"""

from __future__ import annotations

from typing import Any

from src.modelos import CalculoTrecho, FichaRemocao, ReferenciaSesab
from src.regras.comum import erro
from src.tempo import minutos_entre
from src.texto import fmt_minutos, texto_preenchido

_PERMANENCIAS = (
    (
        "Permanência na origem",
        "chegada_origem",
        "saida_origem",
        "permanencia_origem",
        "Origem (permanência)",
    ),
    (
        "Permanência no destino",
        "chegada_destino",
        "saida_destino",
        "permanencia_destino",
        "Destino (permanência)",
    ),
)


def regra_r8(
    ficha: FichaRemocao,
    rotas: list[CalculoTrecho],
    referencia: ReferenciaSesab | None,
    config: dict[str, Any],
) -> list:
    del rotas, referencia
    limite = float(config.get("permanencia_max_minutos", 30))
    erros = []
    for rotulo, chegada_nome, saida_nome, atributo, trecho in _PERMANENCIAS:
        chegada = getattr(ficha, chegada_nome)
        saida = getattr(ficha, saida_nome)
        minutos = minutos_entre(chegada.horario, saida.horario)
        if minutos is None:
            erros.append(
                erro(
                    "R8",
                    rotulo,
                    f"Não foi possível calcular a {rotulo.lower()} porque um dos horários "
                    "não está completo.",
                    "Preencha chegada e saída da unidade no formato dd/mm/aaaa HH:MM.",
                    trecho=trecho,
                )
            )
            continue
        if minutos < 0:
            erros.append(
                erro(
                    "R8",
                    rotulo,
                    f"A saída da unidade é anterior à chegada na {rotulo.lower()} "
                    f"({chegada.horario} → {saida.horario}).",
                    "Corrija os horários. A saída da unidade precisa ser igual ou posterior à chegada.",
                    trecho=trecho,
                )
            )
            continue
        if minutos <= limite + 1e-9:
            continue
        justificativa = getattr(ficha, atributo)
        if texto_preenchido(justificativa):
            continue
        erros.append(
            erro(
                "R8",
                rotulo,
                f"{rotulo} de {fmt_minutos(minutos)} minutos. O limite é {fmt_minutos(limite)} minutos "
                "e não há justificativa da equipe.",
                "Peça à equipe médica ou de enfermagem a justificativa, por exemplo: "
                "estabilização clínica do paciente, ou trâmites admissionais da unidade.",
                trecho=trecho,
            )
        )
    return erros
