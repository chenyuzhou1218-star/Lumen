"""A generated file plays in the chat itself (the user, 2026-11-28): a preview the web view can play (WebM: it has no
H.264), the file listed on its turn, and the page may only reveal or open files inside the project."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from codedoctor.agents.daemon import Daemon
from codedoctor.generation import preview

FFMPEG = preview.ffmpeg()
needs_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="no ffmpeg (CodeCut's or on PATH)")


def clip(path: Path, seconds: float = 1.5) -> Path:
    """A short H.264 + AAC MP4, as a video service returns one."""
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size=640x360:rate=30:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True, capture_output=True)
    return path


@needs_ffmpeg
def test_a_video_gets_a_webm_preview_and_a_poster(tmp_path):
    src = clip(tmp_path / "made.mp4")
    out = preview.make(tmp_path / "data", src, "video")
    assert out["preview"].endswith(".webm") and Path(out["preview"]).stat().st_size > 0
    assert out["poster"].endswith(".jpg") and Path(out["poster"]).is_file()
    probe = subprocess.run([FFMPEG, "-hide_banner", "-i", out["preview"]], capture_output=True, text=True).stderr
    assert "vp9" in probe and "opus" in probe
    again = preview.make(tmp_path / "data", src, "video")  # made once per file version
    assert again == out


def test_pictures_and_playable_audio_are_shown_as_they_are(tmp_path):
    png = tmp_path / "p.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    mp3 = tmp_path / "a.mp3"
    mp3.write_bytes(b"ID3")
    assert preview.make(tmp_path, png, "image") == {"preview": str(png), "poster": None}
    assert preview.make(tmp_path, mp3, "audio") == {"preview": str(mp3), "poster": None}
    assert preview.make(tmp_path, tmp_path / "missing.mp4", "video") == {"preview": None, "poster": None}


@needs_ffmpeg
def test_the_turn_lists_what_was_made_with_its_preview(make_config, project):
    from codedoctor.desktop import web_chat

    d = Daemon(make_config())
    sub = d.submit_task("doctor", "make a clip", "make a short clip")
    made = project / "generated"
    made.mkdir()
    src = clip(made / "clip.mp4")
    shown = preview.make(d.s.config.data_dir, src, "video")
    d.s.journal.append("doctor", "state_change", {"state": "generated", "kind": "video", "file": "generated/clip.mp4",
                                                   "path": str(src.resolve()), "mime": "video/mp4", "size": src.stat().st_size,
                                                   "service": "Test service", **shown}, task_id=sub["task_id"])
    [m] = web_chat._media(d, sub["task_id"])
    assert m["kind"] == "video" and m["name"] == "clip.mp4" and m["service"] == "Test service"
    assert m["src"].startswith("file:///") and m["src"].endswith(".webm") and m["poster"].endswith(".jpg")
    src.unlink()  # the user deleted it: no card any more
    assert web_chat._media(d, sub["task_id"]) == []
    d.s.db.close()


def test_the_page_opens_only_files_inside_the_project(make_config, project, tmp_path):
    from codedoctor.desktop.web_chat import Bridge

    inside = project / "generated" / "x.png"
    inside.parent.mkdir(exist_ok=True)
    inside.write_bytes(b"x")
    outside = tmp_path / "secret.txt"
    outside.write_text("no", encoding="utf-8")

    class Win:
        cfg = make_config()

    made = Bridge._made_file
    fake = type("B", (), {"win": Win()})()
    assert made(fake, str(inside)) == inside.resolve()
    assert made(fake, str(outside)) is None
    assert made(fake, str(project / "generated" / "missing.png")) is None
