"""Fluxo do dia a dia: upload, conferência, rotas e auditoria."""

from __future__ import annotations

import copy
import gc
import logging
from typing import Any

import pandas as pd
import streamlit as st

from src.auditoria import executar_auditoria
from src.pipeline import (
    auditar_ficha_completa,
    calcular_tres_trechos,
    montar_panorama,
    pares_de_endereco,
)
from src.config import diretorio_dados, obter_segredo
from src.db import (
    listar_referencias,
    listar_unidades,
    obter_base,
    registrar_arquivo,
    salvar_auditoria,
    salvar_referencia,
)
from src.exemplos import carregar_pacote
from src.exportacao import gerar_pdf_parecer
from src.leitura_local import ler_texto_local
from src.lgpd import gravar_upload
from src.pdf_imagens import LeituraArquivoError, texto_de_pdf
from src.rotas import (
    RotasError,
    calcular_trecho,
    detalhar_endereco,
    link_google_maps,
    rotulo_botao_rota,
    rota_manual,
    sugerir_enderecos,
)
from src.tempo import agora_iso
from src.texto import parse_km, parse_minutos
from src.visao import ProvedorLeitura, VisaoError, ler_arquivo_por_visao, resolver_provedor
from ui.formulario import aplicar_ficha, garantir_auditoria, ler_ficha, render_formulario
from ui.lgpd_texto import texto_lgpd

logger = logging.getLogger("auditoria.ui")

# pdfplumber num PDF escaneado grande, no mesmo rerun do clique, estourava a RAM.
_LIMITE_TEXTO_LOCAL = 1_500_000

TRECHOS_UI = (
    ("base_origem", "1. Base × Origem"),
    ("origem_destino", "2. Origem × Destino"),
    ("destino_base", "3. Destino × Base"),
)


def _guardar_bytes(chave: str, arquivo: Any) -> bytes:
    """Guarda o upload uma vez. Um rerun seguinte reusa o mesmo buffer."""

    tamanho = int(getattr(arquivo, "size", 0) or 0)
    guardado = st.session_state.get(chave)
    if (
        isinstance(guardado, tuple)
        and len(guardado) == 2
        and guardado[0] == getattr(arquivo, "name", "")
        and len(guardado[1]) == tamanho
    ):
        return guardado[1]
    dados = arquivo.getvalue()
    st.session_state[chave] = (getattr(arquivo, "name", "arquivo"), dados)
    return dados


def _carregar_exemplo(nome: str) -> None:
    pacote = carregar_pacote(nome)
    st.session_state.aud_iniciado = True
    st.session_state.ficha_extraida = copy.deepcopy(pacote["ficha"])
    st.session_state.referencia = copy.deepcopy(pacote.get("referencia"))
    st.session_state.rotas = copy.deepcopy(pacote.get("rotas") or [])
    st.session_state.nome_arquivo = nome
    st.session_state.resultado = None
    st.session_state.texto_pdf = ""
    st.session_state.coords = {}
    st.session_state.pop("_bytes_ficha", None)
    st.session_state.pop("_bytes_ref", None)
    aplicar_ficha(pacote["ficha"])
    for chave, _rotulo in TRECHOS_UI:
        st.session_state.pop(f"w_rota_{chave}", None)
    for rota in st.session_state.rotas:
        st.session_state[f"w_end_o_{rota['trecho']}"] = rota.get("origem") or ""
        st.session_state[f"w_end_d_{rota['trecho']}"] = rota.get("destino") or ""


def _substituir_rota(nova: dict[str, Any]) -> None:
    rotas = [rota for rota in st.session_state.rotas if rota.get("trecho") != nova["trecho"]]
    rotas.append(nova)
    ordem = {"base_origem": 0, "origem_destino": 1, "destino_base": 2}
    rotas.sort(key=lambda item: ordem.get(item.get("trecho"), 9))
    st.session_state.rotas = rotas
    st.session_state.pop(f"w_rota_{nova['trecho']}", None)


def _rotulo_opcao(opcao: dict[str, Any], indice: int) -> str:
    return f"{indice + 1}. {opcao['km']} km · {opcao['minutos']} min · {opcao.get('descricao') or 'rota'}"


def _aplicar_escolha_das_rotas() -> list[dict[str, Any]]:
    rotas = copy.deepcopy(st.session_state.rotas)
    for rota in rotas:
        opcoes = rota.get("opcoes") or []
        rotulos = [_rotulo_opcao(opcao, indice) for indice, opcao in enumerate(opcoes)]
        escolha = st.session_state.get(f"w_rota_{rota['trecho']}")
        if escolha in rotulos:
            indice = rotulos.index(escolha)
        else:
            indice = next((i for i, opcao in enumerate(opcoes) if opcao.get("selecionada")), 0)
        for posicao, opcao in enumerate(opcoes):
            opcao["selecionada"] = posicao == indice
    return rotas


