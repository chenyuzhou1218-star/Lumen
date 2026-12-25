"""Lumen on a Linux desktop (2026-12-22): what has to be right before Qt starts, and what Windows gives by itself.

    usual_places()   the PATH a terminal has, for a Lumen started from its icon: Claude Code, Codex, node, agy
    qt_start()       around QApplication(...): X11, the input method, Lumen's name in the dock
    claim_menu()     Lumen's place in the menu, for one that runs from its own folder
    tell()           a notification of the desktop, and what a click on it does
    pages_closed_off()  whether this system lets Chromium keep web pages in a closed-off space; Ubuntu asks for a rule
                     that names the program first (rule_text, add_rule: only with the user's yes and their password)

Nothing here is imported on Windows.
"""

from __future__ import annotations

import contextlib
import ctypes
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

LINUX = sys.platform.startswith("linux")
ID = "lumen"  # lumen.desktop: the window's name and icon in the dock
ICON = Path(__file__).resolve().parent / "assets" / "lumen.png"


# --- programs of the user ------------------------------------------------------------------------------------------

def _node_folders(home: Path) -> list[Path]:
    """nvm's and fnm's node: the one the user made the usual one, else the newest."""
    out = []
    nvm = Path(os.environ.get("NVM_DIR") or home / ".nvm")
    try:
        wanted = (nvm / "alias" / "default").read_text(encoding="utf-8").strip().lstrip("v")
    except OSError:
        wanted = ""

    def version(p: Path) -> tuple:
        return tuple(int(n) if n.isdigit() else 0 for n in p.name.lstrip("v").split("."))
    try:
        found = sorted((nvm / "versions" / "node").glob("v*"), key=version, reverse=True)
    except OSError:
        found = []
    chosen = [p for p in found if wanted and p.name.lstrip("v").startswith(wanted)] or found
    if chosen:
        out.append(chosen[0] / "bin")
    out.append(home / ".local" / "share" / "fnm" / "aliases" / "default" / "bin")
    return out


def usual_places(home: Path | None = None) -> list[str]:
    """Started from an icon, a program does not have the PATH a terminal has (the shell's own files add to it): the folders
    where the AI programs and node are usually installed are added at the end of PATH when they are there."""
    home = home or Path.home()
    spots = [home / ".local" / "bin", home / "bin", home / ".claude" / "local", home / ".npm-global" / "bin", home / ".bun" / "bin",
             home / ".volta" / "bin", home / ".deno" / "bin", home / ".cargo" / "bin", home / ".local" / "share" / "pnpm",
             home / ".yarn" / "bin", *_node_folders(home), home / ".asdf" / "shims", home / ".local" / "share" / "mise" / "shims",
             Path("/usr/local/bin"), Path("/snap/bin"), Path("/home/linuxbrew/.linuxbrew/bin")]
    have = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    new = [str(p) for p in spots if str(p) not in have and p.is_dir()]
    if new:
        os.environ["PATH"] = os.pathsep.join([*have, *new])
    return new


# --- before Qt -------------------------------------------------------------------------------------------------------

def _running(*names: str) -> bool:
    """One of these programs of this user is running."""
    try:
        for p in Path("/proc").iterdir():
            if p.name.isdigit():
                try:
                    if p.stat().st_uid == os.getuid() and (p / "comm").read_text(encoding="utf-8").strip() in names:
                        return True
                except OSError:
                    pass
    except OSError:
        pass
    return False


def input_method() -> dict[str, str]:
    """Typing Chinese: the Qt that Lumen carries has IBus' plugin and none for fcitx. fcitx 5 answers programs that speak
    IBus' way too, so with either of them that plugin is the one to use."""
    said = " ".join(os.environ.get(k, "") for k in ("QT_IM_MODULES", "QT_IM_MODULE", "GTK_IM_MODULE", "XMODIFIERS")).lower()
    if "fcitx" in said or "ibus" in said or _running("fcitx5", "ibus-daemon"):
        return {"QT_IM_MODULES": "ibus", "QT_IM_MODULE": "ibus"}
    return {}


