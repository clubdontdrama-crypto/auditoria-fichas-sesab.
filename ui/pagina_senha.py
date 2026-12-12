"""Troca de senha do TARM logado."""

from __future__ import annotations

from typing import Any

import streamlit as st

from src.db import alterar_senha


def render(config: dict[str, Any]) -> None:
    st.header("Minha senha")
    if st.session_state.usuario.get("senha_inicial"):
        st.warning("Você ainda está com a senha inicial. Troque agora.")
    with st.form("senha"):
        atual = st.text_input("Senha atual", type="password")
        nova = st.text_input("Nova senha", type="password")
        repetir = st.text_input("Repita a nova senha", type="password")
        gravar = st.form_submit_button("Alterar senha", type="primary")
    if not gravar:
        return
    if nova != repetir:
        st.error("A nova senha e a confirmação não são iguais.")
        return
    try:
        alterar_senha(
            st.session_state.usuario["id"],
            atual,
            nova,
            int(config.get("pbkdf2_iteracoes", 600_000)),
        )
    except ValueError as exc:
        st.error(str(exc))
        return
    st.session_state.usuario["senha_inicial"] = False
    st.success("Senha alterada.")
