"""Changing code: exact-match edits and new files inside the project (ADR 0016).

Offered only when the project allows write_files, and only to the roles that do the work (worker, investigator,
general); guardians and heads never edit. Every change is recorded as evidence - the unified diff plus the changed
lines as they now read - so a guardian can review exactly what changed and re-run the tests against it.
An edit must name text that occurs exactly once (or say replace_all): a stale or ambiguous edit is refused instead
of landing in the wrong place, which also makes two workers editing one file safe.
"""

from __future__ import annotations

import difflib
import threading

from codedoctor.agents.tools import (DEFAULT_TOOLS, SKIP_DIRS, TOOLS, Tool, ToolContext, ToolResult, _code_class, _err, _obj,
                                     _safe_path, root_of)

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock(path) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(str(path).lower(), threading.Lock())


def _allowed(ctx: ToolContext) -> str | None:
    if not ctx.services.config.permissions.write_files:
        return "changing files is disabled in this project's permissions (write_files = false)"
    return None


def _squad_role(ctx: ToolContext) -> str | None:
    from codedoctor.agents import orchestration as orch

    return orch.body_of(orch.task_row(ctx.services, ctx.task_id) or {}).get("squad")


def _origin(ctx: ToolContext, root_task: str, test: str) -> str:
    """'  [failed on the original code: found a bug]' / '  [passed on the original code: old behaviour]' for a test
    written in a squad investigation (its original copy exists); nothing otherwise. One run per test file."""
    from codedoctor.agents import squad

    path = test.split("::", 1)[0]
    if not squad.original_dir(ctx.services, root_task).exists():
        return ""
    seen = ctx.services.__dict__.setdefault("_on_original", {})
    if (root_task, path) not in seen:
        seen[(root_task, path)] = squad.passes_on_original(ctx.services, root_task, path)
    on_original = seen[(root_task, path)]
    if on_original is None:
        return ""
    return "  [passed on the original code: old behaviour]" if on_original else "  [failed on the original code: found a bug]"


def _scout_refuses(ctx: ToolContext, rel: str) -> str | None:
    from codedoctor.agents.ownership import is_test

    if _squad_role(ctx) == "scout" and not is_test(rel):
        return (f"{rel} is not a test file: a scout writes tests only (tests/...), the fixers change the code. Put "
                "your check in a test file.")
    return None