def _has_xcb() -> bool:
    """Qt's X11 plugin needs a small library many desktops do not have; Lumen's packages bring it (tools/make_linux.py)."""
    try:
        import PySide6

        if (Path(PySide6.__file__).parent / "Qt" / "lib" / "libxcb-cursor.so.0").exists():
            return True
        ctypes.CDLL("libxcb-cursor.so.0")
        return True
    except (ImportError, OSError):
        return False


def platform() -> str:
    """"xcb": X11, on a Wayland desktop through XWayland. There a tool's window can be laid inside Lumen's, and a window
    comes back where it was left; Wayland itself has neither. The user's own choice (QT_QPA_PLATFORM) stands."""
    chosen = os.environ.get("QT_QPA_PLATFORM", "")
    if chosen or "-platform" in sys.argv:
        return chosen
    return "xcb" if os.environ.get("DISPLAY") and _has_xcb() else ""


def child_env() -> dict[str, str]:
    """The same for a tool's own process (desktop/tool_view.py)."""
    how = platform()
    pages = {} if os.environ.get("LUMEN_GPU") == "1" else {"QT_QUICK_BACKEND": "software"}  # as plain_pages()
    return {**input_method(), **pages, **({"QT_QPA_PLATFORM": how} if how else {})}


def plain_pages() -> None:
    """Web pages are drawn by the processor (desktop/app.make_app), and Qt Quick puts them on the window. Without a graphics
    driver (a small box, a virtual computer) it had Mesa imitate a graphics card for that, on every processor there is: 3.4 of
    a TV box's 4 for a figure that floats, with nobody there (2026-12-22). So the processor puts them there itself."""
    from PySide6.QtQuick import QQuickWindow

    QQuickWindow.setSceneGraphBackend("software")


@contextlib.contextmanager
def qt_start():
    """Around QApplication(...): what Qt reads while it starts, put back afterwards, so that the terminal on the right and
    the AIs' commands have the user's own environment."""
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QGuiApplication

    QCoreApplication.setApplicationName("Lumen")  # the window's class: the dock finds lumen.desktop by it (StartupWMClass)
    QGuiApplication.setDesktopFileName(ID)
    before = {}
    for key, value in child_env().items():
        before[key] = os.environ.get(key)
        os.environ[key] = value
    try:
        yield
    finally:
        for key, value in before.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _in_entry(path: str) -> str:
    """A path as the Exec line of a .desktop file wants it."""
    inside = "".join("\\" + c if c in '"`$\\' else c for c in path).replace("%", "%%")
    return '"' + inside.replace("\\", "\\\\") + '"'


def claim_menu(app: Path | None = None, system: Path = Path("/usr/share/applications")) -> bool:
    """A Lumen that runs from its own folder (the .tar.gz) gets its place in the menu, which is also where the dock finds the
    window's name and icon - as the Windows one gets its name in the taskbar (winid.py). It is one file in the user's own
    folder. Nothing is done when a package put Lumen there, nor when the entry is another Lumen's that is still there."""
    from codedoctor import update

    app = app or update.app_dir()
    if not update.portable(app) or update.by_package(app) or (system / f"{ID}.desktop").exists():
        return False
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    entry, icon = data / "applications" / f"{ID}.desktop", data / "icons" / "hicolor" / "256x256" / "apps" / f"{ID}.png"
    try:
        text = (app / "tools" / "linux" / "lumen.desktop").read_text(encoding="utf-8")
        text = text.replace("@EXEC@", _in_entry(str(app / "lumen"))).replace("@ICON@", str(icon))
        have = entry.read_text(encoding="utf-8") if entry.exists() else ""
        if have == text and icon.exists():
            return False
        other = next((line[5:] for line in have.splitlines() if line.startswith("Exec=")), "").strip().strip('"')
        if other and other != str(app / "lumen") and Path(other).exists():
            return False
        icon.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ICON, icon)
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(text, encoding="utf-8")
        return True
    except OSError:  # a home folder nobody may write in: Lumen runs all the same
        return False


