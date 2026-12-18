"""定时任务: "every day at 9, run the tests, fix what fails and give me a report".

A scheduled task is the user's message, kept with how it is to be sent (the project, the model or 综合模式 tier, the
approval) and when (每天 / 每周 / 每隔几小时 / 一次). When it is due it goes to the team exactly as a message the user
typed (choice.py builds the same options), as a new chat whose answer is the report.

Who runs it: Lumen, while it is open (desktop/scheduler.py looks every 20 seconds). A task of the project open in the
window runs in the window; a task of another project runs as `codedoctor fix` in the background (that project's chats
get the report). Lumen closed - or the computer asleep - at the time is a missed run: the next time Lumen opens, a
missed run is run once at once (catch_up, on unless the user turns it off for that task), or only reported as missed.
The list lives in CODEDOCTOR_HOME/schedules.json, beside the user's other data, never in the program folder.

Times are the computer's local time, minutes only ("2026-12-06T09:00").
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

KINDS = ("daily", "weekly", "hours", "once")
GRACE = timedelta(minutes=3)   # later than this after its time, a run is "missed" (Lumen was closed or asleep)
HISTORY = 12                   # runs kept per task
_lock = threading.RLock()


def home() -> Path:
    return Path(os.environ.get("CODEDOCTOR_HOME") or Path.home() / ".codedoctor")


def path() -> Path:
    return home() / "schedules.json"


def fmt(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M")


def parse_time(s: str | None) -> datetime | None:
    try:
        return datetime.strptime(str(s)[:16], "%Y-%m-%dT%H:%M") if s else None
    except ValueError:
        return None


# --- storage: one file for every project, changed under a lock other Lumen windows respect --------------------------------

@contextmanager
def _locked():
    """This process's lock and a lock file the other Lumen processes respect (two windows on two projects)."""
    with _lock:
        lock = path().with_suffix(".lock")
        lock.parent.mkdir(parents=True, exist_ok=True)
        fd, deadline = None, time.monotonic() + 5
        while fd is None:
            try:
                fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    if time.time() - lock.stat().st_mtime > 30:  # left by a process that ended mid-write
                        lock.unlink()
                        continue
                except OSError:
                    continue
                if time.monotonic() > deadline:
                    raise TimeoutError("the schedule list is locked by another Lumen") from None
                time.sleep(0.05)
        try:
            yield
        finally:
            os.close(fd)
            try:
                lock.unlink()
            except OSError:
                pass


def _read() -> list[dict]:
    try:
        items = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [i for i in items if isinstance(i, dict) and i.get("id")] if isinstance(items, list) else []


def _write(items: list[dict]) -> None:
    p = path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def load() -> list[dict]:
    with _locked():
        return _read()


def get(task_id: str) -> dict | None:
    return next((i for i in load() if i["id"] == task_id), None)


def _same(a: str | None, b: str | None) -> bool:
    try:
        return bool(a and b) and Path(a).resolve() == Path(b).resolve()
    except OSError:
        return a == b


def of_project(config: str) -> list[dict]:
    return [i for i in load() if _same(i.get("config"), config)]


# --- when ------------------------------------------------------------------------------------------------------------

def check_when(when: dict) -> dict:
    """The schedule as stored, or ValueError saying what is wrong with it."""
    if not isinstance(when, dict) or when.get("kind") not in KINDS:
        raise ValueError("选一种时间：每天、每周、每隔几小时或只一次")
    kind = when["kind"]
    out: dict = {"kind": kind}
    if kind in ("daily", "weekly"):
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(when.get("time", "")))
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ValueError("时间要写成 时:分，例如 09:00")
        out["time"] = f"{int(m.group(1)):02d}:{m.group(2)}"
    if kind == "weekly":
        days = sorted({int(d) for d in when.get("days") or [] if str(d).isdigit() and 0 <= int(d) <= 6})
        if not days:
            raise ValueError("每周的哪几天：至少选一天")
        out["days"] = days
    if kind == "hours":
        try:
            hours = int(when.get("hours"))
        except (TypeError, ValueError):
            hours = 0
        if not 1 <= hours <= 168:
            raise ValueError("每隔几小时：1 到 168 之间")
        out["hours"] = hours
    if kind == "once":
        at = parse_time(when.get("at"))
        if at is None:
            raise ValueError("只一次：要写日期和时间")
        out["at"] = fmt(at)
    return out


