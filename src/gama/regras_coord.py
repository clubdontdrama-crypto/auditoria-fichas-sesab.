"""Checklist da coordenação. Regra só vale depois de aprovada."""

from __future__ import annotations


def nova_regra(
    fonte: str,
    versao: str,
    vigencia: str,
    documento: str,
    campo: str,
    gravidade: str,
    aceita_justificativa: bool,
    texto: str,
) -> dict:
    return {
        "fonte": fonte.strip(),
        "versao": versao.strip(),
        "vigencia": vigencia.strip(),
        "documento": documento.strip(),
        "campo": campo.strip(),
        "gravidade": gravidade.strip(),
        "aceita_justificativa": bool(aceita_justificativa),
        "status_aprovacao": "pendente",
        "texto": texto.strip(),
    }


def aprovar(regra: dict) -> dict:
    nova = dict(regra)
    nova["status_aprovacao"] = "ativa"
    return nova


def inativar(regra: dict) -> dict:
    nova = dict(regra)
    nova["status_aprovacao"] = "inativa"
    return nova


def checklist_completo(regras: list[dict]) -> bool:
    return any(item.get("status_aprovacao") == "ativa" for item in regras)


def regras_vigentes(regras: list[dict]) -> list[dict]:
    return [item for item in regras if item.get("status_aprovacao") == "ativa"]
