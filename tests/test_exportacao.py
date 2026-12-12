"""CSV, Excel e PDF do relatório saem com o conteúdo auditado."""

from __future__ import annotations

import io

import pdfplumber
from openpyxl import load_workbook

from src.exportacao import gerar_csv, gerar_pdf, gerar_xlsx
from src.relatorios import agregar


def _auditorias():
    return [
        {
            "criado_em": "2026-03-26T10:00:00-03:00",
            "tarm_nome": "Maria Souza",
            "viatura": "USA-12",
            "equipe": "Equipe Alfa",
            "paciente": "Maria das Dores Souza",
            "nome_arquivo": "correta.json",
            "status": "aprovada",
            "erros": [],
        },
        {
            "criado_em": "2026-04-02T11:00:00-03:00",
            "tarm_nome": "Maria Souza",
            "viatura": "USB-04",
            "equipe": "Equipe Beta",
            "paciente": "=Joao",
            "nome_arquivo": "erros.json",
            "status": "com_glosa_potencial",
            "erros": [
                {
                    "regra": "R1",
                    "trecho": "—",
                    "campo": "Carimbo do médico na origem",
                    "problema": "Carimbo ilegível",
                    "correcao": "Refazer o carimbo",
                }
            ],
        },
    ]


def test_agregado_e_csv():
    dados = _auditorias()
    resumo = agregar(dados)
    assert resumo["total"] == 2
    assert resumo["com_erro"] == 1
    assert resumo["percentual_erro"] == 50.0
    assert resumo["por_regra"]["R1"] == 1
    assert "R1" in resumo["destaque"]
    texto = gerar_csv(dados).decode("utf-8-sig")
    assert texto.startswith("data_hora;tarm;")
    assert "Maria das Dores Souza" in texto
    assert "R1" in texto
    assert "'=Joao" in texto


def test_excel_tem_abas_e_pdf_tem_a_regra(tmp_path):
    dados = _auditorias()
    resumo = agregar(dados)
    livro = load_workbook(io.BytesIO(gerar_xlsx(dados, resumo)))
    assert livro.sheetnames == ["Resumo", "Por regra", "Evolucao", "Detalhes"]
    assert livro["Resumo"]["B2"].value == 2
    pdf = gerar_pdf(dados, resumo, "Março e abril de 2026")
    assert pdf.startswith(b"%PDF")
    destino = tmp_path / "relatorio.pdf"
    destino.write_bytes(pdf)
    with pdfplumber.open(destino) as documento:
        texto = "\n".join(pagina.extract_text() or "" for pagina in documento.pages)
    assert "R1" in texto
    assert "glosa" in texto.lower()