def next_after(when: dict, after: datetime, anchor: datetime | None = None) -> datetime | None:
    """The first time strictly after `after`; None when there is none (a one-time task already past).
    anchor: for 每隔几小时, the time it counts from (its last run, else its creation)."""
    kind = when.get("kind")
    after = after.replace(second=0, microsecond=0)
    if kind in ("daily", "weekly"):
        hh, mm = (int(x) for x in when["time"].split(":"))
        day = after.replace(hour=hh, minute=mm)
        for i in range(0, 8):
            t = day + timedelta(days=i)
            if t > after and (kind == "daily" or t.weekday() in when.get("days", [])):
                return t
        return None
    if kind == "hours":
        step = timedelta(hours=int(when["hours"]))
        t = (anchor or after).replace(second=0, microsecond=0)
        if t > after:
            return t
        n = int((after - t) / step) + 1
        return t + n * step
    if kind == "once":
        at = parse_time(when.get("at"))
        return at if at and at > after else None
    return None


# --- the list --------------------------------------------------------------------------------------------------------

FIELDS = ("name", "text", "when", "pick", "level", "approval", "agent", "catch_up", "notify", "paused")


def _clean(data: dict, old: dict | None = None) -> dict:
    task = dict(old or {})
    for k in FIELDS:
        if k in data:
            task[k] = data[k]
    task["text"] = str(task.get("text") or "").strip()
    if not task["text"]:
        raise ValueError("写上要做的事")
    if len(task["text"]) > 20000:
        raise ValueError("要做的事太长了（最多 20000 个字）")
    task["name"] = (str(task.get("name") or "").strip() or task["text"].splitlines()[0])[:60]
    task["when"] = check_when(task.get("when") or {})
    if task.get("approval") not in ("ask", "auto", "full"):
        task["approval"] = "ask"
    task["catch_up"] = bool(task.get("catch_up", True))
    task["notify"] = bool(task.get("notify", True))
    task["paused"] = bool(task.get("paused", False))
    return task


