"""Cadastro de unidades. Sigla ambígua suspende o trecho até a coordenação escolher."""

from __future__ import annotations

from src.gama.esquema import ENDERECO_BASE

BASE_OFICIAL = {
    "nome": "GAMA LAURO DE FREITAS",
    "sigla": "GAMA",
    "endereco": ENDERECO_BASE,
    "place_id": "",
    "latitude": -12.8935,
    "longitude": -38.327,
    "validado": True,
}


def buscar_unidade(consulta: str, cadastro: list[dict]) -> dict:
    texto = (consulta or "").strip()
    if not texto:
        return {"status": "ausente", "opcoes": []}
    alvo = texto.casefold()
    iguais = [
        item
        for item in cadastro
        if item.get("nome", "").strip() == texto
        or item.get("sigla", "").strip().casefold() == alvo
        or item.get("endereco", "").strip() == texto
    ]
    if len(iguais) == 1 and iguais[0].get("validado") and (iguais[0].get("endereco") or iguais[0].get("place_id")):
        return {"status": "unico", "opcoes": iguais}
    if len(iguais) > 1:
        return {"status": "ambiguo", "opcoes": iguais}
    return {"status": "nao_encontrada", "opcoes": iguais}


def pode_calcular_trecho(consulta_origem: str, consulta_destino: str, cadastro: list[dict]) -> dict:
    origem = buscar_unidade(consulta_origem, cadastro)
    destino = buscar_unidade(consulta_destino, cadastro)
    if origem["status"] == "ambiguo" or destino["status"] == "ambiguo":
        return {"calcular": False, "motivo": "Sigla ambígua. Confirme o endereço antes de calcular este trecho.", "origem": origem, "destino": destino}
    if origem["status"] != "unico" or destino["status"] != "unico":
        return {"calcular": False, "motivo": "Unidade sem endereço validado.", "origem": origem, "destino": destino}
    return {"calcular": True, "motivo": "", "origem": origem, "destino": destino}
