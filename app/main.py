from __future__ import annotations

import hashlib
import hmac
import base64
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import tempfile
import zipfile
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Iterator
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from cryptography.fernet import Fernet, InvalidToken

from ai import cost_tracking as ai_cost
from ai import authority_review as ai_authority_review
from ai import router as ai_router
from ai import store as ai_store
from ai.config import PROVIDER_LABELS
from ai.http import ProviderError as AIProviderError
from ai.providers import provider_config, provider_status
from ai.quality_control import propagate_translation_highlights, refresh_highlight_colors
from ai.secrets import encrypt_secret, mask_secret
from ai.translation import _review_status, translation_model_label
from .database import db, driver as database_driver, mysql_core_schema, table_columns
from .ai import ProviderError, _propagate_red_translation_highlights, refresh_saved_qc_decision, translate_transcript
from .audio import AudioConversionError, convert_wma_to_mp3
from .config import get_env


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(get_env("VY_DATA_DIR", str(ROOT / "data"))).resolve()
AUDIO_DIR = DATA_DIR / "audio"
DB_PATH = DATA_DIR / "ys_speech_ai.sqlite3"
APP_TZ = ZoneInfo(get_env("VY_TIMEZONE", "Europe/Istanbul"))
MAX_UPLOAD = 250 * 1024 * 1024
ALLOWED = {".mp3", ".wav", ".m4a", ".wma"}
MIME_BY_SUFFIX = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".wma": "audio/x-ms-wma"}
QUALITY_DEFAULTS = {
    "customer_communication": 20,
    "speech_quality": 10,
    "sales_approach": 20,
    "product_explanation": 15,
    "compliance": 20,
    "closing": 15,
}
app = FastAPI(title="VY SPEECH AI", version="3.0.0")
app.mount("/assets", StaticFiles(directory=ROOT / "web"), name="assets")
_worker_stop = threading.Event()
_worker_thread: threading.Thread | None = None
_login_failures: dict[str, list[float]] = {}
_login_failures_lock = threading.Lock()
_LOGIN_FAILURE_WINDOW_SECONDS = 15 * 60
_LOGIN_FAILURE_LIMIT = 6


def _login_client_key(request: Request) -> str:
    # Cloudflare sets this header on proxied requests. Validate it before use;
    # direct local requests fall back to the socket peer address.
    candidate = request.headers.get("CF-Connecting-IP", "").strip()
    try:
        import ipaddress
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return request.client.host if request.client else "unknown"


def _check_login_limit(client_key: str) -> None:
    now_ts = time.monotonic()
    with _login_failures_lock:
        active = [stamp for stamp in _login_failures.get(client_key, [])
                  if now_ts - stamp < _LOGIN_FAILURE_WINDOW_SECONDS]
        if active:
            _login_failures[client_key] = active
        else:
            _login_failures.pop(client_key, None)
        if len(active) >= _LOGIN_FAILURE_LIMIT:
            raise HTTPException(429, "Çok fazla hatalı giriş denemesi. 15 dakika sonra yeniden deneyin.")


def _record_login_failure(client_key: str, failed: bool) -> None:
    now_ts = time.monotonic()
    with _login_failures_lock:
        active = [stamp for stamp in _login_failures.get(client_key, [])
                  if now_ts - stamp < _LOGIN_FAILURE_WINDOW_SECONDS]
        if failed:
            active.append(now_ts)
        else:
            active.clear()
        if active:
            _login_failures[client_key] = active
        else:
            _login_failures.pop(client_key, None)
        if len(_login_failures) > 5000:
            oldest = sorted(_login_failures, key=lambda key: _login_failures[key][-1])
            for key in oldest[:1000]:
                _login_failures.pop(key, None)


def init_db() -> None:
    with db() as c:
        if database_driver() == "mysql":
            c.executescript(mysql_core_schema())
        else:
            c.executescript("""
        CREATE TABLE IF NOT EXISTS agents (
          id INTEGER PRIMARY KEY AUTOINCREMENT, agent_code TEXT UNIQUE NOT NULL,
          name TEXT NOT NULL, email TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS calls (
          id INTEGER PRIMARY KEY AUTOINCREMENT, call_id TEXT UNIQUE NOT NULL,
          owner_username TEXT NOT NULL DEFAULT '',
          agent_id INTEGER REFERENCES agents(id) ON DELETE SET NULL, occurred_at TEXT NOT NULL,
          language TEXT NOT NULL DEFAULT 'de-DE', filename TEXT NOT NULL, storage_key TEXT NOT NULL,
          mime_type TEXT NOT NULL DEFAULT 'application/octet-stream', bytes INTEGER NOT NULL,
          audio_sha256 TEXT,
          status TEXT NOT NULL DEFAULT 'queued', result_json TEXT, error_message TEXT,
          consent_confirmed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_log (
          id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, action TEXT NOT NULL,
          resource TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, role TEXT NOT NULL,
          expires_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS direct_messages (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          sender_username TEXT NOT NULL,
          recipient_username TEXT NOT NULL,
          body TEXT NOT NULL,
          created_at TEXT NOT NULL,
          read_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_direct_messages_pair
          ON direct_messages(sender_username, recipient_username, id DESC);
        CREATE INDEX IF NOT EXISTS idx_direct_messages_inbox
          ON direct_messages(recipient_username, read_at, id DESC);
        CREATE TABLE IF NOT EXISTS chat_groups (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL,
          creator_username TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS chat_group_members (
          group_id INTEGER NOT NULL REFERENCES chat_groups(id) ON DELETE CASCADE,
          username TEXT NOT NULL,
          joined_at TEXT NOT NULL,
          last_read_message_id INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY(group_id, username)
        );
        CREATE TABLE IF NOT EXISTS chat_group_messages (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          group_id INTEGER NOT NULL REFERENCES chat_groups(id) ON DELETE CASCADE,
          sender_username TEXT NOT NULL,
          body TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_chat_group_members_user ON chat_group_members(username, group_id);
        CREATE INDEX IF NOT EXISTS idx_chat_group_messages_group ON chat_group_messages(group_id, id DESC);
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
          salt BLOB NOT NULL, password_hash BLOB NOT NULL, role TEXT NOT NULL,
          password_encrypted BLOB, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS admin_password_override (
          singleton INTEGER PRIMARY KEY CHECK(singleton=1), salt BLOB NOT NULL,
          password_hash BLOB NOT NULL, password_encrypted BLOB NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS forbidden_phrases (
          id INTEGER PRIMARY KEY AUTOINCREMENT, phrase TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'General',
          severity TEXT NOT NULL DEFAULT 'medium', active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS sales_facts (
          call_id TEXT PRIMARY KEY, outcome TEXT NOT NULL CHECK(outcome IN ('successful','failed')),
          external_reference TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'integration',
          confirmed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
            """)
        defaults = [
            ("Anwalt", "Lotto Storno nedeni", "high"),
            ("Polizei", "Lotto Storno nedeni", "high"),
            ("gesetzlicher Betreuer", "Lotto Storno nedeni", "high"),
            ("pflegebedürftig", "Lotto Storno nedeni", "high"),
            ("Pflegebedürftige", "Lotto Storno nedeni", "high"),
            ("P-Konto", "Lotto Storno nedeni", "high"),
            ("Pfändungskonto", "Lotto Storno nedeni", "high"),
            ("Pfaendungskonto", "Lotto Storno nedeni", "high"),
            ("Datenschutzbehörde", "Lotto Storno nedeni", "high"),
            ("Sie müssen nichts bezahlen", "Yanıltıcı ödeme vaadi", "high"),
            ("Sie brauchen nichts zu bezahlen", "Yanıltıcı ödeme vaadi", "high"),
            ("Das ist kostenlos", "Yanıltıcı ödeme vaadi", "high"),
            ("kostenlos", "Yanıltıcı ödeme vaadi", "high"),
            ("Eine andere Institution übernimmt die Kosten", "Yanıltıcı ödeme vaadi", "high"),
            ("Eine andere Stelle zahlt für Sie", "Yanıltıcı ödeme vaadi", "high"),
            ("Gericht", "Lotto Storno sinyali", "high"),
            ("Klage", "Lotto Storno sinyali", "high"),
            ("Rechtliche Schritte", "Lotto Storno sinyali", "high"),
            ("Beschwerde", "Lotto Storno sinyali", "high"),
            ("Verbraucherschutz", "Lotto Storno sinyali", "high"),
            ("Verbraucherzentrale", "Lotto Storno sinyali", "high"),
            ("Betreuung", "Lotto Storno sinyali", "high"),
            ("Vollmacht", "Lotto Storno sinyali", "high"),
            ("Geschäftsunfähigkeit", "Lotto Storno sinyali", "high"),
            ("Vormund", "Lotto Storno sinyali", "high"),
            ("Bevollmächtigte", "Lotto Storno sinyali", "high"),
            ("Betrug", "Lotto Storno sinyali", "high"),
            ("Täuschung", "Lotto Storno sinyali", "high"),
            ("Betrüger", "Lotto Storno sinyali", "high"),
            ("Getäuscht", "Lotto Storno sinyali", "high"),
            ("angelogen", "Lotto Storno sinyali", "high"),
            ("Drohung", "Lotto Storno sinyali", "high"),
            ("Druck", "Lotto Storno sinyali", "high"),
            ("Aggressive Aufforderung", "Lotto Storno sinyali", "high"),
            ("Gewalt", "Lotto Storno sinyali", "high"),
            ("körperliche Bedrohung", "Lotto Storno sinyali", "high"),
            ("Es wird doch schon bei mir abgebucht", "Lotto Storno sinyali", "high"),
            ("Sie hatten doch schon angerufen", "Lotto Storno sinyali", "high"),
            ("Widerrufen", "Lotto Storno sinyali", "high"),
            ("Wie oft muss ich das noch machen", "Lotto Storno sinyali", "high"),
            ("Ich habe das doch schon gemacht", "Lotto Storno sinyali", "high"),
            ("Einwilligung", "Lotto Storno sinyali", "high"),
            ("Widerspruch", "Lotto Storno sinyali", "high"),
            ("Keine Abbuchung erlaubt", "Lotto Storno sinyali", "high"),
            ("Gesundheit", "Lotto Storno sinyali", "high"),
            ("Vulnerabilität", "Lotto Storno sinyali", "high"),
            ("Demenz", "Lotto Storno sinyali", "high"),
            ("Gedächtnis", "Lotto Storno sinyali", "high"),
            ("Schwere Erkrankung", "Lotto Storno sinyali", "high"),
            ("Pflegegrad", "Lotto Storno sinyali", "high"),
            ("Pflegegrad 3", "Lotto Storno sinyali", "high"),
            ("Pflegegrad drei", "Lotto Storno sinyali", "high"),
            ("Pflegegrad 4", "Lotto Storno sinyali", "high"),
            ("Pflegegrad vier", "Lotto Storno sinyali", "high"),
            ("Pflegegrad 5", "Lotto Storno sinyali", "high"),
            ("Pflegegrad fünf", "Lotto Storno sinyali", "high"),
            ("Pflegegrad über 3", "Lotto Storno sinyali", "high"),
            ("Anzeige", "Lotto Storno sinyali", "high"),
            ("melden", "Lotto Storno sinyali", "high"),
            ("Rückbuchung", "Lotto Storno sinyali", "high"),
            ("Bank", "Lotto Storno sinyali", "high"),
            ("Geld zurück", "Lotto Storno sinyali", "high"),
            ("Erstattung", "Lotto Storno sinyali", "high"),
            ("Lastschrift widersprechen", "Lotto Storno sinyali", "high"),
            ("Minderjährig", "Lotto Storno sinyali", "high"),
            ("Verstorben", "Lotto Storno sinyali", "high"),
            ("Sozialleistung", "Lotto Storno sinyali", "high"),
            ("Arbeitslosigkeit", "Lotto Storno sinyali", "high"),
            ("Bürgergeld", "Lotto Storno sinyali", "high"),
            ("Jobcenter", "Lotto Storno sinyali", "high"),
            ("Hartz IV", "Lotto Storno sinyali", "high"),
            ("Hartz 4", "Lotto Storno sinyali", "high"),
            ("Zahlungsunfähigkeit", "Lotto Storno sinyali", "high"),
            ("Ich kann das nicht zahlen", "Lotto Storno sinyali", "high"),
            ("Kein Geld", "Lotto Storno sinyali", "high"),
            ("Kein Einkommen", "Lotto Storno sinyali", "high"),
            ("Schulden", "Lotto Storno sinyali", "high"),
            ("Insolvenz", "Lotto Storno sinyali", "high"),
        ]
        for phrase, category, severity in defaults:
            if not c.execute("SELECT 1 FROM forbidden_phrases WHERE lower(phrase)=lower(?)", (phrase,)).fetchone():
                c.execute("INSERT INTO forbidden_phrases(phrase,category,severity) VALUES(?,?,?)", (phrase, category, severity))


