"""Regras, rotas, workflow, criptografia e o caso fictício da Gama Saúde."""

from __future__ import annotations

import pdfplumber

from src.gama.banco import abrir_pdf, autenticar, guardar_pdf, inicializar
from src.gama.calculos import (
    chegada_referencia,
    dentro_da_tolerancia,
    km_bdv,
    odometro_chegada_referencia,
    odometro_nao_diminui,
    ordem_cronologica,
    passou_meia_noite,
    permanencia_minutos,
    soma_fecha_com_total,
)
from src.gama.carimbos import classificar_carimbo
from src.gama.comparar import comparar_campos, grafia_identica
from src.gama.cripto import cifrar, decifrar
from src.gama.demo import gerar_pdf_demo, montar_caso_demo
from src.gama.leitura import documentos_faltando, identificar_documento, normalizar_campo, recortar_pagina
from src.gama.pendencias import confirmar_leitura, justificar, mensagem_horario, registrar_historico
from src.gama.regras_coord import aprovar, checklist_completo, nova_regra
from src.gama.rotas_ref import classificar_alternativas, descrever_provedor_mapas, escolher_referencia
from src.gama.unidades_cadastro import BASE_OFICIAL, pode_calcular_trecho
from src.gama.workflow import auditoria_parcial, avaliar_bloqueios, pode, transicionar


def test_grafia_carimbo_e_comparacao_ficticia():
    caso = montar_caso_demo()
    assert caso["etiqueta"].startswith("DEMONSTRAÇÃO")
    assert grafia_identica("UPA Fictícia do Litoral", "UPA Fictícia do Litoral")
    assert not grafia_identica(caso["sesab"]["nome_paciente"], caso["remocao"]["nome_paciente"])
    nomes = [item for item in caso["divergencias"] if item["campo"] == "nome_paciente"]
    assert nomes and nomes[0]["diagnostico"] == "abreviacao"
    assert caso["carimbo"] == "carimbo_ilegivel"
    assert classificar_carimbo(False, None, None) == "carimbo_ausente"
    assert classificar_carimbo(True, True, "") == "carimbo_incompleto"
    assert classificar_carimbo(True, True, "CRM-BA 0000") == "ok"


def test_horario_km_meia_noite_odometro_e_permanencia():
    referencia = chegada_referencia("02/02/2026 17:30", 7)
    assert referencia is not None
    assert referencia.strftime("%H:%M") == "17:37"
    assert km_bdv(10000, 10012) == 12
    assert odometro_chegada_referencia(10000, 10) == 10010
    assert not dentro_da_tolerancia(12, 10, 0)
    assert dentro_da_tolerancia(10.04, 10.0, 0, casas=1)
    assert passou_meia_noite("02/02/2026 23:50", "03/02/2026 00:08")
    assert not passou_meia_noite("02/02/2026 10:00", "02/02/2026 10:20")
    assert ordem_cronologica(["02/02/2026 17:30", "02/02/2026 17:42", "02/02/2026 18:00"])
    assert not ordem_cronologica(["02/02/2026 18:00", "02/02/2026 17:00"])
    assert not odometro_nao_diminui([10, 9])
    assert odometro_nao_diminui([10, 12, 12])
    assert permanencia_minutos("02/02/2026 17:42", "02/02/2026 18:00") == 18
    assert soma_fecha_com_total([10, 12], 22, 0)
    texto = mensagem_horario("17h30", 7, "17h37", "17h42", 5)
    assert "Diferença de +5 min" in texto
    assert "justifique a diferença" in texto


def test_rotas_referencia_e_fallback_google():
    opcoes = [{"km": 12, "minutos": 20}, {"km": 10, "minutos": 28}]
    classes = classificar_alternativas(opcoes)
    assert classes["menor_distancia"]["km"] == 10
    assert classes["mais_rapida"]["minutos"] == 20
    assert classes["mesma_rota"] is False
    assert escolher_referencia(opcoes, "pendente")["revisar"] is True
    assert escolher_referencia(opcoes, "menor_distancia")["rota"]["km"] == 10
    assert descrever_provedor_mapas("")["estimativa_sem_transito"] is True
    assert "Google Maps pendente" in descrever_provedor_mapas("")["aviso"]
    assert descrever_provedor_mapas("chave")["provedor"] == "google"


