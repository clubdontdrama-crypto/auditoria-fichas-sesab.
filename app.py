"""Painel de auditoria de fichas de remoção da SESAB.

Execute com: streamlit run app.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import streamlit as st

from src.config import caminho_banco, carregar_config, diretorio_dados
from src.db import inicializar, obter_base
from src.lgpd import expurgo_se_vencido
from ui.pagina_admin import render as render_admin
from ui.pagina_auditoria import render as render_auditoria
from ui.pagina_login import render as render_login
from ui.pagina_referencias import render as render_referencias
from ui.pagina_relatorio import render as render_relatorio
from ui.pagina_senha import render as render_senha
from ui.pagina_unidades import render as render_unidades
from ui.sessao import encerrar

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("urllib3").setLevel(logging.WARNING)
logger = logging.getLogger("auditoria")


def main() -> None:
    config = carregar_config()
    st.set_page_config(
        page_title=config["titulo_sistema"],
        page_icon="🚑",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inicializar(caminho_banco(), config)
    try:
        expurgo_se_vencido(
            int(config.get("retencao_arquivos_dias", 90)),
            caminho_banco(),
            diretorio_dados(),
            config.get("fuso_horario", "America/Bahia"),
        )
    except Exception:
        logger.error("expurgo automatico falhou")

    if st.session_state.get("usuario") is None:
        render_login(config)
        return

    usuario = st.session_state.usuario
    base = obter_base()
    nome_base = (base or {}).get("nome") or config["base_padrao"]["nome"]
    with st.sidebar:
        st.markdown(f"### {config['titulo_sistema']}")
        st.caption(f"Base: {nome_base}")
        st.write(usuario["nome_completo"])
        st.caption(f"{usuario['login']} · {usuario['perfil']}")
        if usuario.get("senha_inicial"):
            st.warning("Troque a senha inicial em Minha senha.")
        opcoes = [
            "Nova auditoria",
            "Referências SESAB",
            "Relatório mensal",
            "Unidades",
            "Minha senha",
        ]
        if usuario["perfil"] == "admin":
            opcoes.append("Administração")
        menu = st.radio("Menu", opcoes, label_visibility="collapsed")
        if st.button("Sair", width="stretch"):
            encerrar()
            st.rerun()

    if menu == "Nova auditoria":
        render_auditoria(config)
    elif menu == "Referências SESAB":
        render_referencias(config)
    elif menu == "Relatório mensal":
        render_relatorio(config)
    elif menu == "Unidades":
        render_unidades(config)
    elif menu == "Minha senha":
        render_senha(config)
    elif menu == "Administração":
        render_admin(config)


if __name__ == "__main__":
    main()