def _tests_after(ctx: ToolContext, rel: str = "", old: str | None = None, new: str = "",
                 undoable: bool = True) -> tuple[str, list[str]]:
    """Live supervision: the system runs the project's tests after the change and reports new failures at once.
    The change is remembered with what broke right after it, so the system can undo it if nobody repairs it."""
    from codedoctor.agents import orchestration as orch, testrun

    if not testrun.command(ctx.services):
        return "", []
    root_task = orch.root_of(ctx.services, ctx.task_id)
    before = testrun.last(ctx.services, ctx.root)  # the run just before this change (anyone's)
    change = testrun.check(ctx.services, root_task, ctx.agent_id, root=ctx.root)
    # Tests written in this investigation are not in the baseline, so breaking one was not a "regression". A real
    # run: a fixer added the duplicate-borrow guard, a contradictory scout test then failed, and it deleted the guard
    # again - flipping the scout test that confirmed the fix back to failing. Say it the moment it happens.
    flipped = sorted({f for f in change.result.failed if before and f in before.passed} - change.regressions)
    flip_note = ""
    if flipped and rel:
        fixed = sorted(f for f in change.result.passed if before and f in before.failed)
        # 20 agents wrote two scout tests that borrow one book over and over; both looked as valid as the one that
        # found the double-borrow bug. Whether a test failed on the ORIGINAL code tells them apart.
        flip_note = ("\n\nBROKEN JUST NOW - these passed in the run right before this change and fail after it:\n- "
                     + "\n- ".join(f + _origin(ctx, root_task, f) for f in flipped[:12]))
        if fixed:
            flip_note += "\nThis change made these pass:\n- " + "\n- ".join(f + _origin(ctx, root_task, f) for f in fixed[:8])
        flip_note += ("\nThe two groups may contradict each other: the README and the task decide which is right. A test "
                      "that FAILED on the original code found a bug; one that PASSED there only describes the old "
                      "behaviour, which may be the very bug - unless the README backs it, the bug-finding test wins. Do "
                      "not satisfy one test by undoing a fix another test confirms; if a test is wrong, say so in one "
                      "line instead of changing code for it.")
    workdir = orch.body_of(orch.task_row(ctx.services, root_task) or {}).get("workdir")
    if rel and undoable and (not ctx.root or ctx.root == workdir):
        testrun.note_edit(ctx.services, root_task, ctx.task_id, ctx.agent_id, rel, old, new, change.regressions)
    res = change.result
    found = ""
    if rel and _squad_role(ctx) == "scout":
        from codedoctor.agents import squad

        failing = {f for f in change.open if f.split("::", 1)[0] == rel}
        warned = ctx.services.__dict__.setdefault("_scout_warned", set())
        if not failing and rel not in warned and squad.passes_on_original(ctx.services, root_task, rel):
            warned.add(rel)
            found = (f"\n\nSCOUT: {rel} passes even on the ORIGINAL code, from before anyone changed anything - so it "
                     "does not reproduce a bug. If your scenario is one of the complaints in the task, your test misses "
                     "it: reproduce exactly what the user reported (the same steps and values, and check the state "
                     "after, e.g. the second booking/borrow/charge really refused, counts and balances unchanged) with "
                     "edit_file. If the scenario is a rule that already held, keep the test and go on.")
        if failing:
            told = squad.scout_found(ctx.services, root_task, ctx.task_id, rel, failing, testrun.why_failed(res.output, 12))
            found = (f"\n\nSCOUT: your test fails, so it found a bug (or the test is wrong - check it against the spec). "
                     f"The system handed it to {told} fixer(s) now. Do not change it to pass; go on with your next scenario.")
    from codedoctor.agents import orchestration as orch

    base = testrun.baseline(ctx.services, orch.root_of(ctx.services, ctx.task_id), root=ctx.root)  # cached: taken before the first change
    testrun.journal_check(ctx.services, ctx.task_id, ctx.agent_id, change, base)
    mine = testrun.own_test_files(ctx.services, ctx.task_id)
    return "\n\n" + testrun.describe(change, mine) + flip_note + found, [res.evidence]


def _baseline_first(ctx: ToolContext) -> None:
    """Record the failures that existed before this investigation's first change (or that it had no tests yet)."""
    from codedoctor.agents import orchestration as orch, testrun

    testrun.start(ctx.services, orch.root_of(ctx.services, ctx.task_id), root=ctx.root)


def _foreign(ctx: ToolContext, rel: str) -> str:
    from codedoctor.agents.ownership import foreign_note

    return foreign_note(ctx.services, ctx.task_id, rel)


def _protected(rel: str) -> str | None:
    parts = rel.split("/")
    if any(part in SKIP_DIRS for part in parts[:-1]) or rel in (".", ""):
        return f"{rel} is inside {', '.join(p for p in parts if p in SKIP_DIRS) or 'the project root'}: not changed"
    return None


def _read(p, raw: bytes | None = None) -> tuple[str, str]:
    """A file's text and the encoding to write it back in: UTF-8 (a BOM stays as the first character), UTF-16 with a
    BOM, else GB18030 (Chinese Windows projects are often GBK, which it contains). Bytes GB18030 cannot read survive
    a round trip (surrogateescape), so an edit never corrupts the rest of the file."""
    raw = p.read_bytes() if raw is None else raw
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16"), "utf-16"
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("gb18030", errors="surrogateescape"), "gb18030"


def _write(p, text: str, encoding: str = "utf-8") -> bytes:
    from codedoctor.workspace import replace_bytes

    data = text.encode(encoding, errors="surrogateescape" if encoding == "gb18030" else "strict")
    replace_bytes(p, data)
    from codedoctor import engine_changes

    engine_changes.tool_wrote(p)  # journaled by this tool: an engine running meanwhile does not count it again
    return data