def _endereco_unidade(nome: str, unidades: list[dict[str, Any]]) -> str:
    from src.texto import normalizar_comparacao

    alvo = normalizar_comparacao(nome)
    for unidade in unidades:
        if normalizar_comparacao(unidade.get("nome")) == alvo and (unidade.get("endereco") or "").strip():
            return unidade["endereco"]
    return nome


def _base_texto() -> str:
    base = obter_base()
    if not base:
        return "GAMA LAURO DE FREITAS"
    return (base.get("endereco") or "").strip() or base.get("nome") or "GAMA LAURO DE FREITAS"


def _mostrar_erros(erros: list[dict[str, str]]) -> None:
    grupos: dict[str, list[dict[str, str]]] = {}
    for erro in erros:
        grupos.setdefault(erro["regra"], []).append(erro)
    for regra, itens in grupos.items():
        with st.expander(f"{regra} — {len(itens)} apontamento(s)", expanded=True):
            for erro in itens:
                with st.container(border=True):
                    st.markdown(f"**Regra {erro['regra']}** · {erro['trecho']} · {erro['campo']}")
                    st.markdown(f"**Problema encontrado:** {erro['problema']}")
                    st.markdown(f"**O que corrigir:** {erro['correcao']}")


def _auditar(config: dict[str, Any]) -> dict[str, Any] | None:
    ficha, erros_formulario = ler_ficha()
    if erros_formulario:
        st.session_state.resultado = None
        for mensagem in erros_formulario:
            st.error(mensagem)
        return None
    rotas = _aplicar_escolha_das_rotas()
    st.session_state.rotas = rotas
    referencia = st.session_state.referencia
    resultado = executar_auditoria(ficha, rotas, referencia, config)
    st.session_state.resultado = resultado
    st.session_state.ficha_revisada = ficha
    st.session_state.panorama = montar_panorama(ficha, st.session_state.rotas, config)
    return resultado


def _info_leitura(config: dict[str, Any]) -> ProvedorLeitura:
    return resolver_provedor(
        config,
        obter_segredo("GEMINI_API_KEY"),
        obter_segredo("ANTHROPIC_API_KEY"),
    )


def _frase_destino(info: ProvedorLeitura) -> str:
    if info.provedor == "gemini":
        return "o Google Gemini"
    if info.provedor == "anthropic":
        return "a Anthropic"
    return "fora deste servidor"


def _rotulo_lgpd(info: ProvedorLeitura) -> str:
    if info.provedor == "gemini":
        return "Confirmo o envio desta ficha à API externa do Google Gemini para leitura automática."
    if info.provedor == "anthropic":
        return "Confirmo o envio desta ficha à API externa da Anthropic para leitura automática."
    return "Confirmo o envio desta ficha à API externa (Google Gemini ou Anthropic) para leitura automática."


def _texto_espera(info: ProvedorLeitura, referencia: bool, usa_api: bool) -> str:
    if not usa_api:
        return "Lendo o texto do arquivo…"
    alvo = "a referência" if referencia else "a ficha"
    return f"Lendo {alvo} com {info.nome}. Aguarde…"


def render(config: dict[str, Any]) -> None:
    garantir_auditoria()
    info = _info_leitura(config)
    st.header("Nova auditoria")
    st.write(
        "Envie a ficha e confirme a LGPD. Um clique lê a ficha, calcula as três rotas e audita. "
        f"Nada é enviado para {_frase_destino(info)} sem essa confirmação."
    )
    _secao_documentos(config, info)
    tem_resultado = bool(st.session_state.get("resultado"))
    if tem_resultado:
        _painel_resultado(config)
    with st.expander("Revisar ou editar campos manualmente", expanded=not tem_resultado):
        render_formulario(mostrar_enderecos=not tem_resultado)
        st.divider()
        _secao_rotas(config)
        colunas = st.columns(2)
        with colunas[0]:
            if st.button("Recalcular rotas e reauditar", width="stretch"):
                _recalcular_e_auditar(config)
        with colunas[1]:
            if st.button("Reauditar com os campos da tela", width="stretch"):
                _auditar(config)


