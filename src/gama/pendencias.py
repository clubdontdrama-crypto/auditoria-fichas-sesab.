"""Mensagens objetivas e ações que não alteram o valor lido."""

from __future__ import annotations

from datetime import datetime


def mensagem_horario(
    saida: str,
    duracao_minutos: int,
    chegada_referencia: str,
    chegada_registrada: str,
    diferenca_minutos: int,
) -> str:
    sinal = f"+{diferenca_minutos}" if diferenca_minutos > 0 else str(diferenca_minutos)
    return (
        "BDV — chegada à unidade de origem. "
        f"Saída registrada às {saida}. Tempo de referência de {duracao_minutos} min. "
        f"Chegada de referência às {chegada_referencia}. Chegada registrada às {chegada_registrada}. "
        f"Diferença de {sinal} min. Confira o horário e envie a ficha corrigida se houver erro de preenchimento. "
        "Se o horário registrado for o real, justifique a diferença."
    )


def confirmar_leitura(pendencia: dict) -> dict:
    nova = dict(pendencia)
    nova["status"] = "leitura_confirmada"
    nova["valor_lido"] = pendencia.get("valor_lido")
    return nova


def justificar(pendencia: dict, texto: str, aceita_justificativa: bool) -> dict:
    if not aceita_justificativa:
        raise PermissionError("Esta regra não aceita justificativa.")
    if not (texto or "").strip():
        raise ValueError("Escreva a justificativa.")
    nova = dict(pendencia)
    nova["justificativa"] = texto.strip()
    nova["status"] = "aguardando_decisao"
    nova["valor_lido"] = pendencia.get("valor_lido")
    return nova


def decidir_justificativa(pendencia: dict, aceitar: bool) -> dict:
    nova = dict(pendencia)
    nova["status"] = "justificativa_aceita" if aceitar else "justificativa_recusada"
    nova["valor_lido"] = pendencia.get("valor_lido")
    return nova


def registrar_historico(historico: list[dict], acao: str, login: str, detalhe: str) -> list[dict]:
    copia = list(historico)
    copia.append({"quando": datetime.now().isoformat(timespec="seconds"), "acao": acao, "login": login, "detalhe": detalhe})
    return copia
