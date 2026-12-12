"""Formulário editável da ficha e leitura dos campos de volta para o JSON."""

from __future__ import annotations

import copy
from typing import Any

import streamlit as st

from src.modelos import PONTOS, TRECHOS, ficha_vazia
from src.texto import parse_km, parse_minutos

OPCOES_BOOL = ["Não informado", "Sim", "Não"]
PARA_BOOL = {"Não informado": None, "Sim": True, "Não": False}
DE_BOOL = {None: "Não informado", True: "Sim", False: "Não"}


def garantir_auditoria() -> None:
    """Prepara a sessão na primeira abertura da tela, com a ficha vazia."""

    if st.session_state.get("aud_iniciado"):
        return
    vazia = ficha_vazia()
    st.session_state.aud_iniciado = True
    st.session_state.ficha_extraida = copy.deepcopy(vazia)
    st.session_state.rotas = []
    st.session_state.referencia = None
    st.session_state.nome_arquivo = ""
    st.session_state.resultado = None
    st.session_state.texto_pdf = ""
    st.session_state.coords = {}
    aplicar_ficha(vazia)


def aplicar_ficha(ficha: dict[str, Any]) -> None:
    """Copia a ficha para os campos da tela. Chamar antes dos widgets nascerem."""

    st.session_state["w_paciente"] = ficha.get("paciente") or ""
    st.session_state["w_idade"] = ficha.get("idade") or ""
    st.session_state["w_unidade_origem"] = ficha.get("unidade_origem") or ""
    st.session_state["w_unidade_destino"] = ficha.get("unidade_destino") or ""
    st.session_state["w_endereco_origem"] = ficha.get("endereco_origem") or ""
    st.session_state["w_endereco_destino"] = ficha.get("endereco_destino") or ""
    st.session_state["w_viatura"] = ficha.get("viatura") or ""
    st.session_state["w_equipe"] = ficha.get("equipe") or ""
    st.session_state["w_datas"] = "\n".join(ficha.get("datas") or [])
    origem = ficha.get("carimbo_medico_origem") or {}
    destino = ficha.get("carimbo_medico_destino") or {}
    st.session_state["w_legivel_origem"] = DE_BOOL.get(origem.get("legivel"), "Não informado")
    st.session_state["w_outro_origem"] = DE_BOOL.get(origem.get("outro_profissional"), "Não informado")
    st.session_state["w_legivel_destino"] = DE_BOOL.get(destino.get("legivel"), "Não informado")
    st.session_state["w_outro_destino"] = DE_BOOL.get(destino.get("outro_profissional"), "Não informado")
    st.session_state["w_email"] = DE_BOOL.get(ficha.get("email_autorizacao_sesab"), "Não informado")
    st.session_state["w_rasuras"] = DE_BOOL.get(ficha.get("rasuras_sinalizadas"), "Não informado")
    bdv = ficha.get("bdv") or {}
    for chave, _rotulo in PONTOS:
        ponto = bdv.get(chave) or {}
        st.session_state[f"w_{chave}_h"] = ponto.get("horario") or ""
        km = ponto.get("km")
        st.session_state[f"w_{chave}_km"] = "" if km is None else str(km).replace(".", ",")
    justificativas = ficha.get("justificativas") or {}
    for chave, _rotulo, _saida, _chegada, _attr in TRECHOS:
        bloco = justificativas.get(chave) or {}
        st.session_state[f"w_jr_{chave}"] = bloco.get("rota_km") or ""
        st.session_state[f"w_jt_{chave}"] = bloco.get("tempo_intercorrencia") or ""
        st.session_state[f"w_jk_{chave}"] = "" if bloco.get("km_rota_justificada") is None else str(bloco.get("km_rota_justificada")).replace(".", ",")
        st.session_state[f"w_jm_{chave}"] = "" if bloco.get("minutos_rota_justificada") is None else str(bloco.get("minutos_rota_justificada")).replace(".", ",")
    st.session_state["w_perm_origem"] = justificativas.get("permanencia_origem") or ""
    st.session_state["w_perm_destino"] = justificativas.get("permanencia_destino") or ""
    st.session_state["w_incertos"] = "\n".join(ficha.get("campos_incertos") or [])


def incertos_atuais() -> set[str]:
    texto = st.session_state.get("w_incertos", "")
    return {linha.strip() for linha in str(texto).splitlines() if linha.strip()}