def add(data: dict, *, project: str, config: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    task = _clean(data)
    task.update(id="sch_" + secrets.token_hex(5), project=project, config=str(Path(config).resolve()),
                created_at=fmt(now), last=None, history=[])
    task["next_at"] = _next(task, now)
    if task["when"]["kind"] == "once" and not task["next_at"]:
        raise ValueError("一次性任务的运行时间必须晚于现在")
    with _locked():
        items = _read()
        items.append(task)
        _write(items)
    return task


def _next(task: dict, after: datetime) -> str | None:
    anchor = parse_time((task.get("last") or {}).get("at")) or parse_time(task.get("created_at"))
    if task["when"]["kind"] == "hours" and anchor is not None:
        anchor = anchor + timedelta(hours=int(task["when"]["hours"]))
    t = next_after(task["when"], after, anchor)
    return fmt(t) if t else None


def update(task_id: str, data: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    with _locked():
        items = _read()
        for i, old in enumerate(items):
            if old["id"] == task_id:
                task = _clean(data, old)
                changed_time = task["when"] != old["when"]
                if changed_time or (old.get("paused") and not task.get("paused") and task["when"]["kind"] != "once"):
                    task["next_at"] = _next(task, now)
                if changed_time and task["when"]["kind"] == "once" and not task["next_at"]:
                    raise ValueError("一次性任务的运行时间必须晚于现在")
                items[i] = task
                _write(items)
                return task
    raise KeyError(task_id)


def remove(task_id: str) -> None:
    with _locked():
        _write([i for i in _read() if i["id"] != task_id])


def record(task_id: str, run: dict) -> dict | None:
    """A run started or ended: {"at", "status": running | done | failed | stopped | missed | error, "task_id"?,
    "text"?, "slot"?}. The same run (same "at") is updated in place."""
    with _locked():
        items = _read()
        for task in items:
            if task["id"] != task_id:
                continue
            _record(task, run)
            _write(items)
            return task
    return None


def run_info(now: datetime, slot: str | None = None) -> dict:
    return {"run_id": "run_" + secrets.token_hex(8), "at": fmt(now), "started_at": now.isoformat(),
            **({"slot": slot} if slot else {})}


def run_key(run: dict) -> str:
    return run.get("run_id") or run["at"]


def _record(task: dict, run: dict) -> None:
    history = list(task.get("history") or [])
    i = next((i for i, h in enumerate(history) if run_key(h) == run_key(run)), None)
    if i is None:
        history.insert(0, run)
    else:
        history[i] = {**history[i], **run}
    history.sort(key=lambda h: h.get("started_at") or h["at"], reverse=True)
    task["history"] = [h for i, h in enumerate(history) if i < HISTORY or h.get("status") in ("starting", "running")]
    task["last"] = next((h for h in history if h.get("status") != "missed"), None)
    if miss := next((h for h in history if h.get("status") == "missed"), None):
        task["missed"] = miss


# --- what is due -----------------------------------------------------------------------------------------------------

def claim_due(now: datetime | None = None, config: str | None = None, starting: bool = False) -> tuple[list[dict], list[dict]]:
    """(to run now, missed) - and each task's next time moved on, in one step under the lock, so two Lumen windows never
    both take the same run. config: only that project's tasks. starting: Lumen just opened (a run more than GRACE late
    was missed while it was closed). A missed run is given back to run once if the task catches up; never more than
    once however many were missed."""
    started = now or datetime.now()
    now = started.replace(second=0, microsecond=0)
    run, missed = [], []
    with _locked():
        items = _read()
        changed = False
        for task in items:
            if task.get("paused") or (config and not _same(task.get("config"), config)):
                continue
            at = parse_time(task.get("next_at"))
            if at is None or at > now:
                continue
            late = now - at > GRACE
            slot = fmt(at)
            task["next_at"] = _next({**task, "last": {"at": fmt(now)}}, now)
            if task["when"]["kind"] == "once":
                task["next_at"] = None
            changed = True
            if late and not task.get("catch_up", True):
                ticket = {**run_info(started, slot), "at": slot, "status": "missed"}
                _record(task, ticket)
                missed.append({**task, **ticket})
            else:
                ticket = {**run_info(started, slot), "status": "starting", "owner_pid": os.getpid()}
                _record(task, ticket)
                run.append({**task, **ticket, "late": late})
        if changed:
            _write(items)
    return run, missed


def release(task_id: str, slot: str) -> None:
    """A claimed run that could not start (its project is open in another Lumen): it goes back to be taken there."""
    with _locked():
        items = _read()
        for task in items:
            if task["id"] == task_id:
                task["next_at"] = slot
        _write(items)


# --- "每天早上 9 点帮我…" in a message ----------------------------------------------------------------------------------

_CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_DAYS = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6, "七": 6}
_NUM = r"(\d{1,3}|[零一二两三四五六七八九十]{1,3})"
_CLOCK = (r"(?P<part>凌晨|早上|早晨|上午|中午|下午|傍晚|晚上|夜里)?\s*(?P<h>\d{1,2}|[零一二两三四五六七八九十]{1,3})\s*"
          r"(?:[:：](?P<m>\d{2})|[点时](?:\s*(?:(?P<half>半)|(?P<q>[一三]刻)|(?P<m2>\d{1,2}|[零一二三四五六七八九十]{1,3})\s*分?))?)")


def _num(s: str) -> int:
    if s.isdigit():
        return int(s)
    if s.startswith("十"):
        return 10 + (_CN_NUM.get(s[1:], 0) if len(s) > 1 else 0)
    if "十" in s:
        a, _, b = s.partition("十")
        return _CN_NUM.get(a, 0) * 10 + (_CN_NUM.get(b, 0) if b else 0)
    return _CN_NUM.get(s, 0)


def _clock(m: re.Match) -> str | None:
    h = _num(m.group("h"))
    mm = int(m.group("m")) if m.group("m") else _num(m.group("m2")) if m.group("m2") else 30 if m.group("half") else 0
    if m.group("q"):
        mm = 15 * _num(m.group("q")[0])
    part = m.group("part") or ""
    if part in ("凌晨", "晚上", "夜里") and h == 12:  # 凌晨 12 点, 晚上 12 点: midnight
        h = 0
    elif part in ("下午", "傍晚", "晚上", "夜里") and h < 12:
        h += 12
    if part == "中午" and h < 6:
        h += 12
    if h > 23 or mm > 59:
        return None
    return f"{h:02d}:{mm:02d}"


_LEAD = re.compile(r"^[\s，,。：:]*(?:请|麻烦)?\s*(?:帮我|给我|替我|你)?\s*[，,：:]?\s*")


_QUOTED = re.compile(r"“[^”]*”|「[^」]*」|『[^』]*』|\"[^\"]*\"|‘[^’]*’")


def _unquoted(text: str) -> str:
    """The text with what is inside quotation marks blanked out (same length, so a match's place stays the same there):
    a time in a sentence to translate or quote is not a schedule."""
    return _QUOTED.sub(lambda m: " " * len(m.group(0)), text)


def _rest(text: str, span: tuple[int, int]) -> str:
    rest = (text[:span[0]] + " " + text[span[1]:]).strip()
    rest = _LEAD.sub("", rest).strip(" ，,。")
    return rest


def parse(text: str, now: datetime | None = None) -> dict | None:
    """{"when", "text"} when the message asks for something to be done on a schedule, else None. Only an offer: the page
    asks the user before anything is created."""
    now = now or datetime.now()
    s = text.strip()
    if not s or len(s) > 2000:
        return None
    seen = _unquoted(s)
    m = re.search(r"每(?:隔)?\s*" + _NUM + r"\s*个?\s*(?:小时|钟头)", seen)
    if m:
        hours = _num(m.group(1))
        if 1 <= hours <= 168:
            return {"when": {"kind": "hours", "hours": hours}, "text": _rest(s, m.span())}
    m = re.search(r"每(?:个)?小时", seen)
    if m:
        return {"when": {"kind": "hours", "hours": 1}, "text": _rest(s, m.span())}
    m = re.search(r"(?:每天|每日|天天|每个工作日|工作日每天|每(?:个)?(?:星期|周|礼拜)(?P<days>[一二三四五六日天七](?:\s*[、,，和及到至-]\s*[一二三四五六日天七])*))\s*"
                  r"(?:的)?\s*" + _CLOCK, seen)
    if m:
        clock = _clock(m)
        if clock:
            head = m.group(0)
            if m.group("days"):
                days = _days(m.group("days"))
                when = {"kind": "weekly", "time": clock, "days": days}
            elif "工作日" in head:
                when = {"kind": "weekly", "time": clock, "days": [0, 1, 2, 3, 4]}
            else:
                when = {"kind": "daily", "time": clock}
            return {"when": when, "text": _rest(s, m.span())}
    m = re.search(r"(?P<day>今天|明天|后天|(?P<mon>\d{1,2})\s*月\s*(?P<d>\d{1,2})\s*[日号])\s*(?:的)?\s*" + _CLOCK, seen)
    if m:
        clock = _clock(m)
        rest = _rest(s, m.span())
        if clock and re.match(r"^(帮我|提醒我|替我|给我|自动|运行|跑|执行)", seen[m.end():].strip(" ，,：:") or ""):
            if m.group("mon"):
                try:
                    day = now.replace(month=int(m.group("mon")), day=int(m.group("d")))
                except ValueError:
                    return None
                if day.date() < now.date():
                    day = day.replace(year=now.year + 1)
            else:
                day = now + timedelta(days=("今天", "明天", "后天").index(m.group("day")))
            hh, mm = (int(x) for x in clock.split(":"))
            at = day.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if at <= now:
                return None
            return {"when": {"kind": "once", "at": fmt(at)}, "text": rest}
    m = re.search(r"\bevery\s+(\d{1,3})\s+hours?\b", seen, re.I)
    if m and 1 <= int(m.group(1)) <= 168:
        return {"when": {"kind": "hours", "hours": int(m.group(1))}, "text": _rest(s, m.span())}
    m = re.search(r"\bevery\s+day\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", seen, re.I)
    if m:
        h, minute, period = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
        if period:
            if not 1 <= h <= 12:
                return None
            h = h % 12 + (12 if period == "pm" else 0)
        if h <= 23 and minute <= 59:
            return {"when": {"kind": "daily", "time": f"{h:02d}:{minute:02d}"}, "text": _rest(s, m.span())}
    return None


def _days(spec: str) -> list[int]:
    days = set()
    for part in re.split(r"[、,，和及]", re.sub(r"\s+", "", spec)):
        bits = re.split(r"[到至-]", part)
        start, end = _DAYS[bits[0]], _DAYS[bits[-1]]
        days.update(i % 7 for i in range(start, end + 1 + (7 if end < start else 0)))
    return sorted(days)


def context(task: dict) -> str:
    """Said to the team behind the task's words: who asked, that nobody is watching, and the report it ends with."""
    return ("\n\n<<lumen:context>>\n"
            f"This is a scheduled run of the user's task \"{task.get('name', '')}\" (Lumen started it at its time; the user may "
            "not be at the computer). Do the work as asked. End with a short report for the user: what you did, the test "
            "results, what you fixed and anything still open or needing their decision. Write it in the user's language.")
