"""QA the worker against an isolated temp DB, away from other running servers."""
import json
import os
import sqlite3
import sys
import tempfile
import time
import wave
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.strip().startswith("#"):
        key, _, value = line.partition("=")
        os.environ[key.strip()] = value.strip().strip('"')

TEMP = tempfile.TemporaryDirectory(prefix="vy-v3-qa-")
os.environ["VY_DATA_DIR"] = TEMP.name

from ai.router import translate_saved  # noqa: E402
from app import main  # noqa: E402

main.startup()
try:
    call_id = "qa-isolated-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    storage_key = f"{call_id}.wav"
    audio_path = main.AUDIO_DIR / storage_key
    with wave.open(str(audio_path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 16000)

    segments = [
        {"id": "1", "start": 0.0, "end": 2.0, "speaker": "A", "text": "Guten Tag, ich biete Ihnen den Vertrag an.", "confidence": 0.98, "unclear": False},
        {"id": "2", "start": 2.0, "end": 4.0, "speaker": "B", "text": "Ja, ich bin einverstanden.", "confidence": 0.97, "unclear": False},
    ]
    print("=== Real DeepL translation ===")
    translations = translate_saved(segments, [], call_id=call_id)
    for segment_id, item in translations.items():
        print(f"  {segment_id}: {item['text_tr']}")

    previous = {
        "transcript": segments,
        "provider": "assemblyai",
        "model": "assemblyai-stt-3-7",
        "compared": False,
        "review_required": False,
    }
    now = datetime.now(timezone.utc).isoformat()
    with main.db() as conn:
        conn.execute(
            "INSERT INTO calls(call_id,owner_username,occurred_at,filename,storage_key,mime_type,bytes,"
            "audio_sha256,status,consent_confirmed,created_at,result_json) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (call_id, "master", now, "qa.wav", storage_key, "audio/wav", audio_path.stat().st_size,
             "", "queued", 1, now, json.dumps(previous, ensure_ascii=False)),
        )

    deadline = time.monotonic() + 45
    row = None
    while time.monotonic() < deadline:
        with main.db() as conn:
            row = conn.execute("SELECT status,error_message,result_json FROM calls WHERE call_id=?", (call_id,)).fetchone()
        if row and row["status"] in ("completed", "review_required", "error"):
            break
        time.sleep(0.5)

    print("=== Worker persistence ===")
    print(f"  status={row['status'] if row else 'missing'}")
    if row:
        print(f"  error_message={str(row['error_message'])[:180]}")
        stored = json.loads(row["result_json"] or "{}")
        print(f"  qc_decision={stored.get('qc_decision')}")
        print(f"  review_required={stored.get('review_required')}")
        print(f"  analysis_error={str(stored.get('analysis_error'))[:180]}")

    print("=== Operation log ===")
    with main.db() as conn:
        rows = conn.execute(
            "SELECT provider,operation,status,error FROM ai_operation_log WHERE call_id=? ORDER BY id",
            (call_id,),
        ).fetchall()
    for item in rows:
        print(f"  {item['provider']:12s} {item['operation']:20s} {item['status']:7s} {str(item['error'] or '')[:100]}")
finally:
    main.shutdown()
    if main._worker_thread:
        main._worker_thread.join(timeout=5)
    TEMP.cleanup()
