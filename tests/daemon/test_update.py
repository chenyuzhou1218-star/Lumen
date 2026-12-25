"""自动更新 (codedoctor/update.py): what GitHub's latest release says, a download checked by size and SHA256, the new
version unpacked beside the program folder with the user's own files carried over, and the switch (and 退回) done by a
script after Lumen ends. GitHub is played by dictionaries and a small zip: nothing is downloaded for real."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from codedoctor import update


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEDOCTOR_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


def release(tag="v0.2.0", size=1234, digest="sha256:" + "ab" * 32, **kw):
    return {"tag_name": tag, "html_url": "https://github.com/chenyuzhou1218-star/Lumen/releases/tag/" + tag, "body": "新东西",
            "published_at": "2026-12-05T10:00:00Z", "draft": False, "prerelease": False,
            "assets": [{"name": "Lumen-windows.zip", "size": size, "digest": digest,
                        "browser_download_url": f"https://github.com/chenyuzhou1218-star/Lumen/releases/download/{tag}/Lumen-windows.zip"}], **kw}


@pytest.fixture(autouse=True)
def the_windows_download(monkeypatch):
    """These are about the Windows zip, wherever they run; the Linux tar.gz has its own in test_linux.py."""
    for name, value in (("LINUX", False), ("MAC", False), ("ASSET", "Lumen-windows.zip"), ("START", "Lumen.cmd"), ("PYTHON", "python/pythonw.exe")):
        monkeypatch.setattr(update, name, value)


def test_check_reads_the_latest_release():
    seen = []
    info = update.check(fetch=lambda url: seen.append(url) or release(), current="0.1.0")
    assert seen == ["https://api.github.com/repos/chenyuzhou1218-star/Lumen/releases/latest"]
    assert info["newer"] and info["latest"] == "0.2.0" and info["size"] == 1234 and info["sha256"] == "ab" * 32
    assert not update.check(fetch=lambda url: release("v0.1.0"), current="0.1.0")["newer"]
    assert not update.check(fetch=lambda url: release("v0.1.0"), current="0.10.0")["newer"]
    sidecar = release(digest="")
    sidecar["assets"].append({"name": "Lumen-windows.zip.sha256", "browser_download_url": "https://x/sha"})
    assert update.check(fetch=lambda url: sidecar, text=lambda url: "cd" * 32 + "  Lumen-windows.zip\n", current="0.1.0")["sha256"] == "cd" * 32
    in_notes = release(digest="", body="SHA256: " + "ef" * 32)
    assert update.check(fetch=lambda url: in_notes, current="0.1.0")["sha256"] == "ef" * 32
    no_zip = {**release(), "assets": []}
    with pytest.raises(update.UpdateError):
        update.check(fetch=lambda url: no_zip, current="0.1.0")


class Stream(io.BytesIO):
    def __enter__(self):
        return self


def test_download_is_checked_by_size_and_sha256(tmp_path):
    data = b"lumen" * 1000
    info = {"latest": "0.2.0", "url": "https://x", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    seen = []
    path = update.download(info, tmp_path / "dl", stream=lambda url: Stream(data), progress=lambda got, total: seen.append(got))
    assert path.read_bytes() == data and seen[-1] == len(data)
    with pytest.raises(update.UpdateError, match="SHA256"):
        update.download({**info, "sha256": "00" * 32}, tmp_path / "dl2", stream=lambda url: Stream(data))
    with pytest.raises(update.UpdateError, match="大小"):
        update.download({**info, "size": 5}, tmp_path / "dl3", stream=lambda url: Stream(data))
    assert not list((tmp_path / "dl2").iterdir()) and not list((tmp_path / "dl3").iterdir())  # nothing half kept


def make_zip(path: Path, version: str, extra: dict | None = None) -> Path:
    files = {"Lumen/Lumen.cmd": "@echo off\r\necho %~dp0> \"%~dp0..\\started.txt\"\r\n",
             "Lumen/daemon/codedoctor/__init__.py": f'__version__ = "{version}"\n', "Lumen/README.md": "new\n",
             "Lumen/python/pythonw.exe": "new runtime", **(extra or {})}
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return path


def make_app(root: Path, version: str) -> Path:
    app = root / "Lumen"
    (app / "daemon" / "codedoctor").mkdir(parents=True)
    (app / "daemon" / "codedoctor" / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    (app / "Lumen.cmd").write_text("@echo off\r\necho %~dp0> \"%~dp0..\\started.txt\"\r\n", encoding="utf-8")
    (app / "README.md").write_text("old\n", encoding="utf-8")
    (app / "models" / "voice").mkdir(parents=True)
    (app / "models" / "voice" / "m.bin").write_bytes(b"model")             # the user's download
    (app / "tools" / "codecut" / "state").mkdir(parents=True)
    (app / "tools" / "codecut" / "state" / "current.json").write_text("{}", encoding="utf-8")
    (app / "python").mkdir()
    (app / "python" / "pythonw.exe").write_bytes(b"")                     # the portable build's own Python: never carried
    return app


def test_stage_unpacks_beside_and_keeps_the_users_files(tmp_path):
    app = make_app(tmp_path / "apps", "0.1.0")
    out = update.stage(make_zip(tmp_path / "new.zip", "0.2.0"), app)
    new = Path(out["folder"])
    assert new == app.parent / "Lumen.new" and out["version"] == "0.2.0"
    assert (new / "README.md").read_text(encoding="utf-8") == "new\n"  # the new version wins
    assert (new / "models" / "voice" / "m.bin").read_bytes() == b"model" and (new / "tools" / "codecut" / "state" / "current.json").exists()
    assert (new / "python" / "pythonw.exe").read_bytes() == b"new runtime" and "python/pythonw.exe" not in out["carried"]
    assert (app / "README.md").read_text(encoding="utf-8") == "old\n"  # the running version is untouched
    assert update.staged(app)["version"] == "0.2.0" and update.previous(app) is None
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../evil.txt", "x")
    with pytest.raises(update.UpdateError):
        update.stage(bad, app)


@pytest.mark.skipif(sys.platform != "win32", reason="the switch is a Windows script")
def test_the_switch_and_the_way_back(tmp_path):
    app = make_app(tmp_path / "apps", "0.1.0")
    update.stage(make_zip(tmp_path / "new.zip", "0.2.0"), app)
    gone = subprocess.Popen(["cmd", "/c", "exit"])
    gone.wait()  # a Lumen that has already ended
    script = update.switch_script(app, gone.pid)
    subprocess.run(["cmd", "/c", str(script)], timeout=60, capture_output=True)
    assert update._version_of(app) == "0.2.0" and update.previous(app)["version"] == "0.1.0"
    assert not (app.parent / "Lumen.new").exists() and (app / "models" / "voice" / "m.bin").exists()
    started = app.parent / "started.txt"
    for _ in range(50):  # the new Lumen.cmd was started (here it only writes where it is)
        if started.exists():
            break
        __import__("time").sleep(0.1)
    assert started.exists()
    back = update.rollback_script(app, gone.pid)
    subprocess.run(["cmd", "/c", str(back)], timeout=60, capture_output=True)
    assert update._version_of(app) == "0.1.0" and update.previous(app)["version"] == "0.2.0"


def test_settings_and_the_check_at_start(monkeypatch):
    assert update.settings()["auto_check"]
    update.save_settings(auto_check=False)
    assert not update.settings()["auto_check"] and not update.due()
    update.save_settings(auto_check=True, last_check=0)
    monkeypatch.setattr(update, "portable", lambda app=None: True)
    assert update.due()
    update.save_settings(last_check=__import__("time").time())
    assert not update.due()
    assert json.loads((Path(os.environ["CODEDOCTOR_HOME"]) / "update.json").read_text(encoding="utf-8"))["auto_check"]


def test_the_settings_page_downloads_only_when_asked_and_switches_through_the_script(tmp_path, monkeypatch):
    import time

    from codedoctor.desktop import web_update

    app = make_app(tmp_path / "apps", "0.1.0")
    monkeypatch.setattr(update, "app_dir", lambda: app)
    monkeypatch.setattr(update, "portable", lambda a=None: False)
    web_update._job.clear()
    web_update._job.update(state="idle")
    assert "error" in web_update.act(None, "update_download", {})  # a git checkout is updated with git pull
    monkeypatch.setattr(update, "portable", lambda a=None: True)
    assert "error" in web_update.act(None, "update_download", {})  # nothing checked yet: nothing to download
    zip_path = make_zip(tmp_path / "rel.zip", "0.2.0")
    data = zip_path.read_bytes()
    monkeypatch.setattr(update, "check", lambda: {"current": "0.1.0", "latest": "0.2.0", "newer": True, "url": "https://x/z",
                                                  "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    monkeypatch.setattr(update, "open_stream", lambda url, timeout=60: Stream(data))
    got = []
    web_update.check_now(got.append)
    for _ in range(100):
        if got:
            break
        time.sleep(0.05)
    assert got[0]["ok"] and web_update.state(None)["info"]["newer"]
    assert web_update.act(None, "update_download", {}) == {"note": "开始下载"}
    for _ in range(200):
        if web_update._job["state"] in ("staged", "error"):
            break
        time.sleep(0.05)
    st = web_update.state(None)
    assert st["job"]["state"] == "staged", st["job"]
    assert st["staged"]["version"] == "0.2.0"
    ran, left = [], []
    monkeypatch.setattr(update, "run_detached", lambda script: ran.append(script))
    monkeypatch.setattr(web_update, "_leave", lambda win, launch: (left.append(win), launch()))
    assert "note" in web_update.act("WIN", "update_switch", {})
    assert ran[0].name == "lumen-switch.cmd" and left == ["WIN"]
    assert "error" in web_update.act("WIN", "update_rollback", {})  # nothing to go back to yet
