"""The window in React (2026-11-10): the sidebar, the new chat, the conversation and the pages around them, drawn by
web/ (built into web_dist/) in one web view.

The user asked for Lumen to look and feel like the AI apps people know; those draw their chats with web technology,
which is what this is. Python stays the program: the page talks to it over QWebChannel inside the window (nothing on a
port: approvals never go over HTTP), and the message box's choices are kept by the same Composer the Qt window used
(models, levels, @ tools, attachments, approval), hidden, so what is sent is exactly what was sent before.

What stays Qt - an @ tool's own window, and the pages not drawn in React yet - lies over the page where the page leaves
room for it: the page reports that rectangle (Bridge.slot) and the widget is put there (WebChat.place).
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtWidgets import QWidget

from codedoctor.agents import orchestration as orch
from codedoctor.agents.daemon import HIDDEN, shown
from codedoctor.ui_text import RESUMABLE, describe_tool_call, duration, parse_ts, task_status

DIST = Path(__file__).resolve().parent / "web_dist"
ASSETS = Path(__file__).resolve().parent / "assets" / "team"


def _t(text):
    from codedoctor.desktop import locale

    return locale.t(text)


def _avatar(agent: str) -> str:
    from codedoctor.agents import team

    m = team.member(agent)
    if m is not None and m.emoji:  # a member the user made: its emoji on a soft disc of its colour
        return emoji_avatar(m.emoji, m.colour)
    path = ASSETS / f"{m.id if m else 'lumen'}.png"
    return QUrl.fromLocalFile(str(path)).toString() if path.is_file() else ""


def emoji_avatar(emoji: str, colour: str) -> str:
    from html import escape
    from urllib.parse import quote

    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
           f'<circle cx="32" cy="32" r="32" fill="{escape(colour)}" fill-opacity="0.16"/>'
           f'<circle cx="32" cy="32" r="31" fill="none" stroke="{escape(colour)}" stroke-opacity="0.35" stroke-width="1.5"/>'
           '<text x="32" y="34" font-size="34" text-anchor="middle" dominant-baseline="central" '
           f'font-family="Segoe UI Emoji, Apple Color Emoji, Noto Color Emoji, sans-serif">{escape(emoji)}</text></svg>')
    return "data:image/svg+xml;charset=utf-8," + quote(svg)


def _without_system_block(text: str) -> str:
    from codedoctor.desktop.task_view import _without_system_block as cut

    return cut(text or "")


def _file_url(path) -> str:
    return QUrl.fromLocalFile(str(path)).toString() if path and Path(path).is_file() else ""


def _media(daemon, task_id: str) -> list[dict]:
    """What a generation service made in this turn, the team's subtasks included (agents/tools_generate.py notes each
    file): the chat plays or shows it in place, from the preview the view can play (generation/preview.py). A file the
    user deleted since is left out."""
    ids = orch.tree(daemon.s, task_id, limit=500)
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    rows = daemon.s.db.query(f"SELECT task_id, doc FROM journal WHERE type = 'state_change' AND task_id IN ({marks}) "
                             "AND doc LIKE '%\"generated\"%' ORDER BY seq", tuple(ids))
    out = []
    for r in rows:
        d = json.loads(r["doc"]).get("data") or {}
        if d.get("state") != "generated" or not Path(d.get("path", "")).is_file():
            continue
        out.append({"kind": d.get("kind", ""), "name": Path(d["path"]).name, "file": d.get("file", ""), "path": d["path"],
                    "src": _file_url(d.get("preview")), "poster": _file_url(d.get("poster")), "size": d.get("size") or 0,
                    "service": d.get("service") or (_t("编辑过的") if d.get("edited_from") else ""), "task": r["task_id"] or ""})
    return out


def _report(daemon, row: dict) -> dict | None:
    return orch.report_of(daemon.s, row["id"])


def _steps(daemon, task_id: str, limit: int = 400) -> list[dict]:
    """What the agent did, as the old window listed it: one line per tool call (with whether it worked), its thoughts
    between calls, the system's test runs, errors and stops."""
    out, by_call = [], {}
    for e in daemon.s.journal.read(task_id=task_id, limit=-1):
        t, d = e["type"], e["data"]
        if e["agent"] == "system" and t != "test_run":
            continue
        if d.get("truncated") and t in ("tool_call", "tool_result", "test_run"):
            d = (daemon.s.journal.original(e) or {}).get("data") or d
        if t == "tool_call":
            tool = d.get("tool", "")
            step = {"kind": "tool", "tool": tool, "text": _t(describe_tool_call(tool, d.get("arguments", {}))), "ok": None, "at": e["at"]}
            by_call[d.get("call_id")] = step
            out.append(step)
        elif t == "tool_result" and d.get("call_id") in by_call:
            by_call[d["call_id"]]["ok"] = d.get("ok")
        elif t == "model_response" and d.get("tool_calls") and d.get("total_ms") is None:
            payload = (daemon.s.journal.original(e) or {}).get("payload") or {}
            text = (payload.get("text") or "").strip() if isinstance(payload, dict) else ""
            if text:
                out.append({"kind": "thought", "text": text[:400], "at": e["at"]})
        elif t == "test_run":
            ok = d.get("exit_code", 0) == 0 and not any(d.get(k) for k in ("failed", "regressions", "open"))
            out.append({"kind": "test", "text": _t(f"系统自动跑测试：{d.get('summary', '')}"), "ok": ok, "at": e["at"]})
        elif t == "model_error":
            busy = d.get("status") == 429 and d.get("retryable")
            out.append({"kind": "note" if busy else "error", "text": _t("模型服务正忙，自动等一会儿再试") if busy else _t("模型出错：") + str(d.get('error', ''))[:200], "at": e["at"]})
        elif t == "mix_switch":  # 综合模式: an engine's quota ran out and the work went on elsewhere (agents/runtime.py)
            from codedoctor import engines

            gone = engines.TITLES.get(d.get("engine", ""), d.get("engine", ""))
            if d.get("to"):
                out.append({"kind": "note", "text": _t("{0} 的额度用完了，后面的活改用 {1}").replace("{0}", gone).replace("{1}", d["to"]), "at": e["at"]})
            else:
                out.append({"kind": "error", "text": _t("{0} 的额度用完了，别的引擎也都用不了，停下了").replace("{0}", gone), "at": e["at"]})
        elif t in ("budget_stop", "stall_stop"):
            out.append({"kind": "error", "text": _t("预算用完，停止" if t == "budget_stop" else "连续几步没有新进展，停止"), "at": e["at"]})
        elif t == "state_change" and d.get("state") == "remembering":  # a new conversation waits for the memory (memory/digest.py)
            out.append({"kind": "note", "text": _t("正在回顾以前的对话……"), "at": e["at"]})
        elif t == "state_change" and d.get("state") == "remembered":
            out.append({"kind": "note", "text": _t("记忆还在整理，先用已有的开始" if d.get("late") else "已经回顾了以前的对话"), "at": e["at"]})
    return out[-limit:] if limit > 0 else out


def _who(daemon, row: dict) -> str:
    from codedoctor.desktop.task_view import engines_label

    body = orch.body_of(row)
    if body.get("engine"):
        from codedoctor import engines

        label = engines.label(body)
        effort = engines.effort_name(body["engine"], body.get("engine_effort"))
        # Claude Code's levels have Chinese names (中等 ...): in the window's language, the model's own name left as it is
        # (the English window showed "Claude Code · Haiku 5.5 · 中等", 2026-11-16)
        return label[: -len(effort)] + _t(effort) if effort and label.endswith(effort) else label
    if body.get("model"):
        return body["model"]["model"]
    agent = daemon.s.config.agents.get(row["agent"])
    if agent is None:
        return ""
    return engines_label(daemon.s.config.endpoints.get(agent.primary.endpoint), agent.primary.model)


def _member(daemon, row: dict) -> dict:
    from codedoctor.agents import team

    body = orch.body_of(row)
    m = team.member(row["agent"])
    sender = team.member(row.get("requester") or "lumen")
    rep = _report(daemon, row)
    return {"id": row["id"], "agent": row["agent"], "name": m.name if m else row["agent"], "cn": m.cn if m else "",
            "job": _t(m.job) if m else "", "colour": m.colour if m else "#888888", "avatar": _avatar(row["agent"]),
            "from": sender.name if sender else "Lumen", "ask": str(body.get("instructions", row["title"]))[:1500],
            "review": bool(body.get("review_of")), "state": row["state"], "outcome": row.get("outcome"),
            "status": _t(task_status(row)), "answer": _without_system_block(rep.get("summary", "")) if rep else "",
            "steps": _steps(daemon, row["id"], 120)}


