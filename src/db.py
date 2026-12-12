"""SQLite da auditoria: usuários, fichas, referências, unidades e arquivos.

A inicialização é idempotente. A tabela ``schema_version`` aplica as
migrações pendentes na ordem, para o banco local nascer sozinho no
primeiro acesso.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from src.auth import (
    LOGIN_INICIAL,
    NOME_INICIAL,
    SENHA_INICIAL,
    conferir_senha,
    gerar_hash,
    validar_login,
    validar_nome_completo,
    validar_senha,
)
from src.config import caminho_banco
from src.tempo import agora_iso

logger = logging.getLogger("auditoria.db")


def _conectar(caminho: Path) -> sqlite3.Connection:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(caminho)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def conexao(caminho: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Abre uma conexão e confirma a transação se não houver erro."""

    conn = _conectar(caminho or caminho_banco())
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migracao_001(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            login TEXT NOT NULL UNIQUE,
            nome_completo TEXT NOT NULL,
            senha_hash TEXT NOT NULL,
            senha_salt TEXT NOT NULL,
            senha_iteracoes INTEGER NOT NULL,
            perfil TEXT NOT NULL CHECK (perfil IN ('admin', 'tarm')),
            ativo INTEGER NOT NULL DEFAULT 1,
            senha_inicial INTEGER NOT NULL DEFAULT 0,
            criado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS unidades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            endereco TEXT NOT NULL DEFAULT '',
            latitude REAL,
            longitude REAL,
            eh_base INTEGER NOT NULL DEFAULT 0,
            ativa INTEGER NOT NULL DEFAULT 1,
            criado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS referencias_sesab (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            paciente TEXT,
            idade TEXT,
            unidade_origem TEXT,
            unidade_destino TEXT,
            observacao TEXT,
            nome_arquivo TEXT,
            criado_por INTEGER,
            criado_em TEXT NOT NULL,
            FOREIGN KEY (criado_por) REFERENCES usuarios(id)
        );

        CREATE TABLE IF NOT EXISTS auditorias (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tarm_id INTEGER NOT NULL,
            tarm_nome TEXT NOT NULL,
            criado_em TEXT NOT NULL,
            nome_arquivo TEXT,
            viatura TEXT,
            equipe TEXT,
            paciente TEXT,
            status TEXT NOT NULL,
            erros_json TEXT NOT NULL,
            dados_extraidos_json TEXT NOT NULL,
            dados_revisados_json TEXT NOT NULL,
            rotas_json TEXT NOT NULL,
            referencia_json TEXT,
            FOREIGN KEY (tarm_id) REFERENCES usuarios(id)
        );

        CREATE TABLE IF NOT EXISTS arquivos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            auditoria_id INTEGER,
            caminho TEXT NOT NULL,
            nome_original TEXT,
            criado_em TEXT NOT NULL,
            expurgado_em TEXT,
            FOREIGN KEY (auditoria_id) REFERENCES auditorias(id)
        );

        CREATE INDEX IF NOT EXISTS idx_auditorias_criado ON auditorias (criado_em);
        CREATE INDEX IF NOT EXISTS idx_auditorias_tarm ON auditorias (tarm_id);
        CREATE INDEX IF NOT EXISTS idx_arquivos_criado ON arquivos (criado_em);
        CREATE INDEX IF NOT EXISTS idx_referencias_paciente ON referencias_sesab (paciente);
        """
    )


MIGRACOES = (_migracao_001,)


def inicializar(caminho: Path, config: dict[str, Any]) -> None:
    """Cria o banco, aplica migrações e garante a conta inicial e a base."""

    with conexao(caminho) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                versao INTEGER PRIMARY KEY,
                aplicada_em TEXT NOT NULL
            )
            """
        )
        atual = conn.execute("SELECT COALESCE(MAX(versao), 0) AS versao FROM schema_version").fetchone()["versao"]
        fuso = str(config.get("fuso_horario") or "America/Bahia")
        for indice, migracao in enumerate(MIGRACOES, start=1):
            if indice > atual:
                migracao(conn)
                conn.execute(
                    "INSERT INTO schema_version (versao, aplicada_em) VALUES (?, ?)",
                    (indice, agora_iso(fuso)),
                )
        _garantir_admin(conn, config)
        _garantir_base(conn, config)


