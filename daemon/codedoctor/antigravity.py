"""Google Antigravity as an executor (2026-12-01): Lumen hands a whole job to the user's own Antigravity CLI (`agy`,
Gemini), headless, on their Google subscription - the third engine beside Claude Code and Codex.

Its terms allow running the unmodified `agy` headless from another harness, as a tool or subagent; they do not allow
using its sign-in or entitlements in other software, or using it as a raw model behind another agent loop. So in Lumen
it only ever does whole jobs as a working agent (a member's job, the lead's turn, a chat turn), never Lumen's own text
calls (memory, summaries, titles: memory/digest.py choice_of passes over it).

How a run goes (docs: antigravity.google/docs/cli/headless, checked by a real run on 2026-12-01):
- `agy --input-format stream-json --output-format stream-json`: the prompt goes on stdin as one {"event": "user"} line;
  events come back as {"event": "init" | "step_update" | "result", <the same key>: {...}}.
- Lumen's own tools for the run: `--settings` takes no MCP servers ("unknown setting mcpServers"), and `agy mcp add`
  would change the user's saved configuration, so each run works in a throwaway workspace folder of Lumen's whose
  .agents/mcp_config.json names Lumen's MCP bridge, with the project added by `--add-dir`; the folder (it holds the
  link's token) is removed afterwards. Its tools, the project's commands and edits are allowed for that run only
  (`--settings` permissions.allow, `--mode accept-edits`); the user's 不同意 in 全部问我 makes it plan only.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import threading
from pathlib import Path

NAME = "antigravity"
LEVELS = ("low", "medium", "high", "xhigh")
_SUFFIX = re.compile(r"^(.+)-(low|medium|high|xhigh)$")
_LABEL = re.compile(r"^(.+?)\s*\((low|medium|high|xhigh)\)\s*$", re.I)

_menu: list[dict] | None = None
_asked = False
_lock = threading.Lock()


def executable() -> str | None:
    """agy on the PATH; else in a folder the user's own PATH names now (the installer adds its folder there, which a Lumen
    started before the install does not see yet); else in AGY_HOME; else where the installer puts it by default."""
    found = shutil.which("agy")
    if found:
        return found
    places = []
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                user_path = str(winreg.QueryValueEx(key, "Path")[0])
            places += [Path(os.path.expandvars(d)) / "agy.exe" for d in user_path.split(";") if d.strip()]
        except OSError:
            pass
    if os.environ.get("AGY_HOME"):
        places.append(Path(os.environ["AGY_HOME"]) / "bin" / "agy.exe")
    if os.environ.get("LOCALAPPDATA"):
        places.append(Path(os.environ["LOCALAPPDATA"]) / "agy" / "bin" / "agy.exe")
    return next((str(p) for p in places if p.is_file()), None)


def parse_models(text: str) -> list[dict]:
    """`agy models` (one "id<TAB>name" per line) as Lumen's menu: a model's levels folded into it, so Gemini 4 Neon is
    one model with Low ... XHigh."""
    out: dict[str, dict] = {}
    for line in text.splitlines():
        if "\t" not in line:
            continue
        mid, name = (x.strip() for x in line.split("\t", 1))
        m = _SUFFIX.match(mid)
        base, level = (m.group(1), m.group(2)) if m else (mid, None)
        label = _LABEL.match(name)
        entry = out.setdefault(base, {"id": base, "name": label.group(1) if label and level else name, "efforts": [],
                                      "default_effort": None, "yours": False})
        if level and level not in entry["efforts"]:
            entry["efforts"].append(level)
    for e in out.values():
        e["efforts"].sort(key=LEVELS.index)
        e["default_effort"] = "medium" if "medium" in e["efforts"] else (e["efforts"][0] if e["efforts"] else None)
    return list(out.values())


def _menu_file() -> Path:
    return Path(os.environ.get("CODEDOCTOR_HOME") or Path.home() / ".codedoctor") / "engines" / "antigravity_models.json"


def refresh() -> list[dict]:
    """Ask agy for its models now (it asks Google; no model runs) and keep the list on disk."""
    global _menu
    exe = executable()
    if exe is None:
        return []
    out = subprocess.run([exe, "models"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                         stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    menu = parse_models(out.stdout)
    if menu:
        path = _menu_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"models": menu}, ensure_ascii=False), encoding="utf-8")
        with _lock:
            _menu = menu
    return menu


def _refresh_quietly() -> None:
    try:
        refresh()
    except Exception:  # offline, signed out: the kept list stays
        pass


def models() -> list[dict]:
    """agy's models: the list kept from last time at once, a fresh one asked for in the background once a run; the very
    first time, asked and waited for."""
    global _menu, _asked
    with _lock:
        menu = _menu
    if menu is None:
        try:
            menu = json.loads(_menu_file().read_text(encoding="utf-8"))["models"]
            with _lock:
                _menu = menu
        except (OSError, ValueError, KeyError, TypeError):
            with _lock:
                first, _asked = not _asked, True
            if first:
                try:
                    menu = refresh()
                except Exception:
                    menu = []
            menu = menu or []
    with _lock:
        later, _asked = not _asked, True
    if later:
        threading.Thread(target=_refresh_quietly, daemon=True, name="antigravity-models").start()
    return [dict(m, efforts=list(m.get("efforts") or [])) for m in menu]


def slug(model: str | None, effort: str | None) -> str | None:
    """The model as agy names it: gemini-4-neon at high is gemini-4-neon-high; a full name stays as it is."""
    if not model:
        return None
    if _SUFFIX.match(model):
        return model
    if effort in LEVELS:
        return f"{model}-{effort}"
    listed = next((m for m in models() if m["id"] == model), None)
    best = listed["default_effort"] if listed else "medium"
    return f"{model}-{best}" if best else model


def argv(exe: str, root, model: str | None, effort: str | None, settings: Path, read_only: bool = False) -> list[str]:
    out = [exe, "--input-format", "stream-json", "--output-format", "stream-json", "--add-dir", str(root),
           "--settings", str(settings), "--mode", "plan" if read_only else "accept-edits"]
    name = slug(model, effort)
    if name:
        out += ["--model", name]
    return out


def workspace(conf, mcp: dict | None, writes: bool, shell: bool) -> tuple[Path, Path]:
    """(working folder, settings file) for one run, in Lumen's data folder for the project: never in the project, never
    in the user's agy configuration."""
    ws = Path(conf.data_dir) / "engines" / f"agy-{secrets.token_hex(6)}"
    (ws / ".agents").mkdir(parents=True, exist_ok=True)
    allow = []
    if mcp:  # Lumen's own tools (codedoctor/mcp_bridge.py)
        (ws / ".agents" / "mcp_config.json").write_text(json.dumps({"mcpServers": {"codedoctor": {
            "command": mcp["command"], "args": list(mcp["args"]), "env": dict(mcp["env"]), "timeoutSeconds": 86460}}}),
            encoding="utf-8")
        allow.append("mcp(codedoctor/*)")
    if shell:
        allow.append("command(regex:.*)")
    if writes:
        allow.append(f"write_file({Path(conf.root)})")
    settings = ws / "settings.json"
    settings.write_text(json.dumps({"permissions": {"allow": allow}}), encoding="utf-8")
    return ws, settings