def embeds() -> bool:
    """Whether a tool's window can be laid inside Lumen's here: X11 (or XWayland)."""
    from PySide6.QtGui import QGuiApplication

    return LINUX and QGuiApplication.platformName() == "xcb"


# --- notifications -----------------------------------------------------------------------------------------------------

def tell(title: str, text: str, clicked=None, action: str = "Open") -> None:
    """A notification of the desktop (GNOME, KDE, Xfce ...: org.freedesktop.Notifications). GNOME has no tray, which is
    what the Windows window uses. `clicked` is called, in a thread, when the user clicks it."""
    def go():
        try:
            from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
            from jeepney.io.blocking import open_dbus_connection

            where = {"bus_name": "org.freedesktop.Notifications", "interface": "org.freedesktop.Notifications"}
            conn = open_dbus_connection(bus="SESSION")
            try:
                rule = MatchRule(type="signal", interface=where["interface"], path="/org/freedesktop/Notifications")
                conn.send_and_get_reply(message_bus.AddMatch(rule), timeout=5)
                with conn.filter(rule, bufsize=20) as heard:
                    body = ("Lumen", 0, str(ICON), title, text, ["default", action], {"desktop-entry": ("s", ID)}, -1)
                    number = conn.send_and_get_reply(
                        new_method_call(DBusAddress("/org/freedesktop/Notifications", **where), "Notify", "susssasa{sv}i", body), timeout=5).body[0]
                    end = time.monotonic() + 1800
                    while clicked is not None and time.monotonic() < end:
                        msg = conn.recv_until_filtered(heard, timeout=max(1.0, end - time.monotonic()))
                        what = msg.header.fields.get(3)  # the signal's name
                        if not msg.body or msg.body[0] != number:
                            continue
                        if what == "ActionInvoked":
                            clicked()
                        if what in ("ActionInvoked", "NotificationClosed"):
                            return
            finally:
                conn.close()
        except Exception:  # no desktop that takes them: the window's own mark in the dock is all there is
            return
    threading.Thread(target=go, name="lumen-notice", daemon=True).start()


def show_in_folder(path: Path) -> bool:
    """The file, selected, in the desktop's file manager (Files, Dolphin, Thunar ...). False: none of them answers to this."""
    try:
        from jeepney import DBusAddress, new_method_call
        from jeepney.io.blocking import open_dbus_connection

        conn = open_dbus_connection(bus="SESSION")
        try:
            where = DBusAddress("/org/freedesktop/FileManager1", bus_name="org.freedesktop.FileManager1", interface="org.freedesktop.FileManager1")
            reply = conn.send_and_get_reply(new_method_call(where, "ShowItems", "ass", ([Path(path).resolve().as_uri()], "")), timeout=4)
            return reply.header.message_type.name == "method_return"
        finally:
            conn.close()
    except Exception:
        return False


# --- the closed-off space for web pages (Chromium's sandbox) --------------------------------------------------------------

# what Chromium does at its start, tried in a process of its own: a user namespace in which this program may do something
_TRY = """
import ctypes, os, sys
c = ctypes.CDLL(None, use_errno=True)
uid, gid = os.getuid(), os.getgid()
if c.unshare(0x10000000): sys.exit(1)
try:
    open('/proc/self/setgroups', 'w').write('deny')
    open('/proc/self/uid_map', 'w').write(f'{uid} {uid} 1')
    open('/proc/self/gid_map', 'w').write(f'{gid} {gid} 1')
except OSError:
    sys.exit(2)
sys.exit(3 if c.unshare(0x20000000 | 0x40000000) else 0)
"""


