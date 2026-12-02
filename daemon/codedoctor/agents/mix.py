"""综合模式 (mixed mode): the work of one message is spread over the user's own Claude Code, Codex and Antigravity, each
job on a model that fits its kind, not all on one.

The user asked for it on 2026-12-01: "Lumen 根据你调用的各个模型来分配工作，或者你来修改分配，节省 token", and the same day
"那个综合模式就最好不要再调用 API 了": this mode runs only on the user's own engines, on their subscriptions (engines.py),
never on an API service.

Later that day the user found that the automatic plan had given the legwork to Claude Haiku 4.5, "so weak it is worse than
not choosing it", and asked for strength tiers chosen by hand instead, with the work routed by its kind (frontend to
Opus, backend to GPT ...). So:

- Only the newest generation of each model family is offered here (newest()): Haiku 4.5, Opus 4.x, GPT-5.6 ... never.
  They stay in the ordinary model menu.
- Six tiers, 低 ... 最高 (TIERS), each a table of the five kinds of work (ROLES) to a model; 最高 and 极高 are as the user
  dictated them. 自定义 is the per-member table in 设置.
- Lumen is told the table and names a model on every job (ask_team's "model"); a job without one goes to the model of
  its member's kind of work. The chosen table travels in the task's body ("mix_plan"), so every member reads the same.
- When an engine's quota runs out in the middle of a task, the job is done again at once on the counterpart model of
  another engine (alternatives()), and that engine is left out for the rest of the task (agents/runtime.py).
"""
from __future__ import annotations

import re

PICK = {"mix": True, "model": "综合模式"}

# an engine's service id (engines.endpoint) -> its name
ENGINES = {"claude-code": "claude_code", "codex": "codex", "antigravity": "antigravity"}

# the model families of each engine; a model outside them (Antigravity's own Claude models, its orchestrators) is not used
FAMILIES = {"claude_code": ("opus", "sonnet", "haiku", "fable"), "codex": ("sol", "astra", "terra", "luna"),
            "antigravity": ("neon", "carbon", "hydrogen")}

# each engine's families from weakest to strongest: a family the user's engine does not list is stood in for by the
# nearest one on the same engine before another engine is asked (its quota is spent as the tier meant)
LADDER = {"claude_code": ("haiku", "sonnet", "opus"), "codex": ("luna", "terra", "sol", "astra"),
          "antigravity": ("hydrogen", "carbon", "neon")}

# the kinds of work, and whose they are when a job names no model
ROLES = ("lead", "frontend", "backend", "check", "legwork")
ROLE_NAMES = {"lead": "统筹", "frontend": "前端", "backend": "后端", "check": "复查", "legwork": "跑腿"}
MEMBER_ROLES = {"lumen": "lead", "spark": "frontend", "prism": "check", "iris": "check",
                "ray": "legwork", "lantern": "legwork", "beacon": "legwork", "torch": "legwork"}

CUSTOM = "custom"
TIERS = (("t1", "低"), ("t2", "偏低"), ("t3", "普通"), ("t4", "高"), ("t5", "极高"), ("t6", "最高"))
EVERYDAY = "t3"  # the tier a member's own model follows when 自定义 leaves it on an API model, and 让 Lumen 分配 fills in

_OPUS, _SONNET, _HAIKU = ("claude-code", "claude-opus-5-5", None), ("claude-code", "claude-sonnet-5-5", None), \
    ("claude-code", "claude-haiku-5-5", None)
_ASTRA, _SOL, _TERRA = ("codex", "gpt-6.2-astra", None), ("codex", "gpt-6.2-sol", None), ("codex", "gpt-6.1-terra", None)
_NEON_HIGH, _HYDROGEN = ("antigravity", "gemini-4-neon", "high"), ("antigravity", "gemini-4-hydrogen", "medium")

# (service id, model, effort or None): 最高 and 极高 as the user dictated them (2026-12-01); never GPT-6-Luna, too weak
TIER_TABLE = {
    "t6": {"lead": _OPUS, "frontend": _OPUS, "backend": _ASTRA, "check": _OPUS, "legwork": _OPUS},
    "t5": {"lead": _OPUS, "frontend": _OPUS, "backend": _SOL, "check": _SOL, "legwork": _SONNET},
    "t4": {"lead": _OPUS, "frontend": _SONNET, "backend": _SOL, "check": _NEON_HIGH, "legwork": _HAIKU},
    "t3": {"lead": _SONNET, "frontend": _SONNET, "backend": _SOL, "check": _SONNET, "legwork": _HYDROGEN},
    "t2": {"lead": _SONNET, "frontend": _SONNET, "backend": _TERRA, "check": _HYDROGEN, "legwork": _HYDROGEN},
    "t1": {"lead": _HAIKU, "frontend": _HAIKU, "backend": _TERRA, "check": _HYDROGEN, "legwork": _HYDROGEN},
}