def _garantir_admin(conn: sqlite3.Connection, config: dict[str, Any]) -> None:
    total = conn.execute("SELECT COUNT(*) AS total FROM usuarios").fetchone()["total"]
    if total:
        return
    iteracoes = int(config.get("pbkdf2_iteracoes", 600_000))
    sal, digest = gerar_hash(SENHA_INICIAL, iteracoes)
    conn.execute(
        """
        INSERT INTO usuarios (
            login, nome_completo, senha_hash, senha_salt, senha_iteracoes,
            perfil, ativo, senha_inicial, criado_em
        ) VALUES (?, ?, ?, ?, ?, 'admin', 1, 1, ?)
        """,
        (LOGIN_INICIAL, NOME_INICIAL, digest, sal, iteracoes, agora_iso(config.get("fuso_horario", "America/Bahia"))),
    )
    logger.info("conta inicial de administrador criada")


def _garantir_base(conn: sqlite3.Connection, config: dict[str, Any]) -> None:
    existe = conn.execute("SELECT id FROM unidades WHERE eh_base = 1 LIMIT 1").fetchone()
    if existe:
        return
    base = config.get("base_padrao") or {}
    conn.execute(
        """
        INSERT INTO unidades (nome, endereco, latitude, longitude, eh_base, ativa, criado_em)
        VALUES (?, ?, ?, ?, 1, 1, ?)
        """,
        (
            base.get("nome") or "GAMA LAURO DE FREITAS",
            base.get("endereco") or "",
            base.get("latitude"),
            base.get("longitude"),
            agora_iso(config.get("fuso_horario", "America/Bahia")),
        ),
    )


def autenticar(login: str, senha: str, caminho: Path | None = None) -> dict[str, Any] | None:
    """Devolve o TARM autenticado, sem o hash. Falha igual para senha errada ou usuário inativo."""

    try:
        login_normalizado = validar_login(login)
    except ValueError:
        return None
    with conexao(caminho) as conn:
        row = conn.execute("SELECT * FROM usuarios WHERE login = ?", (login_normalizado,)).fetchone()
        if row is None or not row["ativo"]:
            return None
        if not conferir_senha(senha, row["senha_salt"], row["senha_hash"], row["senha_iteracoes"]):
            return None
        logger.info("login ok id=%s", row["id"])
        return _usuario_publico(row)


def _usuario_publico(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "login": row["login"],
        "nome_completo": row["nome_completo"],
        "perfil": row["perfil"],
        "senha_inicial": bool(row["senha_inicial"]),
        "ativo": bool(row["ativo"]),
    }