def chat_json(daemon, task_id: str) -> dict:
    """One conversation: every turn's question, who answered, its steps, the team's messages and the answer."""
    from codedoctor.desktop import chat_tools

    task = daemon.task(task_id)
    if task is None:
        return {"missing": True}
    body = orch.body_of(task)
    chat_id = body.get("chat_of") or task_id
    rows = daemon.chat_turns(chat_id) or [task]
    titles = chat_tools.names_of(str(daemon.s.config.source or ""))["titles"]
    from codedoctor.desktop import prefs as ui_prefs

    folds = ui_prefs.load().get("fold_turns") or {}
    turns = []
    for row in rows:
        b = orch.body_of(row) or {"instructions": row["title"]}
        rep = _report(daemon, row)
        usage = json.loads(row["usage"]) if isinstance(row.get("usage"), str) and row["usage"] else (row.get("usage") or {})
        elapsed = time.time() - parse_ts(row["created_at"]) if row["state"] != "finished" else (usage.get("wall_ms") or 0) / 1000
        whole = orch.tree_tokens(daemon.s, row["id"]) or (usage.get("input_tokens", 0) + usage.get("output_tokens", 0))
        cached = orch.tree_cached(daemon.s, row["id"]) or usage.get("cached_tokens", 0)
        msgs = daemon.s.bus.list(task_id=row["id"], kind="escalation", limit=-1)
        over = [e["data"] for e in daemon.s.journal.read(task_id=row["id"], after_seq=0, limit=2000) if e["type"] == "spend_stop"]
        turns.append({
            "id": row["id"], "fold": folds.get(row["id"]), "question": shown(b.get("instructions", row["title"])), "at": row["created_at"], "who": _who(daemon, row),
            "tools": orch.called_tools(b), "chat": bool(b.get("chat")), "state": row["state"], "outcome": row.get("outcome"),
            "status": _t(task_status(row)), "answer": _without_system_block(rep.get("summary", "")) if rep else "",
            "steps": _steps(daemon, row["id"]), "members": [_member(daemon, c) for c in orch.children(daemon.s, row["id"])],
            "media": _media(daemon, row["id"]),
            "elapsed": _t(duration(elapsed)), "tokens": max(0, whole - cached), "over": over[-1] if over else None,
            "needs": [m["body"].get("reason", "") for m in msgs if m["kind"] == "escalation" and m["body"].get("task_id") == row["id"]],
            "branch": _branch(daemon, row),
        })
    last = rows[-1]
    return {"chat_id": chat_id, "task_id": last["id"], "title": titles.get(chat_id) or rows[0]["title"], "turns": turns,
            "running": last["state"] != "finished", "resumable": last["state"] == "finished" and last.get("outcome") in RESUMABLE}


_branch_files: dict[tuple, list] = {}


def _branch(daemon, row: dict) -> dict | None:
    """The turn's own branch (codedoctor/branches.py): its name, whether it waits for 合并 / 丢弃, what it changed."""
    from codedoctor import branches

    rec = branches.of(daemon.s, row["id"])
    if rec is None:
        return None
    info = rec["info"]
    out = {"name": info["branch"], "state": rec["state"], "dirty": bool(info.get("dirty")), "base": info.get("base_branch") or "",
           "running": row["state"] != "finished", "files": 0, "added": 0, "removed": 0}
    if rec["state"] == "merged":
        out["files"] = int(rec["note"] or 0)
    elif rec["state"] == "open" and row["state"] == "finished":
        key = (row["id"], row.get("updated_at"))
        if key not in _branch_files:
            try:
                _branch_files[key] = branches.files(info)
            except branches.BranchError:
                _branch_files[key] = []
        files = _branch_files[key]
        out.update(files=len(files), added=sum(f["added"] for f in files), removed=sum(f["removed"] for f in files))
    return out


def _sent_before(win, text: str) -> bool:
    """Whether these words already went as a question in this project (then they are not a draft to give back)."""
    words = text.strip()
    try:
        rows = win.d.s.db.query("SELECT 1 FROM tasks WHERE trim(json_extract(body, '$.instructions')) = ? OR title = ? LIMIT 1",
                                (words, words))
    except Exception:  # no store to ask: the draft is given back as it was
        return False
    return bool(list(rows))


def side_json(win) -> dict:
    """The sidebar: this folder's chats (by the names given to them, without those put away), which are pinned and which
    is open, the other folders, the services without a key, and which page of the panel on the right is open. The list
    itself is kept by the Qt Sidebar (pins, names, the selection), which the window no longer shows."""
    from codedoctor.desktop import projects
    from codedoctor.desktop.sidebar import RUNNING

    sb = win.sidebar
    here = sb.config_path or ""
    known = projects.load()
    item = next((p for p in known if here and projects._same(p["config"], here)), {})
    folders = [{"name": item.get("label") or sb.project, "config": here, "root": sb.root, "here": True}]
    folders += [{"name": p.get("label") or p.get("name") or p["config"], "config": p["config"], "root": str(p.get("root") or ""), "here": False}
                for p in known if p.get("config") and Path(p["config"]).exists() and not (here and projects._same(p["config"], here))][:19]
    return {"chats": [{"id": c["id"], "title": c["title"], "open": c["open"], "running": task_status(c) in RUNNING} for c in sb.listed()],
            "pins": list(sb.pins), "selected": sb._selected if win._in_chat() else None, "folders": folders,
            "keys_missing": list(getattr(sb, "key_problems", [])),
            "docks": list(getattr(win.dock, "open", [win.dock.current] if win.dock.isVisible() else []))}


def asks_json(win) -> dict:
    """What waits for the user now: actions to approve (the gate's records) and questions in the panel (agents/ask_user.py)."""
    from codedoctor.agents import ask_user
    from codedoctor.desktop.computer_view import describe_cn

    s = win.d.s
    from codedoctor.agents import team

    approvals = []
    gate = getattr(s, "computer", None)
    if gate is not None:
        for rec in reversed(gate.actions(statuses=("pending_user",))):  # oldest first
            m = team.member(rec["agent"])
            item = {"id": rec["id"], "who": rec["agent"], "name": m.name if m else rec["agent"],
                    "text": _t(describe_cn(rec))[:160], "why": _t(rec.get("user_reason") or "")}
            if rec["kind"] == "generate":  # what will be made, with which service, how long: every line on the card
                from codedoctor.desktop.computer_view import generate_lines

                first, *rest = generate_lines(rec["args"])
                item.update(text=_t(first), more=[_t(x) for x in rest])
            approvals.append(item)

    def named(q: dict) -> dict:  # "lumen" -> "Lumen": the member's own name in the panel's title
        m = team.member(q.get("agent", ""))
        return {**q, "agent": m.name if m else q.get("agent", "")}

    return {"approvals": approvals, "questions": [named(q) for q in ask_user.pending(s)]}


def boot_json(win) -> dict:
    """What the page needs once: the interface language and its texts, and the appearance preferences."""
    from codedoctor.desktop import here, i18n

    lang = i18n.language()
    catalog = {}
    if lang == "zh-TW":  # the Chinese texts, converted on the page the same way (zh_hant.py)
        from codedoctor.desktop import zh_hant

        catalog = zh_hant.catalog()
    elif lang != "zh":  # English, with the language's own texts over it (locale.py: fr.json; missing texts stay English)
        from codedoctor.desktop import locale as desktop_locale

        catalog = desktop_locale.catalog(lang)
    names = here.page(lang)
    if names:  # not Windows: what the texts call by Windows' names (desktop/here.py)
        catalog = {**catalog, "here": names}
    return {"lang": lang, "catalog": catalog, "prefs": prefs_json(win.ui), "project": win.cfg.name,
            "welcome": {k: i18n.tr(k) for k in ("tagline", "skip", "enter")}}


def prefs_json(ui: dict) -> dict:
    """The appearance preferences the page itself applies (prefs.py)."""
    from codedoctor.desktop.theme import ACCENTS

    keys = ("font_size", "chat_width", "send_key", "show_times", "expand_steps", "auto_fold", "show_tokens", "reduced_motion", "accent",
            "mode", "term_font", "figure_motion", "spend_limit")
    out = {k: ui.get(k) for k in keys}
    out["accent_colours"] = list(ACCENTS.get(ui.get("accent"), ACCENTS["amber"]))
    return out


def plugins_json(found: list | None, done: bool) -> dict:
    """插件: the big tools, then CodeTools' small plugins by group (listed by CodeTools itself, plugins_view._read), each
    with the line drawing its own window uses."""
    from codedoctor.desktop import i18n
    from codedoctor.desktop.plugins_view import BIG, GLYPHS, GROUP_KEY

    import hashlib

    from codedoctor import market, user_plugins

    groups: dict[str, list] = {}
    mine = []
    records = market.installed()
    for p in found or []:
        if p.get("mine"):  # 自制插件: the user's own, in a section of their own, with where the file is
            item = {"id": p["id"], "name": p["name"], "about": p.get("blurb", ""), "file": p.get("file", "")}
            rec = records.get(p["id"])
            if rec and Path(p.get("file", "")).name == rec.get("file"):  # from the 插件市场: who made it, which version, changed here since?
                try:
                    changed = hashlib.sha256(Path(p["file"]).read_bytes()).hexdigest() != rec.get("sha256")
                except OSError:
                    changed = False
                item["market"] = {"author": rec.get("author", ""), "version": rec.get("version", ""), "changed": changed}
            mine.append(item)
            continue
        groups.setdefault(p["group"], []).append({"id": p["id"], "name": p["name"], "about": p.get("blurb", "")})
    broken = getattr(found, "broken", None) or []
    return {"big": [{"key": k, "name": n, "about": i18n.tr(f"{k}_sub")} for k, n in BIG],
            "groups": [{"name": _t(g), "glyph": GROUP_KEY.get(g.strip().lower(), "创作"),
                        "items": [{**i, "name": _t(i["name"]), "about": _t(i["about"]), **({"glyph": f"p:{i['id']}"} if f"p:{i['id']}" in GLYPHS else {})}
                                  for i in items]} for g, items in groups.items()],
            "mine": mine, "broken": [b for b in broken if b.get("mine")], "waiting": user_plugins.waiting() if done else [],
            "folder": str(user_plugins.folder()), "done": done, "glyphs": GLYPHS}


def plugin_brief(change: bool) -> str:
    """What the team is told behind the user's words when they ask for a plugin of their own (the plugins page: make one, or
    change one), with the page's and the button's names as the user sees them."""
    page, button = _t("插件"), _t("装上")
    if change:
        return ("The user wants to change one of their own plugins. Its file is plugin.py in your working folder (a draft folder in the "
                "user's Lumen data, not their project): change it as they ask, keep its id, and follow the same steps (maker_read "
                "tool=codetools action=schema, then maker_run tool=codetools action=plugin_try project=. file=plugin.py until it works). "
                f"When they press '{button}' on the '{page}' page it replaces the installed one. Answer in the language they wrote in.")
    return ("The user asked for a plugin of their own. Your working folder is a draft folder for this plugin in the user's Lumen data, "
            "not their project. Read maker_read tool=codetools action=schema first: its guide (section 'Making a plugin of the user's "
            "own') and its template say how. Write plugin.py here, try it with maker_run tool=codetools action=plugin_try project=. "
            "file=plugin.py, fix it until every action works on its sample and does what they asked, then tell them what it does and "
            f"what came out, and that it waits on the '{page}' page for them to press '{button}'. Answer in the language they wrote in.")


