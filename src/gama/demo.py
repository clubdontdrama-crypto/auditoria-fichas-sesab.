"""Processo fictício. Nenhum nome, horário ou unidade daqui é de um atendimento real."""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

from src.gama.carimbos import classificar_carimbo
from src.gama.comparar import comparar_campos
from src.gama.pendencias import mensagem_horario
from src.gama.regras_coord import checklist_completo, nova_regra


def sesab_ficticia() -> dict:
    return {
        "nome_paciente": "Helena Martins Costa",
        "idade": "54 anos",
        "data": "02/02/2026",
        "unidade_origem": "UPA Fictícia do Litoral",
        "unidade_destino": "Hospital Fictício da Orla",
    }


def remocao_ficticia() -> dict:
    return {
        "nome_paciente": "Helena M. Costa",
        "idade": "54 anos",
        "data": "03/02/2026",
        "unidade_origem": "UPA Fictícia do Litoral",
        "unidade_destino": "Hospital Fictício da Orla",
    }


def bdv_ficticio() -> dict:
    return {
        "paciente": "Helena Martins Costa",
        "idade": "54",
        "data": "02/02/2026",
        "condutor": "João Demo Condutor",
        "enfermeiro": "Marina Demo Enfermagem",
        "medico": "Paulo Demo Médico",
        "placa": "FIA0D00",
        "covid": "Não COVID-19",
        "tipo_transporte": "USA Adulto",
        "unidade_origem": "UPA Fictícia do Litoral",
        "unidade_destino": "Hospital Fictício da Orla",
    }


def gerar_pdf_demo(destino: Path) -> Path:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=14)
    pdf.cell(text="CENTRAL ESTADUAL DE REGULACAO")
    pdf.ln()
    pdf.set_font("Helvetica", size=11)
    pdf.multi_cell(0, 8, "FORMULARIO DE ATENDIMENTO PARA TRANSPORTE INTER-HOSPITALAR. DEMONSTRACAO. Paciente ficticio Helena Martins Costa.")
    pdf.add_page()
    pdf.set_font("Helvetica", size=14)
    pdf.cell(text="GAMA SAUDE - FICHA DE REMOCAO")
    pdf.ln()
    pdf.set_font("Helvetica", size=11)
    pdf.multi_cell(0, 8, "Registro Multidisciplinar. DEMONSTRACAO. Nome divergente de proposito: Helena M. Costa.")
    pdf.add_page()
    pdf.set_font("Helvetica", size=14)
    pdf.cell(text="GAMA SAUDE - BOLETIM DE VIAGEM")
    pdf.ln()
    pdf.set_font("Helvetica", size=11)
    pdf.multi_cell(0, 8, "Placa da ambulancia FIA0D00. DEMONSTRACAO. Horarios e KM inventados.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(bytes(pdf.output()))
    return destino


def montar_caso_demo() -> dict:
    """Caso etiquetado como demonstração: nome, carimbo, +5 min, KM, meia-noite e nova versão."""

    sesab = sesab_ficticia()
    remocao = remocao_ficticia()
    divergencias = comparar_campos(sesab, remocao, ("nome_paciente", "idade", "data", "unidade_origem", "unidade_destino"))
    carimbo = classificar_carimbo(True, False, "")
    mensagem = mensagem_horario("17h30", 7, "17h37", "17h42", 5)
    regra = nova_regra(
        "checklist fictício da coordenação",
        "0",
        "não vigente",
        "bdv",
        "chegada_origem_hora",
        "bloqueante",
        True,
        "Diferença de horário exige conferência ou justificativa.",
    )
    return {
        "etiqueta": "DEMONSTRAÇÃO — dados fictícios",
        "sesab": sesab,
        "remocao": remocao,
        "bdv": bdv_ficticio(),
        "divergencias": divergencias,
        "carimbo": carimbo,
        "mensagem_horario": mensagem,
        "km_bdv": 12.0,
        "km_referencia": 10.0,
        "meia_noite": ("02/02/2026 23:50", "03/02/2026 00:08"),
        "justificativa": "Demonstração: o horário registrado é o real por causa de uma fila fictícia.",
        "versoes": [1, 2],
        "regra_pendente": regra,
        "checklist_completo": checklist_completo([regra]),
    }