def _secao_documentos(config: dict[str, Any], info: ProvedorLeitura) -> None:
    aviso = st.session_state.pop("_aviso_leitura", None)
    if aviso:
        st.warning(aviso)
    st.subheader("1. Ficha e referência da SESAB")
    arquivo = st.file_uploader(
        "Ficha / BDV (PDF, JPG ou PNG)",
        type=["pdf", "jpg", "jpeg", "png"],
        key="w_arquivo",
    )
    dados_ficha = _guardar_bytes("_bytes_ficha", arquivo) if arquivo is not None else None
    if info.erro:
        st.error(info.erro)
    elif info.mensagem:
        st.info(info.mensagem)
    with st.expander("Aviso de LGPD antes da leitura automática", expanded=not info.api_key):
        st.markdown(texto_lgpd(info.provedor))
    confirmou = st.checkbox(_rotulo_lgpd(info), key="w_lgpd")
    auditar_auto = st.button("Auditar ficha automaticamente", type="primary", width="stretch")
    colunas = st.columns(3)
    with colunas[0]:
        st.button("Exemplo sem glosa", width="stretch", on_click=_carregar_exemplo, args=("ficha_correta.json",))
    with colunas[1]:
        st.button("Exemplo com erros", width="stretch", on_click=_carregar_exemplo, args=("ficha_com_erros.json",))
    with colunas[2]:
        st.button("Limpar formulário", width="stretch", on_click=_carregar_em_branco)

    if (
        dados_ficha
        and arquivo is not None
        and getattr(arquivo, "type", "") == "application/pdf"
        and not auditar_auto
        and len(dados_ficha) <= _LIMITE_TEXTO_LOCAL
    ):
        try:
            texto = texto_de_pdf(dados_ficha)
        except Exception:
            texto = ""
        if texto.strip():
            with st.expander("Texto extraído do PDF neste computador (não sai daqui se você não confirmar a LGPD)"):
                st.text(texto[:8000])
    assinatura = ""
    if arquivo is not None:
        assinatura = f"{getattr(arquivo, 'name', '')}:{getattr(arquivo, 'size', 0)}"
    if auditar_auto:
        _auditar_automatico(arquivo, confirmou, config, info)
    elif (
        confirmou
        and info.api_key
        and arquivo is not None
        and assinatura
        and st.session_state.get("_pipeline_feito") != assinatura
    ):
        _auditar_automatico(arquivo, confirmou, config, info)

    st.markdown("**Referência da SESAB para a regra R4**")
    _bloco_referencia(config, info)
    referencia = st.session_state.referencia
    if referencia:
        st.success(
            "Referência em uso — "
            f"paciente: {referencia.get('paciente') or '—'} · "
            f"idade: {referencia.get('idade') or '—'} · "
            f"{referencia.get('unidade_origem') or '—'} → {referencia.get('unidade_destino') or '—'}"
        )
    else:
        st.warning("Sem referência da SESAB. A regra R4 vai apontar os quatro campos.")


def _carregar_em_branco() -> None:
    from src.modelos import ficha_vazia

    vazia = ficha_vazia()
    st.session_state.aud_iniciado = True
    st.session_state.ficha_extraida = copy.deepcopy(vazia)
    st.session_state.rotas = []
    st.session_state.referencia = None
    st.session_state.nome_arquivo = ""
    st.session_state.resultado = None
    st.session_state.texto_pdf = ""
    st.session_state.coords = {}
    st.session_state.pop("_bytes_ficha", None)
    st.session_state.pop("_bytes_ref", None)
    st.session_state.pop("_pipeline_feito", None)
    st.session_state.pop("panorama", None)
    aplicar_ficha(vazia)
    for chave, _rotulo in TRECHOS_UI:
        st.session_state.pop(f"w_rota_{chave}", None)


def _ler_arquivo(arquivo: Any, confirmou: bool, config: dict[str, Any], referencia: bool) -> None:
    if arquivo is None:
        st.error("Envie um PDF, JPG ou PNG.")
        return
    if int(getattr(arquivo, "size", 0) or 0) > 20 * 1024 * 1024:
        st.error("O arquivo passa de 20 MB. Envie um PDF ou uma foto menor.")
        return
    chave = "_bytes_ref" if referencia else "_bytes_ficha"
    dados = _guardar_bytes(chave, arquivo)
    nome = getattr(arquivo, "name", None) or "ficha"
    info = _info_leitura(config)
    usa_api = bool(confirmou and info.provedor and info.api_key)
    with st.spinner(_texto_espera(info, referencia, usa_api)):
        try:
            _ler_conteudo(dados, nome, confirmou, config, referencia, info)
        except (VisaoError, LeituraArquivoError, ValueError) as exc:
            st.error(str(exc))
        except Exception:
            logger.error("falha na leitura tipo=%s", "referencia" if referencia else "ficha")
            st.error(
                "Não foi possível concluir a leitura. Nada da ficha foi gravado. "
                "Tente de novo ou preencha à mão."
            )
        finally:
            gc.collect()


