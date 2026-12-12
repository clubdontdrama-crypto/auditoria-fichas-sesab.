"""Regras R1 a R9, incluindo limites de tolerância e virada de meia-noite."""

from __future__ import annotations

import copy

from src.regras import REGISTRO
from src.tempo import diagnostico_data, minutos_entre
from src.texto import textos_identicos
from tests.fabrica import codigos, pacote_ok, resultado


def test_registro_tem_as_nove_regras():
    assert [codigo for codigo, _funcao in REGISTRO] == [f"R{n}" for n in range(1, 10)]


def test_ficha_correta_nao_tem_glosa():
    assert resultado(pacote_ok())["status"] == "aprovada"
    assert codigos(pacote_ok()) == set()


def test_r1_carimbo_ilegivel_e_nao_confirmado():
    pacote = pacote_ok()
    pacote["ficha"]["carimbo_medico_origem"]["legivel"] = False
    assert codigos(pacote) == {"R1"}
    pacote["ficha"]["carimbo_medico_destino"]["legivel"] = None
    assert codigos(pacote) == {"R1"}


def test_r2_outro_profissional_sem_email_e_excecao_com_email():
    pacote = pacote_ok()
    pacote["ficha"]["carimbo_medico_destino"]["outro_profissional"] = True
    assert "R2" in codigos(pacote)
    pacote["ficha"]["email_autorizacao_sesab"] = True
    assert "R2" not in codigos(pacote)


def test_r2_nao_confirmado_e_conservador():
    pacote = pacote_ok()
    pacote["ficha"]["carimbo_medico_origem"]["outro_profissional"] = None
    assert "R2" in codigos(pacote)


def test_r3_ano_curto_data_inexistente_e_horario_incompleto():
    pacote = pacote_ok()
    pacote["ficha"]["datas"] = ["26/03/26"]
    assert "R3" in codigos(pacote)
    pacote = pacote_ok()
    pacote["ficha"]["datas"] = ["31/02/2026"]
    assert "R3" in codigos(pacote)
    pacote = pacote_ok()
    pacote["ficha"]["bdv"]["saida_base"]["horario"] = "08:00"
    assert "R3" in codigos(pacote)
    assert diagnostico_data("29/02/2024") is None
    assert diagnostico_data("29/02/2026") is not None
    assert diagnostico_data("26/3/2026") is not None


def test_r4_ignora_so_acento_caixa_e_espaco():
    assert textos_identicos("São  Rafael", "sao rafael")
    assert textos_identicos("MARIA  DAS DORES", "maria das dores")
    assert not textos_identicos("67", "67 anos")
    assert not textos_identicos("UPA-Cajazeiras", "UPA Cajazeiras")
    pacote = pacote_ok()
    pacote["ficha"]["idade"] = "67 anos"
    erros = resultado(pacote)["erros"]
    idade = next(erro for erro in erros if erro["regra"] == "R4" and erro["campo"] == "Idade")
    assert "Na ficha" in idade["problema"] and "Na SESAB" in idade["problema"]
    pacote = pacote_ok()
    pacote["referencia"] = None
    assert sum(1 for erro in resultado(pacote)["erros"] if erro["regra"] == "R4") == 4


def test_r5_alternativa_melhor_exige_justificativa():
    pacote = pacote_ok()
    pacote["rotas"][0]["opcoes"][1] = {"km": 10, "minutos": 30, "descricao": "mais curta", "selecionada": False}
    assert "R5" in codigos(pacote)
    pacote["ficha"]["justificativas"]["base_origem"]["rota_km"] = "Seguimos pela avenida principal por orientação da regulação."
    assert "R5" not in codigos(pacote)


def test_r5_alternativa_mais_rapida_e_rota_ausente():
    pacote = pacote_ok()
    pacote["rotas"][0]["opcoes"][1] = {"km": 20, "minutos": 10, "descricao": "mais rápida", "selecionada": False}
    assert "R5" in codigos(pacote)
    pacote = pacote_ok()
    pacote["rotas"] = []
    assert codigos(pacote) >= {"R5", "R6", "R7"}


def test_r5_justificativa_em_branco_nao_conta():
    pacote = pacote_ok()
    pacote["rotas"][0]["opcoes"][1]["km"] = 1
    pacote["ficha"]["justificativas"]["base_origem"]["rota_km"] = "   "
    assert "R5" in codigos(pacote)


def test_r6_limites_da_tolerancia():
    def com_km(km_chegada: float) -> set[str]:
        pacote = pacote_ok()
        pacote["ficha"]["bdv"]["chegada_origem"]["km"] = km_chegada
        return codigos(pacote)

    # Saída 10000 e Maps 12 km. 11,5 a menos passa; 11,49 não. 0 a mais passa; 0,01 não.
    assert "R6" not in com_km(10011.5)
    assert "R6" in com_km(10011.49)
    assert "R6" not in com_km(10012)
    assert "R6" in com_km(10012.01)


