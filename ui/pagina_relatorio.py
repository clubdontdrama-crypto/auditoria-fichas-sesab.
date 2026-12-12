"""Relatório mensal, indicadores e exportação CSV, Excel e PDF."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from src.config import caminho_banco
from src.db import excluir_auditoria, listar_auditorias, listar_usuarios
from src.exportacao import gerar_csv, gerar_pdf, gerar_xlsx
from src.relatorios import agregar, rotulo_status
from src.tempo import fuso_configurado


def _quando(iso: str) -> str:
    """Mostra a data da auditoria como o TARM escreve na ficha."""

    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return iso or ""


def _periodo_iso(inicio: Any, fim: Any, fuso_nome: str) -> tuple[str, str]:
    fuso = fuso_configurado(fuso_nome)
    começo = datetime(inicio.year, inicio.month, inicio.day, 0, 0, 0, tzinfo=fuso)
    final = datetime(fim.year, fim.month, fim.day, 23, 59, 59, tzinfo=fuso)
    return começo.isoformat(timespec="seconds"), final.isoformat(timespec="seconds")


def render(config: dict[str, Any]) -> None:
    st.header("Relatório mensal")
    st.write("Veja onde a equipe mais erra o preenchimento e exporte o período para o faturamento.")
    fuso = config.get("fuso_horario", "America/Bahia")
    hoje = datetime.now(fuso_configurado(fuso)).date()
    inicio_mes = hoje.replace(day=1)
    periodo = st.date_input("Período", value=(inicio_mes, hoje), format="DD/MM/YYYY")
    if not isinstance(periodo, tuple) or len(periodo) != 2 or periodo[0] is None or periodo[1] is None:
        st.info("Selecione a data inicial e a data final.")
        return
    usuarios = listar_usuarios()
    rotulos = ["Todos"] + [f"{item['nome_completo']} ({item['login']})" for item in usuarios]
    mapa = {rotulos[0]: None}
    for rotulo, item in zip(rotulos[1:], usuarios):
        mapa[rotulo] = item["id"]
    coluna_a, coluna_b, coluna_c = st.columns(3)
    with coluna_a:
        tarm = st.selectbox("TARM", rotulos)
    with coluna_b:
        status = st.selectbox("Status", ["Todos", "Aprovada", "Com glosa potencial"])
    with coluna_c:
        termo = st.text_input("Viatura ou equipe")
    status_codigo = {"Todos": None, "Aprovada": "aprovada", "Com glosa potencial": "com_glosa_potencial"}[status]
    inicio_iso, fim_iso = _periodo_iso(periodo[0], periodo[1], fuso)
    auditorias = listar_auditorias(
        inicio_iso,
        fim_iso,
        mapa[tarm],
        status_codigo,
        termo.strip() or None,
        caminho_banco(),
    )
    resumo = agregar(auditorias)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Fichas", resumo["total"])
    m2.metric("Com glosa", resumo["com_erro"])
    m3.metric("Aprovadas", resumo["aprovadas"])
    m4.metric("% com erro", f"{resumo['percentual_erro']}%")
    st.info(resumo["destaque"])
    if resumo["por_regra"]:
        st.subheader("Erros por regra")
        st.bar_chart(
            pd.DataFrame({"Regra": list(resumo["por_regra"]), "Apontamentos": list(resumo["por_regra"].values())}),
            x="Regra",
            y="Apontamentos",
            x_label="Regra",
            y_label="Apontamentos",
        )
    colunas = st.columns(2)
    with colunas[0]:
        if resumo["por_trecho"]:
            st.subheader("Erros por trecho")
            st.bar_chart(
                pd.DataFrame({"Trecho": list(resumo["por_trecho"]), "Apontamentos": list(resumo["por_trecho"].values())}),
                x="Trecho",
                y="Apontamentos",
                horizontal=True,
            )
    with colunas[1]:
        if resumo["por_tarm"]:
            st.subheader("Erros por TARM")
            st.bar_chart(
                pd.DataFrame({"TARM": list(resumo["por_tarm"]), "Apontamentos": list(resumo["por_tarm"].values())}),
                x="TARM",
                y="Apontamentos",
                horizontal=True,
            )
    if resumo["por_viatura"]:
        st.subheader("Erros por viatura / equipe")
        st.bar_chart(
            pd.DataFrame({"Viatura": list(resumo["por_viatura"]), "Apontamentos": list(resumo["por_viatura"].values())}),
            x="Viatura",
            y="Apontamentos",
            horizontal=True,
        )
    if resumo["evolucao"]:
        st.subheader("Evolução do percentual com erro")
        evolucao = pd.DataFrame(resumo["evolucao"]).rename(columns={"mes": "Mês", "percentual": "Percentual com erro"})
        st.bar_chart(evolucao, x="Mês", y="Percentual com erro", x_label="Mês", y_label="Percentual com erro")
    if not auditorias:
        st.info("Nenhuma ficha neste filtro.")
        return
    tabela = pd.DataFrame(
        [
            {
                "Quando": _quando(item["criado_em"]),
                "TARM": item["tarm_nome"],
                "Viatura": item.get("viatura") or "",
                "Equipe": item.get("equipe") or "",
                "Paciente": item.get("paciente") or "",
                "Status": rotulo_status(item["status"]),
                "Apontamentos": len(item.get("erros") or []),
            }
            for item in auditorias
        ]
    )
    st.dataframe(tabela, width="stretch", hide_index=True)
    for item in auditorias:
        with st.expander(
            f"{_quando(item['criado_em'])} · {item.get('viatura') or 'sem viatura'} · "
            f"{rotulo_status(item['status'])} · {item.get('paciente') or 'sem paciente'}"
        ):
            if not item.get("erros"):
                st.write("Sem apontamentos.")
            else:
                for erro in item["erros"]:
                    st.markdown(
                        f"**{erro['regra']}** · {erro['trecho']} · {erro['campo']}  \n"
                        f"Problema: {erro['problema']}  \n"
                        f"O que corrigir: {erro['correcao']}"
                    )
            revisada = item.get("dados_revisados") or {}
            justificativas = (revisada.get("justificativas") or {}) if isinstance(revisada, dict) else {}
            textos = []
            for trecho in ("base_origem", "origem_destino", "destino_base"):
                bloco = justificativas.get(trecho) or {}
                if isinstance(bloco, dict) and (bloco.get("rota_km") or bloco.get("tempo_intercorrencia")):
                    textos.append(f"{trecho}: rota «{bloco.get('rota_km') or '—'}»; tempo «{bloco.get('tempo_intercorrencia') or '—'}»")
            if textos:
                st.caption("Justificativas registradas: " + " | ".join(textos))
    st.caption("CSV, Excel e PDF usam exatamente o período, o TARM, a viatura e o status filtrados acima.")
    subtitulo = f"Período {periodo[0].strftime('%d/%m/%Y')} a {periodo[1].strftime('%d/%m/%Y')}"
    csv_bytes = gerar_csv(auditorias)
    xlsx_bytes = gerar_xlsx(auditorias, resumo)
    pdf_bytes = gerar_pdf(auditorias, resumo, subtitulo)
    c1, c2, c3 = st.columns(3)
    with c1:
        st.download_button("Baixar CSV", csv_bytes, file_name="auditoria.csv", mime="text/csv", width="stretch")
    with c2:
        st.download_button(
            "Baixar Excel",
            xlsx_bytes,
            file_name="auditoria.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )
    with c3:
        st.download_button("Baixar PDF", pdf_bytes, file_name="auditoria.pdf", mime="application/pdf", width="stretch")

    if st.session_state.usuario["perfil"] == "admin":
        st.subheader("Excluir auditoria")
        opcoes = {
            f"#{item['id']} · {_quando(item['criado_em'])} · {item.get('paciente') or 'sem paciente'}": item["id"]
            for item in auditorias
        }
        escolha = st.selectbox("Auditoria", list(opcoes))
        if st.button("Excluir auditoria e os arquivos dela"):
            caminhos = excluir_auditoria(opcoes[escolha])
            for caminho in caminhos:
                arquivo = Path(caminho)
                if arquivo.is_file():
                    arquivo.unlink()
            st.success("Auditoria excluída.")
            st.rerun()