def _ler_conteudo(
    dados: bytes,
    nome: str,
    confirmou: bool,
    config: dict[str, Any],
    referencia: bool,
    info: ProvedorLeitura,
) -> None:
    if confirmou and info.provedor and info.api_key:
        lado = min(int(config.get("visao_largura_max_px", 1568)), 1568)
        lido = ler_arquivo_por_visao(
            dados,
            nome,
            info.modelo,
            info.api_key,
            int(config["anthropic_max_tokens"]),
            max_paginas=int(config.get("visao_max_paginas", 4)),
            lado_max_imagem=lado,
            referencia=referencia,
            provedor=info.provedor,
        )
        if referencia:
            st.session_state.referencia = lido
            st.success("Referência lida. Confira os quatro campos abaixo antes de auditar.")
        else:
            st.session_state.ficha_extraida = copy.deepcopy(lido)
            st.session_state.nome_arquivo = nome
            st.session_state.texto_pdf = ""
            st.session_state.resultado = None
            aplicar_ficha(lido)
            st.rerun()
        return
    if confirmou and info.erro:
        st.error(info.erro)
        return
    if confirmou and not info.api_key:
        st.error(
            "Você confirmou o envio, mas nenhuma chave de leitura está configurada "
            "(GEMINI_API_KEY ou ANTHROPIC_API_KEY)."
        )
        return
    texto = ""
    if nome.lower().endswith(".pdf"):
        if len(dados) > _LIMITE_TEXTO_LOCAL:
            st.session_state["_aviso_leitura"] = (
                "Este PDF é grande para extrair o texto neste servidor. "
                "Confirme o aviso de LGPD para enviar o arquivo direto à API, ou preencha a ficha à mão."
            )
            if not referencia:
                from src.modelos import ficha_vazia

                vazia = ficha_vazia()
                st.session_state.ficha_extraida = vazia
                st.session_state.nome_arquivo = nome
                st.session_state.resultado = None
                aplicar_ficha(vazia)
                st.rerun()
            return
        texto = texto_de_pdf(dados)
    if not texto.strip():
        st.warning(
            "Este arquivo não tem texto embutido. Sem a leitura por visão, preencha a ficha à mão "
            "ou confirme o aviso de LGPD depois de configurar a chave."
        )
        if not referencia:
            from src.modelos import ficha_vazia

            st.session_state.ficha_extraida = ficha_vazia()
            st.session_state.nome_arquivo = nome
            st.session_state.resultado = None
            aplicar_ficha(ficha_vazia())
            st.rerun()
        return
    pacote = ler_texto_local(texto)
    if referencia:
        if pacote.get("referencia"):
            st.session_state.referencia = pacote["referencia"]
            st.success("Referência lida do texto do PDF, sem usar a API.")
        else:
            st.info("O PDF não trouxe referência estruturada. Preencha os quatro campos à mão.")
        return
    st.session_state.ficha_extraida = copy.deepcopy(pacote["ficha"])
    st.session_state.nome_arquivo = nome
    st.session_state.texto_pdf = texto
    st.session_state.resultado = None
    if pacote.get("referencia") and not st.session_state.referencia:
        st.session_state.referencia = pacote["referencia"]
    if pacote.get("rotas"):
        st.session_state.rotas = pacote["rotas"]
    aplicar_ficha(pacote["ficha"])
    st.rerun()


