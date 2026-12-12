"""Usuários, tolerâncias e expurgo de arquivos."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from src.config import carregar_config, obter_segredo, salvar_config
from src.db import criar_usuario, definir_ativo, listar_usuarios, obter_base, salvar_unidade
from src.lgpd import expurgar_arquivos
from src.config import caminho_banco


def render(config: dict[str, Any]) -> None:
    st.header("Administração")
    st.subheader("Novo TARM")
    with st.form("novo_usuario"):
        nome = st.text_input("Nome completo")
        login = st.text_input("Login")
        senha = st.text_input("Senha temporária", type="password")
        perfil = st.selectbox("Perfil", ["tarm", "admin"])
        gravar = st.form_submit_button("Criar usuário", type="primary")
    if gravar:
        try:
            criar_usuario(
                login,
                nome,
                senha,
                perfil,
                int(config.get("pbkdf2_iteracoes", 600_000)),
                config.get("fuso_horario", "America/Bahia"),
            )
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.success("Usuário criado. Passe a senha temporária em canal seguro e peça a troca.")
            st.rerun()

    st.subheader("Usuários")
    usuarios = listar_usuarios()
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Nome": item["nome_completo"],
                    "Login": item["login"],
                    "Perfil": item["perfil"],
                    "Ativo": "sim" if item["ativo"] else "não",
                    "Senha inicial": "sim" if item["senha_inicial"] else "não",
                }
                for item in usuarios
            ]
        ),
        width="stretch",
        hide_index=True,
    )
    ativos = {f"{item['nome_completo']} ({item['login']})": item for item in usuarios if item["ativo"]}
    if len(ativos) > 1:
        escolha = st.selectbox("Desativar usuário", list(ativos))
        alvo = ativos[escolha]
        if alvo["id"] == st.session_state.usuario["id"]:
            st.caption("Você não pode desativar a própria conta nesta tela.")
        elif st.button("Desativar usuário"):
            definir_ativo(alvo["id"], False)
            st.success("Usuário desativado.")
            st.rerun()

    st.subheader("Tolerâncias e retenção")
    st.caption("Estes valores ficam no config.json. Chaves de API não são gravadas aqui.")
    from src.visao import resolver_provedor

    info = resolver_provedor(config, obter_segredo("GEMINI_API_KEY"), obter_segredo("ANTHROPIC_API_KEY"))
    if info.erro:
        st.caption(info.erro)
    elif info.mensagem:
        st.caption(info.mensagem)
    if obter_segredo("GEMINI_API_KEY"):
        st.caption("GEMINI_API_KEY: configurada.")
    else:
        st.caption("GEMINI_API_KEY: ausente.")
    if obter_segredo("ANTHROPIC_API_KEY"):
        st.caption("ANTHROPIC_API_KEY: configurada.")
    else:
        st.caption("ANTHROPIC_API_KEY: ausente.")
    if obter_segredo("GOOGLE_MAPS_API_KEY"):
        st.caption("GOOGLE_MAPS_API_KEY: configurada.")
    else:
        st.caption("GOOGLE_MAPS_API_KEY: ausente.")
    import os

    if os.environ.get("MODELO_VISAO"):
        st.caption("MODELO_VISAO está definida no ambiente e prevalece sobre o arquivo.")
    if os.environ.get("MODELO_GEMINI"):
        st.caption("MODELO_GEMINI está definida no ambiente e prevalece sobre o arquivo.")
    if os.environ.get("PROVEDOR_VISAO"):
        st.caption("PROVEDOR_VISAO está definida no ambiente e escolhe o provedor da leitura.")

    with st.form("config"):
        permanencia = st.number_input("Permanência máxima (minutos)", min_value=1, value=int(config["permanencia_max_minutos"]))
        km_menos = st.number_input("Tolerância de KM a menos", min_value=0.0, value=float(config["tolerancia_km_menos"]), step=0.1)
        km_mais = st.number_input("Tolerância de KM a mais", min_value=0.0, value=float(config["tolerancia_km_mais"]), step=0.1)
        min_mais = st.number_input("Tolerância de minutos a mais", min_value=0, value=int(config["tolerancia_minutos_mais"]))
        retencao = st.number_input("Retenção dos PDFs e imagens (dias)", min_value=0, value=int(config["retencao_arquivos_dias"]))
        modelo = st.text_input("Modelo de visão", value=str(config["modelo_visao"]))
        base = obter_base() or {}
        nome_base = st.text_input("Nome da base", value=base.get("nome") or config["base_padrao"]["nome"])
        endereco_base = st.text_input("Endereço da base", value=base.get("endereco") or config["base_padrao"].get("endereco") or "")
        salvar = st.form_submit_button("Salvar configurações", type="primary")
    if salvar:
        if not nome_base.strip():
            st.error("A base precisa de um nome.")
        else:
            novo = carregar_config()
            novo["permanencia_max_minutos"] = int(permanencia)
            novo["tolerancia_km_menos"] = float(km_menos)
            novo["tolerancia_km_mais"] = float(km_mais)
            novo["tolerancia_minutos_mais"] = int(min_mais)
            novo["retencao_arquivos_dias"] = int(retencao)
            novo["modelo_visao"] = modelo.strip() or novo["modelo_visao"]
            novo["base_padrao"]["nome"] = nome_base.strip()
            novo["base_padrao"]["endereco"] = endereco_base.strip()
            salvar_config(novo)
            if base.get("id"):
                salvar_unidade(
                    nome_base.strip(),
                    endereco_base.strip(),
                    base.get("latitude"),
                    base.get("longitude"),
                    True,
                    unidade_id=base["id"],
                    fuso=config.get("fuso_horario", "America/Bahia"),
                )
            st.success("Configuração salva. Recarregue a auditoria para usar os novos limites.")
            st.rerun()

    st.subheader("Expurgo de arquivos")
    st.write(
        f"Arquivos de ficha mais antigos que {int(config['retencao_arquivos_dias'])} dias "
        "são apagados. O registro da auditoria continua no relatório."
    )
    if st.button("Expurgar arquivos agora"):
        resultado = expurgar_arquivos(
            int(config["retencao_arquivos_dias"]),
            caminho_banco(),
            config.get("fuso_horario", "America/Bahia"),
        )
        st.success(
            f"Registros expurgados: {resultado['expurgados']}. "
            f"Arquivos apagados: {resultado['arquivos_apagados']}. "
            f"Já ausentes: {resultado['ja_ausentes']}."
        )
