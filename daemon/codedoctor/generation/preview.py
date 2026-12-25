"""What the chat window shows of a generated file: it plays there, with no tool window.

Lumen's web view (Qt WebEngine as PySide6 ships it) has no H.264 and no AAC, so the MP4 a video service returns does not
play in it (tested 2026-11-28: canPlayType('avc1') is '', the element reports MEDIA_ERR_SRC_NOT_SUPPORTED). VP9 and Opus
in WebM do. A generated video therefore gets a WebM copy and a poster frame in Lumen's data folder (previews/); the project
keeps the original file. A picture shows as it is; audio in a format the view plays (mp3, wav, ogg, opus, flac, webm) too,
anything else gets an Opus copy. The ffmpeg is CodeCut's own (tools/codecut/tools/ffmpeg, on Windows ffmpeg.exe), else one on PATH.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

SHOWS_IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif", ".svg"}
PLAYS_AUDIO = {".mp3", ".wav", ".ogg", ".oga", ".opus", ".flac", ".webm"}
MAX_SIDE = 1280  # the preview's width: the chat column is narrower, the enlarged view about this


def ffmpeg() -> str | None:
    from codedoctor import video

    home = video.home()
    own = home / "tools" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg") if home is not None else None  # the source tree holds the one for Windows as well
    if own is not None and own.is_file():
        return str(own)
    return shutil.which("ffmpeg")


def _run(args: list[str], timeout: float) -> bool:
    try:
        return subprocess.run(args, capture_output=True, timeout=timeout,
                              creationflags=0x08000000 if os.name == "nt" else 0).returncode == 0  # no console window
    except (OSError, subprocess.TimeoutExpired):
        return False


def _key(path: Path) -> str:
    st = path.stat()
    return hashlib.sha1(f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8")).hexdigest()[:16]


def make(data_dir: Path | str, path: Path | str, kind: str, timeout: float = 600) -> dict:
    """{'preview': a file the chat view plays or shows (None: it cannot), 'poster': a still of a video or None}.
    Made once per file version (the name holds a hash of path, size and time); a failed conversion leaves no file."""
    path = Path(path)
    out: dict = {"preview": None, "poster": None}
    if not path.is_file():
        return out
    ext = path.suffix.lower()
    if kind == "image":
        out["preview"] = str(path) if ext in SHOWS_IMAGE else None
        return out
    if kind == "audio" and ext in PLAYS_AUDIO:
        out["preview"] = str(path)
        return out
    ff = ffmpeg()
    if ff is None:
        return out
    folder = Path(data_dir) / "previews"
    folder.mkdir(parents=True, exist_ok=True)
    key = _key(path)
    quiet = [ff, "-hide_banner", "-loglevel", "error", "-y"]
    target = folder / f"{key}.webm"
    if not target.is_file():
        part = folder / f"{key}.part.webm"
        if kind == "video":
            args = [*quiet, "-i", str(path), "-vf", f"scale='min({MAX_SIDE},iw)':-2", "-c:v", "libvpx-vp9", "-b:v", "0",
                    "-crf", "32", "-deadline", "realtime", "-cpu-used", "8", "-row-mt", "1", "-c:a", "libopus", "-b:a", "128k", str(part)]
        else:
            args = [*quiet, "-i", str(path), "-vn", "-c:a", "libopus", "-b:a", "128k", str(part)]
        if _run(args, timeout) and part.is_file():
            os.replace(part, target)
        else:
            part.unlink(missing_ok=True)
    out["preview"] = str(target) if target.is_file() else None
    if kind == "video":
        poster = folder / f"{key}.jpg"
        if not poster.is_file():
            for at in ("0.5", "0"):  # a clip shorter than half a second has only its first frame
                if _run([*quiet, "-ss", at, "-i", str(path), "-frames:v", "1", "-vf", f"scale='min({MAX_SIDE},iw)':-2",
                         "-q:v", "3", str(poster)], 60) and poster.is_file():
                    break
        out["poster"] = str(poster) if poster.is_file() else None
    return out