class Bridge(QObject):
    """What the page may ask. Every slot answers JSON text."""
    show = Signal(str)       # {"page": "home"} or {"page": "chat", "task_id": ...}: what to draw
    heard = Signal(str)      # the voice input's text (or {"error": ...})
    changed = Signal(str)    # the message box's state changed on this side (a mention typed, files picked)
    put = Signal(str)        # words to add to the box in front of the user (from the browser or the terminal)
    side = Signal(str)       # the sidebar's lists changed (side_json)
    tool = Signal(str)       # {"on": bool, "name": ...}: an @ tool's own window above the chat
    prefs = Signal(str)      # the appearance preferences changed (prefs_json)
    command = Signal(str)    # {"do": "toggle_side" | "find"}: a shortcut pressed in the window
    found = Signal(str)      # {"count", "at"}: what the find bar found
    plugins_ready = Signal(str)  # plugins_json, once CodeTools has listed its plugins
    market_said = Signal(str)    # 插件市场 (market.py): {"kind": "list" | "staged", ...} once the network has answered
    probed = Signal(str)     # {"token", ...}: a settings test that took a while (web_settings.probe)
    term = Signal(str)       # the terminal: {"out": text} | {"exit": true} | {"ran": {who, command}} (web_dock.py)
    asks = Signal(str)       # what waits for the user: {"approvals": [...], "questions": [...]} (asks_json)
    asks_poke = Signal()     # from any thread: something waiting for the user changed
    browser = Signal(str)    # the browser's tabs, address, star and Ray's panel (BrowserPage.as_json)

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.recorder = None

    # --- what to draw ------------------------------------------------------------------------------------------------

    @Slot(result=str)
    def boot(self) -> str:
        return json.dumps(boot_json(self.win), ensure_ascii=False)

    @Slot(result=str)
    def sidebar(self) -> str:
        return json.dumps(side_json(self.win), ensure_ascii=False)

    @Slot(result=str)
    def home(self) -> str:
        from codedoctor.desktop.composer import MENTIONS, mentionable

        win, c = self.win, self.win.home.composer
        warnings = [{"text": _t(w), "act": ""} if isinstance(w, str) else {"text": _t(w[0]), "act": _t(w[1][0]) if len(w) > 1 and w[1] else ""}
                    for w in (win.home._warnings or [])]
        draft = None
        if not getattr(self, "_draft_given", False):  # what was being written when the window last closed, once
            self._draft_given = True
            draft = c.edit.toPlainText()
            if draft.strip() and _sent_before(win, draft):  # a question that went long ago (2026-12-17: one came back at
                draft = ""                                    # every start, kept and given back each time) is not a draft
                win.web_draft = ""
        return json.dumps({"project": win.cfg.name, "tools": [{"key": k, "name": MENTIONS[k]} for k in mentionable()],
                           "box": self._box(c), "warnings": warnings, "lumen": _avatar("lumen"), "draft": draft}, ensure_ascii=False)

    @Slot(int)
    def warning_action(self, index: int) -> None:
        """The button of a warning on the new chat (改成内部代码)."""
        w = self.win.home._warnings or []
        if 0 <= index < len(w) and not isinstance(w[index], str) and len(w[index]) > 1 and w[index][1]:
            w[index][1][1]()

    @Slot(str)
    def keep_draft(self, text: str) -> None:
        """The new chat's words as they are typed, kept for the next time the window opens."""
        self.win.web_draft = text

    @Slot(str, result=str)
    def chat(self, task_id: str) -> str:
        try:
            out = chat_json(self.win.d, task_id)
        except Exception as e:  # shown on the page; the window stays usable
            out = {"error": f"{type(e).__name__}: {e}"}
        out["box"] = self._box(self.win.task_view.composer)
        out["box"]["running"] = bool(out.get("running"))
        out["lumen"] = _avatar("lumen")
        try:
            self._ask_when_blocked(out)
        except Exception:  # a question that could not be raised never stops the page
            pass
        return json.dumps(out, ensure_ascii=False)

    def _ask_when_blocked(self, out: dict) -> None:
        """A turn seen running here that ended 被拦下 saying what it needs: the question panel asks for it (the user,
        2026-11-14: it should ask, not stop). Once per turn, and only for turns that ended while this window watched."""
        turns = out.get("turns") or []
        if not turns:
            return
        last = turns[-1]
        seen = self.__dict__.setdefault("_seen_running", set())
        if last.get("state") != "finished":
            seen.add(last["id"])
            return
        asked = self.__dict__.setdefault("_asked_blocked", set())
        if last.get("outcome") != "blocked" or last["id"] not in seen or last["id"] in asked:
            return
        asked.add(last["id"])
        from codedoctor.agents import ask_user

        need = (last.get("answer") or "").strip()
        # The AI program itself could not start (not signed in, not installed): the answer already says what to do, and
        # "按你的判断接着做" would mean nothing (the flow check, 2026-11-14: an expired Claude Code sign-in became a question)
        if any(w in need for w in ("没有登录", "登录已过期", "Failed to authenticate", "not logged in", "没有找到 Codex",
                                   "没有找到 Claude Code", "codex login", "claude login")):
            return
        head = "没做完：它需要你给一样东西（权限、文件或回答），见下。"  # engines.py's opening line: the panel asks the rest
        for opening in (head, _t(head)):
            if need.startswith(opening):
                need = need[len(opening):].strip()
        need = need or _t("它需要你给一样东西才能接着做。")
        ask_user.follow_up(self.win.d.s, last["id"], "Lumen", need,
                           [_t("按你的判断接着做"), _t("先不做了")])  # no permission choice: the user's 批准方式 decides that (2026-11-14)
        self.win.web.push_asks()

    def _box(self, c) -> dict:
        """The message box's choices as the Composer holds them: the model, its levels, the approval, the @ tools, files."""
        from codedoctor import engines
        from codedoctor.desktop.composer import MENTIONS

        keys, name = c._levels()
        models = []
        from codedoctor.agents import mix

        if mix.options():  # 综合模式: the work spread over the user's own engines by its kind, no API (agents/mix.py)
            models.append({"group": "综合模式", "label": _t("按分工用不同的模型"), "note": _t("只用你自己的 Claude Code、Codex 和 Antigravity 订阅，不调用 API；在上面选档位"),
                           "pick": dict(mix.PICK)})
        for e in engines.NAMES:
            if not engines.get(e).executable():
                continue
            for m in engines.models(e):
                models.append({"group": engines.TITLES[e], "label": m["name"], "pick": {"engine": e, "id": m["id"], "model": f"{engines.TITLES[e]} · {m['name']}"}})
        for title, endpoint, model in c.choices:
            models.append({"group": title.split(" · ")[0], "label": model, "pick": {"endpoint": endpoint, "model": model}})
        shown = (c.model_choice or {}).get("model", "")
        levels = [{"key": k, "name": _t(name(k))} for k in keys]
        for lv in levels:  # 持续 is shown as a switch under the slider (Composer.jsx), with what it does
            if lv["key"] == engines.PERSISTENT:
                lv["note"] = _t("长任务一直做下去，最长 24 小时")
        label = None
        if (c.model_choice or {}).get("mix"):
            shown = _t("综合模式")
            label = _t("档位")
            for lv in levels:  # each tier's models, on hover and under the slider
                rows = mix.tier_rows(lv["key"])
                lv["note"] = " · ".join(f"{_t(r)} {m}" for r, m in rows) if rows else _t("每个成员用设置里分给它的模型")
        branch = None
        if getattr(self.win, "_git_repo", None) is None:  # asked once: is the project a git repository
            from codedoctor import branches

            self.win._git_repo = bool(branches.repo_of(self.win.cfg.root))
        if self.win._git_repo:
            branch = {"on": bool(getattr(c, "branch_on", False))}
        return {"model": shown, "pick": c.model_choice, "models": models, "level_label": label, "branch": branch,
                "gen": self._gen_menu(c), "levels": levels, "level": c.level,
                "approval": c.approval, "mentions": [{"key": k, "name": MENTIONS.get(k, k)} for k in c.mentions],
                "files": [n for n, _ in c.attached], "running": False,
                "tool": bool(self.win.tool_view.isVisible())}  # an @ tool's window is above: the new chat folds away

    def _gen_menu(self, c) -> dict | None:
        """The model menu's 生成模型: for video, picture and audio, the services of 设置 → 生成服务 and their models, what is
        chosen (checked: the user's choice, else the first service's own model, which is what the message will use), and
        the small tags the box shows. None when no service is set up."""
        from codedoctor import generation
        from codedoctor.generation import presets

        cfg = self.win.cfg
        if not getattr(cfg, "generation", ()):
            return None
        listed = getattr(self.win, "_gen_listed", {})
        chosen = generation.effective(cfg, c.gen_choice)
        kinds, tags = [], []
        for kind in presets.KINDS:
            services = []
            for g in generation.services_of(cfg, kind):
                lists = generation.lists_models(g)
                services.append({"id": g.id, "name": _t(g.name or g.id), "models": generation.models_of(g, listed.get(g.id)), "lists": lists,
                                 "docs": "" if lists else presets.preset(g.provider, kind).docs})
            if not services:
                continue
            pick = chosen.get(kind, "")
            kinds.append({"kind": kind, "label": _t(generation.KIND_CN[kind]), "services": services, "pick": pick, "off": pick == generation.NONE})
            sp = generation.split_pick(pick)
            if sp:
                svc = next((x for x in services if x["id"] == sp[0]), None)
                tags.append({"kind": kind, "model": sp[1], "service": svc["name"] if svc else sp[0]})
        return {"kinds": kinds, "tags": tags}

    # --- the message box -------------------------------------------------------------------------------------------

    def _composer(self, where: str):
        return self.win.home.composer if where == "home" else self.win.task_view.composer

    LIMIT = 48000  # the service takes 50,000 characters of instructions (schemas/agent/message.schema.json)

    def _open_project(self, key: str) -> str:
        """The project file the tool on the right shows (tools/<tool>/state/current.json, written by the tool), when it is in
        this project's folder; else ""."""
        from codedoctor.desktop import tool_view

        try:
            home = tool_view.home(key)
            if home is None:
                return ""
            cur = json.loads((home / "state" / "current.json").read_text(encoding="utf-8"))
            path, folder = Path(cur.get("project") or ""), Path(cur.get("folder") or "")
            root = Path(self.win.d.s.config.root).resolve()
            if path.is_file() and folder and folder.resolve() == root:
                return str(path)
        except (OSError, ValueError):
            pass
        return ""

    def _tool_on_now(self) -> bool:
        web = getattr(self.win, "web", None)
        return bool(web is not None and getattr(web, "_tool_on", False) and getattr(web, "_tool_key", ""))

    @property
    def _tool_key(self) -> str:
        web = getattr(self.win, "web", None)
        return getattr(web, "_tool_key", "") if web is not None else ""

    @Slot(str, str, result=str)  # the page calls this one: the slot mark must stay right above it (moved off it, sending died)
    def send(self, where: str, text: str) -> str:
        """{"ok": true} once the task exists; else why, with the box's files kept (the page keeps the words). "每天 9 点帮我…":
        {"ok": false, "schedule": ...} - the page asks whether to make it a 定时任务 (schedule_from_chat) or send it now
        (send_now); nothing is created without the user's yes."""
        from codedoctor import schedule

        found = schedule.parse(text) if self.win.cfg.source else None
        if found and found["text"]:
            from codedoctor.desktop import web_schedule

            from datetime import datetime

            at = schedule.next_after(found["when"], datetime.now())
            return json.dumps({"ok": False, "schedule": {**found, "describe": web_schedule.describe(found["when"]),
                                                         "next": web_schedule.when_text(schedule.fmt(at)) if at else ""}},
                              ensure_ascii=False)
        return self.send_now(where, text)

    @Slot(str, str, result=str)
    def send_now(self, where: str, text: str) -> str:
        """The message as it is, even when it names a time (the user chose 直接发送)."""
        c = self._composer(where)
        if not c.model_choice:  # nothing is chosen for the user (their rule): they choose before it goes
            return json.dumps({"ok": False, "why": _t("先在输入框右下角选一个模型。")}, ensure_ascii=False)
        size = len(text) + sum(len(body) + 20 for _, body in c.attached)
        if size > self.LIMIT:
            return json.dumps({"ok": False, "why": _t("太长了：连同文件一共 {0} 个字，一次最多 {1} 个。拿掉一个文件，或者只贴要紧的部分。").replace("{0}", f"{size:,}").replace("{1}", f"{self.LIMIT:,}")},
                              ensure_ascii=False)
        files, mentions = list(c.attached), list(c.mentions)
        # The tool open on the right is what the user is working in (2026-11-14: a video was in CodeCut, the user asked to keep
        # its first 30 s, and Lumen searched the folder for an .mp4 and asked for an upload): it goes with the message as if
        # called with @, unless they called other tools themselves.
        open_tool = self._tool_key if self._tool_on_now() else ""
        added = bool(open_tool) and not c.mentions and open_tool not in c.mentions
        if added:
            c.add_mention(open_tool)
        if open_tool:  # the AI works on exactly what is on the right; said behind the user's words, never shown in the chat
            where_open = self._open_project(open_tool)
            name = __import__("codedoctor.desktop.composer", fromlist=["MENTIONS"]).MENTIONS.get(open_tool, open_tool)
            text += (f"{HIDDEN}The {name} window is open on the right side of Lumen"
                     + (f" with this project: {where_open}. Work on this project directly with the tool" if where_open else "")
                     + f"; the window shows each change at once. The computer-use member may also click and type in that window "
                     f"directly: it is listed as '{name} (Lumen)', nobody is asked, and the user watches it work. The user does "
                     "not need to upload anything.")
        if (c.model_choice or {}).get("mix"):  # 综合模式: Lumen is told which model each member has, and what else it may give a job
            from codedoctor.agents import mix

            conf = self.win.cfg
            choices = mix.options()  # the user's own engines only: no API in this mode
            tier = c.level if c.level in dict(mix.TIERS) else None
            text += HIDDEN + mix.brief(conf.endpoints, choices, mix.plan_of(conf, choices), tier,
                                       mix.tier_plan(tier, choices) if tier else None)
        c.edit.setPlainText(text)
        self.win.last_submit_ok = False
        c._send()  # the same path as the old box: @ tools named, files fenced as data, then MainWindow.submit
        if not getattr(self.win, "last_submit_ok", False):
            c.edit.clear()  # the words are kept by the page itself (give_back put them in this box too)
            c.attached = files  # _send emptied the box; nothing was sent, so it all goes back
            c._show_attached()
            for k in mentions:
                c.add_mention(k)
            return json.dumps({"ok": False, "box": self._box(c)}, ensure_ascii=False)
        if where == "home":
            self.win.web_draft = ""  # Accepted sends can navigate away before the page's draft callback runs.
        return json.dumps({"ok": True}, ensure_ascii=False)

    @Slot(str, str, result=str)
    def schedule_from_chat(self, where: str, data: str) -> str:
        """建好定时任务 on the question the page asked: with the model, tier and approval of the box it was typed in."""
        from codedoctor import schedule
        from codedoctor.desktop import web_schedule

        c = self._composer(where)
        if not c.model_choice:
            return json.dumps({"ok": False, "why": _t("先在输入框右下角选一个模型。")}, ensure_ascii=False)
        d = json.loads(data or "{}")
        try:
            task = schedule.add({"text": d.get("text", ""), "when": d.get("when") or {}, "pick": dict(c.model_choice),
                                 "level": c.level or None, "approval": c.approval, "agent": c.mode_agent()},
                                project=self.win.cfg.name, config=str(self.win.cfg.source))
        except ValueError as e:
            return json.dumps({"ok": False, "why": _t(str(e))}, ensure_ascii=False)
        return json.dumps({"ok": True, "note": _t("已建好定时任务，下次运行：{0}").replace("{0}", web_schedule.when_text(task.get("next_at")))
                           + _t("。在 设置 → 定时任务 里可以修改。")}, ensure_ascii=False)

    @Slot(str, result=str)
    def estimate(self, where: str) -> str:
        """Before a message goes: what questions like it used here before, and the user's limit."""
        try:
            out = self.win.estimate(self._composer(where))
        except Exception:  # no estimate: the message still goes, the limit still holds
            out = {"typical": 0, "count": 0, "limit": 0}
        return json.dumps(out)

    @Slot(str, str, result=str)
    def set_model(self, where: str, pick: str) -> str:
        c = self._composer(where)
        c._set_model(json.loads(pick), "")
        self.win.remember_pick(c)  # kept: the chat it opens, the next new chat and the next start show it
        return json.dumps(self._box(c), ensure_ascii=False)

    @Slot(str, str, str, result=str)
    def set_gen(self, where: str, kind: str, pick: str) -> str:
        """The model menu's 生成模型: this kind's service and model ("service/model"), or "none" (不用)."""
        from codedoctor import generation

        c = self._composer(where)
        picks = dict(c.gen_choice)
        if kind in generation.KIND_CN and pick:
            picks[kind] = pick
        c.gen_choice = self.win.valid_gen(picks)
        self.win.remember_gen(c)  # kept: the chat it opens, the next new chat and the next start show it
        return json.dumps(self._box(c), ensure_ascii=False)

    @Slot(str, str, str, str, result=str)
    def set_gen_model(self, where: str, kind: str, service: str, model: str) -> str:
        """A model name typed in the menu for a service that lists none: kept in that service (设置 → 生成服务), and chosen."""
        from codedoctor import generation
        from codedoctor.desktop import web_settings

        c = self._composer(where)
        try:
            model = web_settings.add_generation_model(self.win, service, model)
        except web_settings.Refused as e:
            return json.dumps({**self._box(c), "gen_error": str(e)}, ensure_ascii=False)
        if kind in generation.KIND_CN:
            c.gen_choice = self.win.valid_gen({**c.gen_choice, kind: generation.pick_text(service, model)})
            self.win.remember_gen(c)
        return json.dumps(self._box(c), ensure_ascii=False)

    @Slot(str, str, result=str)
    def set_level(self, where: str, key: str) -> str:
        c = self._composer(where)
        c._set_level(key or None, "")
        self.win.remember_pick(c)
        return json.dumps(self._box(c), ensure_ascii=False)

    @Slot(str, str, bool, result=str)
    def set_approval(self, where: str, key: str, confirmed: bool = False) -> str:
        c = self._composer(where)
        if key == "full" and not confirmed and c.approval != "full":
            pass  # 完全放开 only after the page's own confirmation (it passes confirmed): never from a stray call
        elif key in ("ask", "auto", "full"):
            c.approval = key
        return json.dumps(self._box(c), ensure_ascii=False)

    @Slot(str, bool, result=str)
    def set_branch(self, where: str, on: bool) -> str:
        """在独立分支里改, on or off for the messages of this box."""
        c = self._composer(where)
        c.branch_on = bool(on)
        return json.dumps(self._box(c), ensure_ascii=False)

    @Slot(str, result=str)
    def branch_merge(self, task_id: str) -> str:
        """合并: the branch into the user's own; a conflict is told, never forced; nothing is pushed."""
        from codedoctor import branches

        row = self.win.d.task(task_id) or {}
        try:
            out = branches.merge_task(self.win.d.s, task_id, row.get("title", ""))
        except branches.BranchError as e:
            return json.dumps({"ok": False, "why": _t(str(e))}, ensure_ascii=False)
        if out["ok"]:
            text = _t("没有要合并的改动，分支已删除") if out.get("nothing") else _t("已合并 {0} 个文件到你的分支，没有推送").replace("{0}", str(out["files"]))
            return json.dumps({"ok": True, "text": text}, ensure_ascii=False)
        return json.dumps({"ok": False, "why": _t(out["why"]), "conflicts": out.get("conflicts") or []}, ensure_ascii=False)

    @Slot(str, result=str)
    def branch_discard(self, task_id: str) -> str:
        from codedoctor import branches

        try:
            branches.discard_task(self.win.d.s, task_id)
        except branches.BranchError as e:
            return json.dumps({"ok": False, "why": _t(str(e))}, ensure_ascii=False)
        return json.dumps({"ok": True, "text": _t("已丢弃这个分支和它的文件夹")}, ensure_ascii=False)

    @Slot(str, str, bool, result=str)
    def mention(self, where: str, key: str, on: bool) -> str:
        c = self._composer(where)
        if on:
            c.add_mention(key)
        else:
            c.remove_mention(key)
        return json.dumps(self._box(c), ensure_ascii=False)

    @Slot(str, result=str)
    def pick_files(self, where: str) -> str:
        from PySide6.QtWidgets import QFileDialog

        c = self._composer(where)
        paths, _ = QFileDialog.getOpenFileNames(self.win, _t("加文件"), "", "*.*")
        c.hint.clear()
        c.add_files(paths)
        return json.dumps({**self._box(c), "attach_note": c.hint.text()}, ensure_ascii=False)

    @Slot(str, int, result=str)
    def drop_file(self, where: str, index: int) -> str:
        c = self._composer(where)
        if 0 <= index < len(c.attached):
            del c.attached[index]
            c._show_attached()
        return json.dumps(self._box(c), ensure_ascii=False)

    @Slot()
    def stop(self) -> None:
        self.win.control("cancel_task", confirm=False)

    @Slot()
    def resume(self) -> None:
        self.win.control("resume_task")

    # --- 详细 (web_details.py) -------------------------------------------------------------------------------------------

    @Slot(str, result=str)
    def details_json(self, task_id: str) -> str:
        from codedoctor.desktop import web_details

        try:
            out = web_details.details_json(self.win, task_id)
        except Exception as e:  # shown where the details would be; the chat stays usable
            out = {"error": f"{type(e).__name__}: {e}"}
        return json.dumps(out, ensure_ascii=False)

    @Slot(str, str, result=str)
    def ws_rows(self, task_id: str, tab: str) -> str:
        from codedoctor.desktop import web_details

        try:
            out = web_details.workspace_rows(self.win, task_id, tab)
        except Exception as e:
            out = {"note": f"{type(e).__name__}: {e}", "rows": []}
        return json.dumps(out, ensure_ascii=False)

    @Slot(str, str, int, result=str)
    def ws_detail(self, task_id: str, tab: str, index: int) -> str:
        from codedoctor.desktop import web_details

        return json.dumps(web_details.workspace_detail(self.win, task_id, tab, index), ensure_ascii=False)

    @Slot(str, result=str)
    def ws_undo(self, task_id: str) -> str:
        from codedoctor.desktop import web_details

        return json.dumps(web_details.workspace_undo(self.win, task_id), ensure_ascii=False)

    @Slot(str, str, result=str)
    def remember(self, task_id: str, text: str) -> str:
        from codedoctor.desktop import web_details

        return json.dumps(web_details.remember(self.win, task_id, text), ensure_ascii=False)

    # --- the sidebar ---------------------------------------------------------------------------------------------------

    @Slot(str)
    def go(self, key: str) -> None:
        """home, plugins, settings (or one of its pages), browser, terminal."""
        self.win.navigate(key)

    @Slot(str)
    def open_task(self, task_id: str) -> None:
        self.win.open_task(task_id)

    @Slot(str, str)
    def open_project(self, config: str, task_id: str) -> None:
        """Another folder (on one of its chats): this window closes and opens there, asking first if tasks are running."""
        self.win.switch_project(config, task_id or None)

    @Slot()
    def open_folder(self) -> None:
        self.win.open_folder()

    @Slot(str, result=str)
    def folder_chats(self, config: str) -> str:
        """Another folder's recent chats, read from its database, each once."""
        from codedoctor.desktop.sidebar import RUNNING, other_project_tasks

        return json.dumps([{"id": c["id"], "title": c["title"], "open": c["open"], "running": task_status(c) in RUNNING}
                           for c in other_project_tasks(config, 30)], ensure_ascii=False)

    @Slot(str)
    def pin(self, chat_id: str) -> None:
        self.win.sidebar._toggle_pin(chat_id)
        self.win.web.push_side(force=True)

    @Slot(str, str)
    def rename(self, chat_id: str, name: str) -> None:
        from codedoctor.desktop import chat_tools

        sb = self.win.sidebar
        chat_tools.rename(sb.config_path or "", chat_id, name)
        sb.reload_names()
        self.win.web.push_side(force=True)

    @Slot(str)
    def hide_chat(self, chat_id: str) -> None:
        """从列表里收起: off the list, nothing deleted (Ctrl+K → 放回收起的聊天 shows it again)."""
        self.win.sidebar._put_away(chat_id)
        self.win.web.push_side(force=True)

    @Slot(str)
    def export_chat(self, chat_id: str) -> None:
        self.win.export_chat(chat_id)

    @Slot(str, result=str)
    def search(self, needle: str) -> str:
        """Chats that say this anywhere, in a question or an answer."""
        from codedoctor.desktop import chat_tools

        needle = needle.strip()
        if len(needle) < 2:
            return "[]"
        try:
            found = chat_tools.search_chats(self.win.d, needle)
        except Exception:  # the list's own filter still works
            found = []
        return json.dumps(found, ensure_ascii=False)

    @Slot()
    def palette(self) -> None:
        self.win.open_palette()

    # --- 插件 ----------------------------------------------------------------------------------------------------------

    @Slot(result=str)
    def plugins(self) -> str:
        """What is known now; CodeTools lists its plugins in a moment (Python has to start), then plugins_ready."""
        page = self.win.plugins_page
        if not getattr(self, "_plugins_hooked", False):
            self._plugins_hooked = True
            self._plugins_done = False

            def ready(found):
                self._plugins_done = True
                self.plugins_ready.emit(json.dumps(plugins_json(found, True), ensure_ascii=False))
            page.ready.connect(ready)
        from codedoctor.desktop import i18n

        if page.plugins is None or getattr(page, "lang", None) != i18n.language():
            self._plugins_done = False
            page.load()  # not read yet, or read in another language
        return json.dumps(plugins_json(page.plugins, self._plugins_done), ensure_ascii=False)

    @Slot(str, str)
    def open_plugin(self, tool: str, plugin: str) -> None:
        """A big tool's own window, or one of CodeTools' small plugins in CodeTools."""
        from codedoctor import makers

        makers.open_app(tool, plugin)

    # --- 自制插件 (codedoctor/user_plugins.py) ----------------------------------------------------------------------------

    def _plugin_chat(self, shown_text: str, context: str, draft) -> str:
        """A chat with @CodeTools that works in the plugin's own draft folder. The home box's own words are kept."""
        box = self.win.home.composer
        before = box.edit.toPlainText()
        self.win.next_workdir = str(draft)
        try:
            answer = json.loads(self.send_now("home", f"@CodeTools {shown_text}{HIDDEN}{context}"))
        finally:
            self.win.next_workdir = None
            if before and not box.edit.toPlainText():
                box.edit.setPlainText(before)
        return json.dumps(answer, ensure_ascii=False)

    @Slot(str, result=str)
    def plugin_make(self, words: str) -> str:
        """自制插件: the user said in their own words what the plugin should do; the team writes it, tries it, and it waits for 装上."""
        from codedoctor import user_plugins

        words = words.strip()
        if not words:
            return json.dumps({"ok": False, "why": _t("先说说这个插件要做什么。")}, ensure_ascii=False)
        user_plugins.ensure()
        return self._plugin_chat(_t("自制插件：") + words, plugin_brief(False), user_plugins.new_draft())

    @Slot(str, str, result=str)
    def plugin_change(self, file: str, words: str) -> str:
        """改一下: the installed file is copied into a new draft folder, and the team changes it there."""
        import shutil

        from codedoctor import user_plugins

        src = Path(file)
        words = words.strip()
        if not words:
            return json.dumps({"ok": False, "why": _t("先说说要怎么改。")}, ensure_ascii=False)
        if src.parent.resolve() != user_plugins.folder().resolve() or not src.is_file():
            return json.dumps({"ok": False, "why": _t("没有找到这个插件的文件。")}, ensure_ascii=False)
        draft = user_plugins.new_draft()
        shutil.copyfile(src, draft / "plugin.py")
        return self._plugin_chat(_t("改一下我的插件 {0}：").replace("{0}", src.stem) + words, plugin_brief(True), draft)

    def _plugins_again(self) -> None:
        page = self.win.plugins_page
        self._plugins_done = False
        page.plugins = None
        page.load()

    @Slot(str, result=str)
    def plugin_install(self, pid: str) -> str:
        """装上: the user's own click, the only way a plugin joins the list."""
        from codedoctor import user_plugins

        try:
            user_plugins.install(pid)
        except (OSError, ValueError) as e:
            return json.dumps({"ok": False, "why": _t("没有装上：") + str(e)}, ensure_ascii=False)
        self._plugins_again()
        return json.dumps({"ok": True}, ensure_ascii=False)

    @Slot(str, result=str)
    def plugin_discard(self, pid: str) -> str:
        from codedoctor import user_plugins

        return json.dumps({"ok": user_plugins.discard(pid)}, ensure_ascii=False)

    @Slot(str, result=str)
    def plugin_remove(self, file: str) -> str:
        """删掉: moved into .removed in the plugin folder, not deleted."""
        from codedoctor import user_plugins

        try:
            user_plugins.remove(file)
        except (OSError, ValueError) as e:
            return json.dumps({"ok": False, "why": str(e)}, ensure_ascii=False)
        self._plugins_again()
        return json.dumps({"ok": True}, ensure_ascii=False)

    @Slot()
    def plugin_folder(self) -> None:
        """The plugin folder in the file manager, with _template.py and _README.md in it, for writing one by hand."""
        from PySide6.QtGui import QDesktopServices

        from codedoctor import user_plugins

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(user_plugins.ensure())))

    # --- 插件市场 (codedoctor/market.py): the network is read off the window's thread; the answer comes as market_said ----------

    def _market_job(self, kind: str, work) -> None:
        from codedoctor import market

        def run():
            try:
                said = {"kind": kind, "ok": True, **work()}
            except market.MarketError as e:
                said = {"kind": kind, "ok": False, "why": _t(str(e))}
            except Exception as e:  # noqa: BLE001 (said, never a silent page)
                said = {"kind": kind, "ok": False, "why": f"{type(e).__name__}: {e}"}
            self.market_said.emit(json.dumps(said, ensure_ascii=False))
        threading.Thread(target=run, daemon=True).start()

    @Slot()
    def market(self) -> None:
        """The market's list (index.json at the market's address), with what is installed and what has a newer version."""
        from codedoctor import market

        self._market_job("list", market.fetch)

    @Slot(str)
    def market_stage(self, pid: str) -> None:
        """安装 pressed: the file is downloaded and its sha256 checked; the page then shows what it may do, and its code."""
        from codedoctor import market

        self._market_job("staged", lambda: {"id": pid, **market.stage(pid)})

    @Slot(str, result=str)
    def market_install(self, pid: str) -> str:
        """装上 after the user saw it: the only way a market plugin joins their plugins."""
        from codedoctor import market

        try:
            market.install(pid)
        except (market.MarketError, OSError, ValueError) as e:
            return json.dumps({"ok": False, "why": _t(str(e))}, ensure_ascii=False)
        self._plugins_again()
        return json.dumps({"ok": True}, ensure_ascii=False)

    @Slot(str)
    def market_forget(self, pid: str) -> None:
        from codedoctor import market

        market.forget(pid)

    @Slot(str, result=str)
    def market_set_url(self, address: str) -> str:
        from codedoctor import market

        try:
            return json.dumps({"ok": True, "url": market.set_url(address)}, ensure_ascii=False)
        except (market.MarketError, OSError) as e:
            return json.dumps({"ok": False, "why": _t(str(e))}, ensure_ascii=False)

    @Slot(result=str)
    def market_url(self) -> str:
        from codedoctor import market

        return json.dumps({"url": market.url(), "default": market.DEFAULT_URL}, ensure_ascii=False)

    @Slot()
    def market_help(self) -> None:
        """如何制作插件: the developers' page on Lumen's site, in the user's browser."""
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl("https://lumenai.ca/developers.html"))

    @Slot()
    def plugins_reload(self) -> None:
        """再读一遍: a file dropped into the folder by hand appears without restarting Lumen."""
        self._plugins_again()

    # --- 设置 (web_settings.py) -------------------------------------------------------------------------------------------

    @Slot(result=str)
    def settings(self) -> str:
        from codedoctor.desktop import web_settings

        return json.dumps(web_settings.state(self.win), ensure_ascii=False)

    @Slot(str, result=str)
    def settings_form(self, endpoint_id: str) -> str:
        from codedoctor.desktop import web_settings

        return json.dumps(web_settings.form(self.win, endpoint_id), ensure_ascii=False)

    @Slot(str, str, result=str)
    def settings_act(self, action: str, data: str) -> str:
        """One change; a key typed for a service arrives here and stays in this process (never sent back, never logged)."""
        from codedoctor.desktop import web_settings

        return json.dumps(web_settings.act(self.win, action, json.loads(data or "{}")), ensure_ascii=False)

    @Slot(result=str)
    def settings_save(self) -> str:
        from codedoctor.desktop import web_settings

        return json.dumps(web_settings.save(self.win), ensure_ascii=False)

    @Slot(result=str)
    def settings_revert(self) -> str:
        from codedoctor.desktop import web_settings

        return json.dumps(web_settings.revert(self.win), ensure_ascii=False)

    @Slot(str, str, str)
    def settings_probe(self, what: str, data: str, token: str) -> None:
        from codedoctor.desktop import web_settings

        def done(result: dict) -> None:
            try:
                self.probed.emit(json.dumps({"token": token, **result}, ensure_ascii=False))
            except RuntimeError:  # the window closed meanwhile
                pass
        web_settings.probe(self.win, what, json.loads(data or "{}"), done)

    @Slot(str, str, result=str)
    def knowledge(self, tab: str, needle: str) -> str:
        from codedoctor.desktop import web_settings

        return json.dumps(web_settings.knowledge(self.win, tab, needle), ensure_ascii=False)

    @Slot(str, result=str)
    def book(self, lang: str) -> str:
        from codedoctor.desktop import web_settings

        return json.dumps(web_settings.book(lang), ensure_ascii=False)

    @Slot(str)
    def settings_section(self, key: str) -> None:
        """The section shown, remembered for the next 设置."""
        self.win.web.last = {**self.win.web.last, "section": key}
        self.win.settings_section = key

    @Slot()
    def restart(self) -> None:
        self.win.restart()

    @Slot()
    def replay_welcome(self) -> None:
        self.win._show_welcome()

    # --- the browser on the right: its frame is the page's, its pages Chromium's ----------------------------------------------

    @Slot(result=str)
    def browser_state(self) -> str:
        self.win.browser.ensure()
        return json.dumps(self.win.browser.as_json(), ensure_ascii=False)

    @Slot(str)
    def browser_go(self, text: str) -> None:
        if text.strip():
            self.win.browser.go(text)

    @Slot(str)
    def browser_act(self, what: str) -> None:
        """back, forward, reload, stop, new, reopen, star, to_chat, ray_close, ray_chat."""
        b = self.win.browser
        if what in ("back", "forward", "reload", "stop"):
            b._act(what)
        elif what == "new":
            b.add_tab()
        elif what == "reopen":
            b.reopen_tab()
        elif what == "star":
            b._toggle_star()
        elif what == "to_chat":
            b._to_chat()
        elif what == "ray_close":
            b.panel._close()
        elif what == "ray_chat" and b.panel.task:
            self.win.open_task(b.panel.task)

    @Slot(int)
    def browser_tab(self, index: int) -> None:
        self.win.browser.select_tab(index)

    @Slot(int)
    def browser_close(self, index: int) -> None:
        b = self.win.browser
        if 0 <= index < len(b.views):
            b.close_tab(index)

    @Slot(result=str)
    def browser_marks(self) -> str:
        from codedoctor.desktop import chat_tools

        return json.dumps(chat_tools.bookmarks()[:60], ensure_ascii=False)

    # --- the terminal on the right (web_dock.py) --------------------------------------------------------------------------

    @Slot(result=str)
    def term_state(self) -> str:
        return json.dumps(self.win.dock.term_state(), ensure_ascii=False)

    @Slot(str)
    def term_input(self, data: str) -> None:
        self.win.dock.type(data)

    @Slot(int, int)
    def term_resize(self, cols: int, rows: int) -> None:
        self.win.dock.resize(cols, rows)

    @Slot()
    def term_interrupt(self) -> None:
        self.win.dock.interrupt()

    @Slot(str)
    def term_to_chat(self, text: str) -> None:
        """Right click in the terminal: what was selected, or the last screenful, into the message box."""
        self.win.put_in_box(f"```\n{text}\n```")

    # --- room for what stays Qt ----------------------------------------------------------------------------------------

    @Slot(str, float, float, float, float)
    def slot(self, name: str, x: float, y: float, w: float, h: float) -> None:
        """Where the page left room for a Qt part ("page" or "tool"); zero size: it is not shown."""
        self.win.web.place(name, (x, y, w, h))

    @Slot()
    def close_tool(self) -> None:
        self.win.close_tool()

    @Slot(str)
    def pick_tool(self, key: str) -> None:
        self.win.pick_tool(key)

    @Slot(result=str)
    def asks_now(self) -> str:
        return json.dumps(asks_json(self.win), ensure_ascii=False)

    @Slot(str, bool)
    def decide_ask(self, action_id: str, approve: bool) -> None:
        """The long approve / refuse button: one action waiting for the user (the gate's record), decided here and nowhere else."""
        try:
            self.win.d.s.computer.user_decides(action_id, bool(approve), "decided in the Lumen window")
        except PermissionError:
            pass  # already decided, timed out or stopped meanwhile
        self.win.web.push_asks()

    @Slot(str, str, result=str)
    def answer_ask(self, qid: str, answers: str) -> str:
        """The question panel's answers go straight back to the agent that asked."""
        from codedoctor.agents import ask_user

        given = json.loads(answers or "[]")
        services = self.win.d.s
        source = ask_user.follow_up_task(services, qid)
        if source is not None:
            a = given[0] if given else {}
            words = [str(c) for c in (a.get("choices") or [])]
            other = str(a.get("other") or "").strip()
            if other:
                words.append(other)
            if words and not a.get("skipped") and words != [_t("先不做了")]:
                row = orch.task_row(services, source)
                if row is None:
                    return json.dumps({"ok": False, "why": _t("任务不存在。")}, ensure_ascii=False)
                c = self._composer("chat" if self.win._in_chat() else "home")
                if not c.model_choice:
                    return json.dumps({"ok": False, "why": _t("先在输入框右下角选一个模型。")}, ensure_ascii=False)
                options = c.options()
                options.pop("tools", None)  # The active chat's attachments and tool picks belong to its own draft.
                options["chat_of"] = orch.body_of(row).get("chat_of") or source
                self.win.submit("；".join(words), c.mode_agent(), options)
                if not self.win.last_submit_ok:
                    return json.dumps({"ok": False, "why": _t("提交失败")}, ensure_ascii=False)
        ask_user.answer(services, qid, given)
        ask_user.take_follow_up(services, qid)
        self.win.web.push_asks()
        return '{"ok":true}'

    @Slot(str, bool)
    def fold_turn(self, turn_id: str, folded: bool) -> None:
        """省略 / 展开过程 on one turn: kept for good, so it is the same after another chat or a restart."""
        from codedoctor.desktop import prefs as ui_prefs

        ui = ui_prefs.load()
        folds = dict(ui.get("fold_turns") or {})
        folds.pop(turn_id, None)
        folds[turn_id] = bool(folded)
        ui["fold_turns"] = dict(list(folds.items())[-2000:])
        ui_prefs.save(ui)

    @Slot(str, bool)
    def find(self, text: str, back: bool) -> None:
        self.win.web.find(text, back)

    @Slot()
    def back(self) -> None:
        """返回 above a Qt page (详细): to the chat it belongs to, else the new chat."""
        tid = self.win.task_view.task_id
        if tid and self.win.web.last.get("key") == "details":
            self.win.open_task(tid)
        else:
            self.win.navigate("home")

    # --- elsewhere in the window -------------------------------------------------------------------------------------

    @Slot(str)
    def details(self, task_id: str) -> None:
        """The full investigation view (claims, anomalies, changes, computer actions): the Qt page, as before."""
        self.win.open_details(task_id)

    @Slot(str)
    def open_link(self, url: str) -> None:
        self.win.open_link(url)

    def _made_file(self, path: str) -> Path | None:
        """A file the chat shows as made by a generation service: one inside the open project (the page only names
        those, but a path from the page is still checked)."""
        try:
            p = Path(path).resolve()
            root = Path(self.win.cfg.root).resolve()
        except (OSError, ValueError):
            return None
        return p if p.is_file() and p.is_relative_to(root) else None

    @Slot(str)
    def reveal_file(self, path: str) -> None:
        """The file selected in its folder (Explorer)."""
        import subprocess
        import sys

        p = self._made_file(path)
        if p is None:
            return
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(p)])
        elif sys.platform == "darwin":
            from codedoctor.desktop import macdesk

            macdesk.show_in_finder(p)
        else:
            from PySide6.QtGui import QDesktopServices

            from codedoctor.desktop import linuxdesk

            if not (linuxdesk.LINUX and linuxdesk.show_in_folder(p)):
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent)))

    @Slot(str)
    def open_file(self, path: str) -> None:
        """The file in the program Windows opens it with (the user's own player or viewer)."""
        from PySide6.QtGui import QDesktopServices

        p = self._made_file(path)
        if p is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    # --- the picture editor (web/src/ImageEditor.jsx) ------------------------------------------------------------------

    EDIT_MAX_BYTES = 60 * 1024 * 1024

    @Slot(str, result=str)
    def image_data(self, path: str) -> str:
        """A picture the chat shows, as data the editor's canvas can read and save (a file:// picture would taint it)."""
        import base64
        import mimetypes

        p = self._made_file(path)
        if p is None:
            return json.dumps({"ok": False, "why": _t("这张图片不在项目里了。")}, ensure_ascii=False)
        if p.stat().st_size > self.EDIT_MAX_BYTES:
            return json.dumps({"ok": False, "why": _t("这张图片太大，窗口里编辑不了。")}, ensure_ascii=False)
        mime = mimetypes.guess_type(p.name)[0] or "image/png"
        return json.dumps({"ok": True, "data": f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode("ascii")})

    @Slot(str, str, str, result=str)
    def save_image(self, task_id: str, path: str, data: str) -> str:
        """The edited picture as a new file beside the original, which is never overwritten: name-edited.png, then
        name-edited-2.png ... It is noted like a generated file, so it shows in the chat under the same answer."""
        import base64
        import re

        p = self._made_file(path)
        head, _, body = data.partition(",")
        kind = re.fullmatch(r"data:image/(png|jpeg);base64", head)
        if p is None or kind is None:
            return json.dumps({"ok": False, "why": _t("没能保存。")}, ensure_ascii=False)
        ext = ".jpg" if kind.group(1) == "jpeg" else ".png"
        stem = re.sub(r"-edited(-\d+)?$", "", p.stem)
        n, target = 1, p.with_name(f"{stem}-edited{ext}")
        while target.exists():
            n += 1
            target = p.with_name(f"{stem}-edited-{n}{ext}")
        try:
            raw = base64.b64decode(body, validate=True)
            target.write_bytes(raw)
        except (ValueError, OSError) as e:
            return json.dumps({"ok": False, "why": _t("没能保存：{0}").replace("{0}", str(e)[:200])}, ensure_ascii=False)
        root = Path(self.win.cfg.root).resolve()
        daemon = self.win.d
        task = task_id if task_id and orch.task_row(daemon.s, task_id) else None
        daemon.s.journal.append("user", "state_change", {
            "state": "generated", "kind": "image", "file": target.relative_to(root).as_posix(), "path": str(target),
            "mime": "image/jpeg" if ext == ".jpg" else "image/png", "size": len(raw), "service": "", "edited_from": p.name,
            "preview": str(target), "poster": None}, task_id=task)
        self.changed.emit("{}")  # the chat shows it under the same answer
        return json.dumps({"ok": True, "name": target.name, "path": str(target)}, ensure_ascii=False)

    @Slot(str, result=bool)
    def copy_image(self, data: str) -> bool:
        """The edited picture on the clipboard, to paste anywhere."""
        import base64

        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QApplication

        head, _, body = data.partition(",")
        if not head.startswith("data:image/"):
            return False
        img = QImage()
        if not img.loadFromData(base64.b64decode(body)):
            return False
        QApplication.clipboard().setImage(img)
        return True

    @Slot(str)
    def copy(self, text: str) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(text)

    # --- voice -------------------------------------------------------------------------------------------------------

    @Slot(result=bool)
    def voice_start(self) -> bool:
        from codedoctor.desktop import voice

        if not voice.available():
            return False
        old, self.recorder = self.recorder, None
        if old is not None:  # one still recording would keep the microphone
            old.stop()
        rec = self.recorder = voice.Recorder()
        rec.failed.connect(lambda why: self.heard.emit(json.dumps(
            {"error": _t("没有找到麦克风，或者它被别的程序占用了。") if why == "no_mic" else _t(str(why))}, ensure_ascii=False)))
        rec.start()
        voice.warm()
        return True

    @Slot(str)
    def voice_stop(self, language: str) -> None:
        from codedoctor.desktop import voice

        rec, self.recorder = self.recorder, None
        if rec is None:
            return
        pcm = rec.stop()

        def work():
            try:
                text = voice.transcribe(pcm, language or "zh")
                self.heard.emit(json.dumps({"text": text}, ensure_ascii=False))
            except Exception as e:
                self.heard.emit(json.dumps({"error": _t(str(e))}, ensure_ascii=False))
        threading.Thread(target=work, daemon=True, name="voice-text").start()

    @Slot()
    def voice_cancel(self) -> None:
        rec, self.recorder = self.recorder, None
        if rec is not None:
            rec.stop()