def _record_write(ctx: ToolContext, path: str, before: bytes | None, after: bytes, old: str, new: str) -> None:
    from codedoctor.engine_changes import _count

    added, removed = _count(old, new)
    ctx.services.journal.append(ctx.agent_id, "file_changed",
                                {"path": path, "kind": "created" if before is None else "modified",
                                 "added": added, "removed": removed, "owned": True,
                                 "before": ctx.services.blobs.put(before) if before is not None else None,
                                 "after": ctx.services.blobs.put(after)}, task_id=ctx.task_id)


def _lines_of(text: str) -> list[str]:
    return text.replace("\r\n", "\n").split("\n")


def _reindent(old: list[str], found: list[str], new: list[str]) -> list[str]:
    """`new` moved to the indentation the file has where `old` was found (old was written with another one)."""
    first = next((i for i, ln in enumerate(old) if ln.strip()), 0)
    was = old[first][: len(old[first]) - len(old[first].lstrip())]
    now = found[first][: len(found[first]) - len(found[first].lstrip())]
    return ["" if not ln.strip() else now + ln[len(was):] if ln.startswith(was) else ln for ln in new]


def _loose(text: str, old: str, new: str) -> tuple[str, str, str, str] | str | None:
    """`old` found by whole lines, ignoring trailing spaces, then indentation as well (a model often copies a line
    with its indentation off by a level, or tabs for spaces). Returns (after, how it matched, the file's own text that
    was replaced, what replaced it); a message when it matches in more than one place; None when it does not match."""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    o, n = _lines_of(old), _lines_of(new)
    if old.endswith("\n") and len(o) > 1:
        o = o[:-1]
        n = n[:-1] if new.endswith("\n") else n
    if new == "":
        n = []
    if not any(ln.strip() for ln in o):
        return None
    for how, key in (("ignoring trailing spaces", str.rstrip), ("ignoring indentation", str.strip)):
        want = [key(ln) for ln in o]
        hits = [i for i in range(len(lines) - len(o) + 1)
                if key(lines[i]) == want[0] and all(key(lines[i + j]) == want[j] for j in range(1, len(o)))]
        if len(hits) > 1:
            return f"the text to replace matches {len(hits)} places ({how}): include more surrounding lines so it is unique"
        if hits:
            i = hits[0]
            found = lines[i:i + len(o)]
            put = _reindent(o, found, n) if how == "ignoring indentation" else n
            return nl.join(lines[:i] + put + lines[i + len(o):]), how, nl.join(found), nl.join(put)
    return None


def _closest(text: str, old: str) -> str:
    """Where the file reads most like `old`, numbered, so the model can copy the exact text at once."""
    lines, o = text.splitlines(), [ln.strip() for ln in old.strip("\n").splitlines()]
    if not o or len(lines) > 20000 or len(o) > 80:
        return ""
    want, size = "\n".join(o), len(o)
    best, at = 0.0, 0
    for i in range(max(1, len(lines) - size + 1)):
        sm = difflib.SequenceMatcher(None, want, "\n".join(ln.strip() for ln in lines[i:i + size]), autojunk=False)
        if sm.real_quick_ratio() <= best or sm.quick_ratio() <= best:
            continue
        if (r := sm.ratio()) > best:
            best, at = r, i
    if best < 0.5:
        return ""
    lo, hi = max(0, at - 2), min(len(lines), at + size + 2)
    shown = "\n".join(f"{k + 1:>5}| {lines[k]}" for k in range(lo, hi))
    return (f"\nThe closest text in the file ({int(best * 100)}% alike, lines {at + 1}-{at + size}) reads now:\n{shown}\n"
            "Copy the exact text from here (without the line numbers).")