# what does a job when its engine's quota is used up: the other engine's counterpart first, then the third one's
_ALTERNATIVES = {
    "opus": (_SOL, _NEON_HIGH), "fable": (_SOL, _NEON_HIGH), "sonnet": (_SOL, _NEON_HIGH), "haiku": (_TERRA, _HYDROGEN),
    "astra": (_OPUS, _NEON_HIGH), "sol": (_OPUS, _NEON_HIGH), "terra": (_SONNET, _HYDROGEN), "luna": (_HAIKU, _HYDROGEN),
    "neon": (_OPUS, _SOL), "carbon": (_SONNET, _SOL), "hydrogen": (_HAIKU, _TERRA),
}

# what a model's name says about it, for models outside the families above (a service the user typed in 自定义)
STRONG = re.compile(r"opus|\bpro\b|-pro|max|ultra|reason|r1\b|thinking|sol\b|-sol|large|plus|sonnet|gpt-?[5-9](?!.*mini)|o[1-9]\b|"
                    r"deepseek-?(v3|chat)|qwen.*(max|235b|72b|32b)|claude|kimi|glm-?[4-9]|neon", re.I)
TOP = re.compile(r"opus|ultra|\bmax\b|-max|sol\b|-sol|astra", re.I)  # the strongest of a strong family
CHEAP = re.compile(r"mini|nano|flash|haiku|lite|small|tiny|instant|turbo|air|fast|luna|hydrogen|[0-9.]+b\b|8k|0\.[0-9]b", re.I)


def score(endpoint, model: str) -> int:
    """Higher: likely stronger and dearer. Local models count as weakest: free, but small ones lose their way with tools."""
    s = 0
    if STRONG.search(model):
        s += 2
    if TOP.search(model):
        s += 1
    if CHEAP.search(model):
        s -= 2
    if getattr(endpoint, "local", False):
        s -= 3
    return s


def family(engine: str, model: str) -> str | None:
    """Which of the engine's families a model id is of: claude-opus-5-5 -> opus, gpt-6.2-sol -> sol."""
    words = set(re.split(r"[-_.:]", model.lower()))
    return next((f for f in FAMILIES.get(engine, ()) if f in words), None)


def version(model: str) -> tuple[int, ...]:
    """The generation in a model id: claude-opus-5-5 -> (5, 5), gpt-6.2-sol -> (6, 2), claude-haiku-4-5-20251001 ->
    (4, 5) (a date is not a version)."""
    return tuple(int(n) for n in re.findall(r"\d+", model) if len(n) < 6)


def newest(engine: str, models: list[dict]) -> list[dict]:
    """Of an engine's models, only the newest generation of each family; models of no family are left out."""
    best: dict[str, tuple] = {}
    for m in models:
        f = family(engine, m["id"])
        if f:
            best[f] = max(best.get(f, ()), version(m["id"]))
    return [m for m in models if family(engine, m["id"]) and version(m["id"]) == best[family(engine, m["id"])]]


def options() -> list[tuple[str, str, str]]:
    """What mixed mode may use: [(label, service id, model)] of the user's engines that are installed, the newest
    generation of each family. No API service is ever among them."""
    from codedoctor import engines

    out = []
    for name in engines.NAMES:
        try:
            if not engines.get(name).executable():
                continue
        except Exception:  # an engine that cannot even be looked for is not there
            continue
        for m in newest(name, engines.models(name)):
            out.append((f"{engines.TITLES[name]} · {m['name']}", name.replace("_", "-"), m["id"]))
    return out


def member_of(agent_id: str) -> str:
    """The member an agent is: a helper (spark-h1) is its member."""
    return agent_id.split("-h")[0]


def role(agent_id: str) -> str:
    """The kind of work an agent does when its job names no model: lead, frontend, check or legwork (the members the
    user makes run errands for the others)."""
    return MEMBER_ROLES.get(member_of(agent_id), "legwork" if member_of(agent_id).startswith("made") else "lead")


def ref(slot: tuple) -> str:
    """A model as Lumen names it in ask_team's "model": service/model (Antigravity's with its level, as agy names it)."""
    eid, model, effort = slot
    return f"{eid}/{model}-{effort}" if eid == "antigravity" and effort else f"{eid}/{model}"


