"""One-time, non-destructive copy from the existing SQLite DB into MySQL."""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

# The normal launcher asks Uvicorn to load .env. This one-off command does not,
# so read the same project-local file before importing the app/database modules.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
env_file = PROJECT_ROOT / ".env"
if env_file.is_file():
    for raw_line in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.strip(), value.strip()
        if value.startswith(("'", '"')) and value.endswith(("'", '"')) and len(value) >= 2:
            value = value[1:-1]
        if name:
            os.environ.setdefault(name, value)

from app.database import db, driver
from app.main import AUDIO_DIR, DATA_DIR, init_db
from ai import store as ai_store


def create_pre_migration_backup(source_path: Path) -> Path:
    backup_dir = DATA_DIR / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"pre-mysql-{stamp}.zip"
    snapshot = backup_dir / f"pre-mysql-{stamp}.sqlite3"
    source = sqlite3.connect(source_path)
    destination = sqlite3.connect(snapshot)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    try:
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot, "ys_speech_ai.sqlite3")
            if AUDIO_DIR.exists():
                for audio in AUDIO_DIR.rglob("*"):
                    if audio.is_file():
                        archive.write(audio, str(Path("audio") / audio.relative_to(AUDIO_DIR)))
    finally:
        snapshot.unlink(missing_ok=True)
    return target


def migrate(source_path: Path) -> dict[str, int]:
    if driver() != "mysql":
        raise RuntimeError("Önce .env içinde VY_DB_DRIVER=mysql ayarlanmalı.")
    if not source_path.is_file():
        raise FileNotFoundError(f"SQLite veritabanı bulunamadı: {source_path}")

    # Create the empty target schema and defaults without touching the source DB.
    init_db()
    ai_store.init_ai_tables()
    backup = create_pre_migration_backup(source_path)
    source = sqlite3.connect(f"file:{source_path.as_posix()}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    copied: dict[str, int] = {}
    try:
        tables = [row[0] for row in source.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        with db() as target:
            target.execute("SET FOREIGN_KEY_CHECKS=0")
            for table in tables:
                if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
                    raise RuntimeError(f"Güvenli olmayan tablo adı: {table}")
                source_columns = [row[1] for row in source.execute(f"PRAGMA table_info(`{table}`)")]
                target_columns = target.table_columns(table)
                missing = set(source_columns) - target_columns
                if missing:
                    raise RuntimeError(f"MySQL şeması {table} tablosunda eksik sütun içeriyor: {', '.join(sorted(missing))}")
                primary = [row[1] for row in source.execute(f"PRAGMA table_info(`{table}`)") if row[5]]
                if not primary:
                    raise RuntimeError(f"Birincil anahtarı olmayan tablo aktarılmadı: {table}")
                update_columns = [column for column in source_columns if column not in primary]
                cols_sql = ",".join(f"`{column}`" for column in source_columns)
                values_sql = ",".join("%s" for _ in source_columns)
                if update_columns:
                    updates = ",".join(f"`{column}`=VALUES(`{column}`)" for column in update_columns)
                    sql = f"INSERT INTO `{table}` ({cols_sql}) VALUES ({values_sql}) ON DUPLICATE KEY UPDATE {updates}"
                else:
                    sql = f"INSERT IGNORE INTO `{table}` ({cols_sql}) VALUES ({values_sql})"
                count = 0
                cursor = source.execute(f"SELECT {cols_sql.replace('`', chr(34))} FROM `{table}`")
                # Batch bounded memory use for large audit/transcription databases.
                while rows := cursor.fetchmany(300):
                    target.executemany(sql, [tuple(row) for row in rows])
                    count += len(rows)
                copied[table] = count
            target.execute("SET FOREIGN_KEY_CHECKS=1")
    finally:
        source.close()

    return {"backup": str(backup), **copied}


def main() -> None:
    parser = argparse.ArgumentParser(description="SQLite verisini MySQL'e kopyala; SQLite ve ses dosyaları korunur.")
    parser.add_argument("--source", type=Path, default=DATA_DIR / "ys_speech_ai.sqlite3")
    args = parser.parse_args()
    report = migrate(args.source.resolve())
    backup = report.pop("backup")
    print(f"Önceki SQLite veritabanı ve ses dosyaları yedeği: {backup}")
    print("MySQL'e kopyalanan satırlar:")
    for table, count in report.items():
        print(f"  {table}: {count}")
    print("Aktarım tamamlandı. Eski SQLite dosyası silinmedi.")


if __name__ == "__main__":
    main()
