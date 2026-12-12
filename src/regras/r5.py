"""R5 — a rota adotada deve ser a de menor KM e a de menor tempo.

Se existir outra opção com menos KM ou menos tempo e não houver texto de
justificativa da rota, é erro. Sem cálculo do Maps, também é erro.
Empate exato não conta como alternativa melhor.
"""

from __future__ import annotations

from typing import Any

from src.modelos import TRECHOS, CalculoTrecho, FichaRemocao, ReferenciaSesab
from src.regras.comum import calculo_do_trecho, erro, opcao_adotada
from src.texto import fmt_km, fmt_minutos, texto_preenchido


def regra_r5(
    ficha: FichaRemocao,
    rotas: list[CalculoTrecho],
    referencia: ReferenciaSesab | None,
    config: dict[str, Any],
) -> list:
    del referencia, config
    erros = []
    for chave, rotulo, _saida, _chegada, atributo_just in TRECHOS:
        justificativa = getattr(ficha, atributo_just)
        calculo = calculo_do_trecho(rotas, chave)
        if calculo is None or not calculo.opcoes:
            detalhe = f" {calculo.erro}" if calculo and calculo.erro else ""
            erros.append(
                erro(
                    "R5",
                    "Rota do Google Maps",
                    f"Não há rota calculada para o trecho {rotulo}.{detalhe}",
                    "Calcule o trecho na API do Google ou informe, no modo manual, "
                    "o KM, os minutos e as alternativas vistas no Maps.",
                    trecho=rotulo,
                )
            )
            continue
        adotada = opcao_adotada(calculo)
        if adotada is None:
            erros.append(
                erro(
                    "R5",
                    "Rota adotada",
                    f"Há mais de uma rota em {rotulo} e nenhuma foi marcada como a rota adotada.",
                    "Marque a rota que a equipe percorreu. Ela precisa ser a de menor KM "
                    "e a de menor tempo, ou então descreva a justificativa da rota.",
                    trecho=rotulo,
                )
            )
            continue
        melhores = []
        for opcao in calculo.opcoes:
            if opcao is adotada:
                continue
            if opcao.km < adotada.km - 1e-9:
                melhores.append(f"{fmt_km(opcao.km)} km ({opcao.descricao or 'alternativa'})")
            elif opcao.minutos < adotada.minutos - 1e-9:
                melhores.append(
                    f"{fmt_minutos(opcao.minutos)} min ({opcao.descricao or 'alternativa'})"
                )
        if not melhores:
            continue
        if texto_preenchido(justificativa.rota_km):
            continue
        erros.append(
            erro(
                "R5",
                "Rota adotada",
                f"A rota adotada em {rotulo} ({fmt_km(adotada.km)} km, "
                f"{fmt_minutos(adotada.minutos)} min) não é ao mesmo tempo a de menor KM "
                f"e a de menor tempo. Há alternativa melhor: {'; '.join(melhores)}.",
                "Adote a rota de menor KM e menor tempo ou escreva a justificativa da rota "
                "percorrida. Sem esse texto, a alternativa melhor é glosa.",
                trecho=rotulo,
            )
        )
    return erros