def test_r6_rota_justificada_precisa_bater_com_o_hodometro():
    pacote = pacote_ok()
    pacote["ficha"]["bdv"]["chegada_origem"]["km"] = 10020
    pacote["ficha"]["justificativas"]["base_origem"]["rota_km"] = "Desvio pela avenida paralela."
    pacote["ficha"]["justificativas"]["base_origem"]["km_rota_justificada"] = 20
    assert "R6" not in codigos(pacote)
    pacote["ficha"]["justificativas"]["base_origem"]["km_rota_justificada"] = 12
    assert "R6" in codigos(pacote)


def test_r7_tempo_a_mais_a_menos_e_meia_noite():
    pacote = pacote_ok()
    pacote["ficha"]["bdv"]["chegada_origem"]["horario"] = "26/03/2026 08:10"
    assert "R7" not in codigos(pacote)
    pacote["ficha"]["bdv"]["chegada_origem"]["horario"] = "26/03/2026 08:35"
    assert "R7" in codigos(pacote)
    pacote["ficha"]["justificativas"]["base_origem"]["tempo_intercorrencia"] = (
        "Tempo excedido no trajeto da base à origem devido ao trânsito intenso na avenida paralela."
    )
    assert "R7" not in codigos(pacote)

    pacote = pacote_ok()
    pacote["ficha"]["datas"] = ["26/03/2026", "27/03/2026"]
    pacote["ficha"]["bdv"]["saida_base"]["horario"] = "26/03/2026 23:40"
    pacote["ficha"]["bdv"]["chegada_origem"]["horario"] = "27/03/2026 00:00"
    pacote["ficha"]["bdv"]["saida_origem"]["horario"] = "27/03/2026 00:20"
    pacote["ficha"]["bdv"]["chegada_destino"]["horario"] = "27/03/2026 00:45"
    pacote["ficha"]["bdv"]["saida_destino"]["horario"] = "27/03/2026 01:05"
    pacote["ficha"]["bdv"]["chegada_base"]["horario"] = "27/03/2026 01:30"
    assert codigos(pacote) == set()
    assert minutos_entre("26/03/2026 23:50", "27/03/2026 00:10") == 20


def test_r7_horario_que_volta_no_mesmo_dia_nao_soma_24h():
    pacote = pacote_ok()
    pacote["ficha"]["bdv"]["chegada_origem"]["horario"] = "26/03/2026 07:50"
    assert "R7" in codigos(pacote)
    assert "R9" in codigos(pacote)


def test_r8_limite_inclusivo_e_justificativa():
    def permanencia(saida_origem: str, chegada_destino: str, saida_destino: str, chegada_base: str, texto: str | None = None):
        pacote = pacote_ok()
        bdv = pacote["ficha"]["bdv"]
        bdv["saida_origem"]["horario"] = saida_origem
        bdv["chegada_destino"]["horario"] = chegada_destino
        bdv["saida_destino"]["horario"] = saida_destino
        bdv["chegada_base"]["horario"] = chegada_base
        pacote["ficha"]["justificativas"]["permanencia_origem"] = texto
        return codigos(pacote)

    assert "R8" not in permanencia("26/03/2026 08:50", "26/03/2026 09:15", "26/03/2026 09:35", "26/03/2026 10:00")
    assert "R8" in permanencia("26/03/2026 08:51", "26/03/2026 09:16", "26/03/2026 09:36", "26/03/2026 10:01")
    assert "R8" not in permanencia(
        "26/03/2026 08:51",
        "26/03/2026 09:16",
        "26/03/2026 09:36",
        "26/03/2026 10:01",
        "Estabilização clínica do paciente.",
    )


def test_r9_hodometro_rasura_incerto_e_campo_obrigatorio():
    pacote = pacote_ok()
    pacote["ficha"]["bdv"]["chegada_base"]["km"] = 10010
    assert "R9" in codigos(pacote)
    pacote = pacote_ok()
    pacote["ficha"]["rasuras_sinalizadas"] = None
    assert "R9" in codigos(pacote)
    pacote["ficha"]["rasuras_sinalizadas"] = True
    assert "R9" in codigos(pacote)
    pacote = pacote_ok()
    pacote["ficha"]["campos_incertos"] = ["paciente"]
    assert any(erro["campo"] == "paciente" for erro in resultado(pacote)["erros"])
    pacote = pacote_ok()
    pacote["ficha"]["equipe"] = None
    assert "R9" in codigos(pacote)


def test_exemplo_com_erros_dispara_todas_as_regras():
    from src.exemplos import carregar_pacote

    pacote = copy.deepcopy(carregar_pacote("ficha_com_erros.json"))
    assert resultado(pacote)["status"] == "com_glosa_potencial"
    assert codigos(pacote) == {f"R{n}" for n in range(1, 10)}
