"""What a message asks for besides its words, from the user's pick in the message box: the model (or 综合模式 and its
tier, or the user's own Claude Code / Codex / Antigravity and its level) and the approval. The window's box
(desktop/composer.py), the scheduled tasks (schedule.py) and the MCP server (mcp_server.py) all build the same
options for Daemon.submit_task from it, so a task started any of these ways runs the same way."""

from __future__ import annotations

HIDDEN = "\n\n<<lumen:context>>\n"  # desktop/web_chat.HIDDEN: what follows is context, not the user's words


def options(pick: dict | None, level: str | None, approval: str | None = "ask", mentions: list[str] | None = None,
            gen: dict | None = None) -> dict:
    """{"reasoning", "model", "mix", "engine", ..., "approval"} for Daemon.submit_task (absent: each agent's own settings)."""
    out: dict = {}
    pick = pick or {}
    if pick.get("own"):  # the lead's own model, shown so that nobody has to guess
        if level:
            out["reasoning"] = level
    elif pick.get("mix"):  # 综合模式 (agents/mix.py): a tier's table, or each member's own model
        from codedoctor.agents import mix

        out["mix"] = True
        out["mix_tier"] = level if level in dict(mix.TIERS) else mix.CUSTOM
        plan = mix.tier_plan(out["mix_tier"])
        if plan:
            out["mix_plan"] = plan
    elif pick.get("engine"):
        out["engine"] = pick["engine"]  # Claude Code / Codex on the user's subscription, with its own model and level
        if pick.get("id"):
            out["engine_model"] = pick["id"]
        if level:
            out["engine_effort"] = level
    else:
        if level:
            out["reasoning"] = level
        if pick:
            out["model"] = dict(pick)
    if approval in ("ask", "auto", "full"):
        out["approval"] = approval
    if mentions:
        out["tools"] = list(mentions)
    if gen:  # the generation models chosen in the menu's 生成模型 ({"video": "service/model", ...}): Daemon.submit_task keeps what can run
        out["gen"] = dict(gen)
    return out


def mix_context(cfg, level: str | None) -> str:
    """综合模式: what Lumen is told about which model each member has (the window adds it behind the user's words)."""
    from codedoctor.agents import mix

    choices = mix.options()  # the user's own engines only: no API in this mode
    tier = level if level in dict(mix.TIERS) else None
    return HIDDEN + mix.brief(cfg.endpoints, choices, mix.plan_of(cfg, choices), tier,
                              mix.tier_plan(tier, choices) if tier else None)


def label(pick: dict | None, level: str | None, tr=lambda x: x) -> str:
    """The pick as the box shows it: "Claude Code · Opus 5.5 · high", "综合模式 · t4", "deepseek-chat"."""
    pick = pick or {}
    name = tr("综合模式") if pick.get("mix") else str(pick.get("model") or "")
    shown = level or ""
    try:
        if pick.get("mix") and level:
            from codedoctor.agents import mix

            shown = tr(mix.tier_name(level))
        elif pick.get("engine") and level:
            from codedoctor import engines

            shown = engines.effort_name(pick["engine"], level)
        elif level:
            from codedoctor.models.reasoning import LEVEL_CN

            shown = tr("思考：{0}").replace("{0}", tr(LEVEL_CN.get(level, level)))
    except Exception:  # a name is only a label
        pass
    return " · ".join(x for x in (name, shown) if x)