def resolve(slot: tuple, choices: list[tuple[str, str, str]], out: frozenset | set = frozenset()) -> tuple | None:
    """The slot as these choices have it: the model itself, else the newest of its family on that engine, else the
    counterparts on the other engines (an engine missing here, or out of quota: out). None: nothing fits."""
    def here(s):
        eid, model, effort = s
        if ENGINES.get(eid) in out:
            return None
        mine = [m for _, e, m in choices if e == eid]
        if model in mine:
            return eid, model, effort
        name = ENGINES.get(eid, "")
        fam = family(name, model)
        ladder = LADDER.get(name, ())
        near = []  # the same family, then the next stronger ones, then the next weaker (never Luna, too weak)
        if fam in ladder:
            i = ladder.index(fam)
            near = [fam, *ladder[i + 1:], *[f for f in reversed(ladder[:i]) if f != "luna"]]
        elif fam:
            near = [fam]
        for f in near:
            same = [m for m in mine if family(name, m) == f]
            if same:
                return eid, max(same, key=version), effort
        return None

    got = here(slot)
    if got:
        return got
    fam = family(ENGINES.get(slot[0], ""), slot[1])
    for alt in _ALTERNATIVES.get(fam or "", ()):
        got = here(alt)
        if got:
            return got
    return None


def alternatives(slot: tuple, choices: list[tuple[str, str, str]], out: set, tier: str | None = None) -> tuple | None:
    """What does a job whose engine is out of quota: the counterpart on another engine that is not out (最高's backend
    goes to Astra's counterpart Opus and back the other way too). None: every engine it could go to is out."""
    eid, model, effort = slot
    fam = family(ENGINES.get(eid, ""), model)
    for alt in _ALTERNATIVES.get(fam or "", ()):
        if tier == "t6" and alt == _SOL:
            alt = _ASTRA
        got = resolve(alt, choices, out) if ENGINES[alt[0]] not in out else None
        if got and ENGINES[got[0]] not in out:
            return got
    return None


def tier_plan(tier: str, choices: list[tuple[str, str, str]] | None = None) -> dict[str, dict]:
    """{kind of work: {"endpoint", "model"[, "effort"]}}: a tier as the user's engines have it. Empty for 自定义."""
    if tier not in TIER_TABLE:
        return {}
    choices = options() if choices is None else choices
    out = {}
    for r in ROLES:
        got = resolve(TIER_TABLE[tier][r], choices)
        if got:
            out[r] = {"endpoint": got[0], "model": got[1], **({"effort": got[2]} if got[2] else {})}
    return out


def slot_of(entry: dict) -> tuple:
    return entry["endpoint"], entry["model"], entry.get("effort")


def tier_name(tier: str | None) -> str:
    return dict(TIERS).get(tier or "", "自定义")


def auto_plan(endpoints: dict, choices: list[tuple[str, str, str]], members: list[str]) -> dict[str, tuple[str, str]]:
    """{member: (endpoint, model)}, for 自定义's 让 Lumen 分配 and a member the user makes: the 普通 tier's model for the
    member's kind of work, as these choices have it; for choices outside the engines' families, the strongest for the
    members that plan, write and check, the cheapest one that is not local for the legwork."""
    if not choices:
        return {}
    ranked = sorted(choices, key=lambda c: score(endpoints.get(c[1]), c[2]), reverse=True)
    strong = ranked[0]
    pool = [c for c in ranked if not getattr(endpoints.get(c[1]), "local", False)] or ranked
    low = min(score(endpoints.get(c[1]), c[2]) for c in pool)
    cheap = next(c for c in pool if score(endpoints.get(c[1]), c[2]) == low)  # of the cheapest, the first one listed
    out = {}
    for m in members:
        got = resolve(TIER_TABLE[EVERYDAY][role(m)], choices)
        pick = (got[0], got[1]) if got else ((cheap if role(m) == "legwork" else strong)[1:])
        out[m] = (pick[0], pick[1])
    return out


def engine_for(endpoints: dict, agent_id: str, endpoint: str, model: str,
               choices: list[tuple[str, str, str]] | None = None, plan: dict | None = None,
               given: bool = False) -> tuple[str, str, str | None] | None:
    """In mixed mode, the engine, model and level (name, model, effort) an agent works on: the model Lumen gave this job
    (given), else its kind of work's model in the tier's plan, else the engine model it has in 设置 (自定义), else the
    普通 tier's for its kind of work. None: no engine is installed."""
    ep = endpoints.get(endpoint)
    if given or not plan:
        if ep is not None and getattr(ep, "kind", "") == "engine":
            return ep.base_url.split(":", 1)[1], model, None
        if ep is None and endpoint in ENGINES and model:
            return ENGINES[endpoint], model, None
    if plan and role(agent_id) in plan:
        e = plan[role(agent_id)]
        return ENGINES.get(e["endpoint"], e["endpoint"]), e["model"], e.get("effort")
    got = resolve(TIER_TABLE[EVERYDAY][role(agent_id)], options() if choices is None else choices)
    return (ENGINES[got[0]], got[1], got[2]) if got else None


