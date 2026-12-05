"""设置 → MCP 服务 (web/src/Automation.jsx, codedoctor/mcp_server.py): the lines that add the Lumen team to Claude Code,
Codex and other MCP clients, with this computer's own paths. Nothing to change here: the page only shows and copies."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from codedoctor import update


def state() -> dict:
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":  # the window runs without a console; a client needs python.exe
        python = python.with_name("python.exe")
    daemon = str(Path(__file__).resolve().parents[2])
    portable = update.portable()
    env = {} if portable else {"PYTHONPATH": daemon}
    claude = f'claude mcp add lumen --scope user {"".join(f"-e {k}={v} " for k, v in env.items())}-- "{python}" -m codedoctor.mcp_server'
    codex = ("[mcp_servers.lumen]\n" f"command = '{python}'\n" 'args = ["-m", "codedoctor.mcp_server"]\n'
             + (f"env = {{ PYTHONPATH = '{daemon}' }}\n" if env else "") + "tool_timeout_sec = 660\n")
    entry = {"command": str(python), "args": ["-m", "codedoctor.mcp_server"], **({"env": env} if env else {})}
    return {"claude": claude, "codex": codex, "json": json.dumps({"mcpServers": {"lumen": entry}}, ensure_ascii=False, indent=2),
            "tools": ["lumen_projects", "lumen_start_task", "lumen_task_status", "lumen_wait", "lumen_task_result",
                      "lumen_cancel_task", "lumen_undo_task"]}
