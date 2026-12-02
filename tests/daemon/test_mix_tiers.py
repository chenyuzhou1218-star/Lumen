"""综合模式's tiers (the user, 2026-12-01): only the newest model of each family, six tables of the kinds of work to a
model, the work routed by its kind, and a job done again on another engine when one runs out of quota (agents/mix.py)."""
from __future__ import annotations

from codedoctor.agents import mix

CLAUDE = [{"id": i, "name": i, "efforts": ["low", "medium", "high"]} for i in (
    "claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-haiku-5-5", "claude-fable-5-1",
    "claude-haiku-4-5-20251001", "claude-sonnet-5", "claude-opus-5", "claude-opus-4-8", "claude-sonnet-4-6")]
CODEX = [{"id": i, "name": i, "efforts": ["low", "medium", "high"]} for i in (
    "gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.1-terra", "gpt-6.1-sol", "gpt-6-astra", "gpt-6-sol", "gpt-6-luna",
    "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna")]
GEMINI = [{"id": "gemini-4-neon", "name": "Gemini 4 Neon", "efforts": ["low", "medium", "high", "xhigh"]},
          {"id": "gemini-4-carbon", "name": "Gemini 4 Carbon", "efforts": ["low", "medium", "high"]},
          {"id": "gemini-4-hydrogen", "name": "Gemini 4 Hydrogen", "efforts": ["low", "medium", "high", "xhigh"]},
          {"id": "gemini-pro-orchestrator", "name": "orchestrator", "efforts": []},
          {"id": "claude-opus-5-5", "name": "Claude Opus 5.5 (Antigravity)", "efforts": ["low", "medium", "high"]}]
ALL = ([("c", "claude-code", m["id"]) for m in mix.newest("claude_code", CLAUDE)]
       + [("x", "codex", m["id"]) for m in mix.newest("codex", CODEX)]
       + [("g", "antigravity", m["id"]) for m in mix.newest("antigravity", GEMINI)])


def test_only_the_newest_of_each_family_is_offered():
    assert [m["id"] for m in mix.newest("claude_code", CLAUDE)] == [
        "claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-haiku-5-5"]  # Haiku 4.5: never again
    assert [m["id"] for m in mix.newest("codex", CODEX)] == ["gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.1-terra", "gpt-6-luna"]
    # Antigravity: Gemini's own families only, not its Claude models or orchestrators
    assert [m["id"] for m in mix.newest("antigravity", GEMINI)] == ["gemini-4-neon", "gemini-4-carbon", "gemini-4-hydrogen"]
    assert mix.version("claude-haiku-4-5-20251001") == (4, 5) and mix.family("codex", "gpt-6.2-astra") == "astra"


def test_the_tiers_as_the_user_dictated_them():
    top = mix.tier_plan("t6", ALL)
    assert top["backend"] == {"endpoint": "codex", "model": "gpt-6.2-astra"}  # "6.2A"
    assert {top[r]["model"] for r in ("lead", "frontend", "check", "legwork")} == {"claude-opus-5-5"}
    t5 = mix.tier_plan("t5", ALL)
    assert (t5["check"]["model"], t5["legwork"]["model"]) == ("gpt-6.2-sol", "claude-sonnet-5-5")
    everyday = mix.tier_plan("t3", ALL)
    assert everyday["legwork"] == {"endpoint": "antigravity", "model": "gemini-4-hydrogen", "effort": "medium"}
    assert mix.tier_plan("t4", ALL)["check"] == {"endpoint": "antigravity", "model": "gemini-4-neon", "effort": "high"}
    for tier, _ in mix.TIERS:  # never GPT-6-Luna, never an old model
        for slot in mix.tier_plan(tier, ALL).values():
            assert slot["model"] not in ("gpt-6-luna", "claude-haiku-4-5-20251001")
    assert mix.tier_plan(mix.CUSTOM, ALL) == {}


def test_a_family_missing_is_stood_in_for_on_the_same_engine_first():
    only = [("c", "claude-code", "claude-opus-5-5"), ("c", "claude-code", "claude-haiku-5-5"), ("x", "codex", "gpt-6.1-sol")]
    plan = mix.tier_plan("t3", only)
    assert plan["lead"]["model"] == "claude-opus-5-5"  # no Sonnet here: the next stronger Claude, not Codex
    assert plan["backend"] == {"endpoint": "codex", "model": "gpt-6.1-sol"}  # the newest Sol it has
    assert plan["legwork"]["model"] == "claude-haiku-5-5"  # no Antigravity: Gemini Hydrogen's counterpart
    no_claude = [c for c in ALL if c[1] != "claude-code"]
    assert mix.tier_plan("t6", no_claude)["lead"]["model"] == "gpt-6.2-sol"


def test_each_kind_of_work_goes_to_its_model_when_a_job_names_none():
    plan = mix.tier_plan("t3", ALL)
    assert mix.engine_for({}, "spark", "x", "y", plan=plan)[:2] == ("claude_code", "claude-sonnet-5-5")
    assert mix.engine_for({}, "ray-h1", "x", "y", plan=plan) == ("antigravity", "gemini-4-hydrogen", "medium")
    assert mix.engine_for({}, "made2", "x", "y", plan=plan)[0] == "antigravity"  # a member the user made runs errands
    assert mix.engine_for({}, "iris", "x", "y", plan=plan)[1] == "claude-sonnet-5-5"
    # the model Lumen gave the job wins over the table
    assert mix.engine_for({}, "spark", "codex", "gpt-6.2-sol", plan=plan, given=True) == ("codex", "gpt-6.2-sol", None)
    assert mix.engine_for({}, "ray", "antigravity", "gemini-4-neon-high", plan=plan, given=True)[1] == "gemini-4-neon-high"


