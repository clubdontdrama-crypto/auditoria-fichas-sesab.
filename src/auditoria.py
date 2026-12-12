"""Ponto único que a tela chama para auditar uma ficha já conferida pelo TARM."""

from __future__ import annotations

from typing import Any

from src.modelos import ficha_de_dict, referencia_de_dict, rotas_de_lista
from src.regras import auditar
from src.regras.comum import quadro_trechos


def executar_auditoria(
    ficha: dict[str, Any],
    rotas: list[dict[str, Any]],
    referencia: dict[str, Any] | None,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Aplica R1–R9 e devolve status, erros e o quadro de KM/tempo."""

    ficha_tipada = ficha_de_dict(ficha)
    rotas_tipadas = rotas_de_lista(rotas)
    referencia_tipada = referencia_de_dict(referencia)
    erros = auditar(ficha_tipada, rotas_tipadas, referencia_tipada, config)
    status = "aprovada" if not erros else "com_glosa_potencial"
    return {
        "status": status,
        "erros": [erro.como_dict() for erro in erros],
        "quadro": quadro_trechos(ficha_tipada, rotas_tipadas),
    }
