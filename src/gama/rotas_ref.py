"""Rota mais curta, mais rápida e a referência da coordenação."""

from __future__ import annotations

from typing import Any


def classificar_alternativas(opcoes: list[dict[str, Any]]) -> dict[str, Any]:
    if not opcoes:
        raise ValueError("Não há alternativa de rota para classificar.")
    menor = min(opcoes, key=lambda item: (float(item["km"]), float(item["minutos"])))
    rapida = min(opcoes, key=lambda item: (float(item["minutos"]), float(item["km"])))
    return {
        "menor_distancia": menor,
        "mais_rapida": rapida,
        "mesma_rota": menor is rapida or (
            float(menor["km"]) == float(rapida["km"]) and float(menor["minutos"]) == float(rapida["minutos"])
        ),
    }


def escolher_referencia(opcoes: list[dict[str, Any]], criterio: str) -> dict[str, Any]:
    """Critério pendente com rotas diferentes devolve revisão, sem escolher no escuro."""

    classes = classificar_alternativas(opcoes)
    criterio_limpo = (criterio or "").strip() or "pendente"
    if criterio_limpo == "menor_distancia":
        return {"rota": classes["menor_distancia"], "revisar": False, "criterio": criterio_limpo}
    if criterio_limpo == "mais_rapida":
        return {"rota": classes["mais_rapida"], "revisar": False, "criterio": criterio_limpo}
    if classes["mesma_rota"]:
        return {"rota": classes["menor_distancia"], "revisar": False, "criterio": "pendente"}
    return {"rota": None, "revisar": True, "criterio": "pendente"}


def descrever_provedor_mapas(api_key: str) -> dict[str, Any]:
    if (api_key or "").strip():
        return {
            "provedor": "google",
            "estimativa_sem_transito": False,
            "aviso": "Google Maps Routes API, com trânsito quando a consulta informar.",
        }
    return {
        "provedor": "openstreetmap",
        "estimativa_sem_transito": True,
        "aviso": (
            "Integração Google Maps pendente (sem GOOGLE_MAPS_API_KEY). "
            "O cálculo abaixo é estimativa OpenStreetMap/OSRM, sem trânsito em tempo real."
        ),
    }
