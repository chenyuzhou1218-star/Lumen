"""设置 → 更新 (web/src/Automation.jsx, codedoctor/update.py): check GitHub for a newer Lumen, download it only when the
user says so, switch to it on restart, and go back to the version before. One job at a time, in a thread of its own; the
page asks for the state again while it runs."""

from __future__ import annotations

import threading
import time
import zipfile
from pathlib import Path

from codedoctor import __version__, update
from codedoctor.desktop import locale

t = locale.t
_job: dict = {"state": "idle"}  # idle | checking | downloading | staged | error, with info / got / total / error
_lock = threading.Lock()
_checking_callbacks: list = []


def state(win) -> dict:
    s = update.settings()
    app = update.app_dir()
    info = _job.get("info") or {}
    package = update.by_package(app)
    return {"portable": update.portable(app) and not package, "package": package, "current": __version__, "folder": str(app), "auto_check": s["auto_check"],
            "last_check": time.strftime("%Y-%m-%d %H:%M", time.localtime(s["last_check"])) if s["last_check"] else "",
            "job": {k: v for k, v in _job.items() if k != "cancel"}, "info": info,
            "staged": update.staged(app), "previous": update.previous(app),
            "size_mb": round((info.get("size") or 0) / 1e6, 1), "data_home": str(update.home())}


def check_now(done=None) -> None:
    """Ask GitHub (in a thread); done(result) is called in that thread."""
    with _lock:
        if _job.get("state") == "checking":
            if done:
                _checking_callbacks.append(done)
            return
        if _job.get("state") == "downloading":
            if done:
                done({"ok": True, "info": _job["info"]})
            return
        if done:
            _checking_callbacks.append(done)
        _job.clear()
        _job.update(state="checking")

    def go():
        try:
            info = update.check()
            update.save_settings(last_check=time.time())
            status, result = {"state": "checked", "info": info}, {"ok": True, "info": info}
        except (update.UpdateError, OSError) as e:
            status, result = {"state": "error", "error": str(e)}, {"ok": False, "error": str(e)}
        with _lock:
            _job.update(status)
            callbacks = _checking_callbacks[:]
            _checking_callbacks.clear()
        for callback in callbacks:
            try:
                callback(result)
            except RuntimeError:  # a window closed before the result arrived
                pass
    threading.Thread(target=go, name="lumen-update-check", daemon=True).start()


def _download() -> None:
    info = _job["info"]
    app = update.app_dir()
    path = None
    try:
        path = update.download(info, app.parent / ".lumen-downloads", progress=lambda got, total: _job.update(got=got, total=total),
                               cancel=lambda: _job.get("cancel", False))
        out = update.stage(path, app)
        _job.update(state="staged", staged=out)
    except (update.UpdateError, OSError, zipfile.BadZipFile) as e:
        _job.update(state="error", error=str(e))
    finally:
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


class Refused(ValueError):
    pass


def act(win, action: str, data: dict) -> dict:
    try:
        if action == "update_auto":
            update.save_settings(auto_check=bool(data.get("on")))
            return {"note": ""}
        if action == "update_download":  # the user said yes on the page
            if update.by_package():
                raise Refused(t("这个 Lumen 是用安装包装的：下载新的安装包装上就更新了。"))
            if not update.portable():
                raise Refused(t("这个 Lumen 是从源码运行的，不是便携版：用 git pull 更新。"))
            info = _job.get("info") or {}
            if not info.get("newer") or not info.get("url"):
                raise Refused(t("先检查更新"))
            with _lock:
                if _job.get("state") == "downloading":
                    return {"note": ""}
                _job.update(state="downloading", got=0, total=info.get("size") or 0, cancel=False)
            threading.Thread(target=_download, name="lumen-update-download", daemon=True).start()
            return {"note": t("开始下载")}
        if action == "update_poll":  # the page asks again while a check or a download runs
            return {"note": ""}
        if action == "update_cancel":
            _job["cancel"] = True
            return {"note": ""}
        if action in ("update_switch", "update_rollback"):
            if not update.portable():
                raise Refused(t("这个 Lumen 是从源码运行的，不是便携版：用 git pull 更新。"))
            script = update.switch_script() if action == "update_switch" else update.rollback_script()
            _leave(win, lambda: update.run_detached(script))
            return {"note": t("Lumen 关掉后会自动换好版本并重新打开")}
    except update.UpdateError as e:
        return {"error": t(str(e))}
    except Refused as e:
        return {"error": str(e)}
    return {"error": t("没有这个操作：") + action}


def _leave(win, launch) -> None:
    """Close Lumen so the script can switch the folders (the window asks first if tasks are running)."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    def go():
        win._before_close = launch
        try:
            if win.close():
                QApplication.instance().quit()
        finally:
            win._before_close = None
    QTimer.singleShot(400, go)


def probe(win, data: dict, done) -> None:
    """检查更新, answered on the window's thread."""
    from PySide6.QtCore import QObject, Signal

    class Back(QObject):
        got = Signal(object)

    back = Back()
    back.got.connect(lambda r: (_answer(r, done), back.deleteLater()))
    back._keep = back
    check_now(lambda r: back.got.emit(r))


def _answer(r: dict, done) -> None:
    if not r["ok"]:
        done({"ok": False, "text": t("没有查到：") + t(r["error"])})
        return
    info = r["info"]
    if info["newer"]:
        done({"ok": True, "text": t("有新版本 {0}").replace("{0}", info["latest"])})
    else:
        done({"ok": True, "text": t("已经是最新版本（{0}）").replace("{0}", info["current"])})


def startup(win) -> None:
    """At start, when due: ask GitHub quietly; a newer version is offered on the new chat's page and in 设置 → 更新."""
    if not update.due():
        return

    def done(r):
        info = r.get("info") or {}
        if r.get("ok") and info.get("newer") and info.get("latest") != update.settings()["skipped"]:
            win._update_offer = info["latest"]
    check_now(done)


def folder_note(path: str) -> str:
    return str(Path(path).name)
