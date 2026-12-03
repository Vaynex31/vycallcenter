"""Small SQLite/MySQL compatibility layer used by the application and AI store."""
from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from .config import get_env


def driver() -> str:
    value = (get_env("VY_DB_DRIVER", "sqlite") or "sqlite").strip().lower()
    if value not in {"sqlite", "mysql"}:
        raise RuntimeError("VY_DB_DRIVER yalnızca sqlite veya mysql olabilir")
    return value


class HybridRow(dict):
    """Dict row that also preserves sqlite.Row's numeric indexing behavior."""
    def __init__(self, values: dict[str, Any]):
        super().__init__(values)
        self._values = tuple(values.values())

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


class MySQLCursor:
    def __init__(self, cursor):
        self._cursor = cursor
        self.lastrowid = None
        self.rowcount = -1

    def execute(self, sql: str, params=()):
        self._cursor.execute(_mysql_sql(sql), tuple(params or ()))
        self.lastrowid = self._cursor.lastrowid
        self.rowcount = self._cursor.rowcount
        return self

    def executemany(self, sql: str, rows):
        self._cursor.executemany(_mysql_sql(sql), list(rows))
        self.lastrowid = self._cursor.lastrowid
        self.rowcount = self._cursor.rowcount
        return self

    def fetchone(self):
        row = self._cursor.fetchone()
        return HybridRow(row) if row is not None else None

    def fetchall(self):
        return [HybridRow(row) for row in self._cursor.fetchall()]

    def fetchmany(self, size=1000):
        return [HybridRow(row) for row in self._cursor.fetchmany(size)]

    @property
    def description(self):
        return self._cursor.description

    def close(self):
        self._cursor.close()

    def __iter__(self):
        for row in self._cursor:
            yield HybridRow(row)


class MySQLConnection:
    def __init__(self, connection):
        self._connection = connection
        self._last_rowcount = 0

    @property
    def total_changes(self):
        return self._last_rowcount

    def execute(self, sql: str, params=()):
        cursor = self._connection.cursor()
        try:
            wrapped = MySQLCursor(cursor).execute(sql, params)
        except Exception as exc:
            cursor.close()
            if (getattr(exc, "args", (None,))[0] == 1061
                    and re.match(r"(?is)^\s*CREATE\s+INDEX\s+IF\s+NOT\s+EXISTS\b", sql)):
                wrapped = MySQLCursor(self._connection.cursor())
                wrapped.rowcount = 0
                self._last_rowcount = 0
                return wrapped
            if getattr(exc, "args", (None,))[0] in {1062, 1022, 1451, 1452}:
                raise sqlite3.IntegrityError(str(exc)) from exc
            raise
        self._last_rowcount = wrapped.rowcount
        return wrapped

    def executemany(self, sql: str, rows):
        cursor = self._connection.cursor()
        try:
            wrapped = MySQLCursor(cursor).executemany(sql, rows)
        except Exception as exc:
            cursor.close()
            if getattr(exc, "args", (None,))[0] in {1062, 1022, 1451, 1452}:
                raise sqlite3.IntegrityError(str(exc)) from exc
            raise
        self._last_rowcount = wrapped.rowcount
        return wrapped

    def executescript(self, script: str) -> None:
        # Project DDL scripts contain no semicolons inside string literals.
        for statement in script.split(";"):
            if not statement.strip():
                continue
            try:
                self.execute(statement)
            except Exception as exc:
                # MySQL has no CREATE INDEX IF NOT EXISTS. A repeated index is safe.
                if "CREATE INDEX IF NOT EXISTS" in statement.upper() and getattr(exc, "args", (None,))[0] == 1061:
                    continue
                raise

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()

    def literal(self, value):
        """Return a safely quoted SQL literal for a local backup dump."""
        return self._connection.escape(value)

    def table_columns(self, table: str) -> set[str]:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
            raise ValueError("Geçersiz tablo adı")
        rows = self.execute(
            "SELECT COLUMN_NAME AS name FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=?", (table,),
        ).fetchall()
        return {str(row["name"]) for row in rows}


def _rewrite_outside_quotes(sql: str, rewrite):
    # Keep SQL string literals intact while translating identifiers/operators.
    chunks = re.split(r"('(?:''|[^'])*')", sql)
    return "".join(chunk if chunk.startswith("'") else rewrite(chunk) for chunk in chunks)


