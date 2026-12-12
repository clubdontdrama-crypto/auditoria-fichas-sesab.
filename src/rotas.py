"""Rotas do Google, do OpenStreetMap/OSRM e o modo manual de KM/minutos.

Com ``GOOGLE_MAPS_API_KEY``, cada trecho é uma consulta ``computeRoutes``
com ``TRAFFIC_AWARE`` e rotas alternativas. Sem a chave, o mesmo botão
geocodifica no Nominatim e roteia no OSRM público, sem trânsito em tempo
real. O horário de partida do Google é "agora": a API não guarda o
trânsito histórico do horário do BDV. Para aquele trânsito, o TARM usa o
modo manual com os números que viu no Google Maps.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from urllib.parse import quote

import requests

from src.tempo import agora_iso
from src.texto import normalizar_comparacao
from src.visao import sanitizar_mensagem

URL_ROTAS = "https://routes.googleapis.com/directions/v2:computeRoutes"
URL_AUTOCOMPLETE = "https://places.googleapis.com/v1/places:autocomplete"
URL_PLACE = "https://places.googleapis.com/v1/places/"
URL_NOMINATIM = "https://nominatim.openstreetmap.org/search"
URL_OSRM = "https://router.project-osrm.org/route/v1/driving"
USER_AGENT_OSM = "AuditoriaFichasSESAB/1.0"
# Rua das Pitangueiras, Jardim Aeroporto, Lauro de Freitas, junto ao Delfin / Estrada do Coco.
# O config.json (base_padrao) substitui este par quando latitude e longitude estão preenchidas.
COORDENADA_GAMA_LAURO = (-12.8935, -38.327)
ENDERECO_GAMA_LAURO = (
    "Delfin Complexo Médico - Rua das Pitangueiras - Jardim Aeroporto, Lauro de Freitas - Bahia"
)
_CACHE_GEO: dict[str, tuple[float, float]] = {}

_COORD = re.compile(r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")


class RotasError(RuntimeError):
    """Falha de rota com mensagem já limpa de chaves."""


def rotulo_botao_rota(api_key: str) -> str:
    """Com chave do Google, o botão deixa explícito o provedor pago."""

    if (api_key or "").strip():
        return "Calcular com o Google"
    return "Calcular rota (gratuito)"


def limpar_cache_geocodificacao() -> None:
    """Esvazia o cache do Nominatim. Os testes usam isto entre casos."""

    _CACHE_GEO.clear()


def link_google_maps(origem: str, destino: str) -> str:
    """Link para o TARM abrir o trecho no Maps e copiar KM e minutos no modo manual."""

    return (
        "https://www.google.com/maps/dir/?api=1"
        f"&origin={quote(origem)}&destination={quote(destino)}&travelmode=driving"
    )


def parse_coordenadas(texto: str | None) -> tuple[float, float] | None:
    """Aceita ``lat,lng``. Fora do intervalo geográfico, devolve None."""

    if not texto:
        return None
    correspondencia = _COORD.match(texto)
    if not correspondencia:
        return None
    lat = float(correspondencia.group(1))
    lng = float(correspondencia.group(2))
    if not -90 <= lat <= 90 or not -180 <= lng <= 180:
        return None
    return lat, lng


def montar_waypoint(texto: str | None, latitude: float | None = None, longitude: float | None = None) -> dict[str, Any]:
    """Monta origem ou destino para a Routes API, por coordenada ou endereço."""

    if latitude is not None and longitude is not None:
        return {"location": {"latLng": {"latitude": latitude, "longitude": longitude}}}
    coordenadas = parse_coordenadas(texto)
    if coordenadas:
        lat, lng = coordenadas
        return {"location": {"latLng": {"latitude": lat, "longitude": lng}}}
    endereco = (texto or "").strip()
    if not endereco:
        raise RotasError("Informe o endereço ou as coordenadas do ponto.")
    return {"address": endereco}


def _km_de_metros(metros: int | float) -> float:
    return float((Decimal(str(metros)) / Decimal(1000)).quantize(Decimal("0.001")))


def _minutos_de_duracao(duracao: Any) -> float | None:
    if duracao is None:
        return None
    if isinstance(duracao, (int, float)) and not isinstance(duracao, bool):
        segundos = float(duracao)
    else:
        texto = str(duracao).strip().rstrip("s")
        try:
            segundos = float(texto)
        except ValueError:
            return None
    return float((Decimal(str(segundos)) / Decimal(60)).quantize(Decimal("0.1")))


def interpretar_resposta_rotas(payload: dict[str, Any], trecho: str, origem: str, destino: str, fuso: str) -> dict[str, Any]:
    """Converte a resposta do Google no formato salvo no banco.

    A rota de menor KM fica marcada como adotada. Se ela não for também a
    de menor tempo, a regra R5 pede justificativa.
    """

    brutas = payload.get("routes") if isinstance(payload, dict) else None
    if not isinstance(brutas, list) or not brutas:
        raise RotasError("O Google não devolveu rotas para este trecho. Confira os endereços ou use o modo manual.")
    opcoes = []
    for indice, rota in enumerate(brutas, start=1):
        if not isinstance(rota, dict):
            continue
        if rota.get("distanceMeters") is None:
            continue
        minutos = _minutos_de_duracao(rota.get("duration"))
        if minutos is None:
            continue
        opcoes.append(
            {
                "km": _km_de_metros(rota["distanceMeters"]),
                "minutos": minutos,
                "descricao": (rota.get("description") or f"Rota {indice}").strip(),
                "selecionada": False,
            }
        )
    if not opcoes:
        raise RotasError("A resposta do Google não trouxe KM e duração utilizáveis.")
    menor = min(opcoes, key=lambda item: (item["km"], item["minutos"]))
    menor["selecionada"] = True
    return {
        "trecho": trecho,
        "fonte": "google",
        "calculado_em": agora_iso(fuso),
        "origem": origem,
        "destino": destino,
        "erro": None,
        "opcoes": opcoes,
    }


def _km_uma_casa(metros: int | float) -> float:
    return float((Decimal(str(metros)) / Decimal(1000)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _minutos_inteiros(segundos: int | float) -> float:
    return float((Decimal(str(segundos)) / Decimal(60)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _eh_base_gama(texto: str) -> bool:
    nome = normalizar_comparacao(texto)
    if not nome:
        return False
    if nome in {"gama lauro de freitas", normalizar_comparacao(ENDERECO_GAMA_LAURO)}:
        return True
    if "pitangueiras" in nome and "lauro de freitas" in nome:
        return True
    if "delfin" in nome and "lauro de freitas" in nome:
        return True
    return False


def _coordenada_base(texto: str) -> tuple[float, float] | None:
    if not _eh_base_gama(texto):
        return None
    try:
        from src.config import carregar_config

        base = carregar_config().get("base_padrao") or {}
        lat = base.get("latitude")
        lng = base.get("longitude")
        if lat is not None and lng is not None:
            return float(lat), float(lng)
    except Exception:
        pass
    return COORDENADA_GAMA_LAURO


def _ja_cita_bahia(texto: str) -> bool:
    return "bahia" in normalizar_comparacao(texto)


def _nominatim(consulta: str, session: Any | None) -> tuple[float, float] | None:
    sessao = session or requests
    try:
        resposta = sessao.get(
            URL_NOMINATIM,
            params={"q": consulta, "format": "json", "limit": 1, "countrycodes": "br"},
            headers={"User-Agent": USER_AGENT_OSM},
            timeout=20,
        )
    except requests.Timeout as exc:
        raise RotasError(
            "A busca de endereço no OpenStreetMap demorou demais. Tente de novo ou cole lat,lng do Google Maps."
        ) from exc
    except requests.RequestException as exc:
        raise RotasError(
            "Não foi possível consultar o OpenStreetMap. Tente de novo ou cole lat,lng do Google Maps."
        ) from exc
    if getattr(resposta, "status_code", 200) >= 400:
        raise RotasError("O OpenStreetMap não respondeu à busca de endereço. Tente de novo ou cole lat,lng.")
    try:
        payload = resposta.json()
    except ValueError as exc:
        raise RotasError("O OpenStreetMap não devolveu um endereço utilizável.") from exc
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        return None
    try:
        return float(payload[0]["lat"]), float(payload[0]["lon"])
    except (KeyError, TypeError, ValueError):
        return None


def geocodificar(texto: str | None, session: Any | None = None) -> tuple[float, float]:
    """Coordenada direta, cache, Nominatim e, por último, a base cadastrada."""

    coordenadas = parse_coordenadas(texto)
    if coordenadas:
        return coordenadas
    consulta = (texto or "").strip()
    if not consulta:
        raise RotasError("Informe o endereço ou as coordenadas do ponto.")
    if _eh_base_gama(consulta):
        return _coordenada_base(consulta) or COORDENADA_GAMA_LAURO
    chave = normalizar_comparacao(consulta)
    guardado = _CACHE_GEO.get(chave)
    if guardado:
        return guardado
    achado = _nominatim(consulta, session)
    if achado is None and not _ja_cita_bahia(consulta):
        achado = _nominatim(f"{consulta}, Bahia, Brasil", session)
    if achado is None:
        achado = _coordenada_base(consulta)
    if achado is None:
        raise RotasError(
            f"Não foi possível localizar «{consulta}». "
            "Informe a rua e a cidade, ou cole lat,lng do Google Maps."
        )
    _CACHE_GEO[chave] = achado
    return achado


def interpretar_resposta_osrm(
    payload: dict[str, Any], trecho: str, origem: str, destino: str, fuso: str
) -> dict[str, Any]:
    """A primeira rota do OSRM é a principal. A segunda, se vier, é a alternativa."""

    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        raise RotasError(
            "O OpenStreetMap não encontrou uma rota de carro para este trecho. "
            "Confira os endereços ou use o modo manual."
        )
    brutas = payload.get("routes")
    if not isinstance(brutas, list) or not brutas:
        raise RotasError(
            "O OpenStreetMap não encontrou uma rota de carro para este trecho. "
            "Confira os endereços ou use o modo manual."
        )
    opcoes = []
    for indice, rota in enumerate(brutas, start=1):
        if not isinstance(rota, dict) or rota.get("distance") is None or rota.get("duration") is None:
            continue
        opcoes.append(
            {
                "km": _km_uma_casa(rota["distance"]),
                "minutos": _minutos_inteiros(rota["duration"]),
                "descricao": "Rota principal" if indice == 1 else f"Rota alternativa {indice - 1}",
                "selecionada": indice == 1,
            }
        )
    if not opcoes:
        raise RotasError("A resposta do OpenStreetMap não trouxe KM e duração utilizáveis.")
    return {
        "trecho": trecho,
        "fonte": "openstreetmap",
        "calculado_em": agora_iso(fuso),
        "origem": origem,
        "destino": destino,
        "erro": None,
        "opcoes": opcoes,
    }


def _resolver_ponto(
    texto: str,
    lat: float | None,
    lng: float | None,
    session: Any | None,
    qual: str,
) -> tuple[float, float]:
    if lat is not None and lng is not None:
        return float(lat), float(lng)
    try:
        return geocodificar(texto, session=session)
    except RotasError as exc:
        visivel = (texto or "").strip() or "vazio"
        raise RotasError(f"{qual} «{visivel}»: {exc}") from exc


def _formatar_coord(valor: float) -> str:
    return f"{float(valor):.6f}"


def calcular_trecho_osm(
    trecho: str,
    origem_texto: str,
    destino_texto: str,
    fuso: str = "America/Bahia",
    origem_lat: float | None = None,
    origem_lng: float | None = None,
    destino_lat: float | None = None,
    destino_lng: float | None = None,
    session: Any | None = None,
) -> dict[str, Any]:
    """Geocodifica no Nominatim e pede a rota de carro ao OSRM público."""

    lat1, lon1 = _resolver_ponto(origem_texto, origem_lat, origem_lng, session, "Origem")
    lat2, lon2 = _resolver_ponto(destino_texto, destino_lat, destino_lng, session, "Destino")
    url = (
        f"{URL_OSRM}/{_formatar_coord(lon1)},{_formatar_coord(lat1)};"
        f"{_formatar_coord(lon2)},{_formatar_coord(lat2)}"
        "?overview=false&alternatives=true"
    )
    sessao = session or requests
    try:
        resposta = sessao.get(url, headers={"User-Agent": USER_AGENT_OSM}, timeout=30)
    except requests.Timeout as exc:
        raise RotasError(
            "O cálculo gratuito da rota demorou demais. Tente de novo ou use o modo manual."
        ) from exc
    except requests.RequestException as exc:
        raise RotasError(
            "Não foi possível calcular a rota gratuita (OpenStreetMap). Tente de novo ou use o modo manual."
        ) from exc
    if getattr(resposta, "status_code", 200) >= 400:
        raise RotasError(
            "O OpenStreetMap não calculou esta rota. Confira os endereços ou use o modo manual."
        )
    try:
        payload = resposta.json()
    except ValueError as exc:
        raise RotasError("O OpenStreetMap não devolveu a rota em JSON.") from exc
    return interpretar_resposta_osrm(payload, trecho, origem_texto, destino_texto, fuso)


def calcular_trecho(
    trecho: str,
    origem_texto: str,
    destino_texto: str,
    api_key: str,
    fuso: str = "America/Bahia",
    origem_lat: float | None = None,
    origem_lng: float | None = None,
    destino_lat: float | None = None,
    destino_lng: float | None = None,
    session: Any | None = None,
) -> dict[str, Any]:
    """Google Routes se houver chave. Sem chave, OpenStreetMap/OSRM."""

    if (api_key or "").strip():
        return _calcular_trecho_google(
            trecho,
            origem_texto,
            destino_texto,
            api_key,
            fuso,
            origem_lat,
            origem_lng,
            destino_lat,
            destino_lng,
            session,
        )
    return calcular_trecho_osm(
        trecho,
        origem_texto,
        destino_texto,
        fuso,
        origem_lat,
        origem_lng,
        destino_lat,
        destino_lng,
        session,
    )


def _calcular_trecho_google(
    trecho: str,
    origem_texto: str,
    destino_texto: str,
    api_key: str,
    fuso: str = "America/Bahia",
    origem_lat: float | None = None,
    origem_lng: float | None = None,
    destino_lat: float | None = None,
    destino_lng: float | None = None,
    session: Any | None = None,
) -> dict[str, Any]:
    """Uma consulta ``computeRoutes`` para um dos três trechos."""

    if not api_key:
        raise RotasError("A variável GOOGLE_MAPS_API_KEY não está configurada. Use o modo manual.")
    try:
        origem = montar_waypoint(origem_texto, origem_lat, origem_lng)
        destino = montar_waypoint(destino_texto, destino_lat, destino_lng)
    except RotasError:
        raise
    partida = datetime.now(timezone.utc) + timedelta(minutes=2)
    corpo = {
        "origin": origem,
        "destination": destino,
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
        "computeAlternativeRoutes": True,
        "languageCode": "pt-BR",
        "units": "METRIC",
        "departureTime": partida.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    sessao = session or requests
    try:
        resposta = sessao.post(
            URL_ROTAS,
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": "routes.distanceMeters,routes.duration,routes.description",
            },
            json=corpo,
            timeout=30,
        )
    except requests.RequestException as exc:
        raise RotasError("Não foi possível contactar a API de rotas. Use o modo manual.") from exc
    if resposta.status_code >= 400:
        raise RotasError(sanitizar_mensagem(getattr(resposta, "text", "") or "erro na API de rotas"))
    try:
        payload = resposta.json()
    except ValueError as exc:
        raise RotasError("A API de rotas não devolveu JSON.") from exc
    if isinstance(payload, dict) and payload.get("error"):
        mensagem = payload["error"].get("message") if isinstance(payload["error"], dict) else str(payload["error"])
        raise RotasError(sanitizar_mensagem(mensagem))
    return interpretar_resposta_rotas(payload, trecho, origem_texto, destino_texto, fuso)


def sugerir_enderecos(consulta: str, api_key: str, session: Any | None = None) -> list[dict[str, str]]:
    """Autocomplete do Places restrito ao Brasil. Devolve descrição e place_id."""

    texto = (consulta or "").strip()
    if len(texto) < 3:
        return []
    if not api_key:
        raise RotasError("A variável GOOGLE_MAPS_API_KEY não está configurada.")
    sessao = session or requests
    try:
        resposta = sessao.post(
            URL_AUTOCOMPLETE,
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": "suggestions.placePrediction.placeId,suggestions.placePrediction.text",
            },
            json={"input": texto, "languageCode": "pt-BR", "includedRegionCodes": ["br"]},
            timeout=20,
        )
    except requests.RequestException as exc:
        raise RotasError("Não foi possível buscar endereços. Digite o endereço ou as coordenadas.") from exc
    if resposta.status_code >= 400:
        raise RotasError(sanitizar_mensagem(getattr(resposta, "text", "") or "erro no autocomplete"))
    payload = resposta.json()
    sugestoes = []
    for item in payload.get("suggestions") or []:
        previsao = item.get("placePrediction") if isinstance(item, dict) else None
        if not isinstance(previsao, dict):
            continue
        descricao = ""
        texto_obj = previsao.get("text")
        if isinstance(texto_obj, dict):
            descricao = texto_obj.get("text") or ""
        elif isinstance(texto_obj, str):
            descricao = texto_obj
        place_id = previsao.get("placeId") or ""
        if descricao and place_id:
            sugestoes.append({"descricao": descricao, "place_id": place_id})
    return sugestoes


def detalhar_endereco(place_id: str, api_key: str, session: Any | None = None) -> dict[str, Any]:
    """Busca endereço formatado e coordenadas de um place_id."""

    if not place_id or not api_key:
        raise RotasError("Não há endereço selecionado para detalhar.")
    sessao = session or requests
    try:
        resposta = sessao.get(
            URL_PLACE + quote(place_id, safe=""),
            headers={
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": "formattedAddress,location",
            },
            timeout=20,
        )
    except requests.RequestException as exc:
        raise RotasError("Não foi possível obter o endereço selecionado.") from exc
    if resposta.status_code >= 400:
        raise RotasError(sanitizar_mensagem(getattr(resposta, "text", "") or "erro ao detalhar endereço"))
    payload = resposta.json()
    local = payload.get("location") if isinstance(payload, dict) else None
    return {
        "endereco": (payload.get("formattedAddress") if isinstance(payload, dict) else "") or "",
        "latitude": local.get("latitude") if isinstance(local, dict) else None,
        "longitude": local.get("longitude") if isinstance(local, dict) else None,
    }


def rota_manual(
    trecho: str,
    km: float,
    minutos: float,
    descricao: str,
    origem: str,
    destino: str,
    fuso: str,
    km_alternativa: float | None = None,
    minutos_alternativa: float | None = None,
    descricao_alternativa: str | None = None,
) -> dict[str, Any]:
    """Monta o trecho com os números que o TARM leu no Google Maps."""

    if km < 0 or minutos < 0:
        raise RotasError("KM e minutos da rota não podem ser negativos.")
    opcoes = [
        {
            "km": km,
            "minutos": minutos,
            "descricao": (descricao or "Rota informada pelo TARM").strip(),
            "selecionada": True,
        }
    ]
    if km_alternativa is not None or minutos_alternativa is not None:
        if km_alternativa is None or minutos_alternativa is None:
            raise RotasError("Informe KM e minutos da alternativa, ou deixe os dois vazios.")
        if km_alternativa < 0 or minutos_alternativa < 0:
            raise RotasError("KM e minutos da alternativa não podem ser negativos.")
        opcoes.append(
            {
                "km": km_alternativa,
                "minutos": minutos_alternativa,
                "descricao": (descricao_alternativa or "Alternativa informada pelo TARM").strip(),
                "selecionada": False,
            }
        )
    return {
        "trecho": trecho,
        "fonte": "manual",
        "calculado_em": agora_iso(fuso),
        "origem": origem,
        "destino": destino,
        "erro": None,
        "opcoes": opcoes,
    }