def _titulo(rotulo: str, caminho: str, chave: str, incertos: set[str]) -> str:
    vazio = not str(st.session_state.get(chave, "")).strip()
    if caminho in incertos or vazio:
        return f"⚠️ {rotulo}"
    return rotulo


def campo_texto(rotulo: str, chave: str, caminho: str, incertos: set[str]) -> str:
    valor = st.text_input(_titulo(rotulo, caminho, chave, incertos), key=chave)
    if caminho in incertos:
        st.caption("Leitura incerta. Confira na ficha. Se o valor estiver certo, retire o campo da lista de incertos.")
    elif not str(valor).strip():
        st.caption("Vazio. Preencha com o que está na ficha ou deixe em branco se realmente não houver.")
    return valor


def campo_bool(rotulo: str, chave: str, caminho: str, incertos: set[str]) -> str:
    if chave not in st.session_state:
        st.session_state[chave] = "Não informado"
    titulo = f"⚠️ {rotulo}" if caminho in incertos or st.session_state[chave] == "Não informado" else rotulo
    return st.selectbox(titulo, OPCOES_BOOL, key=chave)


def limpar_incertos() -> None:
    st.session_state["w_incertos"] = ""


def ler_ficha() -> tuple[dict[str, Any], list[str]]:
    """Monta o JSON com o que está na tela. KM inválido volta como erro de formulário."""

    erros: list[str] = []
    ficha = ficha_vazia()
    ficha["paciente"] = st.session_state.get("w_paciente", "").strip() or None
    ficha["idade"] = st.session_state.get("w_idade", "").strip() or None
    ficha["unidade_origem"] = st.session_state.get("w_unidade_origem", "").strip() or None
    ficha["unidade_destino"] = st.session_state.get("w_unidade_destino", "").strip() or None
    ficha["endereco_origem"] = st.session_state.get("w_endereco_origem", "").strip() or None
    ficha["endereco_destino"] = st.session_state.get("w_endereco_destino", "").strip() or None
    ficha["viatura"] = st.session_state.get("w_viatura", "").strip() or None
    ficha["equipe"] = st.session_state.get("w_equipe", "").strip() or None
    ficha["datas"] = [linha.strip() for linha in st.session_state.get("w_datas", "").splitlines() if linha.strip()]
    ficha["carimbo_medico_origem"] = {
        "legivel": PARA_BOOL[st.session_state.get("w_legivel_origem", "Não informado")],
        "outro_profissional": PARA_BOOL[st.session_state.get("w_outro_origem", "Não informado")],
    }
    ficha["carimbo_medico_destino"] = {
        "legivel": PARA_BOOL[st.session_state.get("w_legivel_destino", "Não informado")],
        "outro_profissional": PARA_BOOL[st.session_state.get("w_outro_destino", "Não informado")],
    }
    ficha["email_autorizacao_sesab"] = PARA_BOOL[st.session_state.get("w_email", "Não informado")]
    ficha["rasuras_sinalizadas"] = PARA_BOOL[st.session_state.get("w_rasuras", "Não informado")]
    for chave, rotulo in PONTOS:
        ficha["bdv"][chave]["horario"] = st.session_state.get(f"w_{chave}_h", "").strip() or None
        try:
            ficha["bdv"][chave]["km"] = parse_km(st.session_state.get(f"w_{chave}_km", ""))
        except ValueError:
            erros.append(f"KM inválido em {rotulo}. Use número, por exemplo 10012 ou 10012,5.")
    for chave, rotulo, _saida, _chegada, _attr in TRECHOS:
        bloco = ficha["justificativas"][chave]
        bloco["rota_km"] = st.session_state.get(f"w_jr_{chave}", "").strip() or None
        bloco["tempo_intercorrencia"] = st.session_state.get(f"w_jt_{chave}", "").strip() or None
        try:
            bloco["km_rota_justificada"] = parse_km(st.session_state.get(f"w_jk_{chave}", ""))
        except ValueError:
            erros.append(f"KM da rota justificada inválido no trecho {rotulo}.")
        try:
            bloco["minutos_rota_justificada"] = parse_minutos(st.session_state.get(f"w_jm_{chave}", ""))
        except ValueError:
            erros.append(f"Minutos da rota justificada inválidos no trecho {rotulo}.")
    ficha["justificativas"]["permanencia_origem"] = st.session_state.get("w_perm_origem", "").strip() or None
    ficha["justificativas"]["permanencia_destino"] = st.session_state.get("w_perm_destino", "").strip() or None
    ficha["campos_incertos"] = [linha.strip() for linha in st.session_state.get("w_incertos", "").splitlines() if linha.strip()]
    return ficha, erros


