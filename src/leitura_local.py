"""Leitura local da ficha, sem chamar a API e sem inventar campos.

Há dois caminhos:
- um bloco ``---DADOS---`` com o JSON do exemplo, usado nos PDFs de teste;
- rótulos linha a linha (``Paciente: ...``). Rótulo ausente fica null e
  entra em ``campos_incertos``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from src.modelos import PONTOS, ficha_vazia
from src.texto import normalizar_comparacao, parse_km, parse_minutos

ROTULOS_FICHA = (
    ("paciente", "Paciente"),
    ("idade", "Idade"),
    ("unidade_origem", "Unidade de origem"),
    ("unidade_destino", "Unidade de destino"),
    ("viatura", "Viatura"),
    ("equipe", "Equipe"),
)

ROTULOS_BOOL = (
    ("carimbo_medico_origem.legivel", "Carimbo medico origem legivel"),
    ("carimbo_medico_origem.outro_profissional", "Carimbo medico origem outro profissional"),
    ("carimbo_medico_destino.legivel", "Carimbo medico destino legivel"),
    ("carimbo_medico_destino.outro_profissional", "Carimbo medico destino outro profissional"),
    ("email_autorizacao_sesab", "Email autorizacao SESAB"),
    ("rasuras_sinalizadas", "Rasuras"),
)


def _linha(texto: str, rotulo: str) -> str | None:
    # [ \t]* não atravessa a quebra de linha. \s engoliria o campo seguinte quando este está vazio.
    correspondencia = re.search(rf"(?im)^{re.escape(rotulo)}:[ \t]*(.*)$", texto)
    if not correspondencia:
        return None
    valor = correspondencia.group(1).strip()
    if valor in {"", "—", "-"}:
        return None
    return valor


def _bool_de_texto(valor: str | None) -> bool | None:
    if valor is None:
        return None
    normalizado = normalizar_comparacao(valor)
    if normalizado in {"sim", "s", "true"}:
        return True
    if normalizado in {"nao", "n", "false"}:
        return False
    return None


def _escrever_bool(valor: bool | None) -> str:
    if valor is True:
        return "sim"
    if valor is False:
        return "nao"
    return ""


def ficha_para_linhas(ficha: dict[str, Any]) -> str:
    """Texto com um campo por linha, estável para o PDF de exemplo."""

    linhas = []
    for chave, rotulo in ROTULOS_FICHA:
        linhas.append(f"{rotulo}: {ficha.get(chave) or ''}")
    datas = ficha.get("datas") or []
    linhas.append("Datas: " + "; ".join(datas))
    carimbos = {
        "carimbo_medico_origem.legivel": (ficha.get("carimbo_medico_origem") or {}).get("legivel"),
        "carimbo_medico_origem.outro_profissional": (ficha.get("carimbo_medico_origem") or {}).get("outro_profissional"),
        "carimbo_medico_destino.legivel": (ficha.get("carimbo_medico_destino") or {}).get("legivel"),
        "carimbo_medico_destino.outro_profissional": (ficha.get("carimbo_medico_destino") or {}).get("outro_profissional"),
        "email_autorizacao_sesab": ficha.get("email_autorizacao_sesab"),
        "rasuras_sinalizadas": ficha.get("rasuras_sinalizadas"),
    }
    for caminho, rotulo in ROTULOS_BOOL:
        linhas.append(f"{rotulo}: {_escrever_bool(carimbos[caminho])}")
    bdv = ficha.get("bdv") or {}
    for chave, rotulo in PONTOS:
        ponto = bdv.get(chave) or {}
        linhas.append(f"{rotulo} horario: {ponto.get('horario') or ''}")
        km = ponto.get("km")
        linhas.append(f"{rotulo} KM: {'' if km is None else km}")
    justificativas = ficha.get("justificativas") or {}
    nomes = {
        "base_origem": "Justificativa base origem",
        "origem_destino": "Justificativa origem destino",
        "destino_base": "Justificativa destino base",
    }
    for chave, rotulo in nomes.items():
        bloco = justificativas.get(chave) or {}
        linhas.append(f"{rotulo} rota: {bloco.get('rota_km') or ''}")
        linhas.append(f"{rotulo} tempo: {bloco.get('tempo_intercorrencia') or ''}")
        linhas.append(f"{rotulo} KM: {'' if bloco.get('km_rota_justificada') is None else bloco.get('km_rota_justificada')}")
        linhas.append(
            f"{rotulo} minutos: "
            f"{'' if bloco.get('minutos_rota_justificada') is None else bloco.get('minutos_rota_justificada')}"
        )
    linhas.append(f"Permanencia origem: {justificativas.get('permanencia_origem') or ''}")
    linhas.append(f"Permanencia destino: {justificativas.get('permanencia_destino') or ''}")
    incertos = ficha.get("campos_incertos") or []
    linhas.append("Campos incertos: " + "; ".join(incertos))
    return "\n".join(linhas)


def linhas_para_ficha(texto: str) -> dict[str, Any]:
    """Preenche só o que tiver rótulo. O que faltar fica null e incerto."""

    ficha = ficha_vazia()
    incertos: list[str] = []
    for chave, rotulo in ROTULOS_FICHA:
        if re.search(rf"(?im)^{re.escape(rotulo)}:", texto):
            ficha[chave] = _linha(texto, rotulo)
        else:
            incertos.append(chave)
    if re.search(r"(?im)^Datas:", texto):
        bruto = _linha(texto, "Datas")
        ficha["datas"] = [item.strip() for item in (bruto or "").split(";") if item.strip()]
    else:
        incertos.append("datas")
    for caminho, rotulo in ROTULOS_BOOL:
        if not re.search(rf"(?im)^{re.escape(rotulo)}:", texto):
            incertos.append(caminho)
            continue
        valor = _bool_de_texto(_linha(texto, rotulo))
        if caminho == "email_autorizacao_sesab":
            ficha["email_autorizacao_sesab"] = valor
        elif caminho == "rasuras_sinalizadas":
            ficha["rasuras_sinalizadas"] = valor
        else:
            pai, filho = caminho.split(".")
            ficha[pai][filho] = valor
    for chave, rotulo in PONTOS:
        if re.search(rf"(?im)^{re.escape(rotulo)} horario:", texto):
            ficha["bdv"][chave]["horario"] = _linha(texto, f"{rotulo} horario")
        else:
            incertos.append(f"bdv.{chave}.horario")
        if re.search(rf"(?im)^{re.escape(rotulo)} KM:", texto):
            bruto_km = _linha(texto, f"{rotulo} KM")
            try:
                ficha["bdv"][chave]["km"] = parse_km(bruto_km)
            except ValueError:
                incertos.append(f"bdv.{chave}.km")
        else:
            incertos.append(f"bdv.{chave}.km")
    nomes = {
        "base_origem": "Justificativa base origem",
        "origem_destino": "Justificativa origem destino",
        "destino_base": "Justificativa destino base",
    }
    for chave, rotulo in nomes.items():
        bloco = ficha["justificativas"][chave]
        for sufixo, campo, parser in (
            ("rota", "rota_km", None),
            ("tempo", "tempo_intercorrencia", None),
            ("KM", "km_rota_justificada", parse_km),
            ("minutos", "minutos_rota_justificada", parse_minutos),
        ):
            rotulo_completo = f"{rotulo} {sufixo}"
            if not re.search(rf"(?im)^{re.escape(rotulo_completo)}:", texto):
                continue
            bruto = _linha(texto, rotulo_completo)
            if parser is None:
                bloco[campo] = bruto
            else:
                try:
                    bloco[campo] = parser(bruto)
                except ValueError:
                    incertos.append(f"justificativas.{chave}.{campo}")
    if re.search(r"(?im)^Permanencia origem:", texto):
        ficha["justificativas"]["permanencia_origem"] = _linha(texto, "Permanencia origem")
    if re.search(r"(?im)^Permanencia destino:", texto):
        ficha["justificativas"]["permanencia_destino"] = _linha(texto, "Permanencia destino")
    if re.search(r"(?im)^Campos incertos:", texto):
        bruto = _linha(texto, "Campos incertos")
        for item in (bruto or "").split(";"):
            if item.strip() and item.strip() not in incertos:
                incertos.append(item.strip())
    ficha["campos_incertos"] = incertos
    return ficha


def extrair_bloco_dados(texto: str) -> dict[str, Any] | None:
    """Recupera o JSON entre os marcadores do PDF de exemplo."""

    correspondencia = re.search(r"---DADOS---\s*(\{.*\})\s*---FIM---", texto, flags=re.DOTALL)
    if not correspondencia:
        return None
    try:
        dados = json.loads(correspondencia.group(1))
    except json.JSONDecodeError:
        return None
    if not isinstance(dados, dict) or "ficha" not in dados:
        return None
    return dados


def ler_texto_local(texto: str) -> dict[str, Any]:
    """Devolve ``ficha``, ``referencia`` e ``rotas`` sem completar lacunas."""

    bloco = extrair_bloco_dados(texto)
    if bloco is not None:
        return {
            "ficha": bloco.get("ficha") or ficha_vazia(),
            "referencia": bloco.get("referencia"),
            "rotas": bloco.get("rotas") or [],
        }
    return {"ficha": linhas_para_ficha(texto), "referencia": None, "rotas": []}
