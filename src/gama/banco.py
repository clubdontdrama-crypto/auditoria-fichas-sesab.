"""SQLite do Gama Saúde, separado do banco antigo de fichas."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from src.auth import conferir_senha, gerar_hash
from src.gama.cripto import cifrar, decifrar
from src.gama.esquema import ENDERECO_BASE

ITERACOES = 600_000
USUARIOS_INICIAIS = (
    ("funcionario", "Funcionária Demo", "funcionario", "func12345"),
    ("auditor", "Auditor Demo", "auditor", "audit12345"),
    ("coordenacao", "Coordenação Demo", "coordenacao", "coord12345"),
)


def conectar(caminho: Path) -> sqlite3.Connection:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(caminho)
    conn.row_factory = sqlite3.Row
    return conn


def inicializar(caminho: Path) -> None:
    with conectar(caminho) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY,
                login TEXT UNIQUE,
                nome TEXT,
                perfil TEXT,
                sal TEXT,
                hash TEXT,
                iteracoes INTEGER
            );
            CREATE TABLE IF NOT EXISTS processos (
                id INTEGER PRIMARY KEY,
                codigo TEXT,
                status TEXT,
                responsavel_login TEXT,
                demonstracao INTEGER,
                criado_em TEXT
            );
            CREATE TABLE IF NOT EXISTS versoes (
                id INTEGER PRIMARY KEY,
                processo_id INTEGER,
                numero INTEGER,
                arquivo_cifrado TEXT,
                criado_em TEXT
            );
            CREATE TABLE IF NOT EXISTS pendencias (
                id INTEGER PRIMARY KEY,
                processo_id INTEGER,
                versao_id INTEGER,
                perfil TEXT,
                documento TEXT,
                pagina INTEGER,
                campo TEXT,
                mensagem TEXT,
                regra TEXT,
                status TEXT,
                justificativa TEXT,
                valor_lido TEXT,
                valor_referencia TEXT
            );
            CREATE TABLE IF NOT EXISTS regras (
                id INTEGER PRIMARY KEY,
                conteudo TEXT
            );
            CREATE TABLE IF NOT EXISTS unidades (
                id INTEGER PRIMARY KEY,
                conteudo TEXT
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY,
                quando TEXT,
                login TEXT,
                acao TEXT,
                detalhe TEXT
            );
            """
        )
        for login, nome, perfil, senha in USUARIOS_INICIAIS:
            existe = conn.execute("SELECT 1 FROM usuarios WHERE login = ?", (login,)).fetchone()
            if existe:
                continue
            sal, digest = gerar_hash(senha, ITERACOES)
            conn.execute(
                "INSERT INTO usuarios (login, nome, perfil, sal, hash, iteracoes) VALUES (?, ?, ?, ?, ?, ?)",
                (login, nome, perfil, sal, digest, ITERACOES),
            )
        if conn.execute("SELECT COUNT(*) FROM unidades").fetchone()[0] == 0:
            conn.execute(
                "INSERT INTO unidades (conteudo) VALUES (?)",
                (
                    json.dumps(
                        {
                            "nome": "GAMA LAURO DE FREITAS",
                            "sigla": "GAMA",
                            "endereco": ENDERECO_BASE,
                            "place_id": "",
                            "latitude": -12.8935,
                            "longitude": -38.327,
                            "validado": True,
                        },
                        ensure_ascii=False,
                    ),
                ),
            )


def autenticar(caminho: Path, login: str, senha: str) -> dict | None:
    with conectar(caminho) as conn:
        linha = conn.execute("SELECT * FROM usuarios WHERE login = ?", (login.strip().lower(),)).fetchone()
    if linha is None:
        return None
    if not conferir_senha(senha, linha["sal"], linha["hash"], int(linha["iteracoes"])):
        return None
    return {"login": linha["login"], "nome": linha["nome"], "perfil": linha["perfil"]}


def registrar_log(caminho: Path, login: str, acao: str, detalhe: str) -> None:
    with conectar(caminho) as conn:
        conn.execute(
            "INSERT INTO audit_log (quando, login, acao, detalhe) VALUES (datetime('now'), ?, ?, ?)",
            (login, acao, detalhe[:300]),
        )


def guardar_pdf(pasta: Path, conteudo: bytes) -> bytes:
    return cifrar(pasta, conteudo)


def abrir_pdf(pasta: Path, cifrado: bytes) -> bytes:
    return decifrar(pasta, cifrado)