# The parts over the page are windows of their own, for a tool's window can only be laid into such a one. A Mac's tool lies over
# Lumen's window instead (macglue.py), and there each of these, and every widget around them, would keep pictures as big as the
# whole window: 200 MB for nothing.
OWN_WINDOWS = sys.platform != "darwin"


class WebChat(QWidget):
    """The page and its bridge. show / show_home / show_chat tell the page what to draw; the Qt parts that stay lie over it
    (adopt, place)."""

    def __init__(self, win):
        super().__init__()
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.win = win
        self.setAttribute(Qt.WA_NativeWindow, OWN_WINDOWS)
        self.view = QWebEngineView(self)
        s = self.view.settings()
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        self.bridge = Bridge(win)
        self.channel = QWebChannel(self)
        self.channel.registerObject("lumen", self.bridge)
        self.view.page().setWebChannel(self.channel)
        self.view.page().setBackgroundColor(paper(win.ui))  # nothing white flashes before the page draws in the dark mode
        self.view.setContextMenuPolicy(Qt.NoContextMenu)  # the page has its own menus; 重新加载/查看源代码 are not for users
        self.view.load(QUrl.fromLocalFile(str(DIST / "index.html")))
        self.last: dict = {"page": "home"}
        self.view.loadFinished.connect(lambda _ok: self.bridge.show.emit(json.dumps(self.last)))
        # A white flash with everything gone, then back (the user, 2026-11-14): the page's renderer process dying is that. It
        # is written to flash.log and the page loaded again at once, instead of staying white; a page that starts loading
        # again by itself is written down too.
        self.view.page().renderProcessTerminated.connect(self._renderer_died)
        self.view.loadStarted.connect(lambda: flash_log("page", "loadStarted", (0, 0, 0, 0), (0, 0, 0, 0)))
        self.parts: dict[str, QWidget] = {}
        self.rects: dict[str, tuple] = {}
        self._side = ""
        self._tool_on = False
        self.bridge.asks_poke.connect(self.push_asks)  # emitted from the thread that asks, handled on this one
        self._tools: list = []
        self._tool_key = ""

    # --- the Qt parts over the page ----------------------------------------------------------------------------------

    def adopt(self, page: QWidget, tool: QWidget, browser: QWidget | None = None) -> None:
        """The stack of Qt pages (shown where the page leaves room for it), the @ tool's window (above the chat) and the
        browser's pages (in the panel on the right)."""
        self.parts = {"page": page, "tool": tool}
        tool.frameless = True  # its row, its word while it starts and any error are the page's (Chat.jsx ToolArea)
        tool.changed.connect(self._tool_changed)
        if browser is not None:
            self.parts["browser"] = browser
            browser.go_frameless()
            browser.changed.connect(self._browser_changed)
        for w in self.parts.values():
            w.setParent(self)
            w.setAttribute(Qt.WA_NativeWindow, OWN_WINDOWS)  # native from the start: a native child made later remakes its parents' windows
            w.setAutoFillBackground(True)  # opaque: nothing of the page under it shows through
            pal = w.palette()
            pal.setColor(w.backgroundRole(), paper(self.win.ui))
            w.setPalette(pal)
            w.hide()

    def place(self, name: str, rect: tuple) -> None:
        self.rects[name] = rect
        self._apply(name)

    def _wanted(self, name: str) -> bool:
        if name == "browser":  # while the panel shows the browser its native view stays: the start page is drawn by it too
            return "browser" in getattr(self.win.dock, "open", []) and self.win.browser.current() is not None
        if name == "tool":
            return self._tool_on and self.win.tool_view.ready()
        return self.last.get("page") == "native" if name == "page" else self._tool_on

    def _apply(self, name: str) -> None:
        w = self.parts.get(name)
        if w is None:
            return
        x, y, width, height = self.rects.get(name, (0, 0, 0, 0))
        if not self._wanted(name) or width < 2 or height < 2:
            if w.isVisible():
                self._hide_later(name, w)  # a hide that a show follows at once is not done (each one repaints the window)
            return
        self._cancel_hide(name)
        # Only what changed is touched. These parts are native windows lying over the page's own: moving, showing or raising one
        # that is already there repaints the whole window, which was the flashing white screen (the panel's rect is asked
        # again every 0.8 s by push_side).
        geo = (round(x), round(y), round(width), round(height))
        before = (w.x(), w.y(), w.width(), w.height())
        if before != geo:
            flash_log(name, "setGeometry", before, geo)
            w.setGeometry(*geo)
        if not w.isVisible():
            flash_log(name, "show", before, geo)
            w.show()
            w.raise_()

    def _hide_later(self, name: str, w) -> None:
        from PySide6.QtCore import QTimer

        timers = self.__dict__.setdefault("_hiding", {})
        if name in timers:
            return
        timer = QTimer(self)
        timer.setSingleShot(True)

        def hide() -> None:
            if timers.get(name) is timer:  # a newer timer of this part is not removed by an older one
                timers.pop(name, None)
            if w.isVisible() and not self._wanted(name):
                why = f"hide rect={tuple(round(v) for v in self.rects.get(name, (0, 0, 0, 0)))}"
                if name == "tool":  # why the tool's window went: the pane closed, its program ended, or the page gave no room
                    tv = self.win.tool_view
                    why += f" pane={self._tool_on} state={tv.info.get('state')} current={tv.current}"
                flash_log(name, why, (w.x(), w.y(), w.width(), w.height()), (0, 0, 0, 0))
                w.hide()
        timer.timeout.connect(hide)
        timers[name] = timer
        timer.start(250)

    def _cancel_hide(self, name: str) -> None:
        timer = self.__dict__.get("_hiding", {}).pop(name, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.view.setGeometry(self.rect())

    def _renderer_died(self, status, code) -> None:
        """The page's renderer process ended (it is a separate Chromium process): written down, and the page comes back."""
        flash_log("page", f"renderer-ended status={int(getattr(status, 'value', status))} code={code}", (0, 0, 0, 0), (0, 0, 0, 0))
        QTimer.singleShot(300, lambda: self.view.load(QUrl.fromLocalFile(str(DIST / "index.html"))))

    def changeEvent(self, e):
        super().changeEvent(e)
        from PySide6.QtCore import QEvent

        if e.type() in (QEvent.WindowStateChange, QEvent.ActivationChange):  # with the page's own events, a flash can be placed
            flash_log("window", "state" if e.type() == QEvent.WindowStateChange else "activation", (0, 0, 0, 0), (0, 0, 0, 0))

    # --- what the page draws -----------------------------------------------------------------------------------------

    def show_view(self, view: dict) -> None:
        self.last = view
        self._apply("page")
        self.bridge.show.emit(json.dumps(view, ensure_ascii=False))
        self.push_side()

    def show_home(self) -> None:
        self.show_view({"page": "home"})

    def show_chat(self, task_id: str) -> None:
        chat = self.win.task_view.chat_id
        if getattr(self, "_box_chat", None) not in (None, chat):  # another conversation: its box starts empty
            self.win.task_view.composer.drop_draft()
        self._box_chat = chat
        self.show_view({"page": "chat", "task_id": task_id})

    def show_native(self, key: str, **more) -> None:
        """A page still drawn by Qt, beside the sidebar."""
        self.show_view({"page": "native", "key": key, **more})

    def set_tool(self, on: bool, name: str = "", tools: list | None = None, current: str = "") -> None:
        self._tool_on = on
        self._tools, self._tool_key = tools or [], current
        self._apply("tool")
        info = self.win.tool_view.info if on else {}
        self.bridge.tool.emit(json.dumps({"on": on, "name": name, "tools": tools or [], "current": current, "ask": _t(info.get("ask", "")), "state": info.get("state", ""),
                                          "why": _t(info.get("why", ""))}, ensure_ascii=False))

    def push_asks(self) -> None:
        text = json.dumps(asks_json(self.win), ensure_ascii=False)
        if text != getattr(self, "_asks_last", ""):
            self._asks_last = text
            self.bridge.asks.emit(text)

    def _browser_changed(self) -> None:
        self._apply("browser")
        text = json.dumps(self.win.browser.as_json(), ensure_ascii=False)
        if text != getattr(self, "_browser_last", ""):
            self._browser_last = text
            self.bridge.browser.emit(text)

    def _tool_changed(self) -> None:
        if self._tool_on:
            self.set_tool(True, self.win.tool_view.info.get("name", ""), self._tools, self._tool_key)

    def push_side(self, force: bool = False) -> None:
        """The sidebar again, when anything in it changed (the window refreshes every 0.8 s); the panel on the right with it."""
        self._apply("browser")
        try:
            text = json.dumps(side_json(self.win), ensure_ascii=False)
        except Exception:  # never stops the refresh; the list stays as it was
            return
        if force or text != self._side:
            self._side = text
            self.bridge.side.emit(text)

    def push_prefs(self) -> None:
        self.view.page().setBackgroundColor(paper(self.win.ui))
        if sys.platform == "darwin":
            from codedoctor.desktop import macdesk

            macdesk.paper(self.win, self.win.ui)
        for part in self.parts.values():
            pal = part.palette()
            pal.setColor(part.backgroundRole(), paper(self.win.ui))
            part.setPalette(pal)
        self.bridge.prefs.emit(json.dumps(prefs_json(self.win.ui), ensure_ascii=False))

    def command(self, do: str) -> None:
        self.bridge.command.emit(json.dumps({"do": do}))

    def find(self, text: str, back: bool) -> None:
        from PySide6.QtWebEngineCore import QWebEnginePage

        def done(result):
            self.bridge.found.emit(json.dumps({"count": result.numberOfMatches(), "at": result.activeMatch()}))
        flags = QWebEnginePage.FindFlag.FindBackward if back else QWebEnginePage.FindFlag(0)
        self.view.page().findText(text, flags, done)


_flash_lines = 0


def flash_log(part: str, action: str, old: tuple, new: tuple) -> None:
    """One line in flash.log (next to the user's settings, CODEDOCTOR_HOME) for every time a native part over the page is shown,
    hidden or moved, and who asked - so a flash can be traced to its cause. At most about 2000 lines are kept."""
    global _flash_lines
    import traceback
    from datetime import datetime

    from codedoctor.desktop import prefs

    try:
        path = prefs._path().with_name("flash.log")
        who = " < ".join(f"{f.name}:{f.lineno}" for f in reversed(traceback.extract_stack(limit=5)[:-2][-2:]))
        line = f"{datetime.now().strftime('%H:%M:%S.%f')[:-3]} {part} {action} {tuple(old)} -> {tuple(new)} by {who}\n"
        with path.open("a", encoding="utf-8") as f:
            f.write(line)
        _flash_lines += 1
        if _flash_lines % 200 == 1:  # also the first write of a run: the file of an earlier run is cut too
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
            if len(lines) > 2000:
                path.write_text("".join(lines[-1500:]), encoding="utf-8")
    except OSError:
        pass  # a log must never be the reason for a problem


def Qt_white():
    from PySide6.QtGui import QColor

    return QColor("#ffffff")


def paper(ui: dict):
    """The page's own white, or its dark (styles.css --paper)."""
    from PySide6.QtGui import QColor

    return QColor("#1c1c1f" if ui.get("mode") == "dark" else "#ffffff")


def available() -> bool:
    return (DIST / "index.html").is_file()


def enabled(ui: dict) -> bool:
    """The React window, whenever it is built (npm run build in web/). The light Lumen has no Chromium to draw it with (light.py)."""
    from codedoctor import light

    return available() and not light.ON
