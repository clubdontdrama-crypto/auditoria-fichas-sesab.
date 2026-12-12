"""Horários, odômetro, permanência e meia-noite. Tolerância inicial é zero."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from src.tempo import parse_data_hora


def arredondar(valor: float, casas: int = 0) -> float:
    quant = Decimal("1") if casas <= 0 else Decimal("0." + ("0" * (casas - 1)) + "1")
    return float(Decimal(str(valor)).quantize(quant, rounding=ROUND_HALF_UP))


def dentro_da_tolerancia(valor: float, referencia: float, tolerancia: float = 0, casas: int = 1) -> bool:
    """Com tolerância 0, qualquer diferença que sobrevive ao arredondamento é divergência."""

    esquerda = arredondar(valor, casas)
    direita = arredondar(referencia, casas)
    return abs(esquerda - direita) <= float(tolerancia)


def chegada_referencia(saida: str, duracao_minutos: float) -> datetime | None:
    inicio = parse_data_hora(saida)
    if inicio is None:
        return None
    return inicio + timedelta(minutes=float(duracao_minutos))


def km_bdv(odometro_saida: float, odometro_chegada: float) -> float:
    return arredondar(float(odometro_chegada) - float(odometro_saida), 1)


def odometro_chegada_referencia(odometro_saida: float, km_referencia: float) -> float:
    return arredondar(float(odometro_saida) + float(km_referencia), 1)


def permanencia_minutos(chegada: str, saida: str) -> float | None:
    inicio = parse_data_hora(chegada)
    fim = parse_data_hora(saida)
    if inicio is None or fim is None:
        return None
    return (fim - inicio).total_seconds() / 60.0


def passou_meia_noite(saida: str, chegada: str) -> bool:
    """Só é virada quando a data muda e o relógio da chegada é menor que o da saída."""

    inicio = parse_data_hora(saida)
    fim = parse_data_hora(chegada)
    if inicio is None or fim is None:
        return False
    return fim.date() > inicio.date() and (fim.hour, fim.minute) < (inicio.hour, inicio.minute)


def ordem_cronologica(momentos: list[str]) -> bool:
    lidos = [parse_data_hora(item) for item in momentos]
    if any(item is None for item in lidos):
        return False
    return all(atual <= proximo for atual, proximo in zip(lidos, lidos[1:]))


def odometro_nao_diminui(leituras: list[float]) -> bool:
    return all(float(atual) <= float(proximo) for atual, proximo in zip(leituras, leituras[1:]))


def soma_fecha_com_total(trechos_km: list[float], total_km: float, tolerancia: float = 0) -> bool:
    soma = arredondar(sum(float(item) for item in trechos_km), 1)
    return dentro_da_tolerancia(soma, float(total_km), tolerancia)
