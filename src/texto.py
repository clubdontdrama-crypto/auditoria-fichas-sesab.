"""Normalização de texto e números usados na comparação das fichas.

A regra R4 ignora somente acentos, diferença de maiúsculas/minúsculas e
espaços em branco repetidos. Qualquer outra diferença continua sendo erro.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

_ESPACOS = re.compile(r"\s+")


def normalizar_comparacao(valor: str | None) -> str:
    """Prepara um texto para a comparação da R4.

    Remove acentos, iguala a caixa e troca qualquer sequência de espaços
    (inclusive tabulação) por um único espaço. Não remove pontuação, hífen,
    artigos nem palavras como "anos".
    """

    if valor is None:
        return ""
    texto = unicodedata.normalize("NFD", str(valor))
    texto = "".join(caractere for caractere in texto if unicodedata.category(caractere) != "Mn")
    texto = texto.casefold()
    texto = _ESPACOS.sub(" ", texto).strip()
    return texto


def textos_identicos(esquerda: str | None, direita: str | None) -> bool:
    """Informa se os dois textos são idênticos depois da normalização da R4."""

    if esquerda is None or direita is None:
        return False
    if not str(esquerda).strip() or not str(direita).strip():
        return False
    return normalizar_comparacao(esquerda) == normalizar_comparacao(direita)


def texto_preenchido(valor: str | None) -> bool:
    """Verdadeiro quando há texto visível, ignorando espaços."""

    return valor is not None and bool(str(valor).strip())


def parse_km(valor: object) -> float | None:
    """Converte um KM digitado ou lido para número.

    Aceita ``12.5``, ``12,5`` e ``12,5 km``. Vazio vira ``None``.
    Texto que não é número gera ``ValueError`` — nunca vira zero.
    """

    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(Decimal(str(valor)).quantize(Decimal("0.001")))
    texto = str(valor).strip().lower().replace("km", "").replace(" ", "").replace(",", ".")
    if texto == "":
        return None
    try:
        return float(Decimal(texto).quantize(Decimal("0.001")))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"KM inválido: {valor}") from exc


def parse_minutos(valor: object) -> float | None:
    """Converte minutos. Vazio vira ``None``; texto inválido gera erro."""

    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(Decimal(str(valor)).quantize(Decimal("0.1")))
    texto = str(valor).strip().lower().replace("min", "").replace(" ", "").replace(",", ".")
    if texto == "":
        return None
    try:
        return float(Decimal(texto).quantize(Decimal("0.1")))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Minutos inválidos: {valor}") from exc


def fmt_km(valor: float) -> str:
    """Formata KM no padrão brasileiro, com até três casas quando preciso."""

    texto = f"{valor:.3f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def fmt_minutos(valor: float) -> str:
    """Formata minutos sem casa decimal quando o valor é inteiro."""

    if abs(valor - round(valor)) < 1e-6:
        return str(int(round(valor)))
    return f"{valor:.1f}".replace(".", ",")


def celula_segura(valor: object) -> str:
    """Evita que um texto exportado seja interpretado como fórmula de planilha."""

    if valor is None:
        return ""
    texto = str(valor)
    if texto.startswith(("=", "+", "@", "\t", "\r")):
        return "'" + texto
    return texto
