"""Funções compartilhadas pelas regras R1–R9.

Cada regra recebe a mesma assinatura para o registro central poder chamá-las
sem saber os detalhes de cada uma.
"""

from __future__ import annotations

from src.modelos import TRECHOS, CalculoTrecho, ErroAuditoria, FichaRemocao, JustificativaTrecho, OpcaoRota
from src.tempo import minutos_entre
from src.texto import fmt_km, fmt_minutos, texto_preenchido

SEM_TRECHO = "—"


def erro(
    regra: str,
    campo: str,
    problema: str,
    correcao: str,
    trecho: str = SEM_TRECHO,
) -> ErroAuditoria:
    return ErroAuditoria(
        regra=regra,
        trecho=trecho,
        campo=campo,
        problema=problema,
        correcao=correcao,
    )


def calculo_do_trecho(rotas: list[CalculoTrecho], chave: str) -> CalculoTrecho | None:
    for rota in rotas:
        if rota.trecho == chave:
            return rota
    return None


def opcao_adotada(calculo: CalculoTrecho | None) -> OpcaoRota | None:
    """Rota marcada como adotada. Se houver só uma, ela é a adotada."""

    if calculo is None or not calculo.opcoes:
        return None
    marcadas = [opcao for opcao in calculo.opcoes if opcao.selecionada]
    if len(marcadas) == 1:
        return marcadas[0]
    if len(calculo.opcoes) == 1:
        return calculo.opcoes[0]
    return None


def km_maps(calculo: CalculoTrecho | None) -> float | None:
    """KM de referência do Maps.

    Usa a rota adotada. Se várias opções existirem e nenhuma estiver marcada,
    usa o menor KM (a referência que mais exige justificativa).
    """

    if calculo is None or not calculo.opcoes:
        return None
    adotada = opcao_adotada(calculo)
    if adotada is not None:
        return adotada.km
    return min(opcao.km for opcao in calculo.opcoes)


def minutos_maps(calculo: CalculoTrecho | None) -> float | None:
    """Minutos de referência do Maps, com a mesma regra de escolha do KM."""

    if calculo is None or not calculo.opcoes:
        return None
    adotada = opcao_adotada(calculo)
    if adotada is not None:
        return adotada.minutos
    return min(opcao.minutos for opcao in calculo.opcoes)


def minutos_de_referencia(calculo: CalculoTrecho | None, justificativa: JustificativaTrecho) -> float | None:
    """Tempo contra o qual o BDV é comparado na R7.

    Se o TARM informou os minutos da rota justificada e também descreveu essa
    rota, esse tempo passa a ser a referência. Caso contrário, vale o Maps.
    """

    if justificativa.minutos_rota_justificada is not None and texto_preenchido(justificativa.rota_km):
        return justificativa.minutos_rota_justificada
    return minutos_maps(calculo)


def quadro_trechos(ficha: FichaRemocao, rotas: list[CalculoTrecho]) -> list[dict[str, object]]:
    """Tabela de apoio para o TARM conferir KM e minutos antes de ler os erros."""

    linhas = []
    for chave, rotulo, saida_nome, chegada_nome, _just in TRECHOS:
        saida = getattr(ficha, saida_nome)
        chegada = getattr(ficha, chegada_nome)
        km_bdv = None
        if saida.km is not None and chegada.km is not None:
            km_bdv = round(chegada.km - saida.km, 3)
        minutos = minutos_entre(saida.horario, chegada.horario)
        calculo = calculo_do_trecho(rotas, chave)
        linhas.append(
            {
                "Trecho": rotulo,
                "KM do BDV": fmt_km(km_bdv) if km_bdv is not None else "—",
                "KM do Maps": fmt_km(km_maps(calculo)) if km_maps(calculo) is not None else "—",
                "Minutos do BDV": fmt_minutos(minutos) if minutos is not None else "—",
                "Minutos do Maps": (
                    fmt_minutos(minutos_maps(calculo)) if minutos_maps(calculo) is not None else "—"
                ),
            }
        )
    return linhas
