"""Cadastro e busca de referências da SESAB para reutilizar na regra R4."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from src.db import excluir_referencia, listar_referencias, salvar_referencia
from src.texto import normalizar_comparacao


def _filtrar(registros: list[dict[str, Any]], termo: str) -> list[dict[str, Any]]:
    chave = normalizar_comparacao(termo)
    if not chave:
        return registros
    saida = []
    for item in registros:
        alvo = " ".join(
            str(item.get(campo) or "")
            for campo in ("paciente", "idade", "unidade_origem", "unidade_destino", "observacao")
        )
        if chave in normalizar_comparacao(alvo):
            saida.append(item)
    return saida


def render(config: dict[str, Any]) -> None:
    st.header("Referências da SESAB")
    st.write(
        "Cadastre a ficha da SESAB uma vez e reutilize na auditoria. "
        "A comparação da R4 usa paciente, idade, origem e destino."
    )
    with st.form("nova_referencia"):
        paciente = st.text_input("Paciente")
        idade = st.text_input("Idade, como está escrita")
        origem = st.text_input("Unidade de origem")
        destino = st.text_input("Unidade de destino")
        observacao = st.text_input("Protocolo ou observação interna (sem dado clínico extra)")
        gravar = st.form_submit_button("Cadastrar referência", type="primary")
    if gravar:
        try:
            salvar_referencia(
                paciente.strip() or None,
                idade.strip() or None,
                origem.strip() or None,
                destino.strip() or None,
                observacao.strip() or None,
                None,
                st.session_state.usuario["id"],
                config.get("fuso_horario", "America/Bahia"),
            )
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.success("Referência cadastrada. Selecione-a na nova auditoria.")
            st.rerun()

    termo = st.text_input("Buscar por paciente, idade ou unidade")
    registros = _filtrar(listar_referencias(), termo)
    if not registros:
        st.info("Nenhuma referência encontrada.")
        return
    tabela = pd.DataFrame(
        [
            {
                "ID": item["id"],
                "Paciente": item.get("paciente") or "",
                "Idade": item.get("idade") or "",
                "Origem": item.get("unidade_origem") or "",
                "Destino": item.get("unidade_destino") or "",
                "Quando": item.get("criado_em") or "",
            }
            for item in registros
        ]
    )
    st.dataframe(tabela, width="stretch", hide_index=True)
    if st.session_state.usuario["perfil"] == "admin":
        opcoes = {f"#{item['id']} · {item.get('paciente') or 'sem nome'}": item["id"] for item in registros}
        escolha = st.selectbox("Excluir referência", list(opcoes))
        if st.button("Excluir referência selecionada"):
            excluir_referencia(opcoes[escolha])
            st.success("Referência excluída. Auditorias antigas guardam a cópia que usaram.")
            st.rerun()
