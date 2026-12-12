"""R6 — o KM do hodômetro deve coincidir com o KM do Maps.

A tolerância padrão aceita até 0,5 km a menos e 0 km a mais. KM fora dessa
faixa só passa se houver texto da rota percorrida e o KM dessa rota
justificada cair na mesma tolerância em relação ao hodômetro.
"""

from __future__ import annotations

from typing import Any

from src.modelos import TRECHOS, CalculoTrecho, FichaRemocao, ReferenciaSesab
from src.regras.comum import calculo_do_trecho, erro, km_maps
from src.tempo import dentro_da_tolerancia
from src.texto import fmt_km, texto_preenchido


def _faixa(menos: float, mais: float) -> str:
    return f"até {fmt_km(menos)} km a menos e {fmt_km(mais)} km a mais"


def regra_r6(
    ficha: FichaRemocao,
    rotas: list[CalculoTrecho],
    referencia: ReferenciaSesab | None,
    config: dict[str, Any],
) -> list:
    del referencia
    menos = float(config.get("tolerancia_km_menos", 0.5))
    mais = float(config.get("tolerancia_km_mais", 0.0))
    erros = []
    for chave, rotulo, saida_nome, chegada_nome, atributo_just in TRECHOS:
        saida = getattr(ficha, saida_nome)
        chegada = getattr(ficha, chegada_nome)
        justificativa = getattr(ficha, atributo_just)
        if saida.km is None or chegada.km is None:
            erros.append(
                erro(
                    "R6",
                    "KM do hodômetro",
                    f"KM de saída ou de chegada ausente no trecho {rotulo}.",
                    "Preencha o hodômetro dos dois pontos do trecho. Sem os dois números "
                    "não é possível conferir o KM.",
                    trecho=rotulo,
                )
            )
            continue
        km_bdv = round(chegada.km - saida.km, 6)
        if km_bdv < 0:
            erros.append(
                erro(
                    "R6",
                    "KM do hodômetro",
                    f"No trecho {rotulo}, o hodômetro final ({fmt_km(chegada.km)}) é menor "
                    f"que o inicial ({fmt_km(saida.km)}).",
                    "Corrija os hodômetros. O KM final de cada trecho precisa ser maior ou igual ao inicial.",
                    trecho=rotulo,
                )
            )
            continue
        maps = km_maps(calculo_do_trecho(rotas, chave))
        if maps is None:
            erros.append(
                erro(
                    "R6",
                    "KM do Google Maps",
                    f"Não há KM do Maps para comparar com os {fmt_km(km_bdv)} km do BDV em {rotulo}.",
                    "Calcule a rota ou informe o KM do Maps no modo manual.",
                    trecho=rotulo,
                )
            )
            continue
        if dentro_da_tolerancia(km_bdv, maps, menos, mais):
            continue
        diferenca = km_bdv - maps
        sentido = "a mais" if diferenca > 0 else "a menos, além da tolerância"
        tem_texto = texto_preenchido(justificativa.rota_km)
        km_justificado = justificativa.km_rota_justificada
        if not tem_texto or km_justificado is None:
            erros.append(
                erro(
                    "R6",
                    "KM do hodômetro",
                    f"No trecho {rotulo}, o BDV tem {fmt_km(km_bdv)} km "
                    f"({fmt_km(chegada.km)} − {fmt_km(saida.km)}) e o Maps tem {fmt_km(maps)} km. "
                    f"Há KM {sentido}. A tolerância é {_faixa(menos, mais)}.",
                    "Descreva a rota percorrida e informe o KM dessa rota justificada. "
                    "O hodômetro precisa coincidir com esse KM, na mesma tolerância "
                    f"({_faixa(menos, mais)}).",
                    trecho=rotulo,
                )
            )
            continue
        if not dentro_da_tolerancia(km_bdv, km_justificado, menos, mais):
            erros.append(
                erro(
                    "R6",
                    "KM da rota justificada",
                    f"No trecho {rotulo}, a rota justificada tem {fmt_km(km_justificado)} km, "
                    f"mas o hodômetro registra {fmt_km(km_bdv)} km. Fora da tolerância "
                    f"({_faixa(menos, mais)}).",
                    "Ajuste o KM da rota justificada para o trajeto realmente percorrido "
                    "ou corrija o hodômetro. Os dois valores precisam coincidir dentro da tolerância.",
                    trecho=rotulo,
                )
            )
    return erros
