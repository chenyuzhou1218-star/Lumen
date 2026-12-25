"""liblumenmac.dylib (tools/mac/lumenmac.m), for Python: each function with its types, texts and lists as Python has them.

`lib()` is None where it is not there: on another system, or in a git checkout where nobody built it
(python tools/make_mac.py --only helper). Whoever calls it does without then."""

from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
from ctypes import CFUNCTYPE, POINTER, c_char_p, c_double, c_int, c_long, c_short, c_uint, c_void_p
from pathlib import Path

PATH = Path(__file__).with_name("liblumenmac.dylib")
NOTHING = CFUNCTYPE(None)
NAMED = CFUNCTYPE(None, c_char_p)
SAMPLES = CFUNCTYPE(None, POINTER(c_short), c_int)
TYPES = {  # what it gives, what it takes
    "lumen_free": (None, [c_void_p]),
    "lumen_may_see": (c_int, [c_int]),
    "lumen_may_act": (c_int, [c_int]),
    "lumen_windows": (c_void_p, []),
    "lumen_put_away": (c_void_p, []),
    "lumen_front_pid": (c_int, []),
    "lumen_window_at": (c_uint, [c_double, c_double]),
    "lumen_window": (c_int, [c_int, c_uint, c_int]),
    "lumen_look": (c_void_p, [c_double, c_double, c_int, c_int]),
    "lumen_look_at": (c_void_p, [c_uint, POINTER(c_int), POINTER(c_int)]),
    "lumen_screen": (None, [POINTER(c_double)]),
    "lumen_pointer": (None, [POINTER(c_double)]),
    "lumen_mouse": (None, [c_int, c_double, c_double, c_int, c_int, c_double, c_double, c_int, c_uint]),
    "lumen_key": (None, [c_int, c_int, c_int]),
    "lumen_letter": (None, [c_char_p, c_int]),
    "lumen_keyboard": (None, [POINTER(c_int)]),
    "lumen_stop_keys": (None, [NOTHING]),
    "lumen_find_app": (c_void_p, [c_char_p]),
    "lumen_open_app": (c_int, [c_char_p, c_char_p, c_int]),
    "lumen_quit_app": (c_int, [c_int, c_int]),
    "lumen_window_number": (c_long, [c_void_p]),
    "lumen_window_state": (c_int, [c_void_p]),
    "lumen_is_before": (c_int, [c_long, c_long]),
    "lumen_window_level": (None, [c_void_p, c_int]),
    "lumen_window_paper": (None, [c_void_p, c_double, c_double, c_double, c_int]),
    "lumen_about": (None, []),
    "lumen_help_key": (None, [NOTHING]),
    "lumen_keep_clipboard": (c_int, []),
    "lumen_menu_bar": (None, [c_char_p]),
    "lumen_app_menu": (None, [c_char_p] * 5),
    "lumen_notify": (c_int, [c_char_p, c_char_p, c_char_p, NAMED]),
    "lumen_may_hear": (c_int, [c_int]),
    "lumen_hear": (c_int, [SAMPLES]),
    "lumen_hear_no_more": (None, []),
    "lumen_write_down": (c_void_p, [c_char_p, c_char_p, POINTER(c_int)]),
    "lumen_read_languages": (c_void_p, []),
    "lumen_read_page": (c_void_p, [c_char_p, c_int, c_char_p]),
}
_lib = None
_lock = threading.Lock()


def lib():
    """The library, or None."""
    global _lib
    if _lib is None:
        with _lock:
            if _lib is None:
                _lib = False
                path = os.environ.get("LUMEN_NATIVE") or str(PATH)
                if sys.platform == "darwin" and os.path.isfile(path):
                    try:
                        loaded = ctypes.CDLL(path)
                        for name, (gives, takes) in TYPES.items():
                            f = getattr(loaded, name)
                            f.restype, f.argtypes = gives, takes
                        _lib = loaded
                    except (OSError, AttributeError):  # another processor's, or an older one
                        pass
    return _lib or None


def text(pointer) -> str | None:
    """A text of the library's, freed there."""
    if not pointer:
        return None
    try:
        return ctypes.string_at(pointer).decode("utf-8", "replace")
    finally:
        _lib.lumen_free(pointer)


def rows(pointer) -> list[dict]:
    got = text(pointer)
    return json.loads(got) if got else []


def pixels(pointer, width: int, height: int):
    """A picture of the library's (RGBX) as Pillow's, freed there."""
    from PIL import Image

    if not pointer:
        return None
    try:
        return Image.frombytes("RGB", (width, height), ctypes.string_at(pointer, width * height * 4), "raw", "RGBX")
    finally:
        _lib.lumen_free(pointer)

