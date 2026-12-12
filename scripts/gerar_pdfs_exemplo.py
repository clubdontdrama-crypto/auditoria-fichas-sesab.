"""Gera os PDFs de exemplos/ a partir dos JSON. Rode: python scripts/gerar_pdfs_exemplo.py"""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from src.exemplos import carregar_pacote
from src.exemplos_pdf import gerar_pdf_exemplo


def main() -> None:
    pares = (
        ("ficha_correta.json", "ficha_correta.pdf", "Ficha de exemplo — sem glosa"),
        ("ficha_com_erros.json", "ficha_com_erros.pdf", "Ficha de exemplo — com erros de glosa"),
    )
    for json_nome, pdf_nome, titulo in pares:
        destino = gerar_pdf_exemplo(carregar_pacote(json_nome), RAIZ / "exemplos" / pdf_nome, titulo)
        print(destino)


if __name__ == "__main__":
    main()
