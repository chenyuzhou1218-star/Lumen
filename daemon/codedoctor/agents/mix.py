"""综合模式 (mixed mode): each member of the team works on a model of the user's own choosing, not all on one.

The user asked for it on 2026-12-01: "Lumen 根据你调用的各个模型来分配工作，或者你来修改分配，节省 token". The plan is
each member's own model in 设置 (its primary and fallbacks), which Lumen can fill in once ("让 Lumen 分配") and the user
changes as they like. While a task runs, Lumen may also hand one job to another of the user's models (ask_team's
"model"), e.g. a quick search to a cheap one. Only models of services the user connected are ever used; nothing is
chosen outside them.
"""
from __future__ import annotations

import re

PICK = {"mix": True, "model": "综合模式"}

# what a model's name says about it: a guess the user sees and can change, never a fact about the model
STRONG = re.compile(r"opus|\bpro\b|-pro|max|ultra|reason|r1\b|thinking|sol\b|-sol|large|plus|sonnet|gpt-?[5-9](?!.*mini)|o[1-9]\b|"
                    r"deepseek-?(v3|chat)|qwen.*(max|235b|72b|32b)|claude|kimi|glm-?[4-9]", re.I)
CHEAP = re.compile(r"mini|nano|flash|haiku|lite|small|tiny|instant|turbo|air|fast|[0-9.]+b\b|8k|0\.[0-9]b", re.I)

# who needs a strong head (plans, writes and checks code, drives the computer) and who mostly reads, looks up and runs
HEAVY = ("lumen", "spark", "prism", "iris")
LIGHT = ("ray", "lantern", "beacon", "torch")


def score(endpoint, model: str) -> int:
    """Higher: likely stronger and dearer. Local models count as weakest: free, but small ones lose their way with tools."""
    s = 0
    if STRONG.search(model):
        s += 2
    if CHEAP.search(model):
        s -= 2
    if getattr(endpoint, "local", False):
        s -= 3
    return s


def auto_plan(endpoints: dict, choices: list[tuple[str, str, str]], members: list[str]) -> dict[str, tuple[str, str]]:
    """{member: (endpoint, model)} from the user's models: the strongest for the members that plan, write and check, the
    cheapest one that is not local for those that look up, sort files and watch (a local one only if nothing else is
    there). With one model, everyone gets it."""
    if not choices:
        return {}
    ranked = sorted(choices, key=lambda c: score(endpoints.get(c[1]), c[2]), reverse=True)
    strong = ranked[0]
    remote = [c for c in ranked if not getattr(endpoints.get(c[1]), "local", False)]
    cheap = (remote or ranked)[-1]
    out = {}
    for m in members:
        pick = cheap if m in LIGHT else strong
        out[m] = (pick[1], pick[2])
    return out


def brief(endpoints: dict, choices: list[tuple[str, str, str]], plan: dict[str, tuple[str, str]]) -> str:
    """What Lumen is told, behind the user's words, when a message is sent in 综合模式."""
    rows = []
    for label, eid, model in choices:
        ep = endpoints.get(eid)
        tag = "local, free" if getattr(ep, "local", False) else ("likely strong" if score(ep, model) > 0 else
                                                                 "likely cheap" if score(ep, model) < 0 else "")
        rows.append(f"- {eid}/{model} ({label}{', ' + tag if tag else ''})")
    team = ", ".join(f"{m}: {e}/{mod}" for m, (e, mod) in plan.items())
    return ("Mixed mode (综合模式): the user chose to have the work spread over their own models to save tokens. Each member "
            f"works on the model set for it ({team}). For one job you may give another of these models in ask_team's "
            "\"model\" (as endpoint/model): a cheap one for a quick look-up, sorting files or a plain question, a strong one "
            "for writing or checking code. Only these exist; never name another:\n" + "\n".join(rows))
