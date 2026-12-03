"""SQLite storage for AI settings, routing, operation logs and cost reports."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import get_env
from app.database import db, driver as database_driver

from .config import DEFAULT_COST_LIMITS, DEFAULT_ROUTING, PROVIDER_LABELS


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def db_path() -> Path:
    root = Path(__file__).resolve().parent.parent
    return Path(get_env("VY_DATA_DIR", str(root / "data"))).resolve() / "ys_speech_ai.sqlite3"


SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_provider_settings (
  provider TEXT PRIMARY KEY,
  api_key_encrypted BLOB,
  key_source TEXT NOT NULL DEFAULT 'none',
  model TEXT NOT NULL DEFAULT '',
  endpoint TEXT NOT NULL DEFAULT '',
  active INTEGER NOT NULL DEFAULT 1,
  options_json TEXT NOT NULL DEFAULT '{}',
  test_status TEXT NOT NULL DEFAULT 'untested',
  last_success_at TEXT,
  last_error TEXT,
  last_error_at TEXT,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_routing_policy (
  operation TEXT PRIMARY KEY,
  primary_provider TEXT NOT NULL,
  alternative_provider TEXT NOT NULL DEFAULT '',
  use_alternative INTEGER NOT NULL DEFAULT 0,
  compare_enabled INTEGER NOT NULL DEFAULT 0,
  fallback_on_error INTEGER NOT NULL DEFAULT 1,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_operation_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  call_id TEXT NOT NULL DEFAULT '',
  provider TEXT NOT NULL,
  operation TEXT NOT NULL,
  model TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL,
  units REAL NOT NULL DEFAULT 0,
  unit TEXT NOT NULL DEFAULT '',
  cost_usd REAL NOT NULL DEFAULT 0,
  cost_is_estimate INTEGER NOT NULL DEFAULT 1,
  duration_ms INTEGER NOT NULL DEFAULT 0,
  idempotency_key TEXT UNIQUE,
  request_summary TEXT NOT NULL DEFAULT '',
  response_summary TEXT NOT NULL DEFAULT '',
  error TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_operation_created ON ai_operation_log(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ai_operation_call ON ai_operation_log(call_id);
CREATE TABLE IF NOT EXISTS ai_usage_daily (
  day TEXT NOT NULL,
  provider TEXT NOT NULL,
  operation TEXT NOT NULL,
  requests INTEGER NOT NULL DEFAULT 0,
  errors INTEGER NOT NULL DEFAULT 0,
  units REAL NOT NULL DEFAULT 0,
  unit TEXT NOT NULL DEFAULT '',
  cost_usd REAL NOT NULL DEFAULT 0,
  PRIMARY KEY(day, provider, operation)
);
CREATE TABLE IF NOT EXISTS ai_transcript_comparison (
  call_id TEXT PRIMARY KEY,
  primary_provider TEXT NOT NULL,
  alternative_provider TEXT NOT NULL,
  differences_json TEXT NOT NULL DEFAULT '[]',
  uncertainty_flags_json TEXT NOT NULL DEFAULT '[]',
  selected_provider TEXT NOT NULL,
  review_required INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_dispatch_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  call_id TEXT NOT NULL,
  provider TEXT NOT NULL,
  operation TEXT NOT NULL,
  fields_sent TEXT NOT NULL,
  purpose TEXT NOT NULL,
  record_count INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_alert (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dedupe_key TEXT UNIQUE,
  kind TEXT NOT NULL,
  message TEXT NOT NULL,
  payload_json TEXT NOT NULL DEFAULT '{}',
  acknowledged INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
"""

