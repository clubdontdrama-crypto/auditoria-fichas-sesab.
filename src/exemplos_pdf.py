"""Gera os PDFs de exemplo a partir do JSON, para testar o upload sem a API."""

from __future__ import annotations

import json
from pathlib import Path

from src.exportacao import FONTE, FONTE_NEGRITO, ExportacaoError
from src.leitura_local import ficha_para_linhas


def gerar_pdf_exemplo(pacote: dict, destino: Path, titulo: str) -> Path:
    """PDF textual com os rótulos da ficha e um bloco JSON para a leitura local."""

    if not FONTE.is_file() or not FONTE_NEGRITO.is_file():
        raise ExportacaoError("Fontes DejaVu não encontradas em assets/fonts.")
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_font("DejaVu", "", str(FONTE))
    pdf.add_font("DejaVu", "B", str(FONTE_NEGRITO))
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.set_margins(12, 12, 12)
    pdf.add_page()
    pdf.set_font("DejaVu", "B", 13)
    pdf.multi_cell(pdf.epw, 7, titulo)
    pdf.set_font("DejaVu", size=9)
    pdf.multi_cell(
        pdf.epw,
        5,
        "EXEMPLO FICTICIO para teste do sistema. Nao e ficha real de paciente.",
    )
    pdf.ln(1)
    pdf.set_font("DejaVu", size=8)
    for linha in ficha_para_linhas(pacote["ficha"]).splitlines():
        pdf.cell(pdf.epw, 4.5, linha, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("DejaVu", "B", 8)
    pdf.cell(pdf.epw, 5, "---DADOS---", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", size=7)
    bloco = json.dumps({"ficha": pacote["ficha"], "referencia": pacote.get("referencia"), "rotas": pacote.get("rotas") or []}, ensure_ascii=False, indent=2)
    for linha in bloco.splitlines():
        pdf.cell(pdf.epw, 3.6, linha, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "B", 8)
    pdf.cell(pdf.epw, 5, "---FIM---", new_x="LMARGIN", new_y="NEXT")
    destino.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(destino))
    return destino
