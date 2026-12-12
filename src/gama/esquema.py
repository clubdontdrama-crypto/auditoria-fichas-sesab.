"""Estrutura dos três documentos. Nenhum valor clínico de exemplo entra aqui."""

from __future__ import annotations

DOCUMENTOS = ("sesab", "remocao", "bdv")

CAMPOS_SESAB = (
    "data",
    "cod_ocorrencia",
    "medico_regulador",
    "nome_paciente",
    "vaga_zero",
    "sexo",
    "data_nascimento",
    "idade",
    "peso",
    "liberacao_vaga",
    "recebimento_ficha",
    "distancia_km",
    "unidade_origem",
    "unidade_destino",
    "setor_origem",
    "setor_destino",
    "contato_origem",
    "contato_destino",
    "motivo",
    "observacao",
    "dados_vitais",
    "suporte",
    "hora_saida_base",
    "hora_chegada_base",
    "hora_chegada_origem",
    "hora_saida_origem",
    "hora_chegada_destino",
    "hora_saida_destino",
    "carimbo_origem",
    "carimbo_transporte",
    "carimbo_destino",
)

CAMPOS_REMOCAO = (
    "nome_paciente",
    "idade",
    "sexo",
    "data",
    "unidade_origem",
    "unidade_destino",
    "suspeita_diagnostica",
    "carimbo_medico_origem",
    "carimbo_medico_transporte",
    "carimbo_medico_destino",
)

CAMPOS_BDV = (
    "condutor",
    "enfermeiro",
    "medico",
    "paciente",
    "idade",
    "sexo",
    "data",
    "placa",
    "covid",
    "tipo_transporte",
    "saida_base_hora",
    "saida_base_km",
    "chegada_origem_hora",
    "chegada_origem_km",
    "saida_origem_hora",
    "saida_origem_km",
    "chegada_destino_hora",
    "chegada_destino_km",
    "saida_destino_hora",
    "saida_destino_km",
    "chegada_base_hora",
    "chegada_base_km",
    "carimbo_condutor",
    "carimbo_enfermeiro",
    "carimbo_medico",
)

STATUS_PROCESSO = (
    "Recebido",
    "Em análise",
    "Aguardando correção",
    "Aguardando revisão",
    "Pronto para envio",
    "Enviado",
)

STATUS_LEITURA = ("ok", "em_branco", "duvidoso", "pagina_cortada")
STATUS_CARIMBO = ("ok", "carimbo_ausente", "carimbo_ilegivel", "carimbo_incompleto")

ENDERECO_BASE = (
    "Delfin Complexo Médico - Rua das Pitangueiras - Jardim Aeroporto, Lauro de Freitas - Bahia"
)

PERFIS = ("funcionario", "auditor", "coordenacao")
