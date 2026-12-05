"""在独立分支里改 (codedoctor/branches.py): a task of a git project works in a worktree and branch of its own; the user's
folder is untouched until 合并; a conflict is told and nothing is forced; 丢弃 removes the folder and the branch; nothing
is ever pushed. In the window: the box's toggle, every step of the team in the worktree, the bar under the answer."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from codedoctor import branches


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True).stdout.strip()


def make_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "T")
    (root / "a.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "first")
    return root


def test_not_a_repository_or_no_commit_yet(tmp_path):
    (tmp_path / "plain").mkdir()
    assert branches.repo_of(tmp_path / "plain") is None
    empty = tmp_path / "empty"
    empty.mkdir()
    git(empty, "init", "-q")
    assert branches.repo_of(empty) is None
    with pytest.raises(branches.BranchError):
        branches.create(tmp_path / "plain", "x")


def test_a_branch_is_merged_into_the_users_branch_and_cleaned_up(tmp_path):
    repo = make_repo(tmp_path / "proj")
    info = branches.create(repo, "Fix the parser")
    wt = Path(info["path"])
    assert wt.is_dir() and info["branch"].startswith("lumen/fix-the-parser-") and info["base_branch"] == "main" and not info["dirty"]
    assert ".git" in wt.parts  # out of sight of the project's own file lists
    (wt / "a.txt").write_text("one\nTWO\nthree\n", encoding="utf-8")
    (wt / "new.txt").write_text("hi\n", encoding="utf-8")
    assert sorted(f["path"] for f in branches.files(info)) == ["a.txt", "new.txt"]
    assert (repo / "a.txt").read_text(encoding="utf-8") == "one\ntwo\nthree\n"  # the user's folder: untouched
    out = branches.merge(info, "Lumen: Fix the parser")
    assert out == {"ok": True, "files": 2}
    assert (repo / "a.txt").read_text(encoding="utf-8") == "one\nTWO\nthree\n" and (repo / "new.txt").exists()
    assert git(repo, "log", "-1", "--format=%s") == "Lumen: Fix the parser"
    branches.remove(info)
    assert not wt.exists() and info["branch"] not in git(repo, "branch", "--list")
    assert git(repo, "remote") == ""  # and nothing anywhere to push to: never pushed


def test_a_conflict_is_told_and_nothing_is_forced(tmp_path):
    repo = make_repo(tmp_path / "proj")
    info = branches.create(repo, "change two")
    (Path(info["path"]) / "a.txt").write_text("one\nBRANCH\nthree\n", encoding="utf-8")
    (repo / "a.txt").write_text("one\nMINE\nthree\n", encoding="utf-8")
    git(repo, "commit", "-qam", "mine")
    head = git(repo, "rev-parse", "HEAD")
    out = branches.merge(info, "Lumen: change two")
    assert not out["ok"] and out["conflicts"] == ["a.txt"] and "冲突" in out["why"]
    assert git(repo, "rev-parse", "HEAD") == head and (repo / "a.txt").read_text(encoding="utf-8") == "one\nMINE\nthree\n"
    assert subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], cwd=repo).returncode != 0  # no merge left half-done
    assert info["branch"] in git(repo, "branch", "--list")  # the branch stays for the user


def test_uncommitted_work_of_the_user_in_the_way(tmp_path):
    repo = make_repo(tmp_path / "proj")
    info = branches.create(repo, "x")
    (Path(info["path"]) / "a.txt").write_text("changed\n", encoding="utf-8")
    (repo / "a.txt").write_text("my unsaved work\n", encoding="utf-8")
    out = branches.merge(info, "Lumen: x")
    assert not out["ok"] and "没提交的改动" in out["why"]
    assert (repo / "a.txt").read_text(encoding="utf-8") == "my unsaved work\n"


def test_discard(tmp_path):
    repo = make_repo(tmp_path / "proj")
    info = branches.create(repo, "x")
    branches.remove(info)
    assert not Path(info["path"]).exists() and info["branch"] not in git(repo, "branch", "--list")


@pytest.fixture
def git_window(qapp, tmp_path, monkeypatch, keys):  # noqa: F811
    from test_web_shell import js, pump

    from codedoctor import config as config_mod
    from codedoctor.backend import Backend
    from codedoctor.desktop import app as app_mod
    from codedoctor.desktop import web_chat
    from codedoctor.models import scripted

    if not web_chat.available():
        pytest.skip("the page is not built")
    monkeypatch.setenv("LUMEN_WEB_CHAT", "1")
    scripted.register("branch-demo", [
        {"tool_calls": [{"name": "edit_file", "arguments": {"path": "a.txt", "old": "two", "new": "TWO"}}]},
        {"text": "改好了：a.txt 第二行。"}, {"text": "ok"}, {"text": "ok"}])
    root = make_repo(tmp_path / "site")
    raw = {"cd_schema": "cd.config.project/0", "project": {"name": "site", "root": str(root), "data_dir": str(tmp_path / "data")},
           "endpoints": [{"id": "fake", "kind": "scripted", "base_url": "scripted:", "local": True}],
           "agents": [{"id": "doctor", "role": "general", "endpoint": "fake", "model": "branch-demo"}],
           "permissions": {"write_files": True}}
    path = tmp_path / "codedoctor.toml"
    config_mod.save_raw(raw, path)
    cfg = config_mod.load(path)
    win = app_mod.MainWindow(cfg, Backend(cfg, poll_s=0.05))
    win.resize(1280, 820)
    win.show()
    assert pump(qapp, 20, until=lambda: js(qapp, win, "!!document.querySelector('.side .nav')", 1))
    try:
        yield win, root
    finally:
        win.timer.stop()
        win.closeEvent = lambda e: e.accept()
        win.b.close()
        win.close()


def test_in_the_window_the_team_works_in_its_branch_and_the_user_merges(qapp, git_window):  # noqa: F811
    from test_web_shell import pump

    from codedoctor import interface

    win, root = git_window
    bridge = win.web.bridge
    win.home.composer._set_model({"endpoint": "fake", "model": "branch-demo"}, "")
    assert json.loads(bridge.set_branch("home", True))["branch"] == {"on": True}
    assert json.loads(bridge.send_now("home", "把 a.txt 第二行改成大写"))["ok"]
    row = next(r for r in win.d.recent_tasks(10) if not r.get("parent_task_id"))
    rec = branches.of(win.d.s, row["id"])
    wd = Path(json.loads(win.d.task(row["id"])["body"])["workdir"])
    assert rec["state"] == "open" and wd == Path(rec["info"]["workdir"]) and wd != root
    assert pump(qapp, 30, until=lambda: interface.settled(win.d.s, row["id"]))
    assert (wd / "a.txt").read_text(encoding="utf-8") == "one\nTWO\nthree\n"   # the team's edit: in the branch
    assert (root / "a.txt").read_text(encoding="utf-8") == "one\ntwo\nthree\n"  # the user's folder: untouched
    turn = json.loads(bridge.chat(row["id"]))["turns"][0]
    assert turn["branch"]["state"] == "open" and turn["branch"]["files"] == 1 and turn["branch"]["name"].startswith("lumen/")
    ws = json.loads(bridge.ws_rows(row["id"], "changes"))  # 看改动: the existing 详细 list, read from the branch's folder
    assert "a.txt" in json.dumps(ws, ensure_ascii=False)
    out = json.loads(bridge.branch_merge(row["id"]))
    assert out["ok"] and "1" in out["text"]
    assert (root / "a.txt").read_text(encoding="utf-8") == "one\nTWO\nthree\n" and not wd.exists()
    assert json.loads(bridge.chat(row["id"]))["turns"][0]["branch"]["state"] == "merged"
    assert not json.loads(bridge.branch_merge(row["id"]))["ok"]  # once only


def test_not_a_git_project_offers_no_branch(qapp, window):  # noqa: F811
    window.home.composer._set_model({"endpoint": "fake", "model": "set-demo"}, "")
    assert json.loads(window.web.bridge.home())["box"]["branch"] is None


from test_web_settings import keys, window  # noqa: E402,F401
from test_web_shell import qapp  # noqa: E402,F401