def test_sigla_ambigua_suspende_o_trecho():
    cadastro = [
        BASE_OFICIAL,
        {"nome": "UPA Norte Fictícia", "sigla": "UPA", "endereco": "Rua Norte", "place_id": "n", "validado": True},
        {"nome": "UPA Sul Fictícia", "sigla": "UPA", "endereco": "Rua Sul", "place_id": "s", "validado": True},
    ]
    resultado = pode_calcular_trecho("UPA", "GAMA", cadastro)
    assert resultado["calcular"] is False
    assert "ambígua" in resultado["motivo"]
    unica = pode_calcular_trecho("GAMA LAURO DE FREITAS", "GAMA", [BASE_OFICIAL])
    assert unica["calcular"] is True


def test_checklist_bloqueia_pronto_para_envio_e_permissoes():
    regra = nova_regra("manual", "1", "2026", "sesab", "nome_paciente", "bloqueante", True, "Nome idêntico.")
    assert regra["status_aprovacao"] == "pendente"
    assert checklist_completo([regra]) is False
    estado = {
        "documentos": ["sesab", "bdv"],
        "checklist_completo": False,
        "divergencias_abertas": 1,
        "leituras_pendentes": 1,
        "justificativas_pendentes": 1,
    }
    motivos = avaliar_bloqueios(estado)
    assert "documento_faltando:remocao" in motivos
    assert "checklist_oficial_incompleto" in motivos
    assert auditoria_parcial(estado)
    try:
        transicionar("Em análise", "Pronto para envio", estado)
        raise AssertionError("deveria bloquear")
    except PermissionError as exc:
        assert "Bloqueado" in str(exc)
    liberado = {
        "documentos": ["sesab", "remocao", "bdv"],
        "checklist_completo": True,
        "divergencias_abertas": 0,
        "leituras_pendentes": 0,
        "justificativas_pendentes": 0,
    }
    assert transicionar("Aguardando revisão", "Pronto para envio", liberado) == "Pronto para envio"
    assert transicionar("Pronto para envio", "Enviado", liberado) == "Enviado"
    assert pode("funcionario", "justificar")
    assert not pode("funcionario", "aprovar_regra")
    assert pode("coordenacao", "aprovar_regra")
    assert aprovar(regra)["status_aprovacao"] == "ativa"


def test_justificativa_nao_altera_valor_e_historico_guarda_versao():
    pendencia = {"valor_lido": "17h42", "status": "aberta"}
    confirmada = confirmar_leitura(pendencia)
    assert confirmada["valor_lido"] == "17h42"
    justificada = justificar(pendencia, "Horário real da fila fictícia.", True)
    assert justificada["valor_lido"] == "17h42"
    assert justificada["status"] == "aguardando_decisao"
    historico = registrar_historico([], "nova_versao", "funcionario", "versão 2")
    historico = registrar_historico(historico, "reauditoria", "auditor", "versão 1 preservada")
    assert [item["acao"] for item in historico] == ["nova_versao", "reauditoria"]


def test_criptografia_pdf_demo_e_recorte(tmp_path):
    pasta = tmp_path / "gama"
    pasta.mkdir()
    original = b"pdf ficticio"
    cifrado = cifrar(pasta, original)
    assert cifrado != original
    assert decifrar(pasta, cifrado) == original
    banco = pasta / "gama.db"
    inicializar(banco)
    usuario = autenticar(banco, "coordenacao", "coord12345")
    assert usuario is not None and usuario["perfil"] == "coordenacao"
    assert autenticar(banco, "coordenacao", "errada") is None
    pdf = gerar_pdf_demo(pasta / "demo.pdf")
    guardado = guardar_pdf(pasta, pdf.read_bytes())
    aberto = abrir_pdf(pasta, guardado)
    with pdfplumber.open(pdf) as documento:
        textos = [(pagina.extract_text() or "") for pagina in documento.pages]
    assert identificar_documento(textos[0]) == "sesab"
    assert identificar_documento(textos[1]) == "remocao"
    assert identificar_documento(textos[2]) == "bdv"
    assert documentos_faltando(["sesab", "bdv"]) == ["remocao"]
    jpeg = recortar_pagina(aberto, 0, (0.1, 0.1, 0.4, 0.8), dpi=110)
    assert jpeg.startswith(b"\xff\xd8")
    assert len(jpeg) < 200_000
    campo = normalizar_campo({"valor_lido": None, "status_leitura": "duvidoso", "pagina": 1, "confianca": 0.4})
    assert campo["valor_lido"] is None
    assert campo["status_leitura"] == "duvidoso"
