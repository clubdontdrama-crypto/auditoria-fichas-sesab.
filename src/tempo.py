"""Datas, horários e durações da ficha.

A virada de meia-noite só é aceita quando a data completa muda
(exemplo: 26/03/2026 23:50 → 27/03/2026 00:10). Um horário que "volta"
sem a data do dia seguinte é tratado como inconsistência, não como
um dia a mais inventado pelo sistema.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_DATA = re.compile(r"^(?P<dia>\d{2})/(?P<mes>\d{2})/(?P<ano>\d{4})$")
_DATA_HORA = re.compile(
    r"^(?P<data>\d{2}/\d{2}/\d{4}) (?P<hora>\d{2}):(?P<minuto>\d{2})$"
)
_ANO_CURTO = re.compile(r"^\d{2}/\d{2}/\d{2}(?:\s+\d{2}:\d{2})?$")
_SO_HORA = re.compile(r"^\d{2}:\d{2}$")


def fuso_configurado(nome: str = "America/Bahia") -> timezone | ZoneInfo:
    """Fuso da Bahia. No Windows, depende do pacote ``tzdata``; se faltar, usa UTC−3."""

    try:
        return ZoneInfo(nome or "America/Bahia")
    except Exception:
        return timezone(timedelta(hours=-3))


def agora(nome_fuso: str = "America/Bahia") -> datetime:
    """Data e hora atuais no fuso configurado."""

    return datetime.now(fuso_configurado(nome_fuso))


def agora_iso(nome_fuso: str = "America/Bahia") -> str:
    """Instante atual em ISO 8601, sempre com o mesmo tipo de deslocamento."""

    return agora(nome_fuso).isoformat(timespec="seconds")


def data_calendario_valida(texto: str) -> bool:
    """Confere se a data existe (rejeita 31/02 e 29/02 fora de ano bissexto)."""

    correspondencia = _DATA.match(texto)
    if not correspondencia:
        return False
    try:
        datetime(
            int(correspondencia["ano"]),
            int(correspondencia["mes"]),
            int(correspondencia["dia"]),
        )
    except ValueError:
        return False
    return True


def diagnostico_data(valor: str | None) -> str | None:
    """Devolve o problema da data, ou ``None`` se ela está no formato dd/mm/aaaa."""

    if valor is None or not str(valor).strip():
        return "data ausente"
    texto = str(valor).strip()
    if _ANO_CURTO.match(texto):
        return "ano abreviado; escreva a data com quatro dígitos no formato dd/mm/aaaa"
    if not _DATA.match(texto):
        return "formato diferente de dd/mm/aaaa (dia e mês com dois dígitos e ano com quatro)"
    if not data_calendario_valida(texto):
        return "data inexistente no calendário"
    return None


def diagnostico_data_hora(valor: str | None) -> str | None:
    """Devolve o problema de um horário de BDV, ou ``None`` se estiver completo."""

    if valor is None or not str(valor).strip():
        return "data e horário ausentes"
    texto = str(valor).strip()
    if _SO_HORA.match(texto):
        return "há somente o horário, sem a data dd/mm/aaaa"
    if _ANO_CURTO.match(texto):
        return "ano abreviado; escreva dd/mm/aaaa HH:MM"
    correspondencia = _DATA_HORA.match(texto)
    if not correspondencia:
        return "formato diferente de dd/mm/aaaa HH:MM"
    problema_data = diagnostico_data(correspondencia["data"])
    if problema_data:
        return problema_data
    hora = int(correspondencia["hora"])
    minuto = int(correspondencia["minuto"])
    if hora > 23 or minuto > 59:
        return "horário inválido"
    return None


def parse_data_hora(valor: str | None) -> datetime | None:
    """Interpreta ``dd/mm/aaaa HH:MM``. Devolve ``None`` se o formato não estiver exato."""

    if diagnostico_data_hora(valor) is not None:
        return None
    texto = str(valor).strip()
    return datetime.strptime(texto, "%d/%m/%Y %H:%M")


def minutos_entre(saida: str | None, chegada: str | None) -> float | None:
    """Minutos entre dois horários completos.

    O valor pode ser negativo quando a chegada é anterior à saída.
    Quem chama decide se isso é erro. Não há soma automática de 24 horas.
    """

    inicio = parse_data_hora(saida)
    fim = parse_data_hora(chegada)
    if inicio is None or fim is None:
        return None
    return (fim - inicio).total_seconds() / 60.0


def dentro_da_tolerancia(valor: float, referencia: float, menos: float, mais: float) -> bool:
    """Aceita ``valor`` entre ``referencia - menos`` e ``referencia + mais``, inclusive.

    A diferença é arredondada em 6 casas para não transformar ruído binário
    de ponto flutuante em glosa.
    """

    diferenca = round(valor - referencia, 6)
    return -float(menos) <= diferenca <= float(mais)