def pages_closed_off() -> bool:
    """False where the system keeps this program from making the closed-off space (Ubuntu 23.10 and later, some hardened
    kernels). Asked only where a setting of the kernel says it may be so: the question costs a moment."""
    if not LINUX or os.environ.get("QTWEBENGINE_DISABLE_SANDBOX") or os.getuid() == 0:
        return True

    def says(path: str) -> str:
        try:
            return Path(path).read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    if says("/proc/sys/kernel/apparmor_restrict_unprivileged_userns") != "1" and says("/proc/sys/kernel/unprivileged_userns_clone") != "0" \
            and says("/proc/sys/user/max_user_namespaces") != "0":
        return True
    try:
        return subprocess.run([sys.executable, "-E", "-s", "-c", _TRY], timeout=20, capture_output=True).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return True  # not known: Chromium says it itself


def _folder() -> Path:
    """The folder of the Python that runs Lumen (its rule names the programs in it)."""
    return Path(sys.executable).resolve().parent.parent


def _escaped(path: str) -> str:
    return "".join("\\" + c if c in "\\*?[]{}^\"" else c for c in path)


def rule_name() -> str:
    return "lumen-" + hashlib.sha1(str(_folder()).encode("utf-8")).hexdigest()[:8]


def rule_text(name: str | None = None, folder: Path | None = None) -> str:
    """An AppArmor profile as Ubuntu has one for Chrome, VS Code and others: it confines nothing and allows one thing, the
    user namespace Chromium's sandbox is made of, to the two programs in Lumen's own folder."""
    at = _escaped(str(folder or _folder()))
    return (f"# Lumen: lets its built-in browser close web pages off (user namespaces). Nothing else is allowed or changed by it.\n"
            f"abi <abi/4.0>,\ninclude <tunables/global>\n\n"
            f'profile {name or rule_name()} "{at}/{{bin/python3*,lib/python3*/site-packages/PySide6/Qt/libexec/QtWebEngineProcess}}" flags=(unconfined) {{\n'
            f"  userns,\n}}\n")


def can_add_rule() -> bool:
    return bool(shutil.which("pkexec")) and Path("/etc/apparmor.d/abi/4.0").exists()


def add_rule() -> tuple[bool, str]:
    """Write the rule and load it, as the administrator: the system's own window asks for the password. (done, why not)"""
    name = rule_name()
    with tempfile.TemporaryDirectory(prefix="lumen-rule-") as tmp:
        text = Path(tmp) / name
        text.write_text(rule_text(name), encoding="utf-8")
        script = f"install -o root -g root -m 644 '{text}' '/etc/apparmor.d/{name}' && apparmor_parser -r '/etc/apparmor.d/{name}'"
        try:
            p = subprocess.run(["pkexec", "/bin/sh", "-c", script], capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.TimeoutExpired) as e:
            return False, str(e)
    if p.returncode in (126, 127):
        return False, ""  # the user closed the password window
    return p.returncode == 0 and pages_closed_off(), (p.stderr or "").strip()[-300:]


def ask_for_rule() -> bool:
    """Before the first web page: with the user's yes the rule is added. False: Lumen should not go on (its pages cannot open)."""
    if pages_closed_off():
        return True
    from PySide6.QtWidgets import QMessageBox

    from codedoctor.desktop.locale import t

    why = ""
    while True:
        box = QMessageBox()
        box.setWindowTitle("Lumen")
        box.setIcon(QMessageBox.Information)
        box.setText(t("还差一步，Lumen 才能打开"))
        note = t("这个系统（AppArmor）只让它认识的程序把网页关在隔离区里，Lumen 的界面要用到。点“加上规则”会加一条只管这个 Lumen 文件夹的规则，系统会问一次你的密码。")
        box.setInformativeText(note + (f"\n\n{why}" if why else ""))
        yes = box.addButton(t("加上规则"), QMessageBox.AcceptRole) if can_add_rule() else None
        open_it = box.addButton(t("这次不隔离，直接打开"), QMessageBox.DestructiveRole)
        box.addButton(t("退出"), QMessageBox.RejectRole)
        if yes is not None:
            box.setDefaultButton(yes)
        box.exec()
        if box.clickedButton() is open_it:
            os.environ["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
            return True
        if yes is None or box.clickedButton() is not yes:
            return False
        done, error = add_rule()
        if done:
            return True
        why = t("规则没有加上：") + error if error else t("没有加上：密码窗口关掉了。")
