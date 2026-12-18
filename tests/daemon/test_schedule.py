"""定时任务 (codedoctor/schedule.py, desktop/scheduler.py, desktop/web_schedule.py): when a task runs next, that a due run is
taken once however many Lumen windows look, what a missed run does, the phrases a message may say it in, and a run that
goes to the team as the user's own message would - a new chat, with the box's model and approval."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from codedoctor import schedule


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEDOCTOR_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    return tmp_path / "home"


NOW = datetime(2026, 12, 5, 14, 0)  # a Saturday


def test_next_time_for_every_kind():
    nxt = schedule.next_after
    assert nxt({"kind": "daily", "time": "09:00"}, NOW) == datetime(2026, 12, 6, 9, 0)
    assert nxt({"kind": "daily", "time": "15:30"}, NOW) == datetime(2026, 12, 5, 15, 30)
    assert nxt({"kind": "weekly", "time": "09:00", "days": [0, 2]}, NOW) == datetime(2026, 12, 7, 9, 0)  # Monday
    assert nxt({"kind": "weekly", "time": "14:00", "days": [5]}, NOW) == datetime(2026, 12, 12, 14, 0)  # not this very minute
    assert nxt({"kind": "hours", "hours": 3}, NOW, anchor=datetime(2026, 12, 5, 9, 0)) == datetime(2026, 12, 5, 15, 0)
    assert nxt({"kind": "once", "at": "2026-12-06T08:00"}, NOW) == datetime(2026, 12, 6, 8, 0)
    assert nxt({"kind": "once", "at": "2026-12-04T08:00"}, NOW) is None
    with pytest.raises(ValueError):
        schedule.check_when({"kind": "weekly", "time": "09:00", "days": []})
    with pytest.raises(ValueError):
        schedule.check_when({"kind": "daily", "time": "25:00"})


def _add(**kw):
    data = {"text": "跑一遍测试，有问题就修好，再给我一份报告", "when": {"kind": "daily", "time": "09:00"},
            "pick": {"endpoint": "fake", "model": "m"}, "approval": "ask", **kw}
    return schedule.add(data, project="site", config="D:/x/site.toml", now=NOW)


def test_a_due_run_is_taken_once_and_the_next_time_moves_on():
    task = _add()
    assert task["next_at"] == "2026-12-06T09:00" and task["name"].startswith("跑一遍测试")
    assert schedule.claim_due(datetime(2026, 12, 6, 8, 59)) == ([], [])
    run, missed = schedule.claim_due(datetime(2026, 12, 6, 9, 0))
    assert [r["id"] for r in run] == [task["id"]] and not missed and run[0]["slot"] == "2026-12-06T09:00"
    assert schedule.claim_due(datetime(2026, 12, 6, 9, 0)) == ([], [])  # a second window looking at the same minute: nothing
    assert schedule.get(task["id"])["next_at"] == "2026-12-07T09:00"


def test_a_run_missed_while_lumen_was_closed_runs_once_or_is_only_reported():
    catch = _add(name="补跑")
    skip = _add(name="不补跑", catch_up=False)
    three_days_later = datetime(2026, 12, 9, 10, 0)  # three 9:00 runs went by
    run, missed = schedule.claim_due(three_days_later, starting=True)
    assert [r["id"] for r in run] == [catch["id"]] and run[0]["late"]
    assert [m["id"] for m in missed] == [skip["id"]]
    assert schedule.get(catch["id"])["next_at"] == "2026-12-10T09:00"  # once, not three times
    schedule.record(skip["id"], {"at": missed[0]["slot"], "status": "missed"})
    assert schedule.get(skip["id"])["missed"]["status"] == "missed" and schedule.get(skip["id"])["last"] is None


def test_paused_and_one_time_tasks():
    paused = _add(paused=True)
    once = _add(when={"kind": "once", "at": "2026-12-05T15:00"})
    run, _ = schedule.claim_due(datetime(2026, 12, 6, 9, 0))
    assert [r["id"] for r in run] == [once["id"]]
    assert schedule.get(once["id"])["next_at"] is None
    schedule.update(paused["id"], {"paused": False}, now=datetime(2026, 12, 6, 9, 30))
    assert schedule.get(paused["id"])["next_at"] == "2026-12-07T09:00"
    schedule.remove(paused["id"])
    assert schedule.get(paused["id"]) is None


@pytest.mark.parametrize("text, when, rest", [
    ("每天早上 9 点跑一遍测试，有问题就修好，再给我一份报告", {"kind": "daily", "time": "09:00"}, "跑一遍测试，有问题就修好，再给我一份报告"),
    ("每天晚上十点半备份数据库", {"kind": "daily", "time": "22:30"}, "备份数据库"),
    ("每周一、三 10:30 帮我整理日志", {"kind": "weekly", "time": "10:30", "days": [0, 2]}, "整理日志"),
    ("工作日每天下午3点半汇报进度", {"kind": "weekly", "time": "15:30", "days": [0, 1, 2, 3, 4]}, "汇报进度"),
    ("每隔 3 小时检查一下构建", {"kind": "hours", "hours": 3}, "检查一下构建"),
    ("明天 9 点帮我跑测试", {"kind": "once", "at": "2026-12-06T09:00"}, "跑测试"),
    ("every 2 hours run the tests", {"kind": "hours", "hours": 2}, "run the tests"),
    ("每天凌晨12点备份数据库", {"kind": "daily", "time": "00:00"}, "备份数据库"),  # midnight, not noon
    ("每天晚上12点半提醒我睡觉", {"kind": "daily", "time": "00:30"}, "提醒我睡觉"),
    ("每天中午12点提醒我吃饭", {"kind": "daily", "time": "12:00"}, "提醒我吃饭"),
])
def test_a_message_that_names_a_time(text, when, rest):
    assert schedule.parse(text, NOW) == {"when": when, "text": rest}


@pytest.mark.parametrize("text", ["帮我看看这个 bug", "明天9点的会议资料在哪个文件夹？", "把超时从 3 小时改成 2 小时",
                                  "请把这句翻成葡萄牙语：“每天凌晨12点钟响”。",  # a time quoted, not asked for (2026-12-17)
                                  '把 "every 2 hours" 翻成中文', "「明天9点帮我开会」这句话语法对吗？"])
def test_ordinary_messages_are_not_taken_for_schedules(text):
    assert schedule.parse(text, NOW) is None


def test_the_command_line_passes_the_windows_options(monkeypatch, tmp_path):
    """A task of another project runs as `codedoctor fix --options-json` (desktop/scheduler.py): the same options."""
    from codedoctor import cli
    from codedoctor import config as config_mod

    root = tmp_path / "p"
    root.mkdir()
    raw = {"cd_schema": "cd.config.project/0", "project": {"name": "p", "root": str(root), "data_dir": str(tmp_path / "d")},
           "endpoints": [{"id": "fake", "kind": "scripted", "base_url": "scripted:", "local": True}],
           "agents": [{"id": "doctor", "role": "general", "endpoint": "fake", "model": "x"}]}
    path = tmp_path / "p.toml"
    config_mod.save_raw(raw, path)
    seen = {}

    async def fake_fix(cfg, agent, instructions, timeout, as_json, options=None):
        seen.update(agent=agent, options=options, text=instructions)
        return 0

    monkeypatch.setattr(cli, "_fix", fake_fix)
    opts = {"approval": "auto", "model": {"endpoint": "fake", "model": "x"}, "reasoning": "high", "evil": 1}
    assert cli.main(["fix", "--config", str(path), "--options-json", json.dumps(opts), "做点事"]) == 0
    assert seen["options"] == {"approval": "auto", "model": {"endpoint": "fake", "model": "x"}, "reasoning": "high"}


def test_another_projects_task_runs_in_the_background(monkeypatch, tmp_path):
    """Not the project in the window: `codedoctor fix` in its own process; its JSON answer is the run's result."""
    import subprocess

    from codedoctor import config as config_mod
    from codedoctor.desktop import scheduler

    root = tmp_path / "other"
    root.mkdir()
    raw = {"cd_schema": "cd.config.project/0", "project": {"name": "other", "root": str(root), "data_dir": str(tmp_path / "d")},
           "endpoints": [{"id": "fake", "kind": "scripted", "base_url": "scripted:", "local": True}],
           "agents": [{"id": "doctor", "role": "general", "endpoint": "fake", "model": "x"}]}
    path = tmp_path / "other.toml"
    config_mod.save_raw(raw, path)
    task = schedule.add({"text": "跑测试", "when": {"kind": "daily", "time": "09:00"}, "pick": {"endpoint": "fake", "model": "x"},
                         "approval": "auto"}, project="other", config=str(path))
    started = {}

    class Proc:
        pid, returncode = 4242, None

        def __init__(self, argv, **kw):
            started.update(argv=argv, cwd=kw.get("cwd"))
            kw["stdout"].write(b"Started edit of file {draft}.txt\n")
            kw["stdout"].write(json.dumps({"task_id": "task_1", "answer": "## 报告\n测试全过"}, indent=2).encode())

        def poll(self):
            return 0

    monkeypatch.setattr(subprocess, "Popen", Proc)
    told = []
    win = type("W", (), {"cfg": type("C", (), {"source": tmp_path / "here.toml"})(), "tell_phone": lambda self, *a: told.append(a)})()
    s = scheduler.Scheduler.__new__(scheduler.Scheduler)
    s.win, s.watch, s.procs, s.first = win, {}, {}, False
    assert s.fire(schedule.get(task["id"]))["ok"]
    argv = started["argv"]
    assert argv[argv.index("--config") + 1] == str(path.resolve()) and argv[argv.index("--agent") + 1] == "doctor"
    assert json.loads(argv[argv.index("--options-json") + 1]) == {"model": {"endpoint": "fake", "model": "x"}, "approval": "auto"}
    assert argv[-1].startswith("跑测试") and "scheduled run" in argv[-1]
    s._poll()
    last = schedule.get(task["id"])["last"]
    assert last["status"] == "done" and last["task_id"] == "task_1" and last["text"] == "报告"
    assert told and told[0][0] == "schedule" and told[0][1]["status"] == "done"


