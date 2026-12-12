"""Painel mobile da Auditoria de Remoções — Gama Saúde."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from src.config import carregar_config, diretorio_dados, obter_segredo
from src.gama import TITULO
from src.gama.banco import abrir_pdf, autenticar, guardar_pdf, inicializar, registrar_log
from src.gama.demo import gerar_pdf_demo, montar_caso_demo
from src.gama.esquema import ENDERECO_BASE, STATUS_PROCESSO
from src.gama.regras_coord import aprovar, checklist_completo, nova_regra
from src.gama.rotas_ref import descrever_provedor_mapas
from src.gama.unidades_cadastro import pode_calcular_trecho
from src.gama.workflow import auditoria_parcial, avaliar_bloqueios, pode, transicionar
from src.visao import resolver_provedor

CSS = """
<style>
.block-container {padding-top: 0.8rem; padding-left: 0.7rem; padding-right: 0.7rem; max-width: 760px;}
div[data-testid="stRadio"] label {font-size: 1rem;}
</style>
"""


def _caminhos() -> tuple[Path, Path]:
    pasta = diretorio_dados() / "gama"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta / "gama.db", pasta


def _estado_demo(regras: list[dict]) -> dict:
    caso = montar_caso_demo()
    return {
        "documentos": ["sesab", "remocao", "bdv"],
        "checklist_completo": checklist_completo(regras),
        "divergencias_abertas": len(caso["divergencias"]) + 2,
        "leituras_pendentes": 1,
        "justificativas_pendentes": 1,
    }


def render() -> None:
    st.set_page_config(page_title=TITULO, page_icon="🚑", layout="centered")
    st.markdown(CSS, unsafe_allow_html=True)
    config = carregar_config()
    banco, pasta = _caminhos()
    inicializar(banco)
    if "gama_usuario" not in st.session_state:
        st.session_state.gama_usuario = None
    if st.session_state.gama_usuario is None:
        _login(banco)
        return
    usuario = st.session_state.gama_usuario
    st.markdown(f"### {TITULO}")
    st.caption(f"{usuario['nome']} · {usuario['perfil']}")
    mapas = descrever_provedor_mapas(obter_segredo("GOOGLE_MAPS_API_KEY"))
    st.caption(mapas["aviso"])
    visao = resolver_provedor(config, obter_segredo("GEMINI_API_KEY"), obter_segredo("ANTHROPIC_API_KEY"))
    if visao.provedor:
        st.caption(f"Leitura: {visao.nome} ({visao.modelo}). PDF nativo, sem renderizar o arquivo inteiro.")
    else:
        st.caption("Leitura automática aguardando GEMINI_API_KEY ou ANTHROPIC_API_KEY.")
    opcoes = ["Demonstração", "Pendências"]
    if pode(usuario["perfil"], "ver_bloqueios") or pode(usuario["perfil"], "aprovar_regra"):
        opcoes.append("Coordenação")
    menu = st.radio("Menu", opcoes, horizontal=True, label_visibility="collapsed")
    if st.button("Sair"):
        st.session_state.gama_usuario = None
        st.rerun()
    if menu == "Demonstração":
        _demo(usuario, banco, pasta)
    elif menu == "Pendências":
        _pendencias(usuario)
    else:
        _coordenacao(usuario, banco)


def _login(banco: Path) -> None:
    st.markdown(f"### {TITULO}")
    st.caption("Acesso interno. As senhas iniciais estão no README e devem ser trocadas.")
    login = st.text_input("Login")
    senha = st.text_input("Senha", type="password")
    if st.button("Entrar", type="primary"):
        usuario = autenticar(banco, login, senha)
        if usuario is None:
            st.error("Login ou senha incorretos.")
            return
        st.session_state.gama_usuario = usuario
        registrar_log(banco, usuario["login"], "login", "entrada no painel")
        st.rerun()


def _demo(usuario: dict, banco: Path, pasta: Path) -> None:
    caso = montar_caso_demo()
    st.info(caso["etiqueta"])
    regras = st.session_state.setdefault("gama_regras", [caso["regra_pendente"]])
    estado = _estado_demo(regras)
    if auditoria_parcial(estado):
        st.warning("Auditoria parcial. O checklist oficial ainda não tem regra ativa. A liberação automática está bloqueada.")
    status = st.session_state.setdefault("gama_status", "Aguardando correção")
    st.markdown(f"**Status:** {status}")
    bloqueios = avaliar_bloqueios(estado)
    if bloqueios:
        st.error("Não pode ir para Pronto para envio: " + "; ".join(bloqueios))
    with st.container(border=True):
        st.markdown("**Pendência de horário**")
        st.write(caso["mensagem_horario"])
        st.caption(f"Carimbo da demonstração: {caso['carimbo']}. KM do BDV {caso['km_bdv']} × referência {caso['km_referencia']}.")
        st.caption(f"Missão atravessa a meia-noite: {caso['meia_noite'][0]} → {caso['meia_noite'][1]}.")
    with st.container(border=True):
        st.markdown("**Nome na SESAB × ficha de remoção**")
        for item in caso["divergencias"]:
            st.write(f"{item['campo']}: «{item['sesab']}» × «{item['outro']}» — {item['diagnostico']}")
    st.markdown("**Panorama BDV × mapa (demonstração)**")
    st.dataframe(
        [
            {"Trecho": "1. Base → Origem", "BDV": "17h30 → 17h42", "Referência": "7 min · 17h37", "Status": "⚠️ +5 min"},
            {"Trecho": "2. Origem → Destino", "BDV": "12 km", "Referência": "10 km", "Status": "❌ Fora da tolerância"},
            {"Trecho": "3. Destino → Base", "BDV": "23h50 → 00h08", "Referência": "meia-noite", "Status": "⚠️ Virada conferida"},
        ],
        hide_index=True,
        width="stretch",
    )
    st.caption(f"Base usada na rota: {ENDERECO_BASE}")
    if pode(usuario["perfil"], "justificar") and st.button("Enviar justificativa fictícia"):
        st.session_state.gama_justificativa = caso["justificativa"]
        st.session_state.gama_status = "Aguardando revisão"
        registrar_log(banco, usuario["login"], "justificar", "justificativa da demonstração, sem alterar o valor lido")
        st.success("Justificativa registrada. O horário lido permanece o mesmo.")
    if st.session_state.get("gama_justificativa"):
        st.caption(st.session_state.gama_justificativa)
    pdf = pasta / "demo_ficticia.pdf"
    if st.button("Gerar PDF fictício de 3 páginas"):
        gerar_pdf_demo(pdf)
        cifrado = guardar_pdf(pasta, pdf.read_bytes())
        (pasta / "demo_ficticia.pdf.enc").write_bytes(cifrado)
        st.session_state.gama_versoes = st.session_state.get("gama_versoes", [1]) + [2]
        registrar_log(banco, usuario["login"], "nova_versao", "PDF fictício cifrado. A versão anterior permanece.")
        st.success("Nova versão cifrada. O PDF anterior não foi apagado.")
    if (pasta / "demo_ficticia.pdf.enc").is_file():
        aberto = abrir_pdf(pasta, (pasta / "demo_ficticia.pdf.enc").read_bytes())
        st.caption(f"Arquivo cifrado abre com {len(aberto)} bytes. Versões: {st.session_state.get('gama_versoes', [1])}.")
    if pode(usuario["perfil"], "marcar_enviado"):
        destino = st.selectbox("Mudar status", STATUS_PROCESSO, index=STATUS_PROCESSO.index(status) if status in STATUS_PROCESSO else 0)
        if st.button("Aplicar status"):
            try:
                st.session_state.gama_status = transicionar(status, destino, estado)
                st.rerun()
            except (PermissionError, ValueError) as exc:
                st.error(str(exc))


def _pendencias(usuario: dict) -> None:
    if not pode(usuario["perfil"], "ver_proprias_pendencias") and usuario["perfil"] != "auditor":
        st.info("Este perfil acompanha as pendências pela Coordenação.")
        return
    caso = montar_caso_demo()
    st.markdown("**Suas pendências**")
    with st.container(border=True):
        st.caption("BDV · página 3 · chegada à unidade de origem")
        st.write(caso["mensagem_horario"])
        if pode(usuario["perfil"], "confirmar_leitura") and st.button("Confirmar leitura"):
            st.success("Leitura confirmada. O valor registrado não foi alterado.")
        if pode(usuario["perfil"], "reenviar_pdf"):
            st.file_uploader("Reenviar PDF corrigido", type=["pdf"], key="gama_reenvio")


def _coordenacao(usuario: dict, banco: Path) -> None:
    if not pode(usuario["perfil"], "aprovar_regra"):
        st.error("Só a coordenação aprova o checklist e o cadastro de unidades.")
        return
    st.markdown("**Checklist oficial**")
    regras = st.session_state.setdefault("gama_regras", [])
    fonte = st.text_input("Fonte do manual", value="manual fictício")
    texto = st.text_area("Texto da regra")
    if st.button("Registrar regra pendente") and texto.strip():
        regras.append(nova_regra(fonte, "1", "a definir", "sesab", "nome_paciente", "bloqueante", True, texto))
        registrar_log(banco, usuario["login"], "regra_pendente", "regra aguardando aprovação")
    for indice, regra in enumerate(list(regras)):
        st.write(f"{regra['campo']} · {regra['status_aprovacao']} · {regra['texto'][:120]}")
        if regra["status_aprovacao"] == "pendente" and st.button("Aprovar", key=f"aprovar_{indice}"):
            regras[indice] = aprovar(regra)
            registrar_log(banco, usuario["login"], "regra_ativa", regra["campo"])
            st.rerun()
    if checklist_completo(regras):
        st.success("Há regra ativa. A auditoria deixa de ser parcial quando as outras pendências também fecharem.")
    else:
        st.warning("Auditoria parcial: nenhuma regra oficial ativa.")
    st.markdown("**Unidades**")
    st.caption(ENDERECO_BASE)
    cadastro = [
        {"nome": "GAMA LAURO DE FREITAS", "sigla": "GAMA", "endereco": ENDERECO_BASE, "place_id": "gama", "validado": True},
        {"nome": "UPA Norte Fictícia", "sigla": "UPA", "endereco": "Rua Fictícia Norte, Salvador", "place_id": "upa-norte", "validado": True},
        {"nome": "UPA Sul Fictícia", "sigla": "UPA", "endereco": "Rua Fictícia Sul, Salvador", "place_id": "upa-sul", "validado": True},
    ]
    consulta = st.text_input("Testar sigla", value="UPA")
    resultado = pode_calcular_trecho(consulta, "GAMA", cadastro)
    if resultado["calcular"]:
        st.success("Trecho liberado para cálculo.")
    else:
        st.warning(resultado["motivo"])
