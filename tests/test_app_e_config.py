"""O painel importa e o config.json publicado tem os padrões documentados."""

from __future__ import annotations

import json

import app
from src.config import RAIZ, carregar_config


def test_app_expoe_main():
    assert callable(app.main)


def test_config_publicado():
    dados = json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))
    assert dados["base_padrao"]["nome"] == "GAMA LAURO DE FREITAS"
    assert dados["permanencia_max_minutos"] == 30
    assert dados["tolerancia_km_menos"] == 0.5
    assert dados["tolerancia_km_mais"] == 0.0
    assert dados["tolerancia_minutos_mais"] == 0
    assert dados["retencao_arquivos_dias"] == 90
    assert dados["pbkdf2_iteracoes"] == 600000
    assert dados["modelo_visao"] == "claude-sonnet-4-6"
    assert dados["modelo_gemini"] == "gemini-flash-latest"
    assert dados["provedor_visao"] == ""
    assert "ANTHROPIC" not in json.dumps(dados)
    efetivo = carregar_config()
    assert efetivo["base_padrao"]["nome"] == "GAMA LAURO DE FREITAS"
