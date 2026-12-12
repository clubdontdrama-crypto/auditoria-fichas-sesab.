"""Leitura já feita vira três rotas e a auditoria, com o panorama BDV × mapa."""

from __future__ import annotations

from typing import Any

from src.auditoria import executar_auditoria
from src.modelos import TRECHOS, ficha_de_dict, rotas_de_lista
from src.regras.comum import calculo_do_trecho, km_maps, minutos_maps
from src.rotas import RotasError, calcular_trecho, link_google_maps
from src.tempo import dentro_da_tolerancia, minutos_entre

ROTULOS = {
    "base_origem": "1. Base → Origem",
    "origem_destino": "2. Origem → Destino",
    "destino_base": "3. Destino → Base",
}
def endereco_base(config: dict[str, Any]) -> str:
    base = config.get("base_padrao") or {}
    return (base.get("endereco") or "").strip() or (base.get("nome") or "").strip() or "GAMA LAURO DE FREITAS"


def endereco_da_ficha(ficha: dict[str, Any], lado: str) -> str:
    direto = (ficha.get(f"endereco_{lado}") or "").strip()
    if direto:
        return direto
    return (ficha.get(f"unidade_{lado}") or "").strip()


def pares_de_endereco(ficha: dict[str, Any], config: dict[str, Any]) -> dict[str, tuple[str, str]]:
    base = endereco_base(config)
    origem = endereco_da_ficha(ficha, "origem")
    destino = endereco_da_ficha(ficha, "destino")
    return {
        "base_origem": (base, origem),
        "origem_destino": (origem, destino),
        "destino_base": (destino, base),
    }


def _rota_vazia(trecho: str, origem: str, destino: str, erro: str, fuso: str, fonte: str) -> dict[str, Any]:
    from src.tempo import agora_iso

    return {
        "trecho": trecho,
        "fonte": fonte,
        "calculado_em": agora_iso(fuso),
        "origem": origem,
        "destino": destino,
        "erro": erro,
        "opcoes": [],
    }


def calcular_tres_trechos(
    ficha: dict[str, Any],
    config: dict[str, Any],
    api_key: str = "",
    session: Any | None = None,
) -> list[dict[str, Any]]:
    """Base → origem, origem → destino e destino → base. Um trecho falho não derruba os outros."""

    fuso = config.get("fuso_horario", "America/Bahia")
    fonte = "google" if (api_key or "").strip() else "openstreetmap"
    pares = pares_de_endereco(ficha, config)
    rotas: list[dict[str, Any]] = []
    for chave, _rotulo, _saida, _chegada, _attr in TRECHOS:
        origem, destino = pares[chave]
        if not origem or not destino:
            faltou = "origem" if not origem else "destino"
            rotas.append(
                _rota_vazia(
                    chave,
                    origem,
                    destino,
                    f"Não há endereço de {faltou} para calcular {ROTULOS[chave]}.",
                    fuso,
                    fonte,
                )
            )
            continue
        try:
            rotas.append(
                calcular_trecho(chave, origem, destino, api_key or "", fuso, session=session)
            )
        except RotasError as exc:
            rotas.append(_rota_vazia(chave, origem, destino, str(exc), fuso, fonte))
    return rotas


def _hora_curta(valor: str | None) -> str:
    texto = (valor or "").strip()
    if not texto:
        return "—"
    return texto.split()[-1]


def _num(valor: float | None, casas: int = 1) -> str:
    if valor is None:
        return "—"
    return f"{valor:.{casas}f}".replace(".", ",")


def _status_trecho(
    km_bdv: float | None,
    km_mapa: float | None,
    minutos_bdv: float | None,
    minutos_mapa: float | None,
    config: dict[str, Any],
    erro: str | None,
) -> str:
    if erro or km_mapa is None:
        return "❌ Endereço não localizado" if erro else "⚠️ Divergente"
    menos = float(config.get("tolerancia_km_menos", 0.5))
    mais = float(config.get("tolerancia_km_mais", 0.0))
    tolerancia_min = float(config.get("tolerancia_minutos_mais", 0))
    km_ok = km_bdv is not None and dentro_da_tolerancia(km_bdv, km_mapa, menos, mais)
    tempo_ok = minutos_bdv is None or minutos_mapa is None or minutos_bdv <= minutos_mapa + tolerancia_min + 1e-9
    if km_bdv is None:
        return "⚠️ Divergente"
    if not km_ok:
        return "❌ Fora da tolerância"
    if not tempo_ok:
        return "⚠️ Divergente"
    return "✅ Batendo"


