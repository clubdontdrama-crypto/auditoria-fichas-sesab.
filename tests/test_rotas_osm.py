"""OpenStreetMap/OSRM e a escolha entre Google e o modo gratuito, sem rede."""

from __future__ import annotations

import requests

from src.rotas import (
    COORDENADA_GAMA_LAURO,
    USER_AGENT_OSM,
    RotasError,
    calcular_trecho,
    geocodificar,
    interpretar_resposta_osrm,
    limpar_cache_geocodificacao,
    rotulo_botao_rota,
)


class _Resp:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload
        self.text = ""

    def json(self):
        return self._payload


class _Http:
    def __init__(self, gets=None, posts=None):
        self._gets = list(gets or [])
        self._posts = list(posts or [])
        self.gets = []
        self.posts = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.gets.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        if not self._gets:
            raise AssertionError(f"GET inesperado: {url}")
        item = self._gets.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def post(self, url, headers=None, json=None, timeout=None):
        self.posts.append({"url": url, "headers": headers, "json": json})
        if not self._posts:
            raise AssertionError(f"POST inesperado: {url}")
        item = self._posts.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def setup_function():
    limpar_cache_geocodificacao()


def test_coordenada_direta_nao_chama_nominatim():
    sessao = _Http()
    assert geocodificar("-12.89, -38.32", session=sessao) == (-12.89, -38.32)
    assert sessao.gets == []


def test_nominatim_bahia_e_cache():
    hit = _Resp(200, [{"lat": "-12.9700", "lon": "-38.5000"}])
    sessao = _Http(gets=[_Resp(200, []), hit])
    assert geocodificar("UPA de Cajazeiras", session=sessao) == (-12.97, -38.5)
    primeira, segunda = sessao.gets
    assert primeira["url"] == "https://nominatim.openstreetmap.org/search"
    assert primeira["params"]["format"] == "json"
    assert primeira["params"]["limit"] == 1
    assert primeira["params"]["countrycodes"] == "br"
    assert primeira["params"]["q"] == "UPA de Cajazeiras"
    assert primeira["headers"]["User-Agent"] == USER_AGENT_OSM
    assert segunda["params"]["q"] == "UPA de Cajazeiras, Bahia, Brasil"
    assert geocodificar("UPA de Cajazeiras", session=sessao) == (-12.97, -38.5)
    assert len(sessao.gets) == 2


def test_base_gama_usa_coordenada_da_rua_das_pitangueiras():
    from src.config import carregar_config
    from src.rotas import ENDERECO_GAMA_LAURO

    sessao = _Http()
    assert geocodificar("GAMA LAURO DE FREITAS", session=sessao) == COORDENADA_GAMA_LAURO
    assert geocodificar(ENDERECO_GAMA_LAURO, session=sessao) == COORDENADA_GAMA_LAURO
    assert sessao.gets == []
    base = carregar_config()["base_padrao"]
    assert base["endereco"] == ENDERECO_GAMA_LAURO
    assert base["latitude"] == -12.8935
    assert base["longitude"] == -38.327


def test_endereco_nao_encontrado_explica_o_ponto():
    sessao = _Http(gets=[_Resp(200, []), _Resp(200, [])])
    try:
        calcular_trecho("base_origem", "Rua Que Nao Existe 999", "-12.90, -38.32", "", session=sessao)
        raise AssertionError("deveria falhar")
    except RotasError as exc:
        texto = str(exc)
        assert "Origem" in texto
        assert "Rua Que Nao Existe 999" in texto
        assert "lat,lng" in texto


def test_osrm_rota_principal_e_alternativa():
    payload = {
        "code": "Ok",
        "routes": [
            {"distance": 12500, "duration": 1800},
            {"distance": 15000, "duration": 2100},
            {"distance": 12345, "duration": 90},
        ],
    }
    rota = interpretar_resposta_osrm(payload, "base_origem", "A", "B", "America/Bahia")
    assert rota["fonte"] == "openstreetmap"
    assert rota["opcoes"][0]["selecionada"] is True
    assert rota["opcoes"][0]["km"] == 12.5
    assert rota["opcoes"][0]["minutos"] == 30
    assert rota["opcoes"][1]["selecionada"] is False
    assert rota["opcoes"][1]["km"] == 15.0
    assert rota["opcoes"][1]["minutos"] == 35
    assert rota["opcoes"][2]["km"] == 12.3
    assert rota["opcoes"][2]["minutos"] == 2

    sessao = _Http(gets=[_Resp(200, {"code": "Ok", "routes": payload["routes"][:2]})])
    calculada = calcular_trecho(
        "origem_destino",
        "-12.90, -38.32",
        "-12.97, -38.51",
        "",
        session=sessao,
    )
    assert calculada["opcoes"][0]["km"] == 12.5
    assert calculada["opcoes"][1]["minutos"] == 35
    url = sessao.gets[0]["url"]
    assert url.startswith("https://router.project-osrm.org/route/v1/driving/")
    assert "-38.320000,-12.900000;-38.510000,-12.970000" in url
    assert "overview=false&alternatives=true" in url
    assert sessao.posts == []


def test_escolhe_google_quando_ha_chave_e_osm_quando_nao_ha():
    google = _Resp(
        200,
        {"routes": [{"distanceMeters": 10000, "duration": "1200s", "description": "curta"}]},
    )
    osrm = _Resp(200, {"code": "Ok", "routes": [{"distance": 8000, "duration": 600}]})
    com_chave = _Http(posts=[google])
    calcular_trecho("base_origem", "A", "B", "chave-google", session=com_chave)
    assert com_chave.posts and not com_chave.gets
    assert com_chave.posts[0]["json"]["routingPreference"] == "TRAFFIC_AWARE"
    assert rotulo_botao_rota("chave-google") == "Calcular com o Google"

    sem_chave = _Http(gets=[osrm])
    rota = calcular_trecho("base_origem", "-12.90, -38.32", "-12.97, -38.51", "", session=sem_chave)
    assert rota["fonte"] == "openstreetmap"
    assert rota["opcoes"][0]["km"] == 8.0
    assert rota["opcoes"][0]["minutos"] == 10
    assert sem_chave.gets and not sem_chave.posts
    assert rotulo_botao_rota("") == "Calcular rota (gratuito)"


def test_timeout_do_mapa_nao_derruba():
    sessao = _Http(gets=[requests.Timeout("lento")])
    try:
        geocodificar("Hospital Sao Rafael", session=sessao)
        raise AssertionError("deveria falhar")
    except RotasError as exc:
        assert "demorou" in str(exc).lower()
