"""Estado da sessão do TARM logado."""

from __future__ import annotations

import streamlit as st


def encerrar() -> None:
    """Apaga a sessão, inclusive dados da ficha que estavam na tela."""

    for chave in list(st.session_state.keys()):
        del st.session_state[chave]
