"""Live API connectivity check for all four providers.

Loads real keys from .env and makes minimal real API calls.
Never prints key material. Run manually: .venv\\Scripts\\python.exe tests\\live_api_check.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ENV_FILE = ROOT / ".env"


def load_env():
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value:
            os.environ[key] = value


def main():
    load_env()
    from ai import cost_tracking, store
    from ai.router import test_provider

    store.init_ai_tables()
    print("=== V3 Live API Connectivity Check ===")
    overall_ok = True
    for provider in ("assemblyai", "elevenlabs", "openai", "deepl"):
        started = time.monotonic()
        try:
            result = test_provider(provider)
            elapsed = time.monotonic() - started
            print(
                f"[OK]   {provider:12s} model={result['model']!r} "
                f"cost=${result['cost_usd']:.6f} elapsed={elapsed:.1f}s "
                f"response={str(result['response'])[:80]}"
            )
        except Exception as exc:
            overall_ok = False
            print(f"[FAIL] {provider:12s} {str(exc)[:300]}")
    print("=== Operation log (last 8) ===")
    history = cost_tracking.operation_history(limit=8)
    for row in history["items"]:
        print(
            f"  {row['created_at'][:19]} {row['provider']:12s} {row['operation']:18s} "
            f"{row['status']:7s} ${float(row['cost_usd'] or 0):.6f}"
        )
    print("=== Usage totals ===")
    report = cost_tracking.usage_report(1)
    print(f"  today=${report['totals']['today_cost_usd']:.6f} requests={report['totals']['requests']}")
    return 0 if overall_ok else 1


if __name__ == "__main__":
    sys.exit(main())
