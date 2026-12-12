"""Status do processo e os bloqueios que impedem Pronto para envio."""

from __future__ import annotations

from src.gama.esquema import STATUS_PROCESSO

OBRIGATORIOS = ("sesab", "remocao", "bdv")


def avaliar_bloqueios(estado: dict) -> list[str]:
    motivos = []
    presentes = set(estado.get("documentos") or [])
    for documento in OBRIGATORIOS:
        if documento not in presentes:
            motivos.append(f"documento_faltando:{documento}")
    if not estado.get("checklist_completo"):
        motivos.append("checklist_oficial_incompleto")
    if int(estado.get("divergencias_abertas") or 0) > 0:
        motivos.append("divergencia_bloqueante_aberta")
    if int(estado.get("leituras_pendentes") or 0) > 0:
        motivos.append("leitura_obrigatoria_pendente")
    if int(estado.get("justificativas_pendentes") or 0) > 0:
        motivos.append("justificativa_aguardando_decisao")
    return motivos


def auditoria_parcial(estado: dict) -> bool:
    return "checklist_oficial_incompleto" in avaliar_bloqueios(estado)


def transicionar(atual: str, destino: str, estado: dict) -> str:
    if atual not in STATUS_PROCESSO or destino not in STATUS_PROCESSO:
        raise ValueError("Status desconhecido.")
    if destino == "Pronto para envio":
        motivos = avaliar_bloqueios(estado)
        if motivos:
            raise PermissionError("Bloqueado: " + "; ".join(motivos))
    if destino == "Enviado" and atual != "Pronto para envio":
        raise PermissionError("Só um processo Pronto para envio pode ser marcado como Enviado.")
    return destino


def pode(perfil: str, acao: str) -> bool:
    mapa = {
        "funcionario": {"ver_proprias_pendencias", "confirmar_leitura", "justificar", "reenviar_pdf"},
        "auditor": {"ver_processo", "revisar", "pedir_correcao"},
        "coordenacao": {
            "ver_processo",
            "aprovar_regra",
            "editar_unidade",
            "decidir_justificativa",
            "ver_bloqueios",
            "marcar_enviado",
            "revisar",
        },
    }
    return acao in mapa.get(perfil, set())