def _bloco_referencia(config: dict[str, Any], info: ProvedorLeitura) -> None:
    if info.nome:
        st.caption(f"A leitura deste documento também vai para {info.nome}, com a mesma confirmação de LGPD.")
    referencias = listar_referencias()
    rotulos = ["—"] + [
        f"#{item['id']} · {item.get('paciente') or 'sem nome'} · {item.get('unidade_origem') or '?'} → {item.get('unidade_destino') or '?'}"
        for item in referencias
    ]
    escolha = st.selectbox("Buscar referência já cadastrada", rotulos, key="w_ref_lista")
    if st.button("Usar referência selecionada") and escolha != "—":
        indice = rotulos.index(escolha) - 1
        item = referencias[indice]
        st.session_state.referencia = {
            "id": item["id"],
            "paciente": item.get("paciente"),
            "idade": item.get("idade"),
            "unidade_origem": item.get("unidade_origem"),
            "unidade_destino": item.get("unidade_destino"),
        }
        st.rerun()

    with st.expander("Cadastrar referência agora"):
        paciente = st.text_input("Paciente na SESAB", key="w_ref_paciente")
        idade = st.text_input("Idade na SESAB", key="w_ref_idade")
        origem = st.text_input("Unidade de origem na SESAB", key="w_ref_origem")
        destino = st.text_input("Unidade de destino na SESAB", key="w_ref_destino")
        if st.button("Guardar e usar esta referência"):
            try:
                novo_id = salvar_referencia(
                    paciente.strip() or None,
                    idade.strip() or None,
                    origem.strip() or None,
                    destino.strip() or None,
                    None,
                    None,
                    st.session_state.usuario["id"],
                    config.get("fuso_horario", "America/Bahia"),
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state.referencia = {
                    "id": novo_id,
                    "paciente": paciente.strip() or None,
                    "idade": idade.strip() or None,
                    "unidade_origem": origem.strip() or None,
                    "unidade_destino": destino.strip() or None,
                }
                st.rerun()

    segundo = st.file_uploader(
        "Ou anexe o segundo documento da SESAB (PDF, JPG ou PNG)",
        type=["pdf", "jpg", "jpeg", "png"],
        key="w_arquivo_ref",
    )
    if segundo is not None:
        _guardar_bytes("_bytes_ref", segundo)
    if st.button("Ler documento de referência"):
        _ler_arquivo(segundo, st.session_state.get("w_lgpd", False), config, referencia=True)


def _secao_rotas(config: dict[str, Any]) -> None:
    pendentes = st.session_state.pop("_enderecos_pendentes", None)
    if isinstance(pendentes, dict):
        for chave, par in pendentes.items():
            if not isinstance(par, tuple) or len(par) != 2:
                continue
            st.session_state[f"w_end_o_{chave}"] = par[0]
            st.session_state[f"w_end_d_{chave}"] = par[1]
            st.session_state.pop(f"w_rota_{chave}", None)
    st.subheader("2. Rotas dos três trechos")
    if obter_segredo("GOOGLE_MAPS_API_KEY"):
        st.caption(
            "A referência é o Google Maps. O cálculo pela API usa o trânsito de agora, "
            "não o trânsito da hora da remoção. Para o horário real, abra o link do Maps "
            "e informe KM e minutos no modo manual."
        )
    else:
        st.caption(
            "Cálculo automático pelo OpenStreetMap/OSRM, gratuito e sem trânsito em tempo real. "
            "O link do Google Maps ao lado serve para conferir o trecho."
        )
    st.session_state.setdefault("coords", {})
    if st.session_state.get("erro_endereco"):
        st.error(st.session_state.pop("erro_endereco"))
    unidades = listar_unidades()
    base = _base_texto()
    origem_nome = st.session_state.get("w_unidade_origem", "")
    destino_nome = st.session_state.get("w_unidade_destino", "")
    padroes = {
        "base_origem": (base, _endereco_unidade(origem_nome, unidades)),
        "origem_destino": (_endereco_unidade(origem_nome, unidades), _endereco_unidade(destino_nome, unidades)),
        "destino_base": (_endereco_unidade(destino_nome, unidades), base),
    }
    chave_google = obter_segredo("GOOGLE_MAPS_API_KEY")
    for chave, rotulo in TRECHOS_UI:
        with st.container(border=True):
            st.markdown(f"**{rotulo}**")
            origem_padrao, destino_padrao = padroes[chave]
            if f"w_end_o_{chave}" not in st.session_state:
                st.session_state[f"w_end_o_{chave}"] = origem_padrao
            if f"w_end_d_{chave}" not in st.session_state:
                st.session_state[f"w_end_d_{chave}"] = destino_padrao
            c1, c2 = st.columns(2)
            with c1:
                st.text_input("De (endereço ou lat,lng)", key=f"w_end_o_{chave}")
                if chave_google and st.button("Sugerir origem", key=f"sug_o_{chave}"):
                    _sugerir(chave, "o", chave_google)
            with c2:
                st.text_input("Para (endereço ou lat,lng)", key=f"w_end_d_{chave}")
                if chave_google and st.button("Sugerir destino", key=f"sug_d_{chave}"):
                    _sugerir(chave, "d", chave_google)
            _aplicar_sugestao(chave, "o", chave_google)
            _aplicar_sugestao(chave, "d", chave_google)
            origem_txt = st.session_state.get(f"w_end_o_{chave}", "")
            destino_txt = st.session_state.get(f"w_end_d_{chave}", "")
            if origem_txt and destino_txt:
                st.markdown(f"[Abrir este trecho no Google Maps]({link_google_maps(origem_txt, destino_txt)})")
            botoes = st.columns(2)
            with botoes[0]:
                if st.button(rotulo_botao_rota(chave_google), key=f"calc_{chave}"):
                    _calcular(chave, config, chave_google)
            with botoes[1]:
                st.caption("Modo manual: números que você viu no Maps.")
            m1, m2, m3 = st.columns(3)
            with m1:
                st.text_input("KM da rota usada", key=f"w_man_km_{chave}")
                st.text_input("Minutos da rota usada", key=f"w_man_min_{chave}")
            with m2:
                st.text_input("KM da alternativa", key=f"w_man_km2_{chave}")
                st.text_input("Minutos da alternativa", key=f"w_man_min2_{chave}")
            with m3:
                st.text_input("Descrição da rota usada", key=f"w_man_desc_{chave}")
                st.text_input("Descrição da alternativa", key=f"w_man_desc2_{chave}")
            if st.button("Usar estes números manuais", key=f"man_{chave}"):
                _aplicar_manual(chave, config)
            _mostrar_opcoes(chave)


def _sugerir(trecho: str, lado: str, api_key: str) -> None:
    campo = f"w_end_{lado}_{trecho}"
    try:
        sugestoes = sugerir_enderecos(st.session_state.get(campo, ""), api_key)
    except RotasError as exc:
        st.error(str(exc))
        return
    st.session_state[f"sugs_{lado}_{trecho}"] = sugestoes
    if not sugestoes:
        st.info("Nenhum endereço encontrado. Você pode digitar o endereço ou lat,lng.")


def _usar_endereco(trecho: str, lado: str, place_id: str, api_key: str) -> None:
    """Roda antes dos widgets, para poder preencher o campo de endereço."""

    try:
        detalhe = detalhar_endereco(place_id, api_key)
    except RotasError as exc:
        st.session_state["erro_endereco"] = str(exc)
        return
    endereco = detalhe.get("endereco") or ""
    st.session_state[f"w_end_{lado}_{trecho}"] = endereco
    st.session_state.setdefault("coords", {})
    st.session_state.coords[f"{trecho}_{lado}"] = {
        "texto": endereco,
        "lat": detalhe.get("latitude"),
        "lng": detalhe.get("longitude"),
    }


def _aplicar_sugestao(trecho: str, lado: str, api_key: str) -> None:
    sugestoes = st.session_state.get(f"sugs_{lado}_{trecho}") or []
    if not sugestoes:
        return
    rotulos = [item["descricao"] for item in sugestoes]
    escolha = st.selectbox("Endereços encontrados", rotulos, key=f"pick_{lado}_{trecho}")
    item = next(sugerido for sugerido in sugestoes if sugerido["descricao"] == escolha)
    st.button(
        "Usar este endereço",
        key=f"usar_{lado}_{trecho}",
        on_click=_usar_endereco,
        args=(trecho, lado, item["place_id"], api_key),
    )


def _coordenada(trecho: str, lado: str) -> tuple[float | None, float | None]:
    texto = st.session_state.get(f"w_end_{lado}_{trecho}", "")
    guardado = st.session_state.coords.get(f"{trecho}_{lado}") or {}
    if guardado.get("texto") != texto:
        return None, None
    return guardado.get("lat"), guardado.get("lng")


def _calcular(trecho: str, config: dict[str, Any], api_key: str) -> None:
    lat_o, lng_o = _coordenada(trecho, "o")
    lat_d, lng_d = _coordenada(trecho, "d")
    try:
        rota = calcular_trecho(
            trecho,
            st.session_state.get(f"w_end_o_{trecho}", ""),
            st.session_state.get(f"w_end_d_{trecho}", ""),
            api_key,
            config.get("fuso_horario", "America/Bahia"),
            lat_o,
            lng_o,
            lat_d,
            lng_d,
        )
    except RotasError as exc:
        st.error(str(exc))
        return
    _substituir_rota(rota)
    st.rerun()


def _aplicar_manual(trecho: str, config: dict[str, Any]) -> None:
    try:
        km = parse_km(st.session_state.get(f"w_man_km_{trecho}", ""))
        minutos = parse_minutos(st.session_state.get(f"w_man_min_{trecho}", ""))
        km_alt = parse_km(st.session_state.get(f"w_man_km2_{trecho}", ""))
        min_alt = parse_minutos(st.session_state.get(f"w_man_min2_{trecho}", ""))
        if km is None or minutos is None:
            raise RotasError("Informe o KM e os minutos da rota usada.")
        rota = rota_manual(
            trecho,
            km,
            minutos,
            st.session_state.get(f"w_man_desc_{trecho}", ""),
            st.session_state.get(f"w_end_o_{trecho}", ""),
            st.session_state.get(f"w_end_d_{trecho}", ""),
            config.get("fuso_horario", "America/Bahia"),
            km_alt,
            min_alt,
            st.session_state.get(f"w_man_desc2_{trecho}", ""),
        )
    except (RotasError, ValueError) as exc:
        st.error(str(exc))
        return
    _substituir_rota(rota)
    st.rerun()


def _mostrar_opcoes(trecho: str) -> None:
    rota = next((item for item in st.session_state.rotas if item.get("trecho") == trecho), None)
    if not rota or not rota.get("opcoes"):
        st.caption("Este trecho ainda não tem rota calculada.")
        return
    opcoes = rota["opcoes"]
    rotulos = [_rotulo_opcao(opcao, indice) for indice, opcao in enumerate(opcoes)]
    indice = next((i for i, opcao in enumerate(opcoes) if opcao.get("selecionada")), 0)
    chave = f"w_rota_{trecho}"
    if chave not in st.session_state:
        st.session_state[chave] = rotulos[indice]
    st.radio("Rota adotada neste trecho", rotulos, key=chave)
    fontes = {"google": "Google", "openstreetmap": "OpenStreetMap/OSRM", "manual": "manual"}
    fonte = fontes.get(rota.get("fonte"), "manual")
    st.caption(f"Fonte: {fonte}. Registrado em {rota.get('calculado_em') or '—'}.")


def _auditar_automatico(arquivo: Any, confirmou: bool, config: dict[str, Any], info: ProvedorLeitura) -> None:
    if arquivo is None:
        st.error("Envie um PDF, JPG ou PNG.")
        return
    if not confirmou:
        st.error("Confirme o aviso de LGPD antes de auditar automaticamente.")
        return
    if not info.api_key:
        st.error(info.erro or "Configure GEMINI_API_KEY ou ANTHROPIC_API_KEY para a leitura automática.")
        return
    if int(getattr(arquivo, "size", 0) or 0) > 20 * 1024 * 1024:
        st.error("O arquivo passa de 20 MB. Envie um PDF ou uma foto menor.")
        return
    assinatura = f"{getattr(arquivo, 'name', '')}:{getattr(arquivo, 'size', 0)}"
    dados = _guardar_bytes("_bytes_ficha", arquivo)
    nome = getattr(arquivo, "name", None) or "ficha"
    try:
        with st.status("Auditando a ficha…", expanded=True) as status:
            st.write("Passo 1: lendo a ficha")
            lido = ler_arquivo_por_visao(
                dados,
                nome,
                info.modelo,
                info.api_key,
                int(config["anthropic_max_tokens"]),
                max_paginas=int(config.get("visao_max_paginas", 4)),
                lado_max_imagem=min(int(config.get("visao_largura_max_px", 1568)), 1568),
                referencia=False,
                provedor=info.provedor,
            )
            st.write("Passo 2: calculando as rotas dos três trechos")
            rotas = calcular_tres_trechos(lido, config, obter_segredo("GOOGLE_MAPS_API_KEY"))
            st.write("Passo 3: rodando as regras R1 a R9")
            resultado = executar_auditoria(lido, rotas, st.session_state.get("referencia"), config)
            panorama = montar_panorama(lido, rotas, config)
            status.update(label="Auditoria concluída", state="complete", expanded=False)
    except (VisaoError, LeituraArquivoError, ValueError) as exc:
        st.session_state["_pipeline_feito"] = assinatura
        st.error(str(exc))
        return
    except Exception:
        logger.error("falha na auditoria automatica")
        st.session_state["_pipeline_feito"] = assinatura
        st.error(
            "Não foi possível concluir a auditoria automática. Nada da ficha foi gravado. "
            "Tente de novo ou preencha à mão."
        )
        return
    st.session_state.ficha_extraida = copy.deepcopy(lido)
    st.session_state.ficha_revisada = copy.deepcopy(lido)
    st.session_state.nome_arquivo = nome
    st.session_state.texto_pdf = ""
    st.session_state.rotas = rotas
    st.session_state.resultado = resultado
    st.session_state.panorama = panorama
    st.session_state["_pipeline_feito"] = assinatura
    st.session_state["_enderecos_pendentes"] = pares_de_endereco(lido, config)
    aplicar_ficha(lido)
    st.rerun()


def _recalcular_e_auditar(config: dict[str, Any]) -> None:
    ficha, erros_formulario = ler_ficha()
    if erros_formulario:
        for mensagem in erros_formulario:
            st.error(mensagem)
        return
    pacote = auditar_ficha_completa(
        ficha,
        config,
        obter_segredo("GOOGLE_MAPS_API_KEY"),
        st.session_state.get("referencia"),
    )
    st.session_state.ficha_revisada = ficha
    st.session_state.rotas = pacote["rotas"]
    st.session_state.resultado = pacote["resultado"]
    st.session_state.panorama = pacote["panorama"]
    st.session_state["_enderecos_pendentes"] = pares_de_endereco(ficha, config)
    st.rerun()


def _painel_resultado(config: dict[str, Any]) -> None:
    resultado = st.session_state.resultado
    if not resultado:
        return
    erros = resultado.get("erros") or []
    if resultado.get("status") == "aprovada" and not erros:
        st.success("Sem pendências (pronta para faturar).")
    else:
        st.error(f"Com {len(erros)} pendência(s) encontrada(s).")
        for erro in erros:
            st.markdown(
                f"- **{erro.get('regra', '')}** · {erro.get('trecho', '')}: "
                f"{erro.get('problema', '')} {erro.get('correcao', '')}"
            )
    st.subheader("Panorama de KM e horários (BDV × mapa)")
    panorama = st.session_state.get("panorama") or []
    if panorama:
        visivel = [
            {chave: valor for chave, valor in linha.items() if chave not in {"Mapa", "erro", "trecho"}}
            for linha in panorama
        ]
        st.dataframe(pd.DataFrame(visivel), width="stretch", hide_index=True)
        for linha in panorama:
            if linha.get("erro"):
                st.warning(f"{linha.get('Trecho')}: {linha['erro']}")
            if linha.get("Mapa"):
                st.markdown(f"[{linha.get('Trecho')} no Google Maps]({linha['Mapa']})")
    else:
        st.caption("O panorama aparece depois da auditoria automática.")
    st.caption("Se um endereço não foi localizado, corrija aqui e recalcule.")
    st.text_input("Endereço de origem para as rotas", key="w_endereco_origem")
    st.text_input("Endereço de destino para as rotas", key="w_endereco_destino")
    if st.button("Corrigir endereços e recalcular"):
        _recalcular_e_auditar(config)
    ficha = st.session_state.get("ficha_revisada") or {}
    parecer = {
        "criado_em": agora_iso(config.get("fuso_horario", "America/Bahia")),
        "status": resultado["status"],
        "tarm_nome": st.session_state.usuario["nome_completo"],
        "viatura": ficha.get("viatura"),
        "equipe": ficha.get("equipe"),
        "paciente": ficha.get("paciente"),
        "erros": resultado["erros"],
    }
    st.download_button(
        "Baixar parecer desta ficha (PDF)",
        data=gerar_pdf_parecer(parecer),
        file_name="parecer_ficha.pdf",
        mime="application/pdf",
    )
    if st.button("Salvar auditoria no histórico"):
        _salvar(config)


def _salvar(config: dict[str, Any]) -> None:
    resultado = _auditar(config)
    if resultado is None:
        return
    ficha = st.session_state.ficha_revisada
    fuso = config.get("fuso_horario", "America/Bahia")
    auditoria_id = salvar_auditoria(
        st.session_state.usuario["id"],
        st.session_state.usuario["nome_completo"],
        st.session_state.nome_arquivo or "entrada_manual",
        ficha.get("viatura"),
        ficha.get("equipe"),
        ficha.get("paciente"),
        resultado["status"],
        resultado["erros"],
        st.session_state.ficha_extraida,
        ficha,
        st.session_state.rotas,
        st.session_state.referencia,
        fuso,
    )
    pasta = diretorio_dados()
    for chave_arquivo in ("_bytes_ficha", "_bytes_ref"):
        guardado = st.session_state.get(chave_arquivo)
        if not guardado:
            continue
        nome_arquivo, conteudo = guardado
        destino = gravar_upload(pasta, auditoria_id, nome_arquivo, conteudo)
        registrar_arquivo(auditoria_id, str(destino), nome_arquivo, fuso)
    st.success(f"Auditoria {auditoria_id} salva. Ela já entra no relatório mensal.")
