"""Banco, login e expurgo de arquivos."""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta, timezone

from src.auth import SENHA_INICIAL
from src.db import (
    alterar_senha,
    autenticar,
    criar_usuario,
    definir_ativo,
    inicializar,
    listar_auditorias,
    registrar_arquivo,
    salvar_auditoria,
    salvar_referencia,
)
from src.lgpd import expurgar_arquivos
from tests.fabrica import config_teste, pacote_ok


def _banco(tmp_path):
    caminho = tmp_path / "auditoria.db"
    inicializar(caminho, config_teste())
    return caminho


def test_admin_inicial_e_segunda_inicializacao_nao_duplica(tmp_path):
    banco = _banco(tmp_path)
    usuario = autenticar("admin", SENHA_INICIAL, banco)
    assert usuario is not None
    assert usuario["perfil"] == "admin"
    assert usuario["senha_inicial"] is True
    assert autenticar("admin", "senha-errada", banco) is None
    inicializar(banco, config_teste())
    with sqlite3.connect(banco) as conn:
        assert conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 1
        assert conn.execute("SELECT senha_iteracoes FROM usuarios").fetchone()[0] == 1000
        assert conn.execute("SELECT nome FROM unidades WHERE eh_base = 1").fetchone()[0] == "GAMA LAURO DE FREITAS"


def test_cria_usuario_troca_senha_e_desativa(tmp_path):
    banco = _banco(tmp_path)
    criar_usuario("maria.tarm", "Maria Souza", "senha-forte", "tarm", 1000, caminho=banco)
    assert autenticar("maria.tarm", "senha-forte", banco)["nome_completo"] == "Maria Souza"
    try:
        criar_usuario("maria.tarm", "Maria Souza", "senha-forte", "tarm", 1000, caminho=banco)
        raise AssertionError("login duplicado deveria falhar")
    except ValueError as exc:
        assert "Já existe" in str(exc)
    usuario = autenticar("maria.tarm", "senha-forte", banco)
    alterar_senha(usuario["id"], "senha-forte", "outra-senha", 1000, banco)
    assert autenticar("maria.tarm", "senha-forte", banco) is None
    assert autenticar("maria.tarm", "outra-senha", banco)["senha_inicial"] is False
    definir_ativo(usuario["id"], False, banco)
    assert autenticar("maria.tarm", "outra-senha", banco) is None


def test_salva_auditoria_sem_logar_paciente(tmp_path, caplog):
    banco = _banco(tmp_path)
    admin = autenticar("admin", SENHA_INICIAL, banco)
    pacote = pacote_ok()
    caplog.set_level(logging.INFO)
    salvar_auditoria(
        admin["id"],
        admin["nome_completo"],
        "ficha_correta.json",
        "USA-12",
        "Equipe Alfa",
        "Maria Secreta",
        "aprovada",
        [],
        pacote["ficha"],
        pacote["ficha"],
        pacote["rotas"],
        pacote["referencia"],
        caminho=banco,
    )
    assert "Maria Secreta" not in caplog.text
    lista = listar_auditorias(caminho=banco)
    assert lista[0]["paciente"] == "Maria Secreta"
    assert lista[0]["status"] == "aprovada"
    filtrada = listar_auditorias(status="com_glosa_potencial", caminho=banco)
    assert filtrada == []
    por_viatura = listar_auditorias(termo_viatura="USA-12", caminho=banco)
    assert len(por_viatura) == 1


def test_referencia_e_base(tmp_path):
    banco = _banco(tmp_path)
    admin = autenticar("admin", SENHA_INICIAL, banco)
    salvar_referencia("João da Silva", "70", "UPA", "HGE", "protocolo 12", None, admin["id"], caminho=banco)
    with sqlite3.connect(banco) as conn:
        assert conn.execute("SELECT COUNT(*) FROM referencias_sesab").fetchone()[0] == 1


def test_expurgo_apaga_so_arquivo_antigo_e_mantem_auditoria(tmp_path):
    banco = _banco(tmp_path)
    admin = autenticar("admin", SENHA_INICIAL, banco)
    pacote = pacote_ok()
    auditoria_id = salvar_auditoria(
        admin["id"],
        admin["nome_completo"],
        "velha.pdf",
        "USA-12",
        "Equipe Alfa",
        "Maria Secreta",
        "com_glosa_potencial",
        [{"regra": "R1", "trecho": "—", "campo": "Carimbo", "problema": "ilegível", "correcao": "refazer"}],
        pacote["ficha"],
        pacote["ficha"],
        pacote["rotas"],
        pacote["referencia"],
        caminho=banco,
    )
    antigo = tmp_path / "velha.pdf"
    antigo.write_bytes(b"%PDF-1.4 velha")
    recente = tmp_path / "nova.pdf"
    recente.write_bytes(b"%PDF-1.4 nova")
    sumido = tmp_path / "sumido.pdf"
    registrar_arquivo(auditoria_id, str(antigo), "velha.pdf", caminho=banco, criado_em="2025-01-01T10:00:00-03:00")
    registrar_arquivo(auditoria_id, str(recente), "nova.pdf", caminho=banco, criado_em="2026-06-01T10:00:00-03:00")
    registrar_arquivo(auditoria_id, str(sumido), "sumido.pdf", caminho=banco, criado_em="2025-01-02T10:00:00-03:00")
    momento = datetime(2026, 6, 15, 12, 0, tzinfo=timezone(timedelta(hours=-3)))
    resumo = expurgar_arquivos(90, banco, instante=momento)
    assert not antigo.exists()
    assert recente.exists()
    assert resumo["arquivos_apagados"] == 1
    assert resumo["ja_ausentes"] == 1
    assert len(listar_auditorias(caminho=banco)) == 1
    with sqlite3.connect(banco) as conn:
        marcados = conn.execute("SELECT COUNT(*) FROM arquivos WHERE expurgado_em IS NOT NULL").fetchone()[0]
    assert marcados == 2
