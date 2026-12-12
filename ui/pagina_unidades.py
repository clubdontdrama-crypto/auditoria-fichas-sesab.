"""Unidades frequentes e a base usada nos trechos."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from src.db import desativar_unidade, listar_unidades, salvar_unidade


def _float_opcional(texto: str) -> float | None:
    bruto = (texto or "").strip().replace(",", ".")
    if not bruto:
        return None
    return float(bruto)


def render(config: dict[str, Any]) -> None:
    st.header("Unidades frequentes")
    st.write(
        "Cadastre hospitais e a base para não redigitar o endereço. "
        f"A base padrão do sistema é {config['base_padrao']['nome']}."
    )
    with st.form("unidade"):
        nome = st.text_input("Nome")
        endereco = st.text_input("Endereço completo, ou lat,lng")
        latitude = st.text_input("Latitude (opcional)")
        longitude = st.text_input("Longitude (opcional)")
        eh_base = st.checkbox("Esta unidade é a base da operação")
        gravar = st.form_submit_button("Salvar unidade", type="primary")
    if gravar:
        try:
            salvar_unidade(
                nome,
                endereco,
                _float_opcional(latitude),
                _float_opcional(longitude),
                eh_base,
                fuso=config.get("fuso_horario", "America/Bahia"),
            )
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.success("Unidade salva.")
            st.rerun()
    unidades = listar_unidades()
    if not unidades:
        st.info("Nenhuma unidade cadastrada.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "ID": item["id"],
                    "Nome": item["nome"],
                    "Endereço": item.get("endereco") or "",
                    "Base": "sim" if item.get("eh_base") else "",
                }
                for item in unidades
            ]
        ),
        width="stretch",
        hide_index=True,
    )
    opcoes = {f"{item['nome']}": item["id"] for item in unidades if not item.get("eh_base")}
    if opcoes and st.session_state.usuario["perfil"] == "admin":
        escolha = st.selectbox("Desativar unidade", list(opcoes))
        if st.button("Desativar"):
            try:
                desativar_unidade(opcoes[escolha])
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.success("Unidade desativada.")
                st.rerun()