def _rel(path: str, root) -> str:
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)


def step(info: dict, root) -> dict:
    """An agy tool step as Lumen shows it, in Claude Code's words ({"tool": "Read"/"Edit"/..., "path"/...})."""
    name = str(info.get("name") or "")
    p = info.get("parameters") or {}
    path = next((str(v) for k, v in p.items() if isinstance(v, str) and re.search(r"file|path|dir", k, re.I)), "")
    if name == "run_command":
        return {"tool": "Bash", "command": str(p.get("CommandLine", ""))[:300]}
    if name == "call_mcp_tool":
        from codedoctor.codex import bridged

        return bridged(str(p.get("ToolName", "?")), p.get("Arguments") or {})
    if name in ("view_file", "view_file_outline", "view_code_item", "read_file"):
        return {"tool": "Read", "path": _rel(path, root)}
    if name in ("write_file", "write_to_file", "create_file"):  # write_file {"Path"}: seen in a real run
        return {"tool": "Write", "path": _rel(path, root)}
    if "replace" in name or "edit" in name:
        return {"tool": "Edit", "path": _rel(path, root)}
    if name in ("list_dir",):
        return {"tool": "LS", "path": _rel(path, root)}
    if "search" in name and "web" in name:
        return {"tool": "WebSearch", "pattern": str(p.get("query") or p.get("Query") or "")[:200]}
    if "grep" in name or name in ("find_by_name", "codebase_search"):
        return {"tool": "Grep", "pattern": str(p.get("Query") or p.get("Pattern") or path)[:200]}
    first = next((str(v) for v in p.values() if isinstance(v, (str, int, float))), "")
    return {"tool": name or "?", "description": first[:120]}


def prompt_for(conf, body: dict, setup: dict, cfg, read_only: bool) -> str:
    from codedoctor import codex

    text = codex._member_prompt(conf, body, setup, cfg) if cfg.team else codex.prompt(conf, body, read_only)
    return (f"The project folder is {conf.root} (added to your workspace): do all the work there - read, change and run "
            "things in that folder, not in your current working folder, which is a scratch one of Lumen's.\n\n" + text)


