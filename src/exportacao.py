"""Exportação do relatório em CSV (Excel brasileiro), XLSX e PDF.

Os três formatos saem dos mesmos dados filtrados. Texto que começa com
``=`` recebe apóstrofo para não virar fórmula.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from src.config import RAIZ
from src.relatorios import agregar, rotulo_status
from src.texto import celula_segura

FONTE = RAIZ / "assets" / "fonts" / "DejaVuSans.ttf"
FONTE_NEGRITO = RAIZ / "assets" / "fonts" / "DejaVuSans-Bold.ttf"

COLUNAS = (
    "data_hora",
    "tarm",
    "viatura",
    "equipe",
    "paciente",
    "arquivo",
    "status",
    "regra",
    "trecho",
    "campo",
    "problema",
    "correcao",
)


class ExportacaoError(RuntimeError):
    """Falha ao gerar um arquivo de saída."""


def linhas_detalhe(auditorias: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Uma linha por apontamento. Ficha aprovada aparece uma vez, sem regra."""

    linhas = []
    for item in auditorias:
        base = {
            "data_hora": item.get("criado_em") or "",
            "tarm": item.get("tarm_nome") or "",
            "viatura": item.get("viatura") or "",
            "equipe": item.get("equipe") or "",
            "paciente": item.get("paciente") or "",
            "arquivo": item.get("nome_arquivo") or "",
            "status": rotulo_status(item.get("status") or ""),
        }
        erros = item.get("erros") or []
        if not erros:
            linhas.append({**base, "regra": "", "trecho": "", "campo": "", "problema": "", "correcao": ""})
            continue
        for erro in erros:
            linhas.append(
                {
                    **base,
                    "regra": erro.get("regra") or "",
                    "trecho": erro.get("trecho") or "",
                    "campo": erro.get("campo") or "",
                    "problema": erro.get("problema") or "",
                    "correcao": erro.get("correcao") or "",
                }
            )
    return linhas


def gerar_csv(auditorias: list[dict[str, Any]]) -> bytes:
    """CSV com separador ``;`` e BOM, para abrir direto no Excel em português."""

    buffer = io.StringIO()
    escritor = csv.DictWriter(buffer, fieldnames=COLUNAS, delimiter=";", lineterminator="\n")
    escritor.writeheader()
    for linha in linhas_detalhe(auditorias):
        escritor.writerow({chave: celula_segura(linha[chave]) for chave in COLUNAS})
    return buffer.getvalue().encode("utf-8-sig")


def _preencher_cabecalho(planilha: Any, colunas: list[str]) -> None:
    preenchimento = PatternFill("solid", fgColor="0B6E4F")
    fonte = Font(color="FFFFFF", bold=True)
    for coluna, nome in enumerate(colunas, start=1):
        celula = planilha.cell(1, coluna, nome)
        celula.fill = preenchimento
        celula.font = fonte


def gerar_xlsx(auditorias: list[dict[str, Any]], agregado: dict[str, Any] | None = None) -> bytes:
    """Planilha com resumo, evolução, erros por regra e o detalhamento."""

    resumo = agregado or agregar(auditorias)
    livro = Workbook()
    aba = livro.active
    aba.title = "Resumo"
    aba.append(["Indicador", "Valor"])
    aba.append(["Fichas auditadas", resumo["total"]])
    aba.append(["Com glosa potencial", resumo["com_erro"]])
    aba.append(["Aprovadas", resumo["aprovadas"]])
    aba.append(["Percentual com erro", resumo["percentual_erro"]])
    aba.append([])
    aba.append(["Destaque", resumo["destaque"]])
    _preencher_cabecalho(aba, ["Indicador", "Valor"])

    regras = livro.create_sheet("Por regra")
    regras.append(["Regra", "Apontamentos"])
    for regra, quantidade in resumo["por_regra"].items():
        regras.append([regra, quantidade])
    _preencher_cabecalho(regras, ["Regra", "Apontamentos"])

    evolucao = livro.create_sheet("Evolucao")
    evolucao.append(["Mes", "Total", "Com glosa", "Percentual"])
    for item in resumo["evolucao"]:
        evolucao.append([item["mes"], item["total"], item["com_erro"], item["percentual"]])
    _preencher_cabecalho(evolucao, ["Mes", "Total", "Com glosa", "Percentual"])

    detalhes = livro.create_sheet("Detalhes")
    detalhes.append(list(COLUNAS))
    for linha in linhas_detalhe(auditorias):
        detalhes.append([celula_segura(linha[coluna]) for coluna in COLUNAS])
    _preencher_cabecalho(detalhes, list(COLUNAS))
    for planilha in (aba, regras, evolucao, detalhes):
        planilha.freeze_panes = "A2"
        for coluna in planilha.columns:
            letra = coluna[0].column_letter
            planilha.column_dimensions[letra].width = 22

    buffer = io.BytesIO()
    livro.save(buffer)
    return buffer.getvalue()