def montar_panorama(
    ficha: dict[str, Any],
    rotas: list[dict[str, Any]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    """Quadro trecho a trecho, mais a linha de total."""

    ficha_tipada = ficha_de_dict(ficha)
    rotas_tipadas = rotas_de_lista(rotas)
    por_trecho = {item.get("trecho"): item for item in rotas}
    linhas: list[dict[str, Any]] = []
    soma_km_bdv = 0.0
    soma_km_mapa = 0.0
    soma_min_bdv = 0.0
    soma_min_mapa = 0.0
    tem_km_bdv = tem_km_mapa = tem_min_bdv = tem_min_mapa = False
    for chave, _rotulo, saida_nome, chegada_nome, _attr in TRECHOS:
        saida = getattr(ficha_tipada, saida_nome)
        chegada = getattr(ficha_tipada, chegada_nome)
        km_bdv = None
        if saida.km is not None and chegada.km is not None:
            km_bdv = round(chegada.km - saida.km, 3)
        minutos_bdv = minutos_entre(saida.horario, chegada.horario)
        calculo = calculo_do_trecho(rotas_tipadas, chave)
        km_mapa = km_maps(calculo)
        minutos_mapa = minutos_maps(calculo)
        bruto = por_trecho.get(chave) or {}
        origem = bruto.get("origem") or ""
        destino = bruto.get("destino") or ""
        erro = bruto.get("erro")
        if km_bdv is not None:
            soma_km_bdv += km_bdv
            tem_km_bdv = True
        if km_mapa is not None:
            soma_km_mapa += km_mapa
            tem_km_mapa = True
        if minutos_bdv is not None and minutos_bdv >= 0:
            soma_min_bdv += minutos_bdv
            tem_min_bdv = True
        if minutos_mapa is not None:
            soma_min_mapa += minutos_mapa
            tem_min_mapa = True
        dif_km = None if km_bdv is None or km_mapa is None else round(km_bdv - km_mapa, 3)
        dif_min = None if minutos_bdv is None or minutos_mapa is None else round(minutos_bdv - minutos_mapa, 1)
        dif_pct = None
        if dif_km is not None and km_mapa:
            dif_pct = round(dif_km / km_mapa * 100, 1)
        linhas.append(
            {
                "Trecho": ROTULOS[chave],
                "Endereços": f"{origem} → {destino}".strip(" →"),
                "Horário no BDV": f"{_hora_curta(saida.horario)} → {_hora_curta(chegada.horario)}",
                "Tempo no BDV (min)": _num(minutos_bdv, 0) if minutos_bdv is not None else "—",
                "Tempo no mapa (min)": _num(minutos_mapa, 0) if minutos_mapa is not None else "—",
                "Diferença (min)": _num(dif_min, 0) if dif_min is not None else "—",
                "KM no BDV": _num(km_bdv),
                "KM no mapa": _num(km_mapa),
                "Diferença (KM)": _num(dif_km),
                "Diferença (%)": "—" if dif_pct is None else f"{dif_pct:.1f}".replace(".", ",") + "%",
                "Status": _status_trecho(km_bdv, km_mapa, minutos_bdv, minutos_mapa, config, erro),
                "Mapa": link_google_maps(origem, destino) if origem and destino else "",
                "erro": erro,
                "trecho": chave,
            }
        )
    pior = _pior_status(linha["Status"] for linha in linhas)
    dif_km_total = round(soma_km_bdv - soma_km_mapa, 3) if tem_km_bdv and tem_km_mapa else None
    dif_min_total = round(soma_min_bdv - soma_min_mapa, 1) if tem_min_bdv and tem_min_mapa else None
    dif_pct_total = None
    if dif_km_total is not None and soma_km_mapa:
        dif_pct_total = round(dif_km_total / soma_km_mapa * 100, 1)
    linhas.append(
        {
            "Trecho": "Total",
            "Endereços": "",
            "Horário no BDV": "",
            "Tempo no BDV (min)": _num(soma_min_bdv, 0) if tem_min_bdv else "—",
            "Tempo no mapa (min)": _num(soma_min_mapa, 0) if tem_min_mapa else "—",
            "Diferença (min)": _num(dif_min_total, 0) if dif_min_total is not None else "—",
            "KM no BDV": _num(soma_km_bdv) if tem_km_bdv else "—",
            "KM no mapa": _num(soma_km_mapa) if tem_km_mapa else "—",
            "Diferença (KM)": _num(dif_km_total) if dif_km_total is not None else "—",
            "Diferença (%)": "—" if dif_pct_total is None else f"{dif_pct_total:.1f}".replace(".", ",") + "%",
            "Status": pior,
            "Mapa": "",
            "erro": None,
            "trecho": "total",
        }
    )
    return linhas


def _pior_status(status: Any) -> str:
    textos = [str(item) for item in status]
    if any(item.startswith("❌ Fora") for item in textos):
        return "❌ Fora da tolerância"
    if any(item.startswith("❌") or item.startswith("⚠️") for item in textos):
        return "⚠️ Divergente"
    return "✅ Batendo"


def auditar_ficha_completa(
    ficha: dict[str, Any],
    config: dict[str, Any],
    api_key: str = "",
    referencia: dict[str, Any] | None = None,
    session: Any | None = None,
) -> dict[str, Any]:
    """Calcula os três trechos, roda R1–R9 e monta o panorama."""

    rotas = calcular_tres_trechos(ficha, config, api_key, session=session)
    resultado = executar_auditoria(ficha, rotas, referencia, config)
    return {
        "rotas": rotas,
        "resultado": resultado,
        "panorama": montar_panorama(ficha, rotas, config),
    }
