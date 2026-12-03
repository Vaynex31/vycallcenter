from __future__ import annotations

import shutil
import subprocess
import tempfile
import os
from pathlib import Path


class AudioConversionError(RuntimeError):
    pass


def convert_wma_to_mp3(source: Path, output_dir: Path) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        candidate = next(iter(packages.glob("Gyan.FFmpeg_*/*/bin/ffmpeg.exe")), None) if packages.exists() else None
        ffmpeg = str(candidate) if candidate else None
    if not ffmpeg:
        raise AudioConversionError("WMA dosyasını oynatmak/analiz etmek için FFmpeg kurulu değil. MP3, WAV veya M4A yükleyebilir ya da FFmpeg kurabilirsiniz.")
    output_dir.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(prefix="ys-convert-", suffix=".mp3", dir=output_dir, delete=False)
    target = Path(temp.name)
    temp.close()
    try:
        run = subprocess.run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
                              "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", str(target)],
                             capture_output=True, text=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if run.returncode != 0 or target.stat().st_size == 0:
            reason = (run.stderr or "Dönüştürme başarısız").strip()[-500:]
            raise AudioConversionError(reason)
        return target
    except Exception:
        target.unlink(missing_ok=True)
        raise
