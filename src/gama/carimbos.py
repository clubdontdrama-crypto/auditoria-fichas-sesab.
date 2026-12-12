"""Carimbo ausente, ilegível ou incompleto. O valor lido não é completado."""

from __future__ import annotations


def classificar_carimbo(presente: bool | None, legivel: bool | None, registro: str | None) -> str:
    if not presente:
        return "carimbo_ausente"
    if legivel is False:
        return "carimbo_ilegivel"
    if not (registro or "").strip():
        return "carimbo_incompleto"
    return "ok"
