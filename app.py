"""Auditoria de Remoções — Gama Saúde.

Execute com: streamlit run app.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from ui.gama_painel import render

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("urllib3").setLevel(logging.WARNING)


def main() -> None:
    render()


if __name__ == "__main__":
    main()
