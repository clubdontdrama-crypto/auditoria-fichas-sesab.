"""Retenção e expurgo dos PDFs e imagens da ficha.

O registro da auditoria (necessário ao relatório) permanece. O que se apaga
é o arquivo enviado. O log desta operação não inclui dados do paciente.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

from src.db import listar_arquivos_expurgaveis, marcar_arquivo_expurgado
from src.tempo import agora

logger = logging.getLogger("auditoria.lgpd")


def expurgar_arquivos(
    retencao_dias: int,
    caminho_banco: Path,
    nome_fuso: str = "America/Bahia",
    instante: Any | None = None,
) -> dict[str, int]:
    """Apaga arquivos mais antigos que o prazo e marca a data do expurgo."""

    momento = instante or agora(nome_fuso)
    limite = momento - timedelta(days=int(retencao_dias))
    pendentes = listar_arquivos_expurgaveis(limite.isoformat(timespec="seconds"), caminho_banco)
    apagados = 0
    ja_ausentes = 0
    quando = momento.isoformat(timespec="seconds")
    for registro in pendentes:
        arquivo = Path(registro["caminho"])
        if arquivo.is_file():
            arquivo.unlink()
            apagados += 1
            _remover_pasta_vazia(arquivo.parent)
        else:
            ja_ausentes += 1
        marcar_arquivo_expurgado(registro["id"], quando, caminho_banco)
    logger.info(
        "expurgo arquivos=%s apagados=%s ausentes=%s retencao_dias=%s",
        len(pendentes),
        apagados,
        ja_ausentes,
        retencao_dias,
    )
    return {
        "expurgados": len(pendentes),
        "arquivos_apagados": apagados,
        "ja_ausentes": ja_ausentes,
    }


def _remover_pasta_vazia(pasta: Path) -> None:
    try:
        pasta.rmdir()
    except OSError:
        return


def expurgo_se_vencido(retencao_dias: int, caminho_banco: Path, pasta_dados: Path, nome_fuso: str) -> dict[str, int] | None:
    """Roda o expurgo no máximo uma vez por dia, usando um carimbo na pasta de dados."""

    carimbo = pasta_dados / ".ultimo_expurgo"
    hoje = agora(nome_fuso).date().isoformat()
    if carimbo.is_file() and carimbo.read_text(encoding="utf-8").strip() == hoje:
        return None
    resultado = expurgar_arquivos(retencao_dias, caminho_banco, nome_fuso)
    carimbo.write_text(hoje, encoding="utf-8")
    return resultado


def gravar_upload(pasta_dados: Path, auditoria_id: int, nome: str, conteudo: bytes) -> Path:
    """Grava o arquivo enviado em uma pasta da auditoria, sem aceitar caminho externo."""

    pasta = pasta_dados / "arquivos" / str(auditoria_id)
    pasta.mkdir(parents=True, exist_ok=True)
    nome_seguro = Path(nome).name or "arquivo"
    destino = pasta / nome_seguro
    if destino.exists():
        destino = pasta / f"{destino.stem}_{auditoria_id}{destino.suffix}"
    destino.write_bytes(conteudo)
    return destino