def plan_of(conf, choices: list[tuple[str, str, str]] | None = None) -> dict[str, tuple[str, str]]:
    """{member: (service id, model)}: what each team member really runs on in 自定义 (engine_for)."""
    choices = options() if choices is None else choices
    out = {}
    for aid, a in conf.agents.items():
        if a.team:
            got = engine_for(conf.endpoints, aid, a.primary.endpoint, a.primary.model, choices)
            if got:
                out[aid] = (got[0].replace("_", "-"), got[1])
    return out


def _rows(endpoints: dict, choices: list[tuple[str, str, str]]) -> list[str]:
    """The models Lumen may name, one line each; Antigravity's once per level, as agy names them."""
    from codedoctor import engines

    rows = []
    for label, eid, model in choices:
        ep = endpoints.get(eid)
        tag = "local, free" if getattr(ep, "local", False) else ("likely strong" if score(ep, model) > 0 else
                                                                 "likely cheap" if score(ep, model) < 0 else "")
        if eid == "antigravity":
            listed = next((m for m in engines.models("antigravity") if m["id"] == model), None)
            for e in (listed or {}).get("efforts") or ["medium"]:
                rows.append(f"- {eid}/{model}-{e} ({label} {e}{', ' + tag if tag else ''})")
        else:
            rows.append(f"- {eid}/{model} ({label}{', ' + tag if tag else ''})")
    return rows


def brief(endpoints: dict, choices: list[tuple[str, str, str]], plan: dict[str, tuple[str, str]],
          tier: str | None = None, tier_models: dict | None = None) -> str:
    """What Lumen is told, behind the user's words, when a message is sent in 综合模式: the tier's table and that every
    job names its model (tier), or each member's own model (自定义)."""
    head = ("Mixed mode (综合模式): the user chose to have the work spread over their own Claude Code, Codex and "
            "Antigravity, on their subscriptions, to save their quota; no API service is used in this mode. ")
    if tier and tier_models:
        def m(r):
            return ref(slot_of(tier_models[r])) if r in tier_models else "the member's own"
        body = (f"The user chose the tier {tier_name(tier)}. Route every job by its kind and give ask_team's \"model\" on "
                f"every job: frontend work (UI, HTML/CSS/JS, React, visuals, game screens) -> {m('frontend')}; backend "
                f"work (servers, data, APIs, algorithms, scripts, game logic) -> {m('backend')}; checking and review -> "
                f"{m('check')}; legwork (look-ups, sorting files, watching, running and trying things) -> {m('legwork')}. "
                "A job that is both frontend and backend: split it, or give it the backend model. You yourself run on "
                f"{m('lead')}. ")
    else:
        team = ", ".join(f"{mem}: {e}/{mod}" for mem, (e, mod) in plan.items())
        body = (f"Each member works on the model set for it ({team}). For one job you may give another of these models in "
                "ask_team's \"model\" (as endpoint/model): a cheap one for a quick look-up, sorting files or a plain "
                "question, a strong one for writing or checking code. ")
    return head + body + "Only these exist; never name another:\n" + "\n".join(_rows(endpoints, choices))


def display(entry: dict) -> str:
    """A tier's model as the user reads it: "Claude Code · Opus 5.5", "Antigravity · Gemini 4 Neon · High"."""
    from codedoctor import engines

    name = ENGINES.get(entry["endpoint"], entry["endpoint"])
    shown = next((m["name"] for m in engines.models(name) if m["id"] == entry["model"]), entry["model"])
    parts = [engines.TITLES.get(name, name), shown]
    if entry.get("effort") and name == "antigravity":
        parts.append(engines.effort_name(name, entry["effort"]))
    return " · ".join(parts)


def tier_rows(tier: str, choices: list[tuple[str, str, str]] | None = None) -> list[tuple[str, str]]:
    """[(kind of work's name, model shown)] of a tier as the user's engines have it, in ROLES order."""
    plan = tier_plan(tier, choices)
    return [(ROLE_NAMES[r], display(plan[r])) for r in ROLES if r in plan]