def render_formulario(mostrar_enderecos: bool = True) -> None:
    """Desenha os campos conferíveis pelo TARM."""

    incertos = incertos_atuais()
    if incertos:
        st.warning("Campos com leitura incerta: " + ", ".join(sorted(incertos)))
    st.subheader("Paciente e unidades")
    coluna_a, coluna_b = st.columns(2)
    with coluna_a:
        campo_texto("Paciente", "w_paciente", "paciente", incertos)
        campo_texto("Idade (como está escrita)", "w_idade", "idade", incertos)
        campo_texto("Viatura", "w_viatura", "viatura", incertos)
    with coluna_b:
        campo_texto("Unidade de origem", "w_unidade_origem", "unidade_origem", incertos)
        campo_texto("Unidade de destino", "w_unidade_destino", "unidade_destino", incertos)
        campo_texto("Equipe", "w_equipe", "equipe", incertos)
    if mostrar_enderecos:
        st.caption("Endereço de rua usado nas rotas. Se a leitura só trouxe o nome da unidade, complete aqui.")
        campo_texto("Endereço de origem", "w_endereco_origem", "endereco_origem", incertos)
        campo_texto("Endereço de destino", "w_endereco_destino", "endereco_destino", incertos)
    st.text_area("Datas da ficha, uma por linha (dd/mm/aaaa)", key="w_datas", height=80)
    if "datas" in incertos or not str(st.session_state.get("w_datas", "")).strip():
        st.caption("⚠️ Datas vazias ou incertas. Exemplo aceito: 26/03/2026.")

    st.subheader("Carimbos e autorização")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Origem**")
        campo_bool("Carimbo do médico legível", "w_legivel_origem", "carimbo_medico_origem.legivel", incertos)
        campo_bool("É carimbo de outro profissional", "w_outro_origem", "carimbo_medico_origem.outro_profissional", incertos)
    with c2:
        st.markdown("**Destino**")
        campo_bool("Carimbo do médico legível", "w_legivel_destino", "carimbo_medico_destino.legivel", incertos)
        campo_bool("É carimbo de outro profissional", "w_outro_destino", "carimbo_medico_destino.outro_profissional", incertos)
    campo_bool("Há e-mail da SESAB autorizando outro profissional", "w_email", "email_autorizacao_sesab", incertos)
    campo_bool("A ficha tem rasuras", "w_rasuras", "rasuras_sinalizadas", incertos)

    st.subheader("BDV — horário e hodômetro")
    st.caption("Horário no formato dd/mm/aaaa HH:MM. Na virada de meia-noite, use a data do dia seguinte.")
    for chave, rotulo in PONTOS:
        esquerda, direita = st.columns(2)
        with esquerda:
            campo_texto(f"{rotulo} — horário", f"w_{chave}_h", f"bdv.{chave}.horario", incertos)
        with direita:
            campo_texto(f"{rotulo} — KM", f"w_{chave}_km", f"bdv.{chave}.km", incertos)

    with st.expander("Justificativas de rota, tempo e permanência", expanded=False):
        st.caption(
            "Preencha só quando a regra pedir. Tempo a menos que o Maps não precisa de texto. "
            "Permanência até o limite também não."
        )
        for chave, rotulo, _saida, _chegada, _attr in TRECHOS:
            st.markdown(f"**{rotulo}**")
            st.text_input("Justificativa da rota percorrida", key=f"w_jr_{chave}")
            st.text_input("Justificativa de tempo / intercorrência", key=f"w_jt_{chave}")
            ckm, cmin = st.columns(2)
            with ckm:
                st.text_input("KM da rota justificada", key=f"w_jk_{chave}")
            with cmin:
                st.text_input("Minutos da rota justificada", key=f"w_jm_{chave}")
        st.text_input("Justificativa da permanência na origem", key="w_perm_origem")
        st.text_input("Justificativa da permanência no destino", key="w_perm_destino")

    st.subheader("Campos incertos")
    st.caption("Um caminho por linha, como veio da leitura. Apague a linha depois de conferir o valor.")
    st.text_area("Campos incertos", key="w_incertos", height=80)
    st.button("Marcar leitura como conferida (limpar incertos)", on_click=limpar_incertos)
