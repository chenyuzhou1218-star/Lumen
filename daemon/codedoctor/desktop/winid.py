"""Lumen's own name on Windows (2026-12-05).

The user saw "Python" above Lumen's notification ("Lumen 做完了"): Windows names a notification, and groups a taskbar
button, after the program that sent it, and Lumen runs in (python|pythonw).exe. So the process gets an
AppUserModelID of its own before any window exists, and that id is registered for the current user with the name
"Lumen" and Lumen's icon. That is how Windows looks up a display name for a desktop program without an installer
(HKCU\\Software\\Classes\\AppUserModelId\\<id>). The registration is one key under the user's own classes; no
administrator rights are needed.
"""

from __future__ import annotations

import os
from pathlib import Path

AUMID = "Lumen.Desktop"
NAME = "Lumen"
ICON = Path(__file__).resolve().parent / "assets" / "lumen.ico"
KEY = rf"Software\Classes\AppUserModelId\{AUMID}"


def claim() -> bool:
    """Make this process Lumen in Windows' eyes. True when the id was set. Call it before the first window."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        ok = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(AUMID)) == 0
    except (AttributeError, OSError):
        return False
    register()
    return ok


def register() -> None:
    """The name and icon Windows shows for AUMID: written only when missing or different (a moved Lumen folder)."""
    try:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            for value, data in (("DisplayName", NAME), ("IconUri", str(ICON))):
                try:
                    if winreg.QueryValueEx(key, value)[0] == data:
                        continue
                except OSError:
                    pass
                winreg.SetValueEx(key, value, 0, winreg.REG_SZ, data)
    except OSError:  # a locked-down account: notifications fall back to the program's own name
        pass