async def run(rt, msg: dict, body: dict) -> tuple[str, str, dict]:
    """Do the task with Antigravity; returns (outcome, summary, found) like AgentRuntime._task_loop."""
    from codedoctor import codex, engines
    from codedoctor.agents.runtime import Usage

    s, conf, task_id = rt.s, engines.at(rt.s.config, body), body["task_id"]
    usage = Usage()
    found = {"evidence": [], "claims": [], "usage": usage}
    why = engines.refused(conf, "Antigravity")
    if why:
        return "blocked", why, found
    exe = executable()
    if exe is None:
        return "blocked", "没有找到 Antigravity（agy 命令）。装好 Antigravity CLI，运行一次 agy 登录后再选它。", found
    mcp = None
    setup = await engines.team_setup(rt, body, "")
    if setup["toolsets"]:
        from codedoctor import mcp_bridge

        mcp = mcp_bridge.server(s, setup["toolsets"], setup["env"], conf.root)
    have = set(rt.cfg.tools or ())
    writes = codex.team_rights(conf, rt.cfg)[0] if rt.cfg.team else conf.permissions.write_files
    shell = "run_command" in have if rt.cfg.team else True
    read_only = body.get("check") == "report"  # a re-check that only reads (agents/team.py REPORT_ONLY_TIERS)
    gate = getattr(s, "computer", None)
    tier = gate.tier_of(task_id) if gate is not None else "auto"
    if writes and tier == "ask" and gate is not None:  # 全部问我: asked once, as for Codex (it cannot stop to ask either)
        from codedoctor.agents.tools import ToolContext

        ctx = ToolContext(services=s, agent_id=rt.cfg.id, role=rt.cfg.role, task_id=task_id, model={}, call_entry_id="",
                          thread_id=str(msg.get("thread_id") or ""), known_agents=set(conf.agents), data_class=conf.code_data_class)
        what = {"path": str(conf.root), "detail": str(body.get("instructions") or body.get("title") or "")[:300]}
        if not await gate.ask_plain(ctx, "edit", what, intent=f"{rt.cfg.id} (Antigravity) will change files in this project"):
            read_only = True
    ws, settings = workspace(conf, mcp, writes and not read_only, shell and not read_only)
    line = json.dumps({"event": "user", "message": {"content": prompt_for(conf, body, setup, rt.cfg, read_only)}},
                      ensure_ascii=False) + "\n"
    try:
        proc = await engines.start(argv(exe, conf.root, body.get("engine_model"), body.get("engine_effort"), settings, read_only),
                                   line, ws)
        s.journal.append(rt.id, "state_change", {"state": NAME, "reason": "Antigravity started"}, task_id=task_id)
        texts, got = [], {}

        def on_event(event):
            kind = event.get("event")
            data = event.get(kind) if isinstance(event.get(kind), dict) else {}
            if kind == "step_update" and data.get("state") == "DONE":
                if data.get("step_type") == "tool":
                    info = data.get("tool_info") or {"name": data.get("tool_name")}
                    call_id = f"{data.get('conversation_id', '')}:{data.get('step_index')}"
                    usage.steps += 1
                    s.journal.append(rt.id, "tool_call", {"tool": NAME, "call_id": call_id, "arguments": step(info, conf.root)},
                                     task_id=task_id)
                    s.journal.append(rt.id, "tool_result", {"tool": NAME, "call_id": call_id, "ok": not info.get("error"),
                                                            "claims": [], "evidence": [], "notes": [], "external": True,
                                                            "data_class": conf.code_data_class}, task_id=task_id)
                elif data.get("step_type") == "agent_response":
                    usage.model_calls += 1
            elif kind == "result":
                got["result"] = data
            return None

        outcome = await engines.events(rt, task_id, proc, on_event)
        await proc.wait()
        err = (await proc.stderr.read()).decode("utf-8", "replace").strip()
    finally:
        shutil.rmtree(ws, ignore_errors=True)  # its MCP file holds the link's token
    result = got.get("result") or {}
    u = result.get("usage") or {}
    usage.input_tokens = int(u.get("input_tokens") or 0) + int(u.get("cache_read_tokens") or 0)
    usage.output_tokens = int(u.get("output_tokens") or 0) + int(u.get("thinking_tokens") or 0)
    usage.cached_tokens = int(u.get("cache_read_tokens") or 0)
    if result:
        s.journal.append(rt.id, "model_response", {"finish": str(result.get("status", "")).lower(), "tool_calls": 0,
                                                   "engine": NAME, **({"model": slug(body.get("engine_model"), body.get("engine_effort"))}
                                                                      if body.get("engine_model") else {}),
                                                   "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
                                                   "cached_tokens": usage.cached_tokens}, task_id=task_id)
    report = getattr(proc, "why", "") or str(result.get("response") or "").strip() or (texts[-1] if texts else "")
    if outcome is None:
        status = str(result.get("status") or "")
        said = str(result.get("error") or "") or err[-800:]
        if status == "SUCCESS":
            outcome = "done"
        elif engines.out_of_quota(NAME, said):  # 综合模式 moves the job to another engine (agents/runtime.py)
            found["quota"] = {"until": 0, "why": said[-400:]}
            outcome, report = "failed", f"Antigravity 的额度用完了。它说：{said[-400:]}"
        elif re.search(r"authenticat|sign.?in|log.?in|unauthori[sz]ed|401", said, re.I):
            outcome, report = "blocked", ("Antigravity 没有登录（或登录过期）。在终端运行一次 agy，按提示登录，再回来重试。\n\n"
                                          f"它说：{said[-400:]}")
        else:
            outcome, report = "failed", f"Antigravity stopped without finishing ({status or 'no result'}). {said}"
    outcome, report = await engines.finish(rt, outcome, report, found)
    return outcome, report or "(Antigravity returned no text)", found