def _mysql_sql(sql: str) -> str:
    statement = sql.strip()
    if re.match(r"(?is)^PRAGMA\s+(foreign_keys|busy_timeout)\b", statement):
        return "SELECT 1 WHERE 0"
    pragma = re.match(r"(?is)^PRAGMA\s+table_info\((\w+)\)", statement)
    if pragma:
        return ("SELECT COLUMN_NAME AS name FROM INFORMATION_SCHEMA.COLUMNS "
                "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='" + pragma.group(1) + "'")
    statement = re.sub(
        r"\bjson_extract\s*\(([^()]*)\)",
        lambda m: "NULLIF(JSON_UNQUOTE(JSON_EXTRACT(" + m.group(1) + ")), 'null')",
        statement, flags=re.I,
    )

    def rewrite(part: str) -> str:
        part = re.sub(r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b", "BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY", part, flags=re.I)
        part = re.sub(r"\bCREATE\s+INDEX\s+IF\s+NOT\s+EXISTS\b", "CREATE INDEX", part, flags=re.I)
        part = re.sub(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT IGNORE INTO", part, flags=re.I)
        part = re.sub(r"\bON\s+CONFLICT\s*\([^)]*\)\s+DO\s+UPDATE\s+SET\b", "ON DUPLICATE KEY UPDATE", part, flags=re.I)
        part = re.sub(r"\bexcluded\.([A-Za-z_][A-Za-z0-9_]*)", r"VALUES(`\1`)", part, flags=re.I)
        part = re.sub(r"\bCOLLATE\s+NOCASE\b", "COLLATE utf8mb4_0900_ai_ci", part, flags=re.I)
        part = re.sub(r"(?i)(?<![`A-Z0-9_])role(?![`A-Z0-9_])", "`role`", part)
        if re.search(r"\bapp_settings\b", part, flags=re.I):
            part = re.sub(r"(?i)(?<![`A-Z0-9_])value(?![`A-Z0-9_])", "`value`", part)
        # `key` is quoted only when used as the app_settings field, never for
        # SQL's PRIMARY KEY / FOREIGN KEY syntax.
        # Quote the app_settings column named `key`, but never rewrite the
        # PRIMARY KEY constraint or MySQL's ON DUPLICATE KEY clause.
        part = re.sub(r"(?i)(?<!PRIMARY )(?<![`A-Z0-9_])key(?![`A-Z0-9_])(?=\s*(?:=|,|\)))", "`key`", part)
        return part.replace("?", "%s")

    statement = _rewrite_outside_quotes(statement, rewrite)
    # PyMySQL applies Python's %-formatting whenever an argument tuple is
    # supplied, including an empty tuple. Escape literal percent signs inside
    # SQL string values (for example LIKE 'YS-%') so they remain SQL literals.
    statement = re.sub(r"'(?:''|[^'])*'", lambda match: match.group(0).replace("%", "%%"), statement)
    return statement


def connect_mysql():
    try:
        import pymysql
        from pymysql.cursors import DictCursor
    except ImportError as exc:
        raise RuntimeError("MySQL için PyMySQL eksik; Baslat.bat paketleri yükleyebilir.") from exc
    host = (get_env("VY_MYSQL_HOST", "127.0.0.1") or "127.0.0.1").strip()
    database = (get_env("VY_MYSQL_DATABASE", "vyspeechai") or "vyspeechai").strip()
    username = (get_env("VY_MYSQL_USER", "vy_app") or "vy_app").strip()
    password = get_env("VY_MYSQL_PASSWORD", "") or ""
    try:
        port = int(get_env("VY_MYSQL_PORT", "3306") or "3306")
    except ValueError as exc:
        raise RuntimeError("VY_MYSQL_PORT sayısal olmalı") from exc
    if not password:
        raise RuntimeError("MySQL etkin fakat VY_MYSQL_PASSWORD .env içinde boş")
    connection = pymysql.connect(
        host=host, port=port, user=username, password=password, database=database,
        charset="utf8mb4", cursorclass=DictCursor, autocommit=False,
        connect_timeout=8, read_timeout=60, write_timeout=60,
    )
    return MySQLConnection(connection)


@contextmanager
def db() -> Iterator[Any]:
    if driver() == "mysql":
        conn = connect_mysql()
    else:
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        data_dir = Path(get_env("VY_DATA_DIR", str(root / "data"))).resolve()
        data_dir.mkdir(parents=True, exist_ok=True)
        path = data_dir / "ys_speech_ai.sqlite3"
        conn = sqlite3.connect(path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def using_mysql() -> bool:
    return driver() == "mysql"


def table_columns(connection, table: str) -> set[str]:
    if using_mysql():
        return connection.table_columns(table)
    return {str(row["name"]) for row in connection.execute(f"PRAGMA table_info({table})")}


def mysql_core_schema() -> str:
    return """
    CREATE TABLE IF NOT EXISTS agents (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, agent_code VARCHAR(120) UNIQUE NOT NULL,
      name VARCHAR(255) NOT NULL, email VARCHAR(320) NOT NULL DEFAULT '', active INT NOT NULL DEFAULT 1,
      created_at VARCHAR(64) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS calls (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, call_id VARCHAR(128) UNIQUE NOT NULL,
      owner_username VARCHAR(190) NOT NULL DEFAULT '',
      agent_id BIGINT NULL, occurred_at VARCHAR(64) NOT NULL,
      language VARCHAR(32) NOT NULL DEFAULT 'de-DE', filename VARCHAR(255) NOT NULL, storage_key VARCHAR(255) NOT NULL,
      mime_type VARCHAR(120) NOT NULL DEFAULT 'application/octet-stream', bytes BIGINT NOT NULL,
      audio_sha256 CHAR(64), status VARCHAR(40) NOT NULL DEFAULT 'queued', result_json LONGTEXT, error_message TEXT,
      consent_confirmed INT NOT NULL DEFAULT 0, created_at VARCHAR(64) NOT NULL,
      important INT NOT NULL DEFAULT 0,
      INDEX idx_calls_owner_date(owner_username, occurred_at), INDEX idx_calls_important_date(important, occurred_at),
      INDEX idx_calls_audio_sha256(audio_sha256),
      CONSTRAINT fk_calls_agent FOREIGN KEY(agent_id) REFERENCES agents(id) ON DELETE SET NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS audit_log (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, username VARCHAR(190) NOT NULL, action VARCHAR(120) NOT NULL,
      resource VARCHAR(255) NOT NULL, created_at VARCHAR(64) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS sessions (
      token_hash VARCHAR(128) PRIMARY KEY, username VARCHAR(190) NOT NULL, `role` VARCHAR(32) NOT NULL,
      expires_at BIGINT NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS direct_messages (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, sender_username VARCHAR(190) NOT NULL,
      recipient_username VARCHAR(190) NOT NULL, body TEXT NOT NULL, created_at VARCHAR(64) NOT NULL, read_at VARCHAR(64),
      INDEX idx_direct_messages_pair(sender_username, recipient_username, id),
      INDEX idx_direct_messages_inbox(recipient_username, read_at, id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS chat_groups (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, name VARCHAR(190) NOT NULL,
      creator_username VARCHAR(190) NOT NULL, created_at VARCHAR(64) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS chat_group_members (
      group_id BIGINT NOT NULL, username VARCHAR(190) NOT NULL, joined_at VARCHAR(64) NOT NULL,
      last_read_message_id BIGINT NOT NULL DEFAULT 0, PRIMARY KEY(group_id, username),
      INDEX idx_chat_group_members_user(username, group_id),
      CONSTRAINT fk_chat_member_group FOREIGN KEY(group_id) REFERENCES chat_groups(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS chat_group_messages (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, group_id BIGINT NOT NULL,
      sender_username VARCHAR(190) NOT NULL, body TEXT NOT NULL, created_at VARCHAR(64) NOT NULL,
      INDEX idx_chat_group_messages_group(group_id, id),
      CONSTRAINT fk_chat_message_group FOREIGN KEY(group_id) REFERENCES chat_groups(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS users (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, username VARCHAR(190) UNIQUE NOT NULL,
      salt VARBINARY(64) NOT NULL, password_hash VARBINARY(128) NOT NULL, `role` VARCHAR(32) NOT NULL,
      password_encrypted BLOB, active INT NOT NULL DEFAULT 1, created_at VARCHAR(64) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS admin_password_override (
      singleton INT PRIMARY KEY, salt VARBINARY(64) NOT NULL, password_hash VARBINARY(128) NOT NULL,
      password_encrypted BLOB NOT NULL, updated_at VARCHAR(64) NOT NULL, CONSTRAINT chk_admin_singleton CHECK(singleton=1)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS forbidden_phrases (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, phrase VARCHAR(500) NOT NULL,
      category VARCHAR(190) NOT NULL DEFAULT 'General', severity VARCHAR(20) NOT NULL DEFAULT 'medium',
      active INT NOT NULL DEFAULT 1, INDEX idx_forbidden_active(active)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS sales_facts (
      call_id VARCHAR(128) PRIMARY KEY, outcome VARCHAR(20) NOT NULL,
      external_reference VARCHAR(255) NOT NULL DEFAULT '', source VARCHAR(120) NOT NULL DEFAULT 'integration',
      confirmed_at VARCHAR(64) NOT NULL, CONSTRAINT chk_sales_outcome CHECK(outcome IN ('successful','failed'))
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    CREATE TABLE IF NOT EXISTS app_settings (
      `key` VARCHAR(190) PRIMARY KEY, `value` LONGTEXT NOT NULL, updated_at VARCHAR(64) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """
