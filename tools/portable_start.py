"""Copied by make_portable.py into the portable Lumen's python\\Lib\\site-packages as _lumen_portable.py (with a .pth
line that imports it at every start).

That Python keeps python312._pth, so the Python installed on the computer (its registry entries, its folders) never
mixes in. The ._pth file also makes it isolated, which drops three things an ordinary Python does and Lumen's tools
count on; they are put back here:
  - the script's folder first on sys.path (the current folder for -m, -c and the prompt): a tool's editor.py imports
    the modules beside it
  - PYTHONPATH
  - PYTHONIOENCODING: Lumen reads the tools' output as UTF-8
"""

import os
import sys


def _start() -> None:
    first = sys.argv[0] if sys.argv else ""
    top = os.getcwd() if first in ("", "-c", "-m") else os.path.dirname(os.path.abspath(first))
    extra = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    for path in reversed([top, *extra]):
        if path not in sys.path:
            sys.path.insert(0, path)
    encoding = os.environ.get("PYTHONIOENCODING", "")
    if encoding:
        name, _, errors = encoding.partition(":")
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if stream is not None and hasattr(stream, "reconfigure"):
                try:
                    stream.reconfigure(**({"encoding": name} if name else {}), **({"errors": errors} if errors else {}))
                except (ValueError, OSError):
                    pass


_start()