def criar_usuario(
    login: str,
    nome_completo: str,
    senha: str,
    perfil: str,
    iteracoes: int,
    fuso: str = "America/Bahia",
    caminho: Path | None = None,
) -> int:
    """Cria um TARM ou administrador. A senha é gravada só como hash."""

    login_ok = validar_login(login)
    nome_ok = validar_nome_completo(nome_completo)
    validar_senha(senha)
    if perfil not in {"admin", "tarm"}:
        raise ValueError("O perfil deve ser admin ou tarm.")
    sal, digest = gerar_hash(senha, iteracoes)
    with conexao(caminho) as conn:
        try:
            cursor = conn.execute(
                """
                INSERT INTO usuarios (
                    login, nome_completo, senha_hash, senha_salt, senha_iteracoes,
                    perfil, ativo, senha_inicial, criado_em
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?)
                """,
                (login_ok, nome_ok, digest, sal, iteracoes, perfil, agora_iso(fuso)),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Já existe um usuário com esse login.") from exc
        logger.info("usuario criado id=%s perfil=%s", cursor.lastrowid, perfil)
        return int(cursor.lastrowid)


def alterar_senha(
    usuario_id: int,
    senha_atual: str,
    senha_nova: str,
    iteracoes: int,
    caminho: Path | None = None,
) -> None:
    validar_senha(senha_nova)
    with conexao(caminho) as conn:
        row = conn.execute("SELECT * FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
        if row is None or not row["ativo"]:
            raise ValueError("Usuário não encontrado.")
        if not conferir_senha(senha_atual, row["senha_salt"], row["senha_hash"], row["senha_iteracoes"]):
            raise ValueError("A senha atual não confere.")
        sal, digest = gerar_hash(senha_nova, iteracoes)
        conn.execute(
            """
            UPDATE usuarios
               SET senha_hash = ?, senha_salt = ?, senha_iteracoes = ?, senha_inicial = 0
             WHERE id = ?
            """,
            (digest, sal, iteracoes, usuario_id),
        )
        logger.info("senha alterada id=%s", usuario_id)


def listar_usuarios(caminho: Path | None = None) -> list[dict[str, Any]]:
    with conexao(caminho) as conn:
        rows = conn.execute("SELECT * FROM usuarios ORDER BY nome_completo").fetchall()
        return [_usuario_publico(row) for row in rows]


def definir_ativo(usuario_id: int, ativo: bool, caminho: Path | None = None) -> None:
    with conexao(caminho) as conn:
        conn.execute("UPDATE usuarios SET ativo = ? WHERE id = ?", (1 if ativo else 0, usuario_id))
    logger.info("usuario id=%s ativo=%s", usuario_id, ativo)


def listar_unidades(somente_ativas: bool = True, caminho: Path | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM unidades"
    if somente_ativas:
        sql += " WHERE ativa = 1"
    sql += " ORDER BY eh_base DESC, nome"
    with conexao(caminho) as conn:
        return [dict(row) for row in conn.execute(sql).fetchall()]


def obter_base(caminho: Path | None = None) -> dict[str, Any] | None:
    with conexao(caminho) as conn:
        row = conn.execute(
            "SELECT * FROM unidades WHERE eh_base = 1 AND ativa = 1 ORDER BY id LIMIT 1"
        ).fetchone()
        return dict(row) if row else None


def salvar_unidade(
    nome: str,
    endereco: str,
    latitude: float | None,
    longitude: float | None,
    eh_base: bool,
    unidade_id: int | None = None,
    fuso: str = "America/Bahia",
    caminho: Path | None = None,
) -> int:
    nome_limpo = " ".join((nome or "").split())
    if len(nome_limpo) < 3:
        raise ValueError("Informe o nome da unidade.")
    with conexao(caminho) as conn:
        if eh_base:
            conn.execute("UPDATE unidades SET eh_base = 0")
        if unidade_id is None:
            cursor = conn.execute(
                """
                INSERT INTO unidades (nome, endereco, latitude, longitude, eh_base, ativa, criado_em)
                VALUES (?, ?, ?, ?, ?, 1, ?)
                """,
                (nome_limpo, (endereco or "").strip(), latitude, longitude, 1 if eh_base else 0, agora_iso(fuso)),
            )
            return int(cursor.lastrowid)
        conn.execute(
            """
            UPDATE unidades
               SET nome = ?, endereco = ?, latitude = ?, longitude = ?, eh_base = ?, ativa = 1
             WHERE id = ?
            """,
            (nome_limpo, (endereco or "").strip(), latitude, longitude, 1 if eh_base else 0, unidade_id),
        )
        return unidade_id


def desativar_unidade(unidade_id: int, caminho: Path | None = None) -> None:
    with conexao(caminho) as conn:
        row = conn.execute("SELECT eh_base FROM unidades WHERE id = ?", (unidade_id,)).fetchone()
        if row and row["eh_base"]:
            raise ValueError("A base padrão não pode ser desativada. Marque outra unidade como base antes.")
        conn.execute("UPDATE unidades SET ativa = 0 WHERE id = ?", (unidade_id,))


def salvar_referencia(
    paciente: str | None,
    idade: str | None,
    unidade_origem: str | None,
    unidade_destino: str | None,
    observacao: str | None,
    nome_arquivo: str | None,
    criado_por: int | None,
    fuso: str = "America/Bahia",
    caminho: Path | None = None,
) -> int:
    if not any((paciente, idade, unidade_origem, unidade_destino)):
        raise ValueError("Informe ao menos um campo da referência da SESAB.")
    with conexao(caminho) as conn:
        cursor = conn.execute(
            """
            INSERT INTO referencias_sesab (
                paciente, idade, unidade_origem, unidade_destino, observacao,
                nome_arquivo, criado_por, criado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                paciente,
                idade,
                unidade_origem,
                unidade_destino,
                (observacao or "")[:200],
                nome_arquivo,
                criado_por,
                agora_iso(fuso),
            ),
        )
        return int(cursor.lastrowid)


def listar_referencias(caminho: Path | None = None) -> list[dict[str, Any]]:
    with conexao(caminho) as conn:
        rows = conn.execute("SELECT * FROM referencias_sesab ORDER BY criado_em DESC").fetchall()
        return [dict(row) for row in rows]


def excluir_referencia(referencia_id: int, caminho: Path | None = None) -> None:
    with conexao(caminho) as conn:
        conn.execute("DELETE FROM referencias_sesab WHERE id = ?", (referencia_id,))


def salvar_auditoria(
    tarm_id: int,
    tarm_nome: str,
    nome_arquivo: str | None,
    viatura: str | None,
    equipe: str | None,
    paciente: str | None,
    status: str,
    erros: list[dict[str, Any]],
    dados_extraidos: dict[str, Any],
    dados_revisados: dict[str, Any],
    rotas: list[dict[str, Any]],
    referencia: dict[str, Any] | None,
    fuso: str = "America/Bahia",
    caminho: Path | None = None,
) -> int:
    """Grava a auditoria. O log leva só o id, o status e o TARM — nunca o paciente."""

    if status not in {"aprovada", "com_glosa_potencial"}:
        raise ValueError("Status de auditoria inválido.")
    with conexao(caminho) as conn:
        cursor = conn.execute(
            """
            INSERT INTO auditorias (
                tarm_id, tarm_nome, criado_em, nome_arquivo, viatura, equipe, paciente,
                status, erros_json, dados_extraidos_json, dados_revisados_json,
                rotas_json, referencia_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tarm_id,
                tarm_nome,
                agora_iso(fuso),
                nome_arquivo,
                viatura,
                equipe,
                paciente,
                status,
                json.dumps(erros, ensure_ascii=False),
                json.dumps(dados_extraidos, ensure_ascii=False),
                json.dumps(dados_revisados, ensure_ascii=False),
                json.dumps(rotas, ensure_ascii=False),
                json.dumps(referencia, ensure_ascii=False) if referencia else None,
            ),
        )
        auditoria_id = int(cursor.lastrowid)
    logger.info("auditoria salva id=%s status=%s tarm_id=%s", auditoria_id, status, tarm_id)
    return auditoria_id


def registrar_arquivo(
    auditoria_id: int | None,
    caminho_arquivo: str,
    nome_original: str,
    fuso: str = "America/Bahia",
    caminho: Path | None = None,
    criado_em: str | None = None,
) -> int:
    with conexao(caminho) as conn:
        cursor = conn.execute(
            """
            INSERT INTO arquivos (auditoria_id, caminho, nome_original, criado_em)
            VALUES (?, ?, ?, ?)
            """,
            (auditoria_id, caminho_arquivo, nome_original, criado_em or agora_iso(fuso)),
        )
        return int(cursor.lastrowid)


def listar_arquivos_expurgaveis(limite_iso: str, caminho: Path | None = None) -> list[dict[str, Any]]:
    with conexao(caminho) as conn:
        rows = conn.execute(
            """
            SELECT * FROM arquivos
             WHERE expurgado_em IS NULL AND criado_em < ?
             ORDER BY criado_em
            """,
            (limite_iso,),
        ).fetchall()
        return [dict(row) for row in rows]


def marcar_arquivo_expurgado(arquivo_id: int, quando_iso: str, caminho: Path | None = None) -> None:
    with conexao(caminho) as conn:
        conn.execute(
            "UPDATE arquivos SET expurgado_em = ? WHERE id = ?",
            (quando_iso, arquivo_id),
        )


def listar_auditorias(
    inicio_iso: str | None = None,
    fim_iso: str | None = None,
    tarm_id: int | None = None,
    status: str | None = None,
    termo_viatura: str | None = None,
    caminho: Path | None = None,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM auditorias WHERE 1 = 1"
    parametros: list[Any] = []
    if inicio_iso:
        sql += " AND criado_em >= ?"
        parametros.append(inicio_iso)
    if fim_iso:
        sql += " AND criado_em <= ?"
        parametros.append(fim_iso)
    if tarm_id:
        sql += " AND tarm_id = ?"
        parametros.append(tarm_id)
    if status:
        sql += " AND status = ?"
        parametros.append(status)
    if termo_viatura:
        escapado = termo_viatura.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql += " AND (viatura LIKE ? ESCAPE '\\' OR equipe LIKE ? ESCAPE '\\')"
        parametros.extend([f"%{escapado}%", f"%{escapado}%"])
    sql += " ORDER BY criado_em"
    with conexao(caminho) as conn:
        rows = conn.execute(sql, parametros).fetchall()
    saida = []
    for row in rows:
        item = dict(row)
        item["erros"] = json.loads(item["erros_json"])
        item["dados_revisados"] = json.loads(item["dados_revisados_json"])
        item["rotas"] = json.loads(item["rotas_json"])
        saida.append(item)
    return saida


def excluir_auditoria(auditoria_id: int, caminho: Path | None = None) -> list[str]:
    """Remove o registro e devolve os caminhos de arquivo para o expurgo físico."""

    with conexao(caminho) as conn:
        arquivos = conn.execute(
            "SELECT caminho FROM arquivos WHERE auditoria_id = ?",
            (auditoria_id,),
        ).fetchall()
        conn.execute("DELETE FROM arquivos WHERE auditoria_id = ?", (auditoria_id,))
        conn.execute("DELETE FROM auditorias WHERE id = ?", (auditoria_id,))
    logger.info("auditoria excluida id=%s", auditoria_id)
    return [row["caminho"] for row in arquivos]
