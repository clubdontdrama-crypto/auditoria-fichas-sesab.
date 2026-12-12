"""Leitura do ``config.json`` e das variáveis de ambiente.

Segredos (chaves de API) nunca entram no ``config.json``. Eles vêm do
ambiente, de um arquivo ``.env`` local ou, na nuvem do Streamlit, de
``st.secrets``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
CAMINHO_CONFIG = RAIZ / "config.json"

# claude-sonnet-4-5 (e o snapshot 20250929) foi aposentado na API em 30/11/2026.
# claude-sonnet-4-6 segue ativo e lê PDF nativo e imagem.
MODELO_VISAO_PADRAO = "claude-sonnet-4-6"
MODELOS_VISAO_APOSENTADOS = frozenset(
    {
        "claude-sonnet-4-5",
        "claude-sonnet-4-5-20250929",
    }
)

# Valores usados quando o config.json não traz a chave.
# Tolerâncias padrão: 0,5 km a menos e 0 km a mais; permanência de 30 minutos.
PADRAO: dict[str, Any] = {
    "base_padrao": {
        "nome": "GAMA LAURO DE FREITAS",
        "endereco": "",
        "latitude": None,
        "longitude": None,
    },
    "permanencia_max_minutos": 30,
    "tolerancia_km_menos": 0.5,
    "tolerancia_km_mais": 0.0,
    "tolerancia_minutos_mais": 0,
    "retencao_arquivos_dias": 90,
    "modelo_visao": MODELO_VISAO_PADRAO,
    "anthropic_max_tokens": 8000,
    "visao_max_paginas": 4,
    "visao_largura_max_px": 1568,
    "fuso_horario": "America/Bahia",
    "titulo_sistema": "Auditoria de Fichas de Remoção — SESAB",
    "pbkdf2_iteracoes": 600_000,
}


def carregar_dotenv(caminho: Path | None = None) -> None:
    """Lê um ``.env`` simples sem sobrescrever variáveis já definidas no sistema."""

    arquivo = caminho or (RAIZ / ".env")
    if not arquivo.is_file():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        texto = linha.strip()
        if not texto or texto.startswith("#") or "=" not in texto:
            continue
        chave, _, valor = texto.partition("=")
        chave = chave.strip()
        valor = valor.strip().strip('"').strip("'")
        if chave and chave not in os.environ:
            os.environ[chave] = valor


def _mesclar(destino: dict[str, Any], origem: dict[str, Any]) -> None:
    for chave, valor in origem.items():
        if isinstance(valor, dict) and isinstance(destino.get(chave), dict):
            _mesclar(destino[chave], valor)
        else:
            destino[chave] = valor


def carregar_config(caminho: Path | None = None) -> dict[str, Any]:
    """Devolve a configuração efetiva, com padrão preenchendo chaves ausentes."""

    carregar_dotenv()
    arquivo = caminho or CAMINHO_CONFIG
    dados: dict[str, Any] = {}
    if arquivo.is_file():
        carregado = json.loads(arquivo.read_text(encoding="utf-8"))
        if isinstance(carregado, dict):
            dados = carregado
    config: dict[str, Any] = json.loads(json.dumps(PADRAO))
    _mesclar(config, dados)
    modelo = os.environ.get("MODELO_VISAO", "").strip()
    if modelo:
        config["modelo_visao"] = modelo
    if str(config.get("modelo_visao") or "").strip() in MODELOS_VISAO_APOSENTADOS:
        config["modelo_visao"] = MODELO_VISAO_PADRAO
    return config


def salvar_config(config: dict[str, Any], caminho: Path | None = None) -> None:
    """Grava o config.json. Não inclua chaves de API neste dicionário."""

    arquivo = caminho or CAMINHO_CONFIG
    arquivo.write_text(
        json.dumps(config, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def diretorio_dados() -> Path:
    """Pasta do banco e dos arquivos enviados. Pode ser trocada por ``AUDITORIA_DATA_DIR``."""

    bruto = os.environ.get("AUDITORIA_DATA_DIR", "").strip()
    pasta = Path(bruto) if bruto else RAIZ / "data"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "arquivos").mkdir(parents=True, exist_ok=True)
    return pasta


def caminho_banco() -> Path:
    """Caminho do SQLite. Pode ser trocado por ``AUDITORIA_DB_PATH``."""

    bruto = os.environ.get("AUDITORIA_DB_PATH", "").strip()
    if bruto:
        caminho = Path(bruto)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        return caminho
    return diretorio_dados() / "auditoria.db"


def obter_segredo(nome: str) -> str:
    """Lê um segredo do ambiente ou dos secrets do Streamlit, sem registrar o valor."""

    carregar_dotenv()
    valor = os.environ.get(nome, "").strip()
    if valor:
        return valor
    try:
        import streamlit as st

        secrets = st.secrets
        if nome in secrets:
            return str(secrets[nome]).strip()
    except Exception:
        return ""
    return ""