def _pdf() -> Any:
    if not FONTE.is_file() or not FONTE_NEGRITO.is_file():
        raise ExportacaoError("Fontes DejaVu não encontradas em assets/fonts.")
    from fpdf import FPDF

    class Relatorio(FPDF):
        def footer(self) -> None:
            self.set_y(-15)
            self.set_font("DejaVu", size=8)
            self.cell(0, 8, f"Página {self.page_no()} — uso interno, dados de paciente", align="C")

    pdf = Relatorio()
    pdf.add_font("DejaVu", "", str(FONTE))
    pdf.add_font("DejaVu", "B", str(FONTE_NEGRITO))
    pdf.set_auto_page_break(auto=True, margin=15)
    return pdf


def _paragrafo(pdf: Any, texto: str, negrito: bool = False, tamanho: int = 11) -> None:
    pdf.set_font("DejaVu", "B" if negrito else "", tamanho)
    pdf.multi_cell(pdf.epw, 6, texto)
    pdf.ln(1)


def gerar_pdf(auditorias: list[dict[str, Any]], agregado: dict[str, Any] | None = None, subtitulo: str = "") -> bytes:
    """Relatório mensal em PDF, com indicadores e a lista de apontamentos."""

    resumo = agregado or agregar(auditorias)
    pdf = _pdf()
    pdf.add_page()
    _paragrafo(pdf, "Relatório de auditoria de fichas de remoção — SESAB", negrito=True, tamanho=14)
    if subtitulo:
        _paragrafo(pdf, subtitulo, tamanho=10)
    _paragrafo(
        pdf,
        f"Fichas auditadas: {resumo['total']}. "
        f"Com glosa potencial: {resumo['com_erro']} ({resumo['percentual_erro']}%). "
        f"Aprovadas: {resumo['aprovadas']}.",
    )
    _paragrafo(pdf, resumo["destaque"])
    if resumo["por_regra"]:
        _paragrafo(pdf, "Apontamentos por regra", negrito=True)
        for regra, quantidade in resumo["por_regra"].items():
            _paragrafo(pdf, f"{regra}: {quantidade}", tamanho=10)
    if resumo["evolucao"]:
        _paragrafo(pdf, "Evolução mês a mês", negrito=True)
        for item in resumo["evolucao"]:
            _paragrafo(
                pdf,
                f"{item['mes']}: {item['total']} fichas, {item['com_erro']} com erro ({item['percentual']}%).",
                tamanho=10,
            )
    _paragrafo(pdf, "Detalhamento", negrito=True)
    if not auditorias:
        _paragrafo(pdf, "Nenhuma ficha no filtro.")
    for item in auditorias:
        _paragrafo(
            pdf,
            f"{item.get('criado_em', '')} — {rotulo_status(item.get('status', ''))} — "
            f"TARM {item.get('tarm_nome', '')} — {item.get('viatura') or 'sem viatura'} — "
            f"paciente {item.get('paciente') or 'não informado'}",
            negrito=True,
            tamanho=10,
        )
        erros = item.get("erros") or []
        if not erros:
            _paragrafo(pdf, "Sem apontamentos.", tamanho=9)
            continue
        for erro in erros:
            _paragrafo(
                pdf,
                f"{erro.get('regra')} | {erro.get('trecho')} | {erro.get('campo')}\n"
                f"Problema: {erro.get('problema')}\n"
                f"O que corrigir: {erro.get('correcao')}",
                tamanho=9,
            )
    return bytes(pdf.output())


def gerar_pdf_parecer(auditoria: dict[str, Any]) -> bytes:
    """Parecer de uma ficha, para o TARM anexar ao processo de faturamento."""

    return gerar_pdf([auditoria], subtitulo="Parecer individual da ficha auditada")


def salvar_bytes(conteudo: bytes, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(conteudo)
    return destino