def test_in_the_window_a_task_runs_as_a_new_chat_and_a_message_offers_one(qapp, window, home):  # noqa: F811
    """设置 → 定时任务: made with the box's model and approval; 立即运行一次 sends it to the team as a new chat whose answer is
    the report. "每天 9 点帮我…" typed in the box is not sent: the page asks first."""
    from codedoctor.desktop import web_settings

    win = window
    win.home.composer._set_model({"endpoint": "fake", "model": "set-demo"}, "")
    win.home.composer.approval = "auto"
    st = web_settings.act(win, "sched_add", {"text": "跑一遍测试，再给我一份报告", "when": {"kind": "daily", "time": "09:00"}})
    assert "error" not in st and st["note"].startswith("已建好定时任务")
    item = st["schedules"]["items"][0]
    assert item["here"] and item["describe"] == "每天 09:00" and item["model"] == "set-demo · 思考：中"
    task = schedule.get(item["id"])
    assert task["approval"] == "auto" and task["pick"] == {"endpoint": "fake", "model": "set-demo"}
    before = {r["id"] for r in win.d.recent_tasks(50)}
    assert "error" not in web_settings.act(win, "sched_run", {"id": item["id"]})
    new = [r for r in win.d.recent_tasks(50) if r["id"] not in before and not r.get("parent_task_id")]
    assert len(new) == 1 and new[0]["title"].startswith("⏰ 跑一遍测试")
    body = json.loads(new[0]["body"]) if isinstance(new[0].get("body"), str) else {}
    assert body.get("approval", "auto") == "auto"
    from codedoctor import interface

    assert pump(qapp, 20, until=lambda: interface.settled(win.d.s, new[0]["id"]))
    win.scheduler._poll()
    last = schedule.get(item["id"])["last"]
    assert last["status"] in ("done", "failed") and last["task_id"] == new[0]["id"]
    out = json.loads(win.web.bridge.send("home", "每天早上 9 点帮我跑一遍测试"))
    assert out["ok"] is False and out["schedule"]["when"] == {"kind": "daily", "time": "09:00"} and out["schedule"]["text"] == "跑一遍测试"
    assert len([r for r in win.d.recent_tasks(50) if not r.get("parent_task_id")]) == len(before) + 1  # nothing sent
    made = json.loads(win.web.bridge.schedule_from_chat("home", json.dumps(out["schedule"])))
    assert made["ok"] and len(schedule.load()) == 2
    web_settings.act(win, "sched_pause", {"id": item["id"], "paused": True})
    assert schedule.get(item["id"])["paused"]
    web_settings.act(win, "sched_delete", {"id": item["id"]})
    assert schedule.get(item["id"]) is None


from test_web_settings import keys, window  # noqa: E402,F401  (the real window with a scripted model)
from test_web_shell import pump, qapp  # noqa: E402,F401
