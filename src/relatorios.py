"""Indicadores do relatório mensal, a partir das auditorias já filtradas."""

from __future__ import annotations

from collections import Counter
from typing import Any


def _mes(criado_em: str) -> str:
    return (criado_em or "")[:7]


def agregar(auditorias: list[dict[str, Any]]) -> dict[str, Any]:
    """Conta fichas, percentual com erro e a distribuição R1–R9, trecho, TARM e viatura."""

    total = len(auditorias)
    com_erro = sum(1 for item in auditorias if item.get("status") != "aprovada")
    por_regra: Counter[str] = Counter()
    por_trecho: Counter[str] = Counter()
    por_tarm: Counter[str] = Counter()
    por_viatura: Counter[str] = Counter()
    meses: dict[str, dict[str, int]] = {}
    for item in auditorias:
        mes = _mes(str(item.get("criado_em") or ""))
        bloco = meses.setdefault(mes, {"total": 0, "com_erro": 0})
        bloco["total"] += 1
        if item.get("status") != "aprovada":
            bloco["com_erro"] += 1
        tarm = item.get("tarm_nome") or "Sem TARM"
        viatura = item.get("viatura") or "Sem viatura"
        equipe = item.get("equipe") or "Sem equipe"
        rotulo_viatura = f"{viatura} — {equipe}"
        for erro in item.get("erros") or []:
            por_regra[erro.get("regra") or "?"] += 1
            trecho = erro.get("trecho") or "—"
            if trecho != "—":
                por_trecho[trecho] += 1
            por_tarm[tarm] += 1
            por_viatura[rotulo_viatura] += 1
    evolucao = []
    for mes in sorted(meses):
        bloco = meses[mes]
        percentual = (bloco["com_erro"] / bloco["total"] * 100) if bloco["total"] else 0
        evolucao.append(
            {
                "mes": mes,
                "total": bloco["total"],
                "com_erro": bloco["com_erro"],
                "percentual": round(percentual, 1),
            }
        )
    percentual_erro = (com_erro / total * 100) if total else 0.0
    return {
        "total": total,
        "com_erro": com_erro,
        "aprovadas": total - com_erro,
        "percentual_erro": round(percentual_erro, 1),
        "por_regra": dict(por_regra.most_common()),
        "por_trecho": dict(por_trecho.most_common()),
        "por_tarm": dict(por_tarm.most_common()),
        "por_viatura": dict(por_viatura.most_common()),
        "evolucao": evolucao,
        "destaque": _destaque(por_regra, por_tarm, por_viatura, com_erro),
    }


def _destaque(
    por_regra: Counter[str],
    por_tarm: Counter[str],
    por_viatura: Counter[str],
    com_erro: int,
) -> str:
    if com_erro == 0 or not por_regra:
        return "Nenhuma incoerência de preenchimento no período filtrado."
    regra, quantidade_regra = por_regra.most_common(1)[0]
    partes = [f"Maior concentração de incoerências: regra {regra} ({quantidade_regra} apontamentos)."]
    if por_tarm:
        tarm, quantidade = por_tarm.most_common(1)[0]
        partes.append(f"TARM com mais apontamentos: {tarm} ({quantidade}).")
    if por_viatura:
        viatura, quantidade = por_viatura.most_common(1)[0]
        partes.append(f"Viatura/equipe com mais apontamentos: {viatura} ({quantidade}).")
    return " ".join(partes)


def rotulo_status(status: str) -> str:
    if status == "aprovada":
        return "Aprovada"
    if status == "com_glosa_potencial":
        return "Com glosa potencial"
    return status or ""
