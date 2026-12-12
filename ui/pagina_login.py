"""Tela de entrada do TARM."""

from __future__ import annotations

import time
from typing import Any

import streamlit as st

from src.db import autenticar, listar_usuarios


def render(config: dict[str, Any]) -> None:
    st.title(config["titulo_sistema"])
    st.caption(f"Base padrão: {config['base_padrao']['nome']}")
    st.write(
        "Confira a ficha de remoção antes do faturamento. "
        "O painel aponta o que pode virar glosa e guarda quem auditou."
    )
    if any(usuario.get("senha_inicial") for usuario in listar_usuarios()):
        st.info(
            "Primeiro acesso: login **admin** e senha **admin123**. "
            "Troque essa senha assim que entrar. O aviso some depois da troca."
        )
    with st.form("login"):
        login = st.text_input("Login")
        senha = st.text_input("Senha", type="password")
        entrar = st.form_submit_button("Entrar", type="primary", width="stretch")
    if entrar:
        usuario = autenticar(login, senha)
        if usuario is None:
            time.sleep(0.4)
            st.error("Login ou senha incorretos, ou usuário inativo.")
            return
        st.session_state.usuario = usuario
        st.rerun()