def test_lumen_is_told_the_table_and_names_a_model_on_every_job():
    plan = mix.tier_plan("t3", ALL)
    text = mix.brief({}, ALL, {}, "t3", plan)
    assert "普通" in text and "give ask_team's \"model\" on every job" in text
    assert "frontend work (UI" in text and "-> claude-code/claude-sonnet-5-5" in text and "-> codex/gpt-6.2-sol" in text
    assert "-> antigravity/gemini-4-hydrogen-medium" in text
    assert "- codex/gpt-6.2-sol (" in text and "gpt-5.6" not in text  # what ask_team accepts is listed; old ones are not


def test_out_of_quota_goes_to_the_counterpart_then_the_third_engine():
    assert mix.alternatives(("claude-code", "claude-opus-5-5", None), ALL, {"claude_code"}) == ("codex", "gpt-6.2-sol", None)
    assert mix.alternatives(("claude-code", "claude-opus-5-5", None), ALL, {"claude_code"}, "t6")[1] == "gpt-6.2-astra"
    assert mix.alternatives(("claude-code", "claude-haiku-5-5", None), ALL, {"claude_code"})[1] == "gpt-6.1-terra"
    assert mix.alternatives(("claude-code", "claude-sonnet-5-5", None), ALL, {"claude_code", "codex"}) == \
        ("antigravity", "gemini-4-neon", "high")
    assert mix.alternatives(("codex", "gpt-6.1-terra", None), ALL, {"codex"})[1] == "claude-sonnet-5-5"
    assert mix.alternatives(("antigravity", "gemini-4-hydrogen", "medium"), ALL, {"antigravity"})[1] == "claude-haiku-5-5"
    assert mix.alternatives(("antigravity", "gemini-4-neon", "high"), ALL, {"antigravity", "claude_code"})[1] == "gpt-6.2-sol"
    assert mix.alternatives(("codex", "gpt-6.2-sol", None), ALL, {"codex", "claude_code", "antigravity"}) is None


async def test_a_job_whose_engine_runs_out_goes_to_the_other_engine_and_the_chat_says_so(make_config, monkeypatch):
    """Scripted: Claude Code says its limit is reached; the job is done again at once on Codex, Claude Code is passed over
    for the next job of the same message, and the switch is in the journal the chat shows. Every engine out: it stops."""
    from types import SimpleNamespace

    from codedoctor import engines
    from codedoctor.agents.daemon import Daemon
    from codedoctor.agents.runtime import Usage
    from codedoctor.desktop import web_chat

    ran = []

    def fake(name, out_of_quota):
        async def run(rt, msg, body):
            ran.append((name, body.get("engine_model"), body.get("engine_effort")))
            found = {"evidence": [], "claims": [], "usage": Usage()}
            if name in out_of_quota:
                found["quota"] = {"until": 0, "why": "You've hit your limit · resets 3pm"}
                return "failed", "out", found
            return "done", f"done by {name}", found
        return SimpleNamespace(run=run)

    out = {"claude_code"}
    monkeypatch.setattr(engines, "get", lambda name: fake(name, out))
    monkeypatch.setattr("codedoctor.agents.mix.options", lambda: ALL)
    d = Daemon(make_config({"m": [{"text": "x"}]}), poll_s=0.05)
    sub = d.submit_task("doctor", "t", "做个游戏", mix=True, mix_tier="t3", mix_plan={})
    rt = d.agents["doctor"]
    body = {"task_id": sub["task_id"], "title": "t", "instructions": "i", "mix": True, "mix_tier": "t3",
            "engine": "claude_code", "engine_model": "claude-sonnet-5-5"}
    outcome, summary, _ = await rt._engine_run({"from": "user"}, body)
    assert outcome == "done" and summary == "done by codex"
    assert ran == [("claude_code", "claude-sonnet-5-5", None), ("codex", "gpt-6.2-sol", None)]
    ran.clear()
    await rt._engine_run({"from": "user"}, {**body, "engine_model": "claude-haiku-5-5"})  # straight to Codex now
    assert ran == [("codex", "gpt-6.1-terra", None)]
    steps = web_chat._steps(d, sub["task_id"])
    assert any(s["kind"] == "note" and "Claude Code" in s["text"] and "Codex" in s["text"] for s in steps), steps
    out |= {"codex", "antigravity"}
    outcome, summary, _ = await rt._engine_run({"from": "user"}, {**body, "engine": "codex", "engine_model": "gpt-6.2-sol"})
    assert outcome == "failed" and "额度用完" in summary
    # outside 综合模式 nothing moves: the user chose that one engine
    ran.clear()
    plain = await d.agents["doctor"]._engine_run({"from": "user"}, {"task_id": d.submit_task("doctor", "t", "x")["task_id"],
                                                                    "engine": "claude_code", "title": "t", "instructions": "x"})
    assert plain[0] == "failed" and [r[0] for r in ran] == ["claude_code"]
    await d.s.aclose()