MYSQL_SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_provider_settings (
  provider VARCHAR(64) PRIMARY KEY, api_key_encrypted BLOB, key_source VARCHAR(24) NOT NULL DEFAULT 'none',
  model VARCHAR(190) NOT NULL DEFAULT '', endpoint VARCHAR(500) NOT NULL DEFAULT '', active INT NOT NULL DEFAULT 1,
  options_json LONGTEXT NOT NULL, test_status VARCHAR(32) NOT NULL DEFAULT 'untested',
  last_success_at VARCHAR(64), last_error TEXT, last_error_at VARCHAR(64), updated_at VARCHAR(64) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS ai_routing_policy (
  operation VARCHAR(100) PRIMARY KEY, primary_provider VARCHAR(64) NOT NULL,
  alternative_provider VARCHAR(64) NOT NULL DEFAULT '', use_alternative INT NOT NULL DEFAULT 0,
  compare_enabled INT NOT NULL DEFAULT 0, fallback_on_error INT NOT NULL DEFAULT 1, updated_at VARCHAR(64) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS ai_operation_log (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, call_id VARCHAR(128) NOT NULL DEFAULT '',
  provider VARCHAR(64) NOT NULL, operation VARCHAR(100) NOT NULL, model VARCHAR(190) NOT NULL DEFAULT '',
  status VARCHAR(32) NOT NULL, units DOUBLE NOT NULL DEFAULT 0, unit VARCHAR(32) NOT NULL DEFAULT '',
  cost_usd DOUBLE NOT NULL DEFAULT 0, cost_is_estimate INT NOT NULL DEFAULT 1, duration_ms BIGINT NOT NULL DEFAULT 0,
  idempotency_key VARCHAR(255) UNIQUE, request_summary TEXT NOT NULL, response_summary TEXT NOT NULL,
  error TEXT, created_at VARCHAR(64) NOT NULL, INDEX idx_ai_operation_created(created_at), INDEX idx_ai_operation_call(call_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS ai_usage_daily (
  day VARCHAR(10) NOT NULL, provider VARCHAR(64) NOT NULL, operation VARCHAR(100) NOT NULL,
  requests BIGINT NOT NULL DEFAULT 0, errors BIGINT NOT NULL DEFAULT 0, units DOUBLE NOT NULL DEFAULT 0,
  unit VARCHAR(32) NOT NULL DEFAULT '', cost_usd DOUBLE NOT NULL DEFAULT 0,
  PRIMARY KEY(day,provider,operation)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS ai_transcript_comparison (
  call_id VARCHAR(128) PRIMARY KEY, primary_provider VARCHAR(64) NOT NULL, alternative_provider VARCHAR(64) NOT NULL,
  differences_json LONGTEXT NOT NULL, uncertainty_flags_json LONGTEXT NOT NULL, selected_provider VARCHAR(64) NOT NULL,
  review_required INT NOT NULL DEFAULT 1, created_at VARCHAR(64) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS ai_dispatch_log (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, call_id VARCHAR(128) NOT NULL, provider VARCHAR(64) NOT NULL,
  operation VARCHAR(100) NOT NULL, fields_sent LONGTEXT NOT NULL, purpose VARCHAR(190) NOT NULL,
  record_count BIGINT NOT NULL DEFAULT 0, created_at VARCHAR(64) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS ai_alert (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, dedupe_key VARCHAR(255) UNIQUE, kind VARCHAR(100) NOT NULL,
  message TEXT NOT NULL, payload_json LONGTEXT NOT NULL, acknowledged INT NOT NULL DEFAULT 0,
  created_at VARCHAR(64) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
"""


def init_ai_tables() -> None:
    """Create AI tables and seed safe defaults without overwriting admin edits."""
    with db() as c:
        c.executescript(MYSQL_SCHEMA if database_driver() == "mysql" else SCHEMA)
        for provider, label in PROVIDER_LABELS.items():
            env_name = {
                "assemblyai": "VY_ASSEMBLYAI_API_KEY",
                "elevenlabs": "VY_ELEVENLABS_API_KEY",
                "openai": "VY_OPENAI_API_KEY",
                "xai": "VY_XAI_API_KEY",
                "gemini": "VY_GEMINI_API_KEY",
                "openrouter": "VY_OPENROUTER_API_KEY",
                "groq": "VY_GROQ_API_KEY",
                "anthropic": "VY_ANTHROPIC_API_KEY",
                "deepl": "VY_DEEPL_API_KEY",
                "speechmatics": "VY_SPEECHMATICS_API_KEY",
                "gladia": "VY_GLADIA_API_KEY",
                "ollama": "",
            }[provider]
            has_env_key = bool(get_env(env_name, "").strip())
            c.execute(
                "INSERT OR IGNORE INTO ai_provider_settings"
                "(provider,key_source,active,options_json,updated_at) VALUES(?,?,?,?,?)",
                (provider, "env" if has_env_key else "none", int(has_env_key), "{}", utcnow()),
            )
            # Migrate rows seeded before the environment keys were loaded.
            # Only untouched auto-seeded rows are changed; explicit admin
            # configuration (key_source='db') is never overwritten.
            if has_env_key:
                c.execute(
                    "UPDATE ai_provider_settings SET active=1, key_source='env', updated_at=? "
                    "WHERE provider=? AND key_source='none' AND test_status!='failed'",
                    (utcnow(), provider),
                )
        for operation, policy in DEFAULT_ROUTING.items():
            c.execute(
                "INSERT OR IGNORE INTO ai_routing_policy"
                "(operation,primary_provider,alternative_provider,use_alternative,"
                "compare_enabled,fallback_on_error,updated_at) VALUES(?,?,?,?,?,?,?)",
                (
                    operation,
                    policy["primary_provider"],
                    policy["alternative_provider"],
                    policy["use_alternative"],
                    policy["compare_enabled"],
                    policy["fallback_on_error"],
                    utcnow(),
                ),
            )
        c.execute(
            "INSERT OR IGNORE INTO app_settings(key,value,updated_at) VALUES('ai_cost_limits',?,?)",
            (json.dumps(DEFAULT_COST_LIMITS), utcnow()),
        )


def get_provider_row(provider: str) -> sqlite3.Row | None:
    with db() as c:
        return c.execute(
            "SELECT * FROM ai_provider_settings WHERE provider=?", (provider,)
        ).fetchone()


def list_provider_rows() -> list[sqlite3.Row]:
    with db() as c:
        return c.execute(
            "SELECT * FROM ai_provider_settings ORDER BY provider"
        ).fetchall()


def update_provider_row(provider: str, **fields: Any) -> None:
    allowed = {
        "api_key_encrypted", "key_source", "model", "endpoint", "active",
        "options_json", "test_status", "last_success_at", "last_error",
        "last_error_at", "updated_at",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return
    updates["updated_at"] = utcnow()
    assignments = ",".join(f"{key}=?" for key in updates)
    with db() as c:
        c.execute(
            f"UPDATE ai_provider_settings SET {assignments} WHERE provider=?",
            (*updates.values(), provider),
        )


def get_routing(operation: str) -> dict[str, Any] | None:
    with db() as c:
        row = c.execute(
            "SELECT * FROM ai_routing_policy WHERE operation=?", (operation,)
        ).fetchone()
    return dict(row) if row else None


def list_routing() -> list[sqlite3.Row]:
    with db() as c:
        return c.execute("SELECT * FROM ai_routing_policy ORDER BY operation").fetchall()


def set_routing(operation: str, **fields: Any) -> None:
    allowed = {
        "primary_provider", "alternative_provider", "use_alternative",
        "compare_enabled", "fallback_on_error",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return
    updates["updated_at"] = utcnow()
    assignments = ",".join(f"{key}=?" for key in updates)
    with db() as c:
        c.execute(
            f"UPDATE ai_routing_policy SET {assignments} WHERE operation=?",
            (*updates.values(), operation),
        )


def get_app_setting(key: str, default: Any = None) -> Any:
    with db() as c:
        row = c.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value"])
    except (TypeError, ValueError):
        return row["value"]


def set_app_setting(key: str, value: Any) -> None:
    serialized = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    with db() as c:
        c.execute(
            "INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
            (key, serialized, utcnow()),
        )


def provider_api_key_from_env(provider: str) -> str:
    names = {
        "assemblyai": "VY_ASSEMBLYAI_API_KEY",
        "elevenlabs": "VY_ELEVENLABS_API_KEY",
        "openai": "VY_OPENAI_API_KEY",
        "xai": "VY_XAI_API_KEY",
        "gemini": "VY_GEMINI_API_KEY",
        "openrouter": "VY_OPENROUTER_API_KEY",
        "groq": "VY_GROQ_API_KEY",
        "anthropic": "VY_ANTHROPIC_API_KEY",
        "deepl": "VY_DEEPL_API_KEY",
        "speechmatics": "VY_SPEECHMATICS_API_KEY",
        "gladia": "VY_GLADIA_API_KEY",
    }
    return get_env(names.get(provider, ""), "").strip() if names.get(provider) else ""


def environment_variable_exists(name: str) -> bool:
    return bool(os.getenv(name, "").strip())