@app.on_event("startup")
def startup() -> None:
    global _worker_thread
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    ai_store.init_ai_tables()
    with db() as c:
        user_columns = table_columns(c, "users")
        if "password_encrypted" not in user_columns:
            c.execute("ALTER TABLE users ADD COLUMN password_encrypted BLOB")
        columns = table_columns(c, "calls")
        if "error_message" not in columns:
            c.execute("ALTER TABLE calls ADD COLUMN error_message TEXT")
        if "consent_confirmed" not in columns:
            c.execute("ALTER TABLE calls ADD COLUMN consent_confirmed INTEGER NOT NULL DEFAULT 0")
        if "audio_sha256" not in columns:
            c.execute("ALTER TABLE calls ADD COLUMN audio_sha256 TEXT")
        if "important" not in columns:
            c.execute("ALTER TABLE calls ADD COLUMN important INTEGER NOT NULL DEFAULT 0")
        if "owner_username" not in columns:
            c.execute("ALTER TABLE calls ADD COLUMN owner_username TEXT NOT NULL DEFAULT ''")
        # Older recordings predate per-user workspaces; keep them under the main admin account.
        c.execute("UPDATE calls SET owner_username=? WHERE owner_username='' OR owner_username IS NULL",
                  (get_env("VY_ADMIN_USERNAME", "admin"),))
        c.execute("CREATE INDEX IF NOT EXISTS idx_calls_owner_date ON calls(owner_username, occurred_at DESC)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_calls_important_date ON calls(important DESC, occurred_at DESC)")
        # Backfill hashes for existing recordings so duplicates are detected across old and new uploads.
        for row in c.execute("SELECT id, storage_key FROM calls WHERE audio_sha256 IS NULL").fetchall():
            audio_path = (AUDIO_DIR / row["storage_key"]).resolve()
            if audio_path.parent == AUDIO_DIR.resolve() and audio_path.is_file():
                digest = hashlib.sha256()
                with audio_path.open("rb") as audio:
                    while chunk := audio.read(1024 * 1024):
                        digest.update(chunk)
                c.execute("UPDATE calls SET audio_sha256=? WHERE id=?", (digest.hexdigest(), row["id"]))
        c.execute("CREATE INDEX IF NOT EXISTS idx_calls_audio_sha256 ON calls(audio_sha256)")
        # Older builds marked successful AI results for review. Only promote those
        # with a real result; preserve records whose analysis actually failed.
        # Rename only this app's generated YS-<10 hex> IDs; custom external IDs stay intact.
        for row in c.execute("SELECT call_id FROM calls WHERE call_id LIKE 'YS-%'").fetchall():
            old_id = row["call_id"]
            suffix = old_id[3:]
            if len(suffix) != 10 or any(ch not in "0123456789ABCDEF" for ch in suffix):
                continue
            new_id = "VY-" + suffix
            try:
                c.execute("UPDATE calls SET call_id=? WHERE call_id=?", (new_id, old_id))
                c.execute("UPDATE audit_log SET resource=? WHERE resource=?", (new_id, old_id))
            except sqlite3.IntegrityError:
                continue
        for row in c.execute("SELECT id,status,result_json FROM calls WHERE result_json IS NOT NULL").fetchall():
            try:
                result = json.loads(row["result_json"] or "{}")
            except json.JSONDecodeError:
                continue
            if result.get("analysis_error") or result.get("fatal_error"):
                # A provider failure is not an AI decision; remove historical
                # placeholder scores so dashboards cannot count them as QC outcomes.
                for key in ("qc_decision", "sales_outcome", "quality_score", "quality_category", "criteria"):
                    result.pop(key, None)
                c.execute("UPDATE calls SET result_json=? WHERE id=?",
                          (json.dumps(result, ensure_ascii=False), row["id"]))
            if (row["status"] == "review_required"
                    and not result.get("analysis_error")
                    and not result.get("fatal_error")
                    and not result.get("translation_error")):
                c.execute("UPDATE calls SET status='completed' WHERE id=?", (row["id"],))
            reason = str(result.get("qc_decision_reason") or "")
            old_reason = reason
            if "yönetici kanıtı kontrol etmeli" in reason.lower():
                reason = "AI, görüşmede Storno nedeni tespit ettiği için Onaylanmadı kararı verdi."
            elif "insan incelemesi gerekli" in reason.lower():
                reason = reason.replace("; yine de insan incelemesi gerekli", "").replace("; insan incelemesi gerekli", "")
            if result.get("human_review_required") is not False or reason != old_reason:
                result["human_review_required"] = False
                if reason != old_reason:
                    result["qc_decision_reason"] = reason
                c.execute("UPDATE calls SET result_json=? WHERE id=?", (json.dumps(result, ensure_ascii=False), row["id"]))
        c.execute("UPDATE calls SET status='queued' WHERE status='processing'")
    _worker_stop.clear()
    _worker_thread = threading.Thread(target=_worker_loop, name="ys-analysis-worker", daemon=True)
    _worker_thread.start()


@app.on_event("shutdown")
def shutdown() -> None:
    _worker_stop.set()


def _qc_guideline() -> str:
    with db() as c:
        row = c.execute("SELECT value FROM app_settings WHERE key='qc_guideline_text'").fetchone()
    return str(row["value"] or "") if row else ""


def _quality_weights() -> dict[str, int]:
    with db() as c:
        row = c.execute("SELECT value FROM app_settings WHERE key='quality_weights'").fetchone()
    if not row:
        return QUALITY_DEFAULTS.copy()
    try:
        stored = json.loads(row["value"])
        if set(stored) == set(QUALITY_DEFAULTS) and sum(stored.values()) == 100:
            return {key: int(stored[key]) for key in QUALITY_DEFAULTS}
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    return QUALITY_DEFAULTS.copy()


def _active_forbidden_phrases() -> list[dict]:
    with db() as c:
        return [dict(row) for row in c.execute(
            "SELECT phrase,category,severity FROM forbidden_phrases WHERE active=1"
        )]


def _worker_loop() -> None:
    last_retention = 0.0
    while not _worker_stop.is_set():
        if time.monotonic() - last_retention > 3600:
            try: _apply_retention()
            except Exception: pass
            last_retention = time.monotonic()
        if not _ai_ready():
            _worker_stop.wait(4)
            continue
        with db() as c:
            row = c.execute("""SELECT c.id,c.call_id,c.storage_key,c.result_json,c.language,a.name agent_name
              FROM calls c LEFT JOIN agents a ON a.id=c.agent_id WHERE c.status='queued'
              ORDER BY c.created_at LIMIT 1""").fetchone()
            if row:
                c.execute("UPDATE calls SET status='processing',error_message=NULL WHERE id=? AND status='queued'", (row["id"],))
                if c.total_changes == 0:
                    row = None
        if not row:
            _worker_stop.wait(2)
            continue
        try:
            audio_path = (AUDIO_DIR / row["storage_key"]).resolve()
            if audio_path.parent != AUDIO_DIR.resolve() or not audio_path.exists():
                raise ProviderError("Ses dosyası depolamada bulunamadı.")
            with db() as c:
                phrases = [dict(p) for p in c.execute("SELECT phrase,category,severity FROM forbidden_phrases WHERE active=1")]
            previous = json.loads(row["result_json"] or "{}")
            common = {
                "forbidden": phrases,
                "agent_name": row["agent_name"],
                "qc_guideline": _qc_guideline(),
                "quality_weights": _quality_weights(),
                "call_id": row["call_id"],
                "language": row["language"] or "de",
            }
            if previous.get("transcript"):
                result = ai_router.process_stored(previous, audio_path=audio_path, **common)
            else:
                result = ai_router.process_audio(audio_path, **common)
            if result.get("fatal_error"):
                raise ProviderError(result["fatal_error"])
            with db() as c:
                fact = c.execute("SELECT outcome,external_reference,source,confirmed_at FROM sales_facts WHERE call_id=?", (row["call_id"],)).fetchone()
            apply_external_sales(result, fact)
            status = "completed"
            if result.get("review_required") or result.get("analysis_error") or result.get("translation_error"):
                status = "review_required"
            with db() as c:
                c.execute("UPDATE calls SET result_json=?,status=?,error_message=? WHERE id=?",
                          (json.dumps(result, ensure_ascii=False), status, str(result.get("analysis_error") or "")[:700] or None, row["id"]))
        except Exception as e:
            message = str(e)[:700] or "Bilinmeyen analiz hatası"
            with db() as c:
                c.execute("UPDATE calls SET status='error',error_message=? WHERE id=?", (message, row["id"]))


def _apply_retention() -> None:
    with db() as c:
        setting = c.execute("SELECT value FROM app_settings WHERE key='retention_days'").fetchone()
        days = int(setting["value"]) if setting else int(get_env("VY_RETENTION_DAYS", "0") or 0)
        if days <= 0: return
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        rows = c.execute("SELECT id,call_id,storage_key FROM calls WHERE occurred_at<?", (cutoff,)).fetchall()
        if not rows: return
        c.executemany("DELETE FROM calls WHERE id=?", [(r["id"],) for r in rows])
        c.executemany("INSERT INTO audit_log(username,action,resource,created_at) VALUES('system','retention.delete',?,?)",
                      [(r["call_id"], now()) for r in rows])
    for row in rows:
        (AUDIO_DIR / row["storage_key"]).unlink(missing_ok=True)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _provider_configured(name: str) -> bool:
    try:
        config = provider_config(name)
        return bool(config.active and (config.api_key or name == "ollama"))
    except Exception:
        return False


def _provider_test_status(name: str) -> str:
    try:
        row = ai_store.get_provider_row(name)
        return str(row["test_status"] or "untested") if row else "untested"
    except Exception:
        return "untested"


def _provider_has_key(name: str) -> bool:
    try:
        return bool(provider_config(name).api_key)
    except Exception:
        return False


def _ai_ready() -> bool:
    """Any active provider with a backend key is enough to run the worker."""
    return any(_provider_configured(name) for name in PROVIDER_LABELS)


def _primary_label() -> str | None:
    policy = ai_store.get_routing("stt") or {}
    name = str(policy.get("primary_provider") or "")
    return PROVIDER_LABELS.get(name) if name else None


