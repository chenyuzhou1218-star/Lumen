"""Compaction for long tasks: when eliding tool output no longer keeps the conversation under COMPACT_AT of the room,
the model summarises the older turns and the task goes on, instead of stopping with "the request would be about N
tokens". The journal still rebuilds the conversation, and a failed summary leaves the conversation as it was."""

from __future__ import annotations

import asyncio

from codedoctor.agents.daemon import Daemon
from codedoctor.agents.runtime import COMPACT_MARK, ContextPolicy

from conftest import unique_model

WM = "[Code Doctor working memory"
STEPS = 30


def is_compaction(messages) -> bool:
    return bool(messages) and (messages[0].content or "").startswith("You are compacting")


def long_task(project, summary="SUMMARY: read server/big.py in parts; next: answer.", summary_error=None):
    """A model that reads a file in many small parts, each call with a long note (the agent's own words are never
    elided), answers a summarising call with `summary` (or fails it), then answers."""
    (project / "server").mkdir(exist_ok=True)
    (project / "server" / "big.py").write_text("".join(f"x{i} = {i}\n" for i in range(1, 400)), encoding="utf-8")
    state = {"reads": 0, "summaries": 0}

    def turn(messages):
        if is_compaction(messages):
            state["summaries"] += 1
            return {"error": summary_error, "retryable": False, "status": 400} if summary_error else {"text": summary}
        if state["reads"] >= STEPS - 4:
            return {"text": "done: the file holds x1 .. x399"}
        state["reads"] += 1
        i = state["reads"]
        return {"text": f"Reading part {i}. " + "My notes on what I have seen so far. " * 40,
                "tool_calls": [{"name": "read_file", "arguments": {"path": "server/big.py", "start_line": i, "end_line": i + 1}}]}

    return [turn] * (STEPS * 2), state


async def run(cfg, policy=None, timeout=60):
    d = Daemon(cfg, poll_s=0.02)
    if policy is not None:
        for a in d.agents.values():
            a.policy = policy
    await d.start()
    try:
        sub = d.submit_task("doctor", "read big.py", "Read server/big.py and say what it holds.")
        report = await asyncio.wait_for(d.wait_for_report(sub["task_id"]), timeout)
    finally:
        await d.halt()
    return d, sub, report


def config(make_config, model, turns, budget):
    return make_config({model: turns}, defaults={"budget": {"max_steps": STEPS * 2}, "stall_steps": STEPS},
                       agents=[{"id": "doctor", "role": "general", "endpoint": "fake", "model": model,
                                "context_budget_tokens": budget}])


def states(d, task_id, name):
    return [e["data"] for e in d.s.journal.read(task_id=task_id) if e["type"] == "state_change" and e["data"].get("state") == name]


def tools_tokens(make_config) -> int:
    """The tool descriptions and the system prompt of this agent, which every request carries."""
    from codedoctor.store.db import dumps

    d = Daemon(make_config({"m": []}))
    a = d.agents["doctor"]
    chars = sum(len(dumps({"name": t.name, "description": t.description, "parameters": t.parameters})) for t in a.tools.values())
    d.s.db.close()
    return chars // 3


async def test_a_long_task_is_compacted_and_finishes(make_config, project):
    model = unique_model()
    turns, state = long_task(project)
    budget = tools_tokens(make_config) + 9000
    d, sub, report = await run(config(make_config, model, turns, budget))
    assert report["body"]["outcome"] == "done", report["body"]["summary"]
    assert state["summaries"] >= 1
    done = states(d, sub["task_id"], "compacted")
    assert done and all(s["chars_after"] < s["chars_before"] for s in done)
    sent = d.s.models.client("fake").calls
    summarising = [c for c in sent if is_compaction(c["messages"])]
    assert summarising and all(c["tools"] == [] for c in summarising)  # sent without tools
    after = [c for c in sent if not is_compaction(c["messages"]) and any((m.content or "").startswith(COMPACT_MARK) for m in c["messages"])]
    assert after, "the summary goes on in the requests after it"
    note = next(m.content for m in after[0]["messages"] if (m.content or "").startswith(COMPACT_MARK))
    assert "SUMMARY: read server/big.py in parts" in note
    # every request stayed inside the budget
    assert all(sum(len(m.content or "") for m in c["messages"]) <= budget * 3 for c in sent)


async def test_the_journal_rebuilds_the_compacted_conversation(make_config, project):
    model = unique_model()
    turns, _ = long_task(project)
    d, sub, _ = await run(config(make_config, model, turns, tools_tokens(make_config) + 9000))
    rebuilt, _ = d.agents["doctor"]._rebuild_convo(sub["task_id"])
    last = [c for c in d.s.models.client("fake").calls if not is_compaction(c["messages"])][-1]["messages"]
    last = last[:-1] if (last[-1].content or "").startswith(WM) else last
    assert [m.content for m in rebuilt[:len(last)]] == [m.content for m in last]
    assert rebuilt[2].content.startswith(COMPACT_MARK)
    assert not any(is_compaction([m]) for m in rebuilt)  # the summarising call is not part of the conversation


async def test_a_failed_summary_leaves_the_conversation_as_it_was(make_config, project):
    model = unique_model()
    turns, state = long_task(project, summary_error="the service refused")
    d, sub, report = await run(config(make_config, model, turns, tools_tokens(make_config) + 9000))
    assert state["summaries"] >= 1
    assert states(d, sub["task_id"], "compaction_failed")
    assert not states(d, sub["task_id"], "compacted")
    assert not any(COMPACT_MARK in (m.content or "") for c in d.s.models.client("fake").calls for m in c["messages"])
    assert report["body"]["outcome"] in ("done", "blocked")  # elision and the budget check still hold


async def test_no_compaction_when_the_policy_turns_it_off(make_config, project):
    model = unique_model()
    turns, state = long_task(project)
    d, sub, _ = await run(config(make_config, model, turns, tools_tokens(make_config) + 9000), policy=ContextPolicy(compact=False))
    assert state["summaries"] == 0
    assert not states(d, sub["task_id"], "compacted")


def test_the_transcript_fits_its_limit_and_keeps_the_agents_words():
    from codedoctor.agents.runtime import _transcript
    from codedoctor.models.base import ChatMessage, ToolCall

    msgs = []
    for i in range(60):
        msgs.append(ChatMessage("assistant", f"step {i}: I decided to keep the cache", [ToolCall(f"c{i}", "read_file", {"path": f"f{i}.py"})]))
        msgs.append(ChatMessage("tool", "line\n" * 2000, tool_call_id=f"c{i}", name="read_file"))
    text = _transcript(msgs, 20000)
    assert len(text) <= 20000
    assert "step 0: I decided to keep the cache" in text and "step 59: I decided" in text
