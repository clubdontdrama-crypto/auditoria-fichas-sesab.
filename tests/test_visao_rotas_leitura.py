"""Visão, rotas, leitura local e PDF de exemplo, sem rede."""

from __future__ import annotations

import json

import pdfplumber

from src.exemplos import carregar_pacote, pacote_para_auditoria
from src.exemplos_pdf import gerar_pdf_exemplo
from src.leitura_local import ficha_para_linhas, ler_texto_local, linhas_para_ficha
from src.modelos import ficha_vazia
from src.rotas import (
    calcular_trecho,
    interpretar_resposta_rotas,
    link_google_maps,
    montar_waypoint,
    parse_coordenadas,
    rota_manual,
)
from src.visao import extrair_json, normalizar_ficha, sanitizar_mensagem
from tests.fabrica import resultado


class _Resposta:
    def __init__(self, status, payload=None, texto=""):
        self.status_code = status
        self._payload = payload or {}
        self.text = texto

    def json(self):
        return self._payload


class _Sessao:
    def __init__(self, resposta):
        self.resposta = resposta
        self.chamadas = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.chamadas.append({"url": url, "headers": headers, "json": json})
        return self.resposta


def test_normalizar_nao_inventa_e_rejeita_tipo_errado():
    vazio = normalizar_ficha(ficha_vazia())
    assert vazio["paciente"] is None
    assert vazio["campos_incertos"] == []
    incompleto = normalizar_ficha({"idade": 67, "carimbo_medico_origem": {"legivel": "sim"}})
    assert incompleto["idade"] == "67"
    assert incompleto["paciente"] is None
    assert "paciente" in incompleto["campos_incertos"]
    assert incompleto["carimbo_medico_origem"]["legivel"] is None
    assert "carimbo_medico_origem.legivel" in incompleto["campos_incertos"]


def test_extrai_json_cercado_e_esconde_chave():
    bruto = extrair_json('```json\n{"paciente": null}\n```')
    assert bruto == {"paciente": None}
    texto = sanitizar_mensagem("falha sk-ant-abc123 e AIzaSyD-example1234567890")
    assert "sk-ant-abc123" not in texto
    assert "AIzaSyD-example1234567890" not in texto


def test_google_escolhe_menor_km_e_nao_vaza_chave():
    payload = {
        "routes": [
            {"distanceMeters": 15000, "duration": "1800s", "description": "longa"},
            {"distanceMeters": 10000, "duration": "1200s", "description": "curta"},
        ]
    }
    rota = interpretar_resposta_rotas(payload, "base_origem", "Base", "UPA", "America/Bahia")
    adotada = next(opcao for opcao in rota["opcoes"] if opcao["selecionada"])
    assert adotada["km"] == 10
    assert adotada["minutos"] == 20
    sessao = _Sessao(_Resposta(403, texto="API key AIzaSyD-example1234567890 rejected"))
    try:
        calcular_trecho("base_origem", "A", "B", "AIzaSyD-example1234567890", session=sessao)
        raise AssertionError("deveria falhar")
    except Exception as exc:
        assert "AIzaSyD-example1234567890" not in str(exc)
    corpo = sessao.chamadas[0]["json"]
    assert corpo["routingPreference"] == "TRAFFIC_AWARE"
    assert corpo["computeAlternativeRoutes"] is True
    assert "departureTime" in corpo


def test_coordenada_link_e_modo_manual():
    assert parse_coordenadas("-12.89, -38.32") == (-12.89, -38.32)
    assert parse_coordenadas("100, 10") is None
    assert montar_waypoint("-12.89, -38.32")["location"]["latLng"]["latitude"] == -12.89
    assert "travelmode=driving" in link_google_maps("Base", "UPA")
    manual = rota_manual("base_origem", 12, 20, "via principal", "A", "B", "America/Bahia", 10, 18, "alternativa")
    assert manual["opcoes"][0]["selecionada"] is True
    assert manual["opcoes"][1]["selecionada"] is False
    try:
        rota_manual("base_origem", 12, 20, "", "A", "B", "America/Bahia", 10, None)
        raise AssertionError("alternativa incompleta deveria falhar")
    except Exception as exc:
        assert "alternativa" in str(exc).lower()


def test_leitura_local_e_pdf_de_exemplo_roundtrip(tmp_path):
    pacote = carregar_pacote("ficha_correta.json")
    texto = ficha_para_linhas(pacote["ficha"])
    lido = linhas_para_ficha(texto)
    assert lido["paciente"] == pacote["ficha"]["paciente"]
    assert lido["bdv"]["saida_base"]["km"] == 10000
    assert lido["rasuras_sinalizadas"] is False
    assert lido["campos_incertos"] == []
    destino = tmp_path / "ficha_correta.pdf"
    gerar_pdf_exemplo(pacote, destino, "Exemplo")
    with pdfplumber.open(destino) as documento:
        extraido = "\n".join(pagina.extract_text() or "" for pagina in documento.pages)
    pacote_lido = ler_texto_local(extraido)
    ficha, rotas, referencia = pacote_para_auditoria(
        {"ficha": pacote_lido["ficha"], "rotas": pacote_lido["rotas"], "referencia": pacote_lido["referencia"]}
    )
    assert ficha["paciente"] == "Maria das Dores Souza"
    assert referencia["unidade_destino"] == "Hospital Sao Rafael"
    assert resultado({"ficha": ficha, "rotas": rotas, "referencia": referencia})["status"] == "aprovada"
    assert "Maria das Dores Souza" in extraido


def test_json_do_exemplo_e_valido():
    for nome in ("ficha_correta.json", "ficha_com_erros.json"):
        pacote = carregar_pacote(nome)
        json.dumps(pacote)
        assert "ficha" in pacote and "rotas" in pacote and "referencia" in pacote