def require_auth(authorization: Annotated[str | None, Header()] = None) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Giriş gerekli")
    token = authorization.split(" ", 1)[1]
    with db() as c:
        row = c.execute("SELECT username, role FROM sessions WHERE token_hash=? AND expires_at>?",
                        (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
    if not row:
        raise HTTPException(401, "Oturum geçersiz veya sona ermiş")
    user = dict(row)
    if user["username"] == get_env("VY_ADMIN_USERNAME", "admin"):
        user["role"] = "master"
    return user


Auth = Annotated[dict, Depends(require_auth)]


def _call_scope(user: dict, alias: str = "c") -> tuple[str, tuple]:
    """Master sees all recordings; every other role shares non-master recordings."""
    if user.get("role") == "master":
        return "", ()
    with db() as c:
        master_names = {str(r["username"]) for r in c.execute(
            "SELECT username FROM users WHERE role='master'"
        )}
    master_names.add(get_env("VY_ADMIN_USERNAME", "admin"))
    placeholders = ",".join("?" for _ in master_names)
    return f" AND {alias}.owner_username NOT IN ({placeholders})", tuple(sorted(master_names))


def _call_visible(row: sqlite3.Row | dict | None, user: dict) -> bool:
    if not row:
        return False
    if user.get("role") == "master":
        return True
    with db() as c:
        master_names = {str(r["username"]) for r in c.execute(
            "SELECT username FROM users WHERE role='master'"
        )}
    master_names.add(get_env("VY_ADMIN_USERNAME", "admin"))
    return str(row["owner_username"] or "") not in master_names


def _require_call_visible(row: sqlite3.Row | dict | None, user: dict) -> None:
    if not _call_visible(row, user):
        # Return the same response for missing and private IDs to avoid confirming their existence.
        raise HTTPException(404, "Kayıt bulunamadı")


def _active_chat_user(username: str) -> dict | None:
    """Resolve a chat recipient without exposing disabled or unknown accounts."""
    username = str(username or "").strip()
    if not username:
        return None
    if username == get_env("VY_ADMIN_USERNAME", "admin"):
        return {"username": username, "role": "master"}
    with db() as c:
        row = c.execute("SELECT username,role FROM users WHERE username=? AND active=1", (username,)).fetchone()
    return dict(row) if row else None


@app.get("/api/chat/users")
def chat_users(user: Auth, q: str = "", all: bool = False):
    """Show existing chats when idle; search every active username when a query is supplied."""
    query = str(q or "").strip()[:80].casefold()
    current = user["username"]
    with db() as c:
        rows = [dict(row) for row in c.execute(
            "SELECT username,role FROM users WHERE active=1 AND username<>? ORDER BY username COLLATE NOCASE",
            (current,),
        )]
        env_master = get_env("VY_ADMIN_USERNAME", "admin")
        if env_master != current and not any(row["username"] == env_master for row in rows):
            rows.append({"username": env_master, "role": "master"})
        if query:
            rows = [row for row in rows if query in row["username"].casefold()]
            if env_master != current and query in env_master.casefold() and not any(row["username"] == env_master for row in rows):
                rows.append({"username": env_master, "role": "master"})
        elif not (all and user.get("role") in {"admin", "master"}):
            contacts = {
                row[0] for row in c.execute(
                    "SELECT CASE WHEN sender_username=? THEN recipient_username ELSE sender_username END "
                    "FROM direct_messages WHERE sender_username=? OR recipient_username=? GROUP BY 1",
                    (current, current, current),
                )
            }
            rows = [row for row in rows if row["username"] in contacts]
            if env_master != current and env_master in contacts and not any(row["username"] == env_master for row in rows):
                rows.append({"username": env_master, "role": "master"})
        result = []
        for recipient in rows:
            name = recipient["username"]
            last = c.execute(
                "SELECT id,sender_username,body,created_at,read_at FROM direct_messages "
                "WHERE (sender_username=? AND recipient_username=?) OR (sender_username=? AND recipient_username=?) "
                "ORDER BY id DESC LIMIT 1", (current, name, name, current),
            ).fetchone()
            unread = c.execute(
                "SELECT count(*) FROM direct_messages WHERE sender_username=? AND recipient_username=? AND read_at IS NULL",
                (name, current),
            ).fetchone()[0]
            result.append({
                **recipient,
                "last_message": dict(last) if last else None,
                "unread_count": int(unread),
            })
    result.sort(key=lambda item: (
        0 if item["unread_count"] else 1,
        -(int(item["last_message"]["id"]) if item["last_message"] else 0),
        item["username"].casefold(),
    ))
    with db() as c:
        total_unread = c.execute(
            "SELECT count(*) FROM direct_messages WHERE recipient_username=? AND read_at IS NULL",
            (current,),
        ).fetchone()[0]
    return {"users": result, "total_unread": int(total_unread)}


@app.get("/api/chat/groups")
def chat_groups(user: Auth):
    current = user["username"]
    with db() as c:
        groups = c.execute(
            "SELECT g.id,g.name,g.creator_username,g.created_at FROM chat_groups g "
            "JOIN chat_group_members m ON m.group_id=g.id WHERE m.username=? ORDER BY g.id DESC",
            (current,),
        ).fetchall()
        result = []
        total_unread = 0
        for group in groups:
            member = c.execute(
                "SELECT last_read_message_id FROM chat_group_members WHERE group_id=? AND username=?",
                (group["id"], current),
            ).fetchone()
            last = c.execute(
                "SELECT id,sender_username,body,created_at FROM chat_group_messages WHERE group_id=? ORDER BY id DESC LIMIT 1",
                (group["id"],),
            ).fetchone()
            unread = c.execute(
                "SELECT count(*) FROM chat_group_messages WHERE group_id=? AND id>? AND sender_username<>?",
                (group["id"], int(member["last_read_message_id"]), current),
            ).fetchone()[0]
            total_unread += int(unread)
            result.append({**dict(group), "last_message": dict(last) if last else None, "unread_count": int(unread)})
    return {"groups": result, "total_unread": total_unread}


@app.post("/api/chat/groups")
def create_chat_group(payload: dict, user: Auth):
    if user.get("role") not in {"admin", "master"}:
        raise HTTPException(403, "Grup oluşturmak için Admin veya Master yetkisi gerekli")
    name = str(payload.get("name") or "").strip()
    if not name or len(name) > 80:
        raise HTTPException(422, "Grup adı 1–80 karakter olmalı")
    requested = payload.get("members") or []
    if not isinstance(requested, list):
        raise HTTPException(422, "Grup üyeleri geçersiz")
    names = list(dict.fromkeys([user["username"], *[str(value).strip() for value in requested if str(value).strip()]]))
    if len(names) < 2 or len(names) > 100:
        raise HTTPException(422, "Grup için en az bir başka aktif kullanıcı seçin")
    resolved = [name for name in names if _active_chat_user(name)]
    if len(resolved) != len(names):
        raise HTTPException(422, "Seçilen kullanıcılardan biri etkin değil veya bulunamadı")
    timestamp = now()
    with db() as c:
        cur = c.execute("INSERT INTO chat_groups(name,creator_username,created_at) VALUES(?,?,?)", (name, user["username"], timestamp))
        group_id = int(cur.lastrowid)
        c.executemany(
            "INSERT INTO chat_group_members(group_id,username,joined_at) VALUES(?,?,?)",
            [(group_id, username, timestamp) for username in resolved],
        )
        group = c.execute("SELECT id,name,creator_username,created_at FROM chat_groups WHERE id=?", (group_id,)).fetchone()
    return {"group": dict(group)}


def _require_chat_group_member(c: sqlite3.Connection, group_id: int, username: str):
    row = c.execute(
        "SELECT g.id,g.name,g.creator_username,g.created_at,m.last_read_message_id "
        "FROM chat_groups g JOIN chat_group_members m ON m.group_id=g.id "
        "WHERE g.id=? AND m.username=?", (group_id, username),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Grup bulunamadı")
    return row


@app.get("/api/chat/groups/{group_id}")
def chat_group_conversation(group_id: int, user: Auth, limit: int = 100, before_id: int | None = None):
    limit = max(1, min(int(limit), 100))
    with db() as c:
        group = _require_chat_group_member(c, group_id, user["username"])
        where_before = " AND id<?" if before_id else ""
        params: tuple = (group_id,)
        if before_id:
            params += (int(before_id),)
        params += (limit,)
        rows = c.execute(
            "SELECT id,group_id,sender_username,body,created_at FROM chat_group_messages WHERE group_id=?" + where_before + " ORDER BY id DESC LIMIT ?",
            params,
        ).fetchall()
        latest_id = c.execute("SELECT coalesce(max(id),0) FROM chat_group_messages WHERE group_id=?", (group_id,)).fetchone()[0]
        c.execute("UPDATE chat_group_members SET last_read_message_id=? WHERE group_id=? AND username=?", (latest_id, group_id, user["username"]))
        members = [dict(row) for row in c.execute(
            "SELECT u.username,u.role FROM chat_group_members m LEFT JOIN users u ON u.username=m.username "
            "WHERE m.group_id=? ORDER BY m.username COLLATE NOCASE", (group_id,),
        )]
        env_master = get_env("VY_ADMIN_USERNAME", "admin")
        for member in members:
            if member["username"] == env_master:
                member["role"] = "master"
        group_data = {key: group[key] for key in ("id", "name", "creator_username", "created_at")}
    return {"group": group_data, "members": members, "messages": [dict(row) for row in reversed(rows)]}


@app.post("/api/chat/groups/{group_id}/messages")
def send_chat_group_message(group_id: int, payload: dict, user: Auth):
    body = str(payload.get("message") or "").strip()
    if not body:
        raise HTTPException(422, "Boş mesaj gönderilemez")
    if len(body) > 3000:
        raise HTTPException(422, "Mesaj en fazla 3000 karakter olabilir")
    timestamp = now()
    with db() as c:
        _require_chat_group_member(c, group_id, user["username"])
        since = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        recent = c.execute("SELECT count(*) FROM chat_group_messages WHERE sender_username=? AND created_at>=?", (user["username"], since)).fetchone()[0]
        if recent >= 30:
            raise HTTPException(429, "Çok sık mesaj gönderildi. Bir dakika sonra tekrar deneyin.")
        cur = c.execute(
            "INSERT INTO chat_group_messages(group_id,sender_username,body,created_at) VALUES(?,?,?,?)",
            (group_id, user["username"], body, timestamp),
        )
        row = c.execute("SELECT id,group_id,sender_username,body,created_at FROM chat_group_messages WHERE id=?", (cur.lastrowid,)).fetchone()
    return {"message": dict(row)}


@app.get("/api/chat/unread")
def chat_unread(user: Auth):
    with db() as c:
        direct_count = c.execute(
            "SELECT count(*) FROM direct_messages WHERE recipient_username=? AND read_at IS NULL",
            (user["username"],),
        ).fetchone()[0]
        group_count = c.execute(
            "SELECT count(*) FROM chat_group_messages gm JOIN chat_group_members m ON m.group_id=gm.group_id "
            "WHERE m.username=? AND gm.id>m.last_read_message_id AND gm.sender_username<>?",
            (user["username"], user["username"]),
        ).fetchone()[0]
    return {"unread_count": int(direct_count) + int(group_count)}


@app.get("/api/chat/conversations/{other_username}")
def chat_conversation(other_username: str, user: Auth, limit: int = 100, before_id: int | None = None):
    other = _active_chat_user(other_username)
    if not other or other["username"] == user["username"]:
        raise HTTPException(404, "Kullanıcı bulunamadı")
    limit = max(1, min(int(limit), 100))
    current = user["username"]
    with db() as c:
        c.execute(
            "UPDATE direct_messages SET read_at=? WHERE sender_username=? AND recipient_username=? AND read_at IS NULL",
            (now(), other["username"], current),
        )
        where_before = " AND id<?" if before_id else ""
        params: tuple = (current, other["username"], other["username"], current)
        if before_id:
            params += (int(before_id),)
        params += (limit,)
        rows = c.execute(
            "SELECT id,sender_username,recipient_username,body,created_at,read_at FROM direct_messages "
            "WHERE ((sender_username=? AND recipient_username=?) OR (sender_username=? AND recipient_username=?))"
            + where_before + " ORDER BY id DESC LIMIT ?", params,
        ).fetchall()
    messages = [dict(row) for row in reversed(rows)]
    return {"user": other, "messages": messages}


@app.post("/api/chat/messages")
def send_chat_message(payload: dict, user: Auth):
    recipient_name = str(payload.get("recipient_username") or "").strip()
    body = str(payload.get("message") or "").strip()
    if len(body) > 3000:
        raise HTTPException(422, "Mesaj en fazla 3000 karakter olabilir")
    if not body:
        raise HTTPException(422, "Boş mesaj gönderilemez")
    recipient = _active_chat_user(recipient_name)
    if not recipient or recipient_name == user["username"]:
        raise HTTPException(404, "Alıcı kullanıcı bulunamadı veya etkin değil")
    timestamp = now()
    with db() as c:
        recent = c.execute(
            "SELECT count(*) FROM direct_messages WHERE sender_username=? AND created_at>=?",
            (user["username"], (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()),
        ).fetchone()[0]
        if recent >= 30:
            raise HTTPException(429, "Çok sık mesaj gönderildi. Bir dakika sonra tekrar deneyin.")
        cur = c.execute(
            "INSERT INTO direct_messages(sender_username,recipient_username,body,created_at) VALUES(?,?,?,?)",
            (user["username"], recipient_name, body, timestamp),
        )
        row = c.execute(
            "SELECT id,sender_username,recipient_username,body,created_at,read_at FROM direct_messages WHERE id=?",
            (cur.lastrowid,),
        ).fetchone()
    return {"message": dict(row)}


def require_admin(user: Auth) -> dict:
    if user["role"] not in {"admin", "master"}:
        raise HTTPException(403, "Bu işlem için yönetici yetkisi gerekli")
    return user


def require_master(user: Auth) -> dict:
    if user["role"] != "master":
        raise HTTPException(403, "Bu bölüm yalnızca Master kullanıcısına açıktır")
    return user


def password_cipher() -> Fernet:
    secret = get_env("VY_SESSION_SECRET", "")
    if len(secret) < 32:
        raise HTTPException(503, "Parola görüntüleme için VY_SESSION_SECRET ayarlanmalı")
    key = base64.urlsafe_b64encode(hashlib.sha256(b"vy-user-password-v1:" + secret.encode()).digest())
    return Fernet(key)


def audit(user: dict, action: str, resource: str) -> None:
    with db() as c:
        c.execute("INSERT INTO audit_log(username,action,resource,created_at) VALUES(?,?,?,?)",
                  (user["username"], action, resource, now()))


def apply_external_sales(result: dict, fact: sqlite3.Row | dict | None) -> dict:
    if not fact:
        return result
    external = dict(fact)
    ai_outcome = result.get("sales_outcome")
    result["external_sales"] = external
    result["sales_verification"] = (
        "matched" if ai_outcome == external["outcome"] else
        "conflict" if ai_outcome in {"successful", "failed"} else "ai_uncertain"
    )
    return result


def _compact_call_analysis(qc_decision, quality_score, sales_outcome) -> dict | None:
    """Small list-row summary; transcript/audio details are loaded only on call open."""
    if qc_decision is None and quality_score is None and sales_outcome is None:
        return None
    return {"qc_decision": qc_decision, "quality_score": quality_score,
            "sales_outcome": sales_outcome}


@app.get("/")
def index():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/api/health")
def health():
    ready = _ai_ready()
    return {
        "ok": True,
        "ai_configured": ready,
        "provider": _primary_label(),
        "elevenlabs_configured": _provider_configured("elevenlabs"),
        "openai_review_configured": _provider_configured("openai"),
        "openai_key_present": _provider_has_key("openai"),
        "perplexity_review_configured": ai_authority_review.configured(),
        "perplexity_model": ai_authority_review.configured_model(),
        "xai_configured": _provider_configured("xai"),
        "xai_key_present": _provider_has_key("xai"),
        "xai_test_status": _provider_test_status("xai"),
        "gemini_configured": _provider_configured("gemini"),
        "gemini_key_present": _provider_has_key("gemini"),
        "gemini_test_status": _provider_test_status("gemini"),
        "openrouter_configured": _provider_configured("openrouter"),
        "openrouter_key_present": _provider_has_key("openrouter"),
        "groq_configured": _provider_configured("groq"),
        "groq_key_present": _provider_has_key("groq"),
        "anthropic_configured": _provider_configured("anthropic"),
        "anthropic_key_present": _provider_has_key("anthropic"),
        "anthropic_test_status": _provider_test_status("anthropic"),
        "assemblyai_configured": _provider_configured("assemblyai"),
        "deepl_configured": _provider_configured("deepl"),
        "speechmatics_configured": _provider_configured("speechmatics"),
        "gladia_configured": _provider_configured("gladia"),
        "gladia_key_present": _provider_has_key("gladia"),
        "gladia_test_status": _provider_test_status("gladia"),
        "ollama_configured": _provider_configured("ollama"),
        "stt_configured": _provider_configured("assemblyai") or _provider_configured("elevenlabs"),
        "rest_ingest_configured": bool(get_env("VY_INGEST_API_KEY", "").strip()),
        "worker": "active" if ready else "waiting_for_analysis_provider",
        "version": "3.0.0",
    }


@app.get("/api/ai/status")
def ai_status(user: Auth):
    call_filter, call_params = _call_scope(user)
    with db() as c:
        counts = {r["status"]: r["n"] for r in c.execute("SELECT c.status,count(*) n FROM calls c WHERE 1=1" + call_filter + " GROUP BY c.status", call_params)}
        qc_uncertain = c.execute("SELECT count(*) FROM calls c WHERE json_extract(c.result_json,'$.qc_decision')='uncertain'" + call_filter, call_params).fetchone()[0]
    return {
        "provider": _primary_label(), "configured": _ai_ready(),
        "elevenlabs_configured": _provider_configured("elevenlabs"),
        "openai_review_configured": _provider_configured("openai"),
        "openai_key_present": _provider_has_key("openai"),
        "perplexity_review_configured": ai_authority_review.configured(),
        "perplexity_model": ai_authority_review.configured_model(),
        "xai_configured": _provider_configured("xai"),
        "xai_key_present": _provider_has_key("xai"),
        "xai_test_status": _provider_test_status("xai"),
        "gemini_configured": _provider_configured("gemini"),
        "gemini_key_present": _provider_has_key("gemini"),
        "gemini_test_status": _provider_test_status("gemini"),
        "openrouter_configured": _provider_configured("openrouter"),
        "openrouter_key_present": _provider_has_key("openrouter"),
        "groq_configured": _provider_configured("groq"),
        "groq_key_present": _provider_has_key("groq"),
        "anthropic_configured": _provider_configured("anthropic"),
        "anthropic_key_present": _provider_has_key("anthropic"),
        "anthropic_test_status": _provider_test_status("anthropic"),
        "assemblyai_configured": _provider_configured("assemblyai"),
        "deepl_configured": _provider_configured("deepl"),
        "speechmatics_configured": _provider_configured("speechmatics"),
        "gladia_configured": _provider_configured("gladia"),
        "gladia_key_present": _provider_has_key("gladia"),
        "gladia_test_status": _provider_test_status("gladia"),
        "ollama_configured": _provider_configured("ollama"),
        "worker": "active" if _ai_ready() else "waiting_for_analysis_provider",
        "queued": counts.get("queued", 0), "processing": counts.get("processing", 0),
        "completed": counts.get("completed", 0), "review_required": counts.get("review_required", 0),
        "qc_uncertain": qc_uncertain,
    }


@app.post("/api/auth/login")
def login(payload: dict, request: Request):
    client_key = _login_client_key(request)
    _check_login_limit(client_key)
    username = get_env("VY_ADMIN_USERNAME")
    password = get_env("VY_ADMIN_PASSWORD")
    secret = get_env("VY_SESSION_SECRET", "")
    if not username or not password or len(secret) < 32:
        raise HTTPException(503, "Giriş için VY_ADMIN_USERNAME, VY_ADMIN_PASSWORD ve 32+ karakter VY_SESSION_SECRET ayarlayın")
    attempt_user, attempt_password = str(payload.get("username", "")), str(payload.get("password", ""))
    role = None
    if hmac.compare_digest(attempt_user, username):
        with db() as c:
            override = c.execute("SELECT salt,password_hash FROM admin_password_override WHERE singleton=1").fetchone()
        if override:
            candidate = hashlib.pbkdf2_hmac("sha256", attempt_password.encode(), override["salt"], 310_000)
            if hmac.compare_digest(candidate, override["password_hash"]):
                role = "master"
        elif hmac.compare_digest(attempt_password, password):
            role = "master"
    else:
        with db() as c:
            row = c.execute("SELECT salt,password_hash,role FROM users WHERE username=? AND active=1", (attempt_user,)).fetchone()
        if row:
            candidate = hashlib.pbkdf2_hmac("sha256", attempt_password.encode(), row["salt"], 310_000)
            if hmac.compare_digest(candidate, row["password_hash"]): role = row["role"]
    if not role:
        _record_login_failure(client_key, True)
        raise HTTPException(401, "Kullanıcı adı veya parola hatalı")
    _record_login_failure(client_key, False)
    token = secrets.token_urlsafe(36)
    with db() as c:
        c.execute("INSERT INTO sessions VALUES(?,?,?,?)",
                  (hashlib.sha256(token.encode()).hexdigest(), attempt_user, role, int(time.time()) + 8 * 3600))
    return {"token": token, "user": {"username": attempt_user, "role": role}, "expires_in": 28800}


@app.post("/api/auth/logout")
def logout(user: Auth, authorization: Annotated[str, Header()]):
    token = authorization.split(" ", 1)[1]
    with db() as c:
        c.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
    return {"ok": True}


@app.get("/api/dashboard")
def dashboard(user: Auth):
    local_now = datetime.now(APP_TZ)
    local_day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_start_utc = local_day_start.astimezone(timezone.utc).isoformat()
    tomorrow_start_utc = (local_day_start + timedelta(days=1)).astimezone(timezone.utc).isoformat()
    trend_start_utc = (local_day_start - timedelta(days=6)).astimezone(timezone.utc).isoformat()
    current_utc = local_now.astimezone(timezone.utc).isoformat()
    call_filter, call_params = _call_scope(user)
    with db() as c:
        total_agents = c.execute("SELECT count(*) FROM agents WHERE active=1").fetchone()[0]
        total_calls = c.execute("SELECT count(*) FROM calls c WHERE 1=1" + call_filter, call_params).fetchone()[0]
        today_calls = c.execute("SELECT count(*) FROM calls c WHERE c.occurred_at>=? AND c.occurred_at<?" + call_filter,
                                (today_start_utc, tomorrow_start_utc, *call_params)).fetchone()[0]
        statuses = {r["status"]: r["n"] for r in c.execute("SELECT c.status,count(*) n FROM calls c WHERE 1=1" + call_filter + " GROUP BY c.status", call_params)}
        rows = c.execute("""SELECT json_extract(result_json,'$.quality_score') quality_score,
          json_extract(result_json,'$.sales_outcome') sales_outcome,
          json_extract(result_json,'$.external_sales') external_sales,
          json_extract(result_json,'$.sales_verification') sales_verification,
          json_extract(result_json,'$.qc_decision') qc_decision,
          json_extract(result_json,'$.violations') violations_json
          FROM calls c WHERE c.result_json IS NOT NULL""" + call_filter, call_params).fetchall()
        agents = c.execute("""SELECT a.id,a.agent_code,a.name,count(c.id) calls,
          sum(CASE WHEN json_extract(c.result_json,'$.sales_outcome')='successful' THEN 1 ELSE 0 END) sales,
          avg(json_extract(c.result_json,'$.quality_score')) avg_quality
          FROM agents a LEFT JOIN calls c ON c.agent_id=a.id""" + call_filter + " WHERE a.active=1 GROUP BY a.id ORDER BY calls DESC LIMIT 8", call_params).fetchall()
        trend_rows = c.execute("SELECT c.occurred_at FROM calls c WHERE c.occurred_at>=? AND c.occurred_at<?" + call_filter,
                               (trend_start_utc, current_utc, *call_params)).fetchall()
    trend_counts: dict[str, int] = {}
    for item in trend_rows:
        try:
            stamp = datetime.fromisoformat(str(item["occurred_at"]).replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            day = stamp.astimezone(APP_TZ).date().isoformat()
            trend_counts[day] = trend_counts.get(day, 0) + 1
        except ValueError:
            continue
    trend = [{"day": day, "calls": count} for day, count in sorted(trend_counts.items())]
    scores, sales, violations = [], {"successful": 0, "failed": 0, "uncertain": 0}, 0
    external_sales = {"total": 0, "matched": 0, "conflict": 0, "ai_uncertain": 0}
    qc_decisions = {"approved": 0, "rejected": 0, "uncertain": 0}
    quality_distribution = {"İYİ": 0, "ORTA": 0, "KÖTÜ": 0, "ÇOK KÖTÜ": 0}
    violation_categories: dict[str, int] = {}
    for r in rows:
        score = r["quality_score"]
        if isinstance(score, (int, float)): scores.append(score)
        if isinstance(score, (int, float)):
            bucket = "İYİ" if score >= 85 else "ORTA" if score >= 65 else "KÖTÜ" if score >= 40 else "ÇOK KÖTÜ"
            quality_distribution[bucket] += 1
        outcome = r["sales_outcome"]
        if outcome in sales: sales[outcome] += 1
        if r["external_sales"]:
            external_sales["total"] += 1
            verification = r["sales_verification"]
            if verification in external_sales: external_sales[verification] += 1
        qc_decision = r["qc_decision"]
        if qc_decision in qc_decisions: qc_decisions[qc_decision] += 1
        try:
            findings = json.loads(r["violations_json"] or "[]")
        except json.JSONDecodeError:
            findings = []
        violations += len(findings) if isinstance(findings, list) else 0
        for v in findings if isinstance(findings, list) else []:
            category = str(v.get("category") or "Diğer")[:80]
            violation_categories[category] = violation_categories.get(category, 0) + 1
    return {"agents": total_agents, "calls_total": total_calls, "calls_today": today_calls,
            "calls_analyzed": statuses.get("completed", 0), "calls_queued": statuses.get("queued", 0),
            "calls_review": 0, "qc_uncertain": qc_decisions["uncertain"], "calls_error": statuses.get("error", 0),
            "sales": sales, "external_sales": external_sales, "qc_decisions": qc_decisions, "violations": violations,
            "average_quality": round(sum(scores) / len(scores)) if scores else None,
            "quality_distribution": quality_distribution,
            "violation_categories": sorted([{"category": k, "count": v} for k, v in violation_categories.items()], key=lambda x: -x["count"]),
            "daily_calls": [dict(r) for r in trend], "agent_performance": [dict(r) for r in agents],
            "ai_configured": _ai_ready()}


@app.get("/api/agents")
def list_agents(user: Auth):
    call_filter, call_params = _call_scope(user)
    with db() as c:
        return [dict(r) for r in c.execute("""SELECT a.id,a.agent_code,a.name,a.email,a.active,
          count(c.id) calls, sum(CASE WHEN json_extract(c.result_json,'$.sales_outcome')='successful' THEN 1 ELSE 0 END) sales,
          avg(json_extract(c.result_json,'$.quality_score')) avg_quality
          FROM agents a LEFT JOIN calls c ON c.agent_id=a.id""" + call_filter + " GROUP BY a.id ORDER BY a.name", call_params)]


@app.get("/api/agents/{agent_id}")
def agent_detail(agent_id: int, user: Auth, limit: int = 10, offset: int = 0):
    limit = max(1, min(limit, 50))
    offset = max(0, offset)
    call_filter, call_params = _call_scope(user)
    with db() as c:
        agent = c.execute("SELECT id,agent_code,name,email,active,created_at FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not agent: raise HTTPException(404, "Agent bulunamadı")
        summary = c.execute("""SELECT count(c.id) calls_count,
          sum(CASE WHEN json_extract(c.result_json,'$.sales_outcome')='successful' THEN 1 ELSE 0 END) successful_sales,
          avg(json_extract(c.result_json,'$.quality_score')) average_quality
          FROM calls c WHERE c.agent_id=?""" + call_filter, (agent_id, *call_params)).fetchone()
        violation_rows = c.execute("""SELECT json_extract(c.result_json,'$.violations') violations_json
          FROM calls c WHERE c.agent_id=? AND c.result_json IS NOT NULL""" + call_filter,
          (agent_id, *call_params))
        violation_count = 0
        for violation_row in violation_rows:
            try:
                findings = json.loads(violation_row["violations_json"] or "[]")
                if isinstance(findings, list): violation_count += len(findings)
            except (TypeError, json.JSONDecodeError):
                continue
        rows = c.execute("""SELECT c.call_id,c.agent_id,a.agent_code,a.name agent_name,c.occurred_at,c.language,c.filename,c.bytes,c.status,
          json_extract(c.result_json,'$.qc_decision') qc_decision,
          json_extract(c.result_json,'$.quality_score') quality_score,
          json_extract(c.result_json,'$.sales_outcome') sales_outcome,c.error_message
          FROM calls c LEFT JOIN agents a ON a.id=c.agent_id WHERE c.agent_id=?""" + call_filter +
          " ORDER BY c.occurred_at DESC LIMIT ? OFFSET ?", (agent_id, *call_params, limit, offset)).fetchall()
    calls = []
    for row in rows:
        item = dict(row)
        item["analysis"] = _compact_call_analysis(item.pop("qc_decision"), item.pop("quality_score"),
                                                   item.pop("sales_outcome")) or {}
        calls.append(item)
    return {**dict(agent), "calls_count": summary["calls_count"] or 0,
            "successful_sales": summary["successful_sales"] or 0,
            "average_quality": round(summary["average_quality"]) if summary["average_quality"] is not None else None,
            "violations": violation_count, "calls": calls, "calls_offset": offset, "calls_limit": limit}


@app.post("/api/agents")
def create_agent(payload: dict, user: Auth):
    require_admin(user)
    code, name = str(payload.get("agent_code", "")).strip(), str(payload.get("name", "")).strip()
    if not name: raise HTTPException(422, "Agent adı zorunludur")
    if not code:
        code = "AG-" + secrets.token_hex(4).upper()
    try:
        with db() as c:
            cur = c.execute("INSERT INTO agents(agent_code,name,email,created_at) VALUES(?,?,?,?)",
                            (code, name, payload.get("email", ""), now()))
            agent_id = cur.lastrowid
    except sqlite3.IntegrityError: raise HTTPException(409, "Bu Agent ID zaten kayıtlı")
    audit(user, "agent.create", code)
    return {"id": agent_id, "agent_code": code, "name": name}


@app.delete("/api/agents/{agent_id}")
def delete_agent(agent_id: int, user: Auth):
    require_admin(user)
    with db() as c:
        cur = c.execute("UPDATE agents SET active=0 WHERE id=?", (agent_id,))
        if not cur.rowcount: raise HTTPException(404, "Agent bulunamadı")
    audit(user, "agent.deactivate", str(agent_id))
    return {"ok": True}


@app.delete("/api/agents/{agent_id}/permanent")
def permanently_delete_agent(agent_id: int, user: Auth):
    require_admin(user)
    with db() as c:
        row = c.execute("SELECT agent_code FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not row: raise HTTPException(404, "Agent bulunamadı")
        c.execute("DELETE FROM agents WHERE id=?", (agent_id,))
    audit(user, "agent.delete", row["agent_code"])
    return {"ok": True}


@app.patch("/api/agents/{agent_id}/active")
def set_agent_active(agent_id: int, payload: dict, user: Auth):
    require_admin(user)
    active = bool(payload.get("active"))
    with db() as c:
        row = c.execute("SELECT agent_code FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not row: raise HTTPException(404, "Agent bulunamadı")
        c.execute("UPDATE agents SET active=? WHERE id=?", (int(active), agent_id))
    audit(user, "agent.activate" if active else "agent.deactivate", row["agent_code"])
    return {"ok": True, "active": active}


@app.get("/api/calls")
def list_calls(user: Auth, limit: int = 100, offset: int = 0, status: str | None = None):
    limit = max(1, min(limit, 250)); offset = max(0, offset)
    query = """SELECT c.id,c.call_id,c.agent_id,a.agent_code,a.name agent_name,c.occurred_at,c.language,c.filename,c.bytes,c.status,c.error_message,c.important,
       json_extract(c.result_json,'$.qc_decision') qc_decision,
       json_extract(c.result_json,'$.quality_score') quality_score,
       json_extract(c.result_json,'$.sales_outcome') sales_outcome,
       json_extract(c.result_json,'$.analysis_error') analysis_error,
       json_extract(c.result_json,'$.fatal_error') fatal_error,
       sf.outcome external_sales_outcome,sf.external_reference sales_external_reference,sf.confirmed_at sales_confirmed_at,sf.source sales_source
       FROM calls c LEFT JOIN agents a ON a.id=c.agent_id LEFT JOIN sales_facts sf ON sf.call_id=c.call_id"""
    params: list = []
    call_filter, call_params = _call_scope(user)
    query += " WHERE 1=1" + call_filter
    params.extend(call_params)
    if status:
        query += " AND c.status=?"; params.append(status)
    query += " ORDER BY c.important DESC,c.occurred_at DESC LIMIT ? OFFSET ?"; params += [limit, offset]
    with db() as c: rows = c.execute(query, params).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["analysis"] = _compact_call_analysis(item.pop("qc_decision"), item.pop("quality_score"),
                                                   item.pop("sales_outcome")) or {}
        item["analysis"]["analysis_error"] = item.pop("analysis_error", None)
        item["analysis"]["fatal_error"] = item.pop("fatal_error", None)
        out.append(item)
    return out


@app.get("/api/calls/alerts")
def list_call_alerts(user: Auth):
    """AI/QC alerts are restricted to master and admin accounts."""
    require_admin(user)
    call_filter, call_params = _call_scope(user)
    query = """SELECT c.call_id,c.status,c.error_message,c.occurred_at,a.name agent_name,
       json_extract(c.result_json,'$.qc_decision') qc_decision,
       json_extract(c.result_json,'$.analysis_error') analysis_error,
       json_extract(c.result_json,'$.fatal_error') fatal_error,
       json_extract(c.result_json,'$.translation_error') translation_error
       FROM calls c LEFT JOIN agents a ON a.id=c.agent_id
       WHERE 1=1""" + call_filter + " ORDER BY c.occurred_at DESC LIMIT 1000"
    with db() as c:
        rows = c.execute(query, call_params).fetchall()
    alerts = []
    for row in rows:
        item = dict(row)
        if item.get("analysis_error") or item.get("fatal_error") or item["status"] == "error":
            issue_type, issue_title = "analysis_error", "Analiz hatası"
            detail = item.get("analysis_error") or item.get("fatal_error") or item.get("error_message")
        elif item.get("translation_error"):
            issue_type, issue_title = "translation_error", "Türkçe çeviri hatası"
            detail = item["translation_error"]
        elif item.get("qc_decision") == "rejected":
            issue_type, issue_title = "qc_rejected", "QC onaylanmadı"
            detail = "AI görüşmeyi QC kurallarına göre onaylamadı."
        elif item.get("qc_decision") == "uncertain":
            issue_type, issue_title = "qc_uncertain", "QC sonucu belirsiz"
            detail = "AI karar için yeterli kanıt bulamadı; kayıt incelenmeli."
        else:
            continue
        alerts.append({
            "call_id": item["call_id"], "status": item["status"],
            "agent_name": item.get("agent_name"), "occurred_at": item["occurred_at"],
            "issue_type": issue_type, "issue_title": issue_title,
            "detail": str(detail or "")[:700],
        })
    return alerts


@app.patch("/api/calls/{call_id}/important")
def set_call_important(call_id: str, payload: dict, user: Auth):
    require_admin(user)
    important = payload.get("important")
    if not isinstance(important, bool):
        raise HTTPException(422, "important alanı true/false olmalı")
    with db() as c:
        row = c.execute("SELECT id,owner_username FROM calls WHERE call_id=?", (call_id,)).fetchone()
        _require_call_visible(row, user)
        c.execute("UPDATE calls SET important=? WHERE id=?", (int(important), row["id"]))
    audit(user, "call.mark_important" if important else "call.unmark_important", call_id)
    return {"call_id": call_id, "important": important}


async def _store_call(user: dict, file: UploadFile, agent_id: int | None,
                      call_id: str | None, occurred_at: str | None,
                      consent_confirmed: bool, *, require_agent: bool) -> dict:
    if not consent_confirmed:
        raise HTTPException(422, "Ses kaydını analiz etme yetkiniz olduğunu onaylayın")
    if require_agent and agent_id is None:
        raise HTTPException(422, "Kayıt kuyruğa eklenmeden önce bir Agent seçilmelidir")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED: raise HTTPException(415, "Desteklenen biçimler: MP3, WAV, M4A, WMA")
    if agent_id is not None:
        with db() as c:
            if not c.execute("SELECT 1 FROM agents WHERE id=? AND active=1", (agent_id,)).fetchone(): raise HTTPException(422, "Agent bulunamadı")
    key = f"{uuid.uuid4().hex}{suffix}"
    target = AUDIO_DIR / key
    size = 0
    digest = hashlib.sha256()
    try:
        with target.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD: raise HTTPException(413, "Dosya boyutu 250 MB sınırını aşıyor")
                out.write(chunk)
                digest.update(chunk)
        if size == 0: raise HTTPException(422, "Ses dosyası boş")
        cid = (call_id or f"VY-{uuid.uuid4().hex[:10].upper()}").strip()
        when = occurred_at or now()
        try:
            when_dt = datetime.fromisoformat(when.replace("Z", "+00:00"))
            if when_dt.tzinfo is None:
                when_dt = when_dt.replace(tzinfo=APP_TZ)
            when = when_dt.astimezone(timezone.utc).isoformat()
        except ValueError:
            raise HTTPException(422, "Geçerli bir ISO tarih girin")
        with db() as c:
            duplicate = c.execute("SELECT call_id FROM calls WHERE audio_sha256=? AND owner_username=? LIMIT 1",
                                  (digest.hexdigest(), user.get("username") or get_env("VY_ADMIN_USERNAME", "admin"))).fetchone()
            if duplicate:
                raise HTTPException(409, f"Bu ses kaydı daha önce yüklenmiş. Mevcut görüşme ID: {duplicate['call_id']}")
            owner_username = user.get("username") or get_env("VY_ADMIN_USERNAME", "admin")
            c.execute("INSERT INTO calls(call_id,owner_username,agent_id,occurred_at,filename,storage_key,mime_type,bytes,audio_sha256,status,consent_confirmed,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      (cid, owner_username, agent_id, when, Path(file.filename).name, key, MIME_BY_SUFFIX[suffix], size, digest.hexdigest(), "queued", 1, now()))
    except Exception:
        target.unlink(missing_ok=True)
        raise
    audit(user, "call.upload", cid)
    return {"call_id": cid, "status": "queued", "bytes": size, "message": "Kayıt kuyruğa eklendi. AI sağlayıcısı yapılandırılmadıysa analiz başlatılamaz."}


@app.post("/api/calls/upload")
async def upload_call(user: Auth, file: UploadFile = File(...), agent_id: int | None = Form(None),
                      call_id: str | None = Form(None), occurred_at: str | None = Form(None),
                      consent_confirmed: bool = Form(False)):
    return await _store_call(user, file, agent_id, call_id, occurred_at,
                             consent_confirmed, require_agent=True)


@app.get("/api/calls/{call_id}/audio")
def get_audio(call_id: str, user: Auth):
    with db() as c:
        row = c.execute("SELECT owner_username,storage_key,filename,mime_type FROM calls WHERE call_id=?", (call_id,)).fetchone()
    _require_call_visible(row, user)
    path = (AUDIO_DIR / row["storage_key"]).resolve()
    if path.parent != AUDIO_DIR.resolve() or not path.exists(): raise HTTPException(404, "Ses dosyası bulunamadı")
    audit(user, "call.audio_access", call_id)
    if path.suffix.lower() == ".wma":
        try: converted = convert_wma_to_mp3(path, AUDIO_DIR)
        except AudioConversionError as e: raise HTTPException(503, str(e))
        return FileResponse(converted, media_type="audio/mpeg", headers={"Content-Disposition": f'inline; filename="{row["storage_key"]}.mp3"', "X-Content-Type-Options": "nosniff"},
                            background=BackgroundTask(converted.unlink, missing_ok=True))
    return FileResponse(path, media_type=row["mime_type"], headers={"Content-Disposition": f'inline; filename="{row["storage_key"]}"', "X-Content-Type-Options": "nosniff"})


@app.post("/api/integrations/records")
async def ingest_record(x_vy_ingest_key: Annotated[str | None, Header()] = None,
                        x_ys_ingest_key: Annotated[str | None, Header()] = None,
                        file: UploadFile = File(...),
                        agent_id: int | None = Form(None), call_id: str | None = Form(None),
                        occurred_at: str | None = Form(None), consent_confirmed: bool = Form(False)):
    expected = get_env("VY_INGEST_API_KEY", "")
    supplied_key = x_vy_ingest_key or x_ys_ingest_key
    if not expected or not supplied_key or not hmac.compare_digest(supplied_key, expected):
        raise HTTPException(401, "Kayıt entegrasyon anahtarı geçersiz veya ayarlanmamış")
    return await _store_call({"username": "rest-ingest", "role": "admin"}, file, agent_id,
                             call_id, occurred_at, consent_confirmed, require_agent=False)


@app.post("/api/integrations/sales")
def ingest_sales_fact(payload: dict, x_vy_ingest_key: Annotated[str | None, Header()] = None,
                      x_ys_ingest_key: Annotated[str | None, Header()] = None):
    expected = get_env("VY_INGEST_API_KEY", "")
    supplied = x_vy_ingest_key or x_ys_ingest_key
    if not expected or not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(401, "Satış entegrasyon anahtarı geçersiz veya ayarlanmamış")
    call_id = str(payload.get("call_id", "")).strip()
    outcome = str(payload.get("outcome", "")).strip().lower()
    external_reference = str(payload.get("external_reference", "")).strip()[:200]
    if not call_id:
        raise HTTPException(422, "call_id zorunludur")
    if outcome not in {"successful", "failed"}:
        raise HTTPException(422, "outcome successful veya failed olmalıdır")
    fact = {"call_id": call_id, "outcome": outcome, "external_reference": external_reference,
            "source": "integration", "confirmed_at": now()}
    with db() as c:
        c.execute("INSERT INTO sales_facts(call_id,outcome,external_reference,source,confirmed_at) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(call_id) DO UPDATE SET outcome=excluded.outcome,external_reference=excluded.external_reference,source=excluded.source,confirmed_at=excluded.confirmed_at",
                  (call_id, outcome, external_reference, "integration", fact["confirmed_at"]))
        row = c.execute("SELECT result_json FROM calls WHERE call_id=?", (call_id,)).fetchone()
        if row and row["result_json"]:
            try:
                result = json.loads(row["result_json"])
            except json.JSONDecodeError:
                result = {}
            apply_external_sales(result, fact)
            c.execute("UPDATE calls SET result_json=? WHERE call_id=?", (json.dumps(result, ensure_ascii=False), call_id))
        c.execute("INSERT INTO audit_log(username,action,resource,created_at) VALUES('sales-integration','sales.fact.upsert',?,?)",
                  (call_id, now()))
    return {"call_id": call_id, "outcome": outcome, "ai_verification": "available after analysis" if row else "pending call"}


@app.post("/api/calls/{call_id}/external-sale")
def save_external_sale(call_id: str, payload: dict, user: Auth):
    require_admin(user)
    outcome = str(payload.get("outcome", "")).strip().lower()
    if outcome not in {"successful", "failed"}:
        raise HTTPException(422, "Kesin satış sonucu başarılı veya başarısız olmalı")
    reference = str(payload.get("external_reference", "")).strip()[:200]
    with db() as c:
        call = c.execute("SELECT owner_username,result_json FROM calls WHERE call_id=?", (call_id,)).fetchone()
        _require_call_visible(call, user)
        stamp = now()
        c.execute("INSERT INTO sales_facts(call_id,outcome,external_reference,source,confirmed_at) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(call_id) DO UPDATE SET outcome=excluded.outcome,external_reference=excluded.external_reference,source=excluded.source,confirmed_at=excluded.confirmed_at",
                  (call_id, outcome, reference, "admin", stamp))
        if call["result_json"]:
            try: result = json.loads(call["result_json"])
            except json.JSONDecodeError: result = {}
            apply_external_sales(result, {"outcome": outcome, "external_reference": reference, "source": "admin", "confirmed_at": stamp})
            c.execute("UPDATE calls SET result_json=? WHERE call_id=?", (json.dumps(result, ensure_ascii=False), call_id))
    audit(user, "sales.fact.upsert", call_id)
    return {"call_id": call_id, "outcome": outcome, "saved": True}


@app.post("/api/calls/{call_id}/reanalyze")
def reanalyze(call_id: str, user: Auth):
    if user["role"] not in {"master", "admin", "analyst"}:
        raise HTTPException(403, "Analiz işini yalnızca yönetici veya analist kuyruğa alabilir")
    with db() as c:
        row = c.execute("SELECT id,owner_username FROM calls WHERE call_id=?", (call_id,)).fetchone()
        _require_call_visible(row, user)
        # Preserve a completed transcript so retrying an LLM failure does not upload or transcribe audio again.
        c.execute("UPDATE calls SET status='queued',error_message=NULL WHERE call_id=?", (call_id,))
    audit(user, "call.requeue", call_id)
    return {"status": "queued", "message": "İş kuyruğa alındı. İşleyici ve AI sağlayıcısı yapılandırması bekleniyor."}


@app.get("/api/forbidden-phrases")
def get_phrases(user: Auth):
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM forbidden_phrases ORDER BY id DESC")]


@app.post("/api/forbidden-phrases")
def add_phrase(payload: dict, user: Auth):
    require_admin(user)
    phrase = str(payload.get("phrase", "")).strip()
    if not phrase: raise HTTPException(422, "İfade boş olamaz")
    category = str(payload.get("category", "General")).strip() or "General"
    severity = str(payload.get("severity", "medium")).strip().lower()
    if len(phrase) > 450 or len(category) > 80: raise HTTPException(422, "İfade en fazla 450, kategori en fazla 80 karakter olabilir")
    if severity not in {"low", "medium", "high", "critical"}: raise HTTPException(422, "Önem seviyesi geçersiz")
    with db() as c:
        cur = c.execute("INSERT INTO forbidden_phrases(phrase,category,severity) VALUES(?,?,?)",
                        (phrase, category, severity))
    audit(user, "phrase.create", str(cur.lastrowid))
    return {"id": cur.lastrowid, "phrase": phrase}


@app.post("/api/forbidden-phrases/import")
def import_forbidden_phrases(payload: dict, user: Auth):
    require_admin(user)
    raw = payload.get("phrases")
    if not isinstance(raw, list): raise HTTPException(422, "phrases listesi gerekli")
    severity = str(payload.get("severity", "medium")).strip().lower()
    category = str(payload.get("category", "İçe aktarılan ifade")).strip() or "İçe aktarılan ifade"
    if severity not in {"low", "medium", "high", "critical"}: raise HTTPException(422, "Önem seviyesi geçersiz")
    if len(category) > 80: raise HTTPException(422, "Kategori en fazla 80 karakter olabilir")
    phrases: list[str] = []
    seen: set[str] = set()
    total_bytes = 0
    for value in raw:
        if not isinstance(value, str): continue
        phrase = value.lstrip("\ufeff").strip()
        if not phrase: continue
        if len(phrase) > 450: raise HTTPException(422, "Her ifade en fazla 450 karakter olabilir")
        total_bytes += len(phrase.encode("utf-8"))
        key = phrase.casefold()
        if key not in seen:
            seen.add(key)
            phrases.append(phrase)
    if total_bytes > 1024 * 1024: raise HTTPException(413, "Metin dosyası en fazla 1 MB olabilir")
    if not phrases: raise HTTPException(422, "Dosyada aktarılacak ifade bulunamadı")
    if len(phrases) > 800: raise HTTPException(413, "Bir dosyada en fazla 800 farklı ifade olabilir")
    inserted = 0
    with db() as c:
        existing = {str(row[0]).casefold() for row in c.execute("SELECT phrase FROM forbidden_phrases")}
        for phrase in phrases:
            if phrase.casefold() in existing: continue
            c.execute("INSERT INTO forbidden_phrases(phrase,category,severity) VALUES(?,?,?)",
                      (phrase, category, severity))
            inserted += 1
    audit(user, "phrase.import", f"inserted={inserted}; skipped={len(phrases)-inserted}")
    return {"inserted": inserted, "skipped": len(phrases) - inserted, "total": len(phrases)}


@app.patch("/api/forbidden-phrases/{phrase_id}")
def update_phrase(phrase_id: int, payload: dict, user: Auth):
    require_admin(user)
    active = payload.get("active")
    if not isinstance(active, bool): raise HTTPException(422, "active alanı true/false olmalı")
    with db() as c:
        cur = c.execute("UPDATE forbidden_phrases SET active=? WHERE id=?", (int(active), phrase_id))
        if not cur.rowcount: raise HTTPException(404, "İfade bulunamadı")
    audit(user, "phrase.activate" if active else "phrase.deactivate", str(phrase_id))
    return {"id": phrase_id, "active": active}


@app.get("/api/calls/{call_id}")
def call_detail(call_id: str, user: Auth):
    with db() as c:
        row = c.execute("""SELECT c.*,a.name agent_name,a.agent_code,sf.outcome external_sales_outcome,
          sf.external_reference sales_external_reference,sf.confirmed_at sales_confirmed_at,sf.source sales_source
          FROM calls c LEFT JOIN agents a ON a.id=c.agent_id LEFT JOIN sales_facts sf ON sf.call_id=c.call_id
          WHERE c.call_id=?""", (call_id,)).fetchone()
    _require_call_visible(row, user)
    audit(user, "call.read", call_id)
    item = dict(row)
    item.pop("owner_username", None)
    try: item["analysis"] = json.loads(item.pop("result_json") or "{}")
    except json.JSONDecodeError: item["analysis"] = {}
    if user.get("role") not in {"admin", "master"}:
        item["analysis"].pop("authority_review", None)
    if item.get("external_sales_outcome"):
        apply_external_sales(item["analysis"], {"outcome": item["external_sales_outcome"],
            "external_reference": item.get("sales_external_reference", ""), "source": item.get("sales_source") or "integration",
            "confirmed_at": item.get("sales_confirmed_at", "")})
    if item["analysis"].get("ai_engine") == "vy-multi-ai-v3":
        refresh_highlight_colors(item["analysis"], _active_forbidden_phrases())
        propagate_translation_highlights(item["analysis"])
    else:
        item["analysis"] = refresh_saved_qc_decision(item["analysis"], bool(_qc_guideline().strip()),
                                                       _active_forbidden_phrases())
        _propagate_red_translation_highlights(item["analysis"])
    item.pop("storage_key", None)
    return item


@app.post("/api/calls/{call_id}/translate")
def translate_saved_call(call_id: str, user: Auth):
    if user["role"] not in {"master", "admin", "analyst"}:
        raise HTTPException(403, "Çeviri işlemini yalnızca yönetici veya analist başlatabilir")
    with db() as c:
        row = c.execute("SELECT owner_username,result_json FROM calls WHERE call_id=?", (call_id,)).fetchone()
        _require_call_visible(row, user)
        if not row["result_json"]: raise HTTPException(409, "Önce ses kaydının Almanca transkripti oluşturulmalı")
        try: analysis = json.loads(row["result_json"])
        except json.JSONDecodeError: raise HTTPException(409, "Görüşme analiz verisi okunamadı")
        if analysis.get("ai_engine") != "vy-multi-ai-v3":
            analysis = refresh_saved_qc_decision(analysis, bool(_qc_guideline().strip()),
                                                 _active_forbidden_phrases())
        segments = analysis.get("transcript") if isinstance(analysis, dict) else None
        if not isinstance(segments, list) or not segments:
            raise HTTPException(409, "Çevrilecek transkript bulunamadı")
    try:
        translations = ai_router.translate_saved(
            segments, analysis.get("violations", []), call_id=call_id
        )
    except (ProviderError, AIProviderError) as e:
        raise HTTPException(502, str(e)) from e
    for segment in segments:
        translated = translations.get(str(segment.get("id")))
        if not translated:
            continue
        segment["translation_tr"] = translated["text_tr"]
        segment["translation_highlights"] = translated["highlights_tr"]
        segment["translation_source"] = translated["original_text"]
    analysis["transcript"] = segments
    analysis["translation_review"] = _review_status(translations)
    if analysis.get("ai_engine") == "vy-multi-ai-v3":
        propagate_translation_highlights(analysis)
    else:
        _propagate_red_translation_highlights(analysis)
    analysis["translation_language"] = "tr"
    analysis["translation_model"] = translation_model_label(translations)
    analysis.pop("translation_error", None)
    with db() as c:
        c.execute("UPDATE calls SET result_json=? WHERE call_id=?", (json.dumps(analysis, ensure_ascii=False), call_id))
    audit(user, "call.translate_tr", call_id)
    return {"translated_segments": len(translations), "language": "tr"}


@app.get("/api/reports/calls.csv")
def report_csv(user: Auth):
    from fastapi.responses import StreamingResponse
    import csv, io
    call_filter, call_params = _call_scope(user)
    with db() as c: rows = c.execute("""SELECT c.call_id,a.agent_code,c.occurred_at,c.language,c.filename,c.status,c.result_json,sf.outcome external_sales_outcome,sf.external_reference
        FROM calls c LEFT JOIN agents a ON a.id=c.agent_id LEFT JOIN sales_facts sf ON sf.call_id=c.call_id WHERE 1=1""" + call_filter + " ORDER BY c.occurred_at DESC", call_params).fetchall()
    guide_configured = bool(_qc_guideline().strip())
    def safe(value):
        value = "" if value is None else str(value)
        return "'" + value if value.startswith(("=", "+", "-", "@")) else value
    stream = io.StringIO(); writer = csv.writer(stream); writer.writerow(["call_id","agent_id","occurred_at","language","filename","status","sales_outcome_ai","sales_outcome_external","external_reference","sales_verification","qc_decision","quality_score","quality_category","violations"])
    for row in rows:
        try: result = refresh_saved_qc_decision(json.loads(row["result_json"] or "{}"), guide_configured)
        except json.JSONDecodeError: result = {}
        writer.writerow([safe(row["call_id"]),safe(row["agent_code"]),safe(row["occurred_at"]),safe(row["language"]),safe(row["filename"]),safe(row["status"]),
                         safe(result.get("sales_outcome")),safe(row["external_sales_outcome"]),safe(row["external_reference"]),safe(result.get("sales_verification")),safe(result.get("qc_decision")),safe(result.get("quality_score")),
                         safe(result.get("quality_category")),len(result.get("violations",[]))])
    stream.seek(0)
    audit(user, "report.export", "calls.csv")
    return StreamingResponse(iter([stream.getvalue()]), media_type="text/csv; charset=utf-8", headers={"Content-Disposition":"attachment; filename=vy-speech-ai-calls.csv"})


@app.get("/api/reports/calls.xlsx")
def report_xlsx(user: Auth):
    from fastapi.responses import Response
    from .export import make_xlsx
    call_filter, call_params = _call_scope(user)
    with db() as c:
        rows = c.execute("""SELECT c.call_id,a.agent_code,c.occurred_at,c.language,c.filename,c.status,c.result_json,sf.outcome external_sales_outcome,sf.external_reference
          FROM calls c LEFT JOIN agents a ON a.id=c.agent_id LEFT JOIN sales_facts sf ON sf.call_id=c.call_id WHERE 1=1""" + call_filter + " ORDER BY c.occurred_at DESC", call_params).fetchall()
    guide_configured = bool(_qc_guideline().strip())
    data = []
    for row in rows:
        try: result = refresh_saved_qc_decision(json.loads(row["result_json"] or "{}"), guide_configured)
        except json.JSONDecodeError: result = {}
        data.append([row["call_id"],row["agent_code"],row["occurred_at"],row["language"],row["filename"],row["status"],
                     result.get("sales_outcome"),row["external_sales_outcome"],row["external_reference"],result.get("sales_verification"),result.get("qc_decision"),result.get("quality_score"),
                     result.get("quality_category"),len(result.get("violations",[]))])
    workbook = make_xlsx(["call_id","agent_id","occurred_at","language","filename","status","sales_outcome_ai","sales_outcome_external","external_reference","sales_verification","qc_decision","quality_score","quality_category","violations"], data)
    audit(user, "report.export", "calls.xlsx")
    return Response(workbook, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition":"attachment; filename=vy-speech-ai-calls.xlsx"})


@app.get("/api/backups/download")
def download_backup(user: Auth):
    require_master(user)
    mysql_mode = database_driver() == "mysql"
    if not mysql_mode and not DB_PATH.exists(): raise HTTPException(503, "Veritabanı henüz oluşturulmadı")
    temp = tempfile.NamedTemporaryFile(prefix="vy-backup-", suffix=".zip", delete=False)
    temp_path = Path(temp.name); temp.close()
    snapshot_path = temp_path.with_suffix(".sql" if mysql_mode else ".sqlite3")
    try:
        if mysql_mode:
            with db() as source, snapshot_path.open("w", encoding="utf-8", newline="\n") as dump:
                tables = [row["TABLE_NAME"] for row in source.execute(
                    "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE' ORDER BY TABLE_NAME"
                ).fetchall()]
                dump.write("SET FOREIGN_KEY_CHECKS=0;\n")
                definitions = []
                for table in tables:
                    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
                        raise RuntimeError("Yedekte geçersiz tablo adı")
                    row = source.execute(f"SHOW CREATE TABLE `{table}`").fetchone()
                    definitions.append(row["Create Table"])
                for definition in definitions:
                    dump.write(definition + ";\n\n")
                for table in tables:
                    columns = source.execute(f"SELECT * FROM `{table}` LIMIT 0").description
                    names = [column[0] for column in columns]
                    select = source.execute(f"SELECT * FROM `{table}`")
                    while rows := select.fetchmany(500):
                        for values in rows:
                            serialized = ",".join(source.literal(values[name]) for name in names)
                            dump.write(f"INSERT INTO `{table}` ({','.join(f'`{name}`' for name in names)}) VALUES ({serialized});\n")
                    select.close()
                dump.write("SET FOREIGN_KEY_CHECKS=1;\n")
        else:
            source = sqlite3.connect(DB_PATH)
            target = sqlite3.connect(snapshot_path)
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
        with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot_path, "vyspeechai-mysql.sql" if mysql_mode else "ys_speech_ai.sqlite3")
            if AUDIO_DIR.exists():
                for audio in AUDIO_DIR.rglob("*"):
                    if audio.is_file(): archive.write(audio, str(Path("audio") / audio.relative_to(AUDIO_DIR)))
    except Exception as e:
        temp_path.unlink(missing_ok=True)
        raise HTTPException(500, f"Yedek oluşturulamadı: {e}")
    finally:
        snapshot_path.unlink(missing_ok=True)
    audit(user, "backup.download", temp_path.name)
    stamp = datetime.now(APP_TZ).strftime("%Y%m%d-%H%M%S")
    return FileResponse(temp_path, media_type="application/zip", filename=f"vy-speech-ai-yedek-{stamp}.zip",
                        background=BackgroundTask(temp_path.unlink, missing_ok=True))


@app.delete("/api/calls/{call_id}")
def delete_call(call_id: str, user: Auth):
    require_admin(user)
    with db() as c:
        row = c.execute("SELECT id,owner_username,storage_key FROM calls WHERE call_id=?", (call_id,)).fetchone()
        _require_call_visible(row, user)
        c.execute("DELETE FROM calls WHERE id=?", (row["id"],))
    (AUDIO_DIR / row["storage_key"]).unlink(missing_ok=True)
    audit(user, "call.delete", call_id)
    return {"ok": True}


@app.get("/api/users")
def list_users(user: Auth):
    require_master(user)
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT id,username,role,active,created_at FROM users ORDER BY username")]
        override = c.execute("SELECT updated_at FROM admin_password_override WHERE singleton=1").fetchone()
    admin_name = get_env("VY_ADMIN_USERNAME", "admin")
    if not any(r["username"] == admin_name for r in rows):
        rows.insert(0, {"id": None, "username": admin_name, "role": "master", "active": 1,
                        "created_at": "environment", "password_source": "database" if override else "environment"})
    return rows


@app.post("/api/users")
def create_user(payload: dict, user: Auth):
    require_master(user)
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    role = str(payload.get("role", "reviewer"))
    if len(username) < 3 or len(username) > 80:
        raise HTTPException(422, "Kullanıcı adı 3–80 karakter arasında olmalı")
    if len(password) < 12:
        raise HTTPException(422, "Parola en az 12 karakter olmalı")
    if role not in {"master", "admin", "analyst", "reviewer"}:
        raise HTTPException(422, "Geçerli roller: master, admin, analyst veya reviewer")
    if username == get_env("VY_ADMIN_USERNAME", "admin"):
        raise HTTPException(409, "Bu kullanıcı adı yönetici hesabına ayrılmış")
    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    encrypted_password = password_cipher().encrypt(password.encode())
    try:
        with db() as c:
            cur = c.execute("INSERT INTO users(username,salt,password_hash,role,password_encrypted,created_at) VALUES(?,?,?,?,?,?)",
                            (username, salt, password_hash, role, encrypted_password, now()))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Kullanıcı adı zaten kullanılıyor")
    audit(user, "user.create", username)
    return {"id": cur.lastrowid, "username": username, "role": role, "active": 1}


@app.get("/api/users/environment/password")
def get_environment_admin_password(user: Auth):
    require_master(user)
    with db() as c:
        override = c.execute("SELECT password_encrypted FROM admin_password_override WHERE singleton=1").fetchone()
    if override:
        try:
            password = password_cipher().decrypt(override["password_encrypted"]).decode()
        except (InvalidToken, UnicodeDecodeError):
            raise HTTPException(409, "Yönetici parolası çözülemedi; yeni parola belirleyin.")
    else:
        password = get_env("VY_ADMIN_PASSWORD", "")
    if not password: raise HTTPException(404, "Yönetici parolası ortam ayarlarında bulunamadı")
    audit(user, "user.password.view", get_env("VY_ADMIN_USERNAME", "admin"))
    return {"password": password}


@app.patch("/api/users/environment/password")
def change_environment_admin_password(payload: dict, user: Auth,
                                      authorization: Annotated[str, Header()]):
    require_master(user)
    admin_name = get_env("VY_ADMIN_USERNAME", "admin")
    if user["username"] != admin_name:
        raise HTTPException(403, "Bu işlem yalnızca ana yönetici hesabından yapılabilir")
    current_password = str(payload.get("current_password", ""))
    new_password = str(payload.get("new_password", ""))
    if len(new_password) < 12 or len(new_password) > 256:
        raise HTTPException(422, "Yeni parola 12–256 karakter arasında olmalı")
    with db() as c:
        override = c.execute("SELECT salt,password_hash FROM admin_password_override WHERE singleton=1").fetchone()
    if override:
        current_hash = hashlib.pbkdf2_hmac("sha256", current_password.encode(), override["salt"], 310_000)
        current_valid = hmac.compare_digest(current_hash, override["password_hash"])
    else:
        current_valid = hmac.compare_digest(current_password, get_env("VY_ADMIN_PASSWORD", ""))
    if not current_valid:
        raise HTTPException(401, "Mevcut yönetici parolası hatalı")
    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac("sha256", new_password.encode(), salt, 310_000)
    encrypted_password = password_cipher().encrypt(new_password.encode())
    with db() as c:
        c.execute("""INSERT INTO admin_password_override(singleton,salt,password_hash,password_encrypted,updated_at)
                     VALUES(1,?,?,?,?) ON CONFLICT(singleton) DO UPDATE SET
                     salt=excluded.salt,password_hash=excluded.password_hash,
                     password_encrypted=excluded.password_encrypted,updated_at=excluded.updated_at""",
                  (salt, password_hash, encrypted_password, now()))
        active_token_hash = hashlib.sha256(authorization.split(" ", 1)[1].encode()).hexdigest()
        c.execute("DELETE FROM sessions WHERE username=? AND token_hash<>?", (admin_name, active_token_hash))
    audit(user, "user.password.change", admin_name)
    return {"ok": True}


@app.get("/api/users/{user_id}/password")
def get_user_password(user_id: int, user: Auth):
    require_master(user)
    with db() as c:
        row = c.execute("SELECT username,password_encrypted FROM users WHERE id=?", (user_id,)).fetchone()
    if not row: raise HTTPException(404, "Kullanıcı bulunamadı")
    if not row["password_encrypted"]:
        raise HTTPException(409, "Bu eski hesabın parolası görüntülenemiyor. Önce Parolayı değiştir ile yeni parola belirleyin.")
    try:
        password = password_cipher().decrypt(row["password_encrypted"]).decode()
    except (InvalidToken, UnicodeDecodeError):
        raise HTTPException(409, "Parola anahtarı değişmiş; hesabın parolasını yenileyin.")
    audit(user, "user.password.view", row["username"])
    return {"password": password}


@app.patch("/api/users/{user_id}/password")
def change_user_password(user_id: int, payload: dict, user: Auth):
    require_master(user)
    password = str(payload.get("password", ""))
    if len(password) < 12 or len(password) > 256:
        raise HTTPException(422, "Yeni parola 12–256 karakter arasında olmalı")
    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    encrypted_password = password_cipher().encrypt(password.encode())
    with db() as c:
        row = c.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
        if not row: raise HTTPException(404, "Kullanıcı bulunamadı")
        c.execute("UPDATE users SET salt=?,password_hash=?,password_encrypted=? WHERE id=?", (salt, password_hash, encrypted_password, user_id))
        c.execute("DELETE FROM sessions WHERE username=?", (row["username"],))
    audit(user, "user.password.change", row["username"])
    return {"ok": True}


@app.delete("/api/users/{user_id}")
def deactivate_user(user_id: int, user: Auth):
    return set_user_active(user_id, {"active": False}, user)


@app.delete("/api/users/{user_id}/permanent")
def permanently_delete_user(user_id: int, user: Auth):
    require_master(user)
    with db() as c:
        row = c.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
        if not row: raise HTTPException(404, "Kullanıcı bulunamadı")
        if row["username"] == user["username"]:
            raise HTTPException(409, "Kendi hesabınızı silemezsiniz")
        c.execute("DELETE FROM sessions WHERE username=?", (row["username"],))
        c.execute("DELETE FROM users WHERE id=?", (user_id,))
    audit(user, "user.delete", row["username"])
    return {"ok": True}


@app.patch("/api/users/{user_id}")
def set_user_active(user_id: int, payload: dict, user: Auth):
    require_master(user)
    active = payload.get("active")
    if not isinstance(active, bool): raise HTTPException(422, "active alanı true/false olmalı")
    with db() as c:
        row = c.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
        if not row: raise HTTPException(404, "Kullanıcı bulunamadı")
        if not active and row["username"] == user["username"]:
            raise HTTPException(409, "Kendi yönetici hesabınızı buradan kapatamazsınız")
        c.execute("UPDATE users SET active=? WHERE id=?", (int(active), user_id))
        if not active:
            c.execute("DELETE FROM sessions WHERE username=?", (row["username"],))
    audit(user, "user.activate" if active else "user.deactivate", row["username"])
    return {"ok": True, "active": active}


@app.get("/api/settings/data")
def get_data_settings(user: Auth):
    require_master(user)
    with db() as c:
        row = c.execute("SELECT value FROM app_settings WHERE key='retention_days'").fetchone()
    days = int(row["value"]) if row else int(get_env("VY_RETENTION_DAYS", "0") or 0)
    return {"retention_days": days, "auto_delete": days > 0,
            "description": "0 = otomatik silme kapalı; pozitif değer = görüşme tarihinden itibaren gün."}


def _upload_limit_enabled() -> bool:
    with db() as c:
        row = c.execute("SELECT value FROM app_settings WHERE key='upload_limit_enabled'").fetchone()
    return str(row["value"]).strip().lower() not in {"0", "false", "off", "no"} if row else True


@app.get("/api/upload-policy")
def get_upload_policy(user: Auth):
    return {"limit_enabled": _upload_limit_enabled(), "max_files": 3}


@app.patch("/api/settings/upload-policy")
def save_upload_policy(payload: dict, user: Auth):
    require_master(user)
    enabled = payload.get("limit_enabled")
    if not isinstance(enabled, bool):
        raise HTTPException(422, "limit_enabled true veya false olmalı")
    with db() as c:
        c.execute("INSERT INTO app_settings(key,value,updated_at) VALUES('upload_limit_enabled',?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
                  ("1" if enabled else "0", now()))
    audit(user, "settings.upload_limit.update", "enabled" if enabled else "disabled")
    return {"limit_enabled": enabled, "max_files": 3}


@app.get("/api/settings/qc-guideline")
def get_qc_guideline_setting(user: Auth):
    require_master(user)
    return {"text": _qc_guideline()}


@app.get("/api/settings/quality-weights")
def get_quality_weights(user: Auth):
    require_master(user)
    return _quality_weights()


@app.post("/api/settings/quality-weights")
def save_quality_weights(payload: dict, user: Auth):
    require_master(user)
    weights = payload.get("weights")
    if not isinstance(weights, dict) or set(weights) != set(QUALITY_DEFAULTS):
        raise HTTPException(422, "Altı kalite kriterinin tamamı için ağırlık girilmelidir")
    if any(not isinstance(weights[key], int) or isinstance(weights[key], bool) for key in QUALITY_DEFAULTS):
        raise HTTPException(422, "Kriter ağırlıkları tam sayı olmalıdır")
    normalized = {key: weights[key] for key in QUALITY_DEFAULTS}
    if any(value < 0 or value > 100 for value in normalized.values()) or sum(normalized.values()) != 100:
        raise HTTPException(422, "Kriter ağırlıkları 0–100 arasında olmalı ve toplamı 100 etmelidir")
    with db() as c:
        c.execute("INSERT INTO app_settings(key,value,updated_at) VALUES('quality_weights',?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
                  (json.dumps(normalized), now()))
    audit(user, "settings.quality_weights.update", "quality_weights")
    return normalized


@app.post("/api/settings/qc-guideline")
def save_qc_guideline_setting(payload: dict, user: Auth):
    require_master(user)
    text = str(payload.get("text", ""))
    if len(text) > 50_000:
        raise HTTPException(422, "QC Leitfaden en fazla 50.000 karakter olabilir")
    with db() as c:
        c.execute("INSERT INTO app_settings(key,value,updated_at) VALUES('qc_guideline_text',?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
                  (text.strip(), now()))
    audit(user, "settings.qc_guideline.update", "qc_guideline_text")
    return {"saved": True, "characters": len(text.strip())}


@app.get("/api/audit")
def list_audit(user: Auth, limit: int = 100, offset: int = 0):
    require_master(user)
    limit = max(1, min(limit, 500)); offset = max(0, offset)
    with db() as c:
        total = c.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
        items = [dict(r) for r in c.execute("SELECT id,username,action,resource,created_at FROM audit_log ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset))]
        return {"items": items, "total": total}


@app.post("/api/settings/data")
def save_data_settings(payload: dict, user: Auth):
    require_master(user)
    try: days = int(payload.get("retention_days", 0))
    except (ValueError, TypeError): raise HTTPException(422, "Saklama süresi tam sayı olmalı")
    if not 0 <= days <= 3650: raise HTTPException(422, "Saklama süresi 0–3650 gün aralığında olmalı")
    with db() as c:
        c.execute("INSERT INTO app_settings(key,value,updated_at) VALUES('retention_days',?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
                  (str(days), now()))
    audit(user, "settings.retention.update", str(days))
    return {"retention_days": days, "auto_delete": days > 0}


# ---------------------------------------------------------------------------
# Multi-AI management (master only). API keys are encrypted in SQLite and are
# never returned to the browser; only a masked hint is exposed.
# ---------------------------------------------------------------------------

def _require_known_provider(provider: str) -> str:
    provider = provider.strip().lower()
    if provider not in PROVIDER_LABELS:
        raise HTTPException(404, "Bilinmeyen AI sağlayıcı")
    return provider


@app.get("/api/ai/providers")
def ai_providers(user: Auth):
    require_master(user)
    return {
        "providers": provider_status(),
        "routing": ai_router.get_routing(),
        "limits": ai_cost.get_limits(),
        "version": "3.0.0",
        "cost_note": "Maliyetler tahmindir; kesin fatura sağlayıcıda tutulur.",
    }


@app.post("/api/ai/providers/{provider}/test")
def test_ai_provider(provider: str, user: Auth):
    require_master(user)
    provider = _require_known_provider(provider)
    try:
        result = ai_router.test_provider(provider)
    except AIProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    audit(user, "ai.provider.test", provider + ":" + result["status"])
    return result


@app.patch("/api/ai/providers/{provider}")
def update_ai_provider(provider: str, payload: dict, user: Auth):
    require_master(user)
    provider = _require_known_provider(provider)
    fields: dict[str, object] = {}
    if "api_key" in payload:
        key = str(payload.get("api_key") or "").strip()
        if key:
            try:
                fields["api_key_encrypted"] = encrypt_secret(key)
            except Exception as exc:
                raise HTTPException(503, str(exc)) from exc
            fields["key_source"] = "db"
            fields["last_error"] = None
            fields["last_error_at"] = None
        elif bool(payload.get("clear_api_key")):
            fields["api_key_encrypted"] = None
            fields["key_source"] = "none"
            fields["test_status"] = "untested"
    if "clear_api_key" in payload and "api_key" not in payload and bool(payload["clear_api_key"]):
        fields.update({"api_key_encrypted": None, "key_source": "none", "test_status": "untested"})
    if "model" in payload:
        model = str(payload.get("model") or "").strip()
        if len(model) > 120:
            raise HTTPException(422, "Model adı en fazla 120 karakter olabilir")
        fields["model"] = model
    if "endpoint" in payload:
        endpoint = str(payload.get("endpoint") or "").strip().rstrip("/")
        if endpoint and not endpoint.startswith(("https://", "http://")):
            raise HTTPException(422, "Endpoint http(s) ile başlamalı")
        fields["endpoint"] = endpoint[:300]
    if "active" in payload:
        fields["active"] = int(bool(payload["active"]))
    if "options" in payload:
        options = payload["options"]
        if not isinstance(options, dict):
            raise HTTPException(422, "options bir nesne olmalı")
        fields["options_json"] = json.dumps(options, ensure_ascii=False)
    if fields:
        ai_store.update_provider_row(provider, **fields)
    audit(user, "ai.provider.update", provider)
    return {"provider": provider, "saved": True,
            "providers": provider_status()}


@app.get("/api/ai/routing")
def get_ai_routing(user: Auth):
    require_master(user)
    return {"routing": ai_router.get_routing()}


@app.put("/api/ai/routing")
def save_ai_routing(payload: dict, user: Auth):
    require_master(user)
    try:
        routing = ai_router.update_routing(payload)
    except AIProviderError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit(user, "ai.routing.update", ",".join(sorted(routing)))
    return {"routing": routing}


@app.get("/api/ai/usage")
def ai_usage(user: Auth, days: int = 30):
    require_master(user)
    return ai_cost.usage_report(days)


@app.get("/api/ai/operations")
def ai_operations(user: Auth, limit: int = 100, offset: int = 0,
                  provider: str = "", call_id: str = ""):
    require_master(user)
    return ai_cost.operation_history(limit=limit, offset=offset, provider=provider, call_id=call_id)


@app.get("/api/ai/review")
def ai_review(user: Auth, limit: int = 50):
    require_master(user)
    return {"items": ai_cost.comparison_history(limit)}


@app.get("/api/ai/cost-limits")
def ai_cost_limits(user: Auth):
    require_master(user)
    return ai_cost.get_limits()


@app.post("/api/ai/cost-limits")
def save_ai_cost_limits(payload: dict, user: Auth):
    require_master(user)
    try:
        limits = ai_cost.set_limits(payload)
    except AIProviderError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit(user, "ai.cost_limits.update", json.dumps(limits, ensure_ascii=False)[:300])
    return limits


@app.post("/api/ai/alerts/{alert_id}/acknowledge")
def acknowledge_ai_alert(alert_id: int, user: Auth):
    require_master(user)
    with db() as c:
        result = c.execute("UPDATE ai_alert SET acknowledged=1 WHERE id=?", (alert_id,))
        if result.rowcount == 0:
            raise HTTPException(404, "Uyarı bulunamadı")
    audit(user, "ai.alert.acknowledge", str(alert_id))
    return {"id": alert_id, "acknowledged": True}
