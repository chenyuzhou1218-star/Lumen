"""Lumen's notifications say Lumen, not Python (desktop/winid.py, 2026-12-05)."""
from __future__ import annotations

import os

import pytest

from codedoctor.desktop import winid

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows only")


@pytest.fixture
def scratch_key(monkeypatch):
    import winreg

    key = r"Software\Classes\AppUserModelId\Lumen.Test.WinId"
    monkeypatch.setattr(winid, "KEY", key)
    yield key
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    except OSError:
        pass


def test_the_name_and_icon_are_registered_and_kept_up_to_date(scratch_key, tmp_path, monkeypatch):
    import winreg

    winid.register()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, scratch_key) as k:
        assert winreg.QueryValueEx(k, "DisplayName")[0] == "Lumen"
        assert winreg.QueryValueEx(k, "IconUri")[0] == str(winid.ICON)
    moved = tmp_path / "lumen.ico"  # Lumen unzipped somewhere else: the icon follows it
    monkeypatch.setattr(winid, "ICON", moved)
    winid.register()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, scratch_key) as k:
        assert winreg.QueryValueEx(k, "IconUri")[0] == str(moved)


def test_the_process_takes_lumens_id(scratch_key):
    import ctypes
    from ctypes import wintypes

    assert winid.claim()
    got = ctypes.c_wchar_p()
    ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(got))
    assert got.value == winid.AUMID
    ctypes.windll.ole32.CoTaskMemFree(ctypes.cast(got, wintypes.LPVOID))
    assert winid.ICON.is_file()
