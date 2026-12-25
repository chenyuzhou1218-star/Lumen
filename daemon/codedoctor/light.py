"""轻便版 (the user, 2026-12-22: "你再弄一个轻便版的，就是特别小的负载，特别小的"): the same Lumen without what weighs, for a small
computer such as a TV box.

Left out: Chromium - the window is Qt's own, which was Lumen's window before its page was drawn in React, and links open in
the browser the computer has - and the big tools (CodeCut, Code3D, CodePage ...). Kept: the chats, the team, reading and
changing files, commands and tests, the terminal, the settings, the memory, the schedules.

While nobody works in it, it does next to nothing: the figure stands still, the window looks for news less often, and a
Claude Code is started when it is needed and goes soon after.

On when the program folder holds a file named LIGHT (tools/make_linux.py --light puts it there), or with LUMEN_LIGHT=1.
"""

from __future__ import annotations

import os
from pathlib import Path

ON = os.environ.get("LUMEN_LIGHT") == "1" or (Path(__file__).resolve().parents[2] / "LIGHT").is_file()
IDLE_MS = 3000  # how often the window looks for news while nothing runs (800 ms otherwise)
