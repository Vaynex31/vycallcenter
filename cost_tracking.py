"""Usage, estimated cost, limits and alerts for every AI operation."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from . import store
from .config import DEFAULT_COST_LIMITS, cost_rate
from .http import ProviderError


def calculate_cost(provider: str, usage: dict[str, Any] | None = None) -> tuple[float, float, str, bool]:
    """Return (estimated USD cost, units, unit label, is_estimate)."""
    usage = usage or {}
    if provider in {"openai", "openrouter", "anthropic"}:
        if provider == "openrouter" and usage.get("provider_cost_usd") is not None:
            input_tokens = float(usage.get("input_tokens", 0) or 0)
            cached_tokens = float(usage.get("cached_input_tokens", 0) or 0)
            output_tokens = float(usage.get("output_tokens", 0) or 0)
            return round(float(usage["provider_cost_usd"]), 6), input_tokens + cached_tokens + output_tokens, "tokens", False
        input_tokens = float(usage.get("input_tokens", 0) or 0)
        cached_tokens = float(usage.get("cached_input_tokens", 0) or 0)
        output_tokens = float(usage.get("output_tokens", 0) or 0)
        cost = (
            input_tokens / 1_000_000 * cost_rate("openai_usd_per_million_input")
            + cached_tokens / 1_000_000 * cost_rate("openai_usd_per_million_cached_input")
            + output_tokens / 1_000_000 * cost_rate("openai_usd_per_million_output")
        )
        return round(cost, 6), input_tokens + cached_tokens + output_tokens, "tokens", True
    if provider == "gemini":
        input_tokens = float(usage.get("input_tokens", 0) or 0)
        cached_tokens = float(usage.get("cached_input_tokens", 0) or 0)
        output_tokens = float(usage.get("output_tokens", 0) or 0)
        cost = (
            max(0.0, input_tokens - cached_tokens) / 1_000_000 * cost_rate("gemini_usd_per_million_input")
            + cached_tokens / 1_000_000 * cost_rate("gemini_usd_per_million_cached_input")
            + output_tokens / 1_000_000 * cost_rate("gemini_usd_per_million_output")
        )
        return round(cost, 6), input_tokens + output_tokens, "tokens", True
    if provider == "xai":
        input_tokens = float(usage.get("input_tokens", 0) or 0)
        cached_tokens = float(usage.get("cached_input_tokens", 0) or 0)
        output_tokens = float(usage.get("output_tokens", 0) or 0)
        cost = (
            max(0.0, input_tokens - cached_tokens) / 1_000_000 * cost_rate("xai_usd_per_million_input")
            + cached_tokens / 1_000_000 * cost_rate("xai_usd_per_million_cached_input")
            + output_tokens / 1_000_000 * cost_rate("xai_usd_per_million_output")
        )
        return round(cost, 6), input_tokens + output_tokens, "tokens", True
    if provider == "groq":
        input_tokens = float(usage.get("input_tokens", 0) or 0)
        output_tokens = float(usage.get("output_tokens", 0) or 0)
        cost = (
            input_tokens / 1_000_000 * cost_rate("groq_usd_per_million_input")
            + output_tokens / 1_000_000 * cost_rate("groq_usd_per_million_output")
        )
        return round(cost, 6), input_tokens + output_tokens, "tokens", True
    if provider == "deepl":
        characters = float(usage.get("billed_characters", 0) or usage.get("characters", 0) or 0)
        return round(characters * cost_rate("deepl_usd_per_character"), 6), characters, "characters", True
    if provider == "assemblyai":
        seconds = float(usage.get("audio_duration_seconds", 0) or 0)
        return round(seconds / 60 * cost_rate("assemblyai_stt_usd_per_minute"), 6), seconds, "seconds", True
    if provider == "elevenlabs":
        seconds = float(usage.get("audio_duration_seconds", 0) or 0)
        return round(seconds / 60 * cost_rate("elevenlabs_stt_usd_per_minute"), 6), seconds, "seconds", True
    return 0.0, 0.0, "", True


def _period_totals() -> tuple[float, float, str, str]:
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    month = today[:7]
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
    current = now.isoformat()
    with store.db() as c:
        daily = c.execute(
            "SELECT COALESCE(SUM(cost_usd),0) FROM ai_operation_log WHERE created_at>=? AND created_at<?",
            (day_start, (now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).isoformat()),
        ).fetchone()[0]
        monthly = c.execute(
            "SELECT COALESCE(SUM(cost_usd),0) FROM ai_operation_log WHERE created_at>=? AND created_at<?",
            (month_start, current),
        ).fetchone()[0]
    return float(daily or 0), float(monthly or 0), today, month


def get_limits() -> dict[str, Any]:
    stored = store.get_app_setting("ai_cost_limits", {})
    if not isinstance(stored, dict):
        stored = {}
    result = DEFAULT_COST_LIMITS.copy()
    for key in result:
        if key in stored:
            result[key] = stored[key]
    return result


def set_limits(payload: dict[str, Any]) -> dict[str, Any]:
    limits = get_limits()
    for key in ("daily_usd", "monthly_usd", "alert_percent"):
        if key in payload:
            try:
                value = float(payload[key])
            except (TypeError, ValueError):
                raise ProviderError(f"{key} sayısal olmalıdır")
            if value < 0 or (key == "alert_percent" and value > 100):
                raise ProviderError(f"{key} geçersiz aralıkta")
            limits[key] = value
    if "currency" in payload:
        limits["currency"] = str(payload["currency"] or "USD")[:10]
    store.set_app_setting("ai_cost_limits", limits)
    return limits


def enforce_limits() -> None:
    """Block new paid operations after a hard limit is breached."""
    limits = get_limits()
    daily, monthly, _, _ = _period_totals()
    try:
        daily_limit = float(limits.get("daily_usd", 0) or 0)
        monthly_limit = float(limits.get("monthly_usd", 0) or 0)
    except (TypeError, ValueError):
        return
    if daily_limit > 0 and daily >= daily_limit:
        raise ProviderError(f"Günlük AI maliyet limiti aşıldı ({daily:.4f}/{daily_limit:.2f} USD).")
    if monthly_limit > 0 and monthly >= monthly_limit:
        raise ProviderError(f"Aylık AI maliyet limiti aşıldı ({monthly:.4f}/{monthly_limit:.2f} USD).")


def _create_alert(kind: str, message: str, dedupe_key: str, payload: dict[str, Any]) -> None:
    with store.db() as c:
        c.execute(
            "INSERT OR IGNORE INTO ai_alert(dedupe_key,kind,message,payload_json,created_at) VALUES(?,?,?,?,?)",
            (dedupe_key, kind, message, json.dumps(payload, ensure_ascii=False), store.utcnow()),
        )


def check_limits_and_alert() -> None:
    limits = get_limits()
    daily, monthly, today, month = _period_totals()
    try:
        daily_limit = float(limits.get("daily_usd", 0) or 0)
        monthly_limit = float(limits.get("monthly_usd", 0) or 0)
        percent = float(limits.get("alert_percent", 80) or 80)
    except (TypeError, ValueError):
        return
    for label, spent, limit, stamp in (
        ("daily", daily, daily_limit, today),
        ("monthly", monthly, monthly_limit, month),
    ):
        if limit <= 0 or spent < limit * percent / 100:
            continue
        breached = spent >= limit
        kind = "cost_limit_breached" if breached else "cost_limit_warning"
        message = (
            f"{label.title()} AI maliyet {'limiti aşıldı' if breached else 'uyarı seviyesine ulaştı'}: "
            f"{spent:.4f}/{limit:.2f} USD"
        )
        _create_alert(
            kind,
            message,
            f"cost:{kind}:{label}:{stamp}",
            {"period": label, "spent_usd": spent, "limit_usd": limit, "day": stamp},
        )


def record_operation(
    *,
    provider: str,
    operation: str,
    status: str,
    model: str = "",
    call_id: str = "",
    usage: dict[str, Any] | None = None,
    duration_ms: int = 0,
    idempotency_key: str | None = None,
    request_summary: str = "",
    response_summary: str = "",
    error: str | None = None,
) -> tuple[float, float, str]:
    cost, units, unit, is_estimate = calculate_cost(provider, usage)
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with store.db() as c:
        c.execute(
            "INSERT OR IGNORE INTO ai_operation_log"
            "(call_id,provider,operation,model,status,units,unit,cost_usd,cost_is_estimate,"
            "duration_ms,idempotency_key,request_summary,response_summary,error,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                call_id, provider, operation, model, status, units, unit, cost,
                int(is_estimate), duration_ms, idempotency_key,
                str(request_summary)[:600], str(response_summary)[:600],
                str(error)[:1000] if error else None, store.utcnow(),
            ),
        )
        c.execute(
            "INSERT INTO ai_usage_daily(day,provider,operation,requests,errors,units,unit,cost_usd) "
            "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(day,provider,operation) DO UPDATE SET "
            "requests=requests+1, errors=errors+excluded.errors, units=units+excluded.units, "
            "unit=excluded.unit, cost_usd=cost_usd+excluded.cost_usd",
            (day, provider, operation, 1, int(status != "success"), units, unit, cost),
        )
    check_limits_and_alert()
    return cost, units, unit


def log_dispatch(
    *, call_id: str, provider: str, operation: str, fields: list[str],
    purpose: str, record_count: int = 0,
) -> None:
    with store.db() as c:
        c.execute(
            "INSERT INTO ai_dispatch_log(call_id,provider,operation,fields_sent,purpose,record_count,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (call_id, provider, operation, json.dumps(fields, ensure_ascii=False), purpose, record_count, store.utcnow()),
        )


def save_comparison(
    *, call_id: str, primary_provider: str, alternative_provider: str,
    differences: list[dict], uncertainty_flags: list[dict], selected_provider: str,
    review_required: bool = True,
) -> None:
    with store.db() as c:
        c.execute(
            "INSERT INTO ai_transcript_comparison"
            "(call_id,primary_provider,alternative_provider,differences_json,"
            "uncertainty_flags_json,selected_provider,review_required,created_at) "
            "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(call_id) DO UPDATE SET "
            "primary_provider=excluded.primary_provider,alternative_provider=excluded.alternative_provider,"
            "differences_json=excluded.differences_json,uncertainty_flags_json=excluded.uncertainty_flags_json,"
            "selected_provider=excluded.selected_provider,review_required=excluded.review_required,"
            "created_at=excluded.created_at",
            (
                call_id, primary_provider, alternative_provider,
                json.dumps(differences, ensure_ascii=False),
                json.dumps(uncertainty_flags, ensure_ascii=False),
                selected_provider, int(review_required), store.utcnow(),
            ),
        )


def operation_history(
    *, limit: int = 100, offset: int = 0, provider: str = "", call_id: str = ""
) -> dict[str, Any]:
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    where, params = [], []
    if provider:
        where.append("provider=?"); params.append(provider)
    if call_id:
        where.append("call_id=?"); params.append(call_id)
    clause = " WHERE " + " AND ".join(where) if where else ""
    with store.db() as c:
        total = c.execute("SELECT COUNT(*) FROM ai_operation_log" + clause, params).fetchone()[0]
        rows = c.execute(
            "SELECT * FROM ai_operation_log" + clause + " ORDER BY id DESC LIMIT ? OFFSET ?",
            (*params, limit, offset),
        ).fetchall()
    return {"items": [dict(row) for row in rows], "total": total}


def usage_report(days: int = 30) -> dict[str, Any]:
    days = max(1, min(int(days), 365))
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()
    with store.db() as c:
        rows = c.execute(
            "SELECT * FROM ai_usage_daily WHERE day>=? ORDER BY day DESC",
            (cutoff,),
        ).fetchall()
        total = c.execute(
            "SELECT COALESCE(SUM(cost_usd),0),COALESCE(SUM(requests),0),COALESCE(SUM(errors),0) FROM ai_usage_daily"
        ).fetchone()
        alerts = c.execute(
            "SELECT * FROM ai_alert ORDER BY id DESC LIMIT 50"
        ).fetchall()
    daily, monthly, _, _ = _period_totals()
    return {
        "days": days,
        "daily_rows": [dict(row) for row in rows],
        "totals": {
            "cost_usd": round(float(total[0] or 0), 6),
            "requests": int(total[1] or 0),
            "errors": int(total[2] or 0),
            "today_cost_usd": round(daily, 6),
            "month_cost_usd": round(monthly, 6),
        },
        "limits": get_limits(),
        "alerts": [dict(row) for row in alerts],
        "cost_note": "Maliyetler yapılandırılmış oranlarla tahmin edilir; sağlayıcı faturalaması kesin kaynaktır.",
    }


def comparison_history(limit: int = 50) -> list[dict[str, Any]]:
    with store.db() as c:
        rows = c.execute(
            "SELECT * FROM ai_transcript_comparison ORDER BY created_at DESC LIMIT ?",
            (max(1, min(int(limit), 200)),),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        for key in ("differences", "uncertainty_flags"):
            try:
                item[key] = json.loads(item.pop(key + "_json"))
            except (KeyError, TypeError, ValueError):
                item[key] = []
        result.append(item)
    return result