def _apply(text: str, old: str, new: str, replace_all: bool) -> tuple[str, str, str, str] | str:
    """One replacement on `text`: exact first (CRLF files take LF text), then by whole lines (_loose). Returns
    (after, how it matched or "", the text replaced, what replaced it), or the reason it cannot be applied."""
    tries = [(old, new)]
    if "\r\n" in text and "\r\n" not in old:  # read_file shows lines; a CRLF file needs CRLF to match
        tries.append(tuple(t.replace("\n", "\r\n") for t in (old, new)))
    for o, n in tries:
        count = text.count(o)
        if count == 1 or (count > 1 and replace_all):
            return (text.replace(o, n) if replace_all else text.replace(o, n, 1)), "", o, n
        if count > 1:
            return f"the text to replace occurs {count} times: include more surrounding lines so it is unique, or set replace_all"
    loose = _loose(text, old, new)
    if loose is None:
        return ("the text to replace does not occur in the file (it may have changed since you read it: copy the exact "
                "text, including indentation)" + _closest(text, old))
    return loose


def _record(ctx: ToolContext, rel: str, before: str, after: str, tool: str) -> tuple[str, list[str], str]:
    """Diff evidence plus an excerpt of the changed region as it now reads. Returns (summary, evidence, diff)."""
    diff = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), f"a/{rel}", f"b/{rel}", n=2))
    ev = [ctx.services.evidence.add_blob(diff.encode("utf-8"), "text/x-diff", source="tool",
                                         collected_by=f"tools.{tool}/0.1.0", agent_id=ctx.agent_id,
                                         data_class=_code_class(ctx))]
    new_lines = after.splitlines()
    first = next((i for i, (a, b) in enumerate(zip(before.splitlines(), new_lines)) if a != b),
                 min(len(before.splitlines()), len(new_lines)))
    if new_lines:
        start = max(1, first + 1 - 2)
        end = min(len(new_lines), start + max(4, after.count("\n") - before.count("\n") + 6))
        code_ev, _ = ctx.services.evidence.add_code_excerpt(root_of(ctx), rel, start, end,
                                                            agent_id=ctx.agent_id, data_class=_code_class(ctx))
        ev.append(code_ev)
    added = sum(1 for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---"))
    return f"changed {rel}: +{added} -{removed} lines", ev, diff


def edit_file(ctx: ToolContext, args: dict) -> ToolResult:
    if (why := _allowed(ctx)):
        return _err(why)
    p, rel = _safe_path(ctx, args["path"])
    if (why := _protected(rel)):
        return _err(why)
    if not p.is_file():
        return _err(f"{rel} is not a file (use create_file for a new one)")
    if (why := _scout_refuses(ctx, rel)):
        return _err(why)
    edits = args.get("edits") or ([{"old": args["old"], "new": args.get("new", ""), "replace_all": args.get("replace_all")}]
                                  if "old" in args else [])
    if not edits:
        return _err("give old and new, or edits: a list of {old, new}")
    if any(not e.get("old") for e in edits):
        return _err("every edit needs the text to replace in old (to add text, include a line next to where it goes)")
    if all(e["old"] == e.get("new", "") for e in edits):
        return _err("old and new are the same: nothing to change")
    _baseline_first(ctx)
    loose: list[str] = []
    with _lock(p):
        original = p.read_bytes()
        before, encoding = _read(p, original)
        after = before
        swaps: list[tuple[str, str]] = []
        for k, e in enumerate(edits, 1):  # in order, each on the result of the one before; all or nothing
            done = _apply(after, e["old"], e.get("new", ""), bool(e.get("replace_all")))
            if isinstance(done, str):
                which = f"edit {k} of {len(edits)}: " if len(edits) > 1 else ""
                return _err(f"{which}{done}" + ("\nNothing was changed (the edits apply all or none)." if len(edits) > 1 else "")
                            + f"\n(file: {rel})")
            after, how, replaced, put = done
            swaps.append((replaced, put))
            if how:
                loose.append(f"edit {k}: matched {how}" if len(edits) > 1 else f"matched {how}")
        if after == before:
            return _err("the edits leave the file as it was: nothing to change")
        written = _write(p, after, encoding)
        _record_write(ctx, rel, original, written, before, after)
    summary, ev, diff = _record(ctx, rel, before, after, "edit_file")
    single = len(swaps) == 1 and not edits[0].get("replace_all")
    old, new = swaps[0] if single else (before, after)  # several edits: undone as a whole
    tests, test_ev = _tests_after(ctx, rel, old, new, undoable=single or after.count(new) == 1)
    note = f"\n({'; '.join(loose)}: the file's own text was replaced, check the diff)" if loose else ""
    return ToolResult(ok=True, content=f"{summary}{note}{_foreign(ctx, rel)}\nevidence: {', '.join(ev)}\n{diff[:4000]}{tests}",
                      evidence=ev + test_ev, data_class=_code_class(ctx))


def create_file(ctx: ToolContext, args: dict) -> ToolResult:
    if (why := _allowed(ctx)):
        return _err(why)
    p, rel = _safe_path(ctx, args["path"])
    if (why := _protected(rel)):
        return _err(why)
    if (why := _scout_refuses(ctx, rel)):
        return _err(why)
    _baseline_first(ctx)
    content = args["content"]
    with _lock(p):
        before = None
        original = None
        if p.exists():
            if not args.get("overwrite"):
                return _err(f"{rel} already exists: change it with edit_file, or set overwrite to replace all of it")
            if not p.is_file():
                return _err(f"{rel} is a folder")
            original = p.read_bytes()
            before, encoding = _read(p, original)
            if "\r\n" in before and "\r\n" not in content:  # the file keeps its line endings
                content = content.replace("\n", "\r\n")
            written = _write(p, content, encoding)
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            written = _write(p, content)
        _record_write(ctx, rel, original, written, before or "", content)
    summary, ev, diff = _record(ctx, rel, before or "", content, "create_file")
    tests, test_ev = _tests_after(ctx, rel, before, content)
    head = f"created {rel}" if before is None else f"replaced all of {rel}"
    shown = f"\n{diff[:4000]}" if before is not None else ""
    return ToolResult(ok=True, content=f"{head}\n{summary}{_foreign(ctx, rel) if before is not None else ''}\nevidence: "
                                       f"{', '.join(ev)}{shown}{tests}", evidence=ev + test_ev, data_class=_code_class(ctx))


EDIT_TOOLS = ("edit_file", "create_file")
for _t in [
    Tool("edit_file", "Change a project file: replace the text `old` (copied from read_file without the line numbers; it "
                      "must occur exactly once unless replace_all) with `new`. Whole lines that differ from the file "
                      "only in trailing spaces or indentation still match, and `new` takes the file's indentation. "
                      "Several changes to one file: give `edits`, a list of {old, new, replace_all}, applied in order, "
                      "all or none. Returns the diff as evidence; when `old` is not found, the closest text in the file.",
         _obj({"path": {"type": "string"}, "old": {"type": "string", "minLength": 1}, "new": {"type": "string"},
               "replace_all": {"type": "boolean"},
               "edits": {"type": "array", "minItems": 1, "items": _obj({
                   "old": {"type": "string", "minLength": 1}, "new": {"type": "string"}, "replace_all": {"type": "boolean"}},
                   ["old", "new"])}}, ["path"]),
         edit_file, effect_class="external", retry_safe=False),
    Tool("create_file", "Create a new project file (for example a regression test). An existing file is only replaced "
                        "with overwrite: true (then all of it; for changes to part of a file use edit_file).",
         _obj({"path": {"type": "string"}, "content": {"type": "string"}, "overwrite": {"type": "boolean"}},
              ["path", "content"]),
         create_file, effect_class="external", retry_safe=False),
]:
    TOOLS[_t.name] = _t
for _role in ("general", "worker", "investigator", "guardian"):  # guardian: fixes what its review finds
    DEFAULT_TOOLS[_role] = [*DEFAULT_TOOLS[_role], *EDIT_TOOLS]
if "submit_claim" not in DEFAULT_TOOLS["guardian"]:
    DEFAULT_TOOLS["guardian"] = [*DEFAULT_TOOLS["guardian"], "submit_claim"]  # offered only with write_files (usable)
if "run_command" not in DEFAULT_TOOLS["guardian"]:
    DEFAULT_TOOLS["guardian"] = [*DEFAULT_TOOLS["guardian"], "run_command"]  # re-run the tests against a fix
