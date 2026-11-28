"""A brief the system writes in English (a review, a re-check) says which language to answer in: the user's. A Chinese
request reached Beacon inside an English brief and its review came back in English (2026-11-28)."""

from __future__ import annotations

from codedoctor.agents import orchestration as orch
from codedoctor.agents.daemon import Daemon


def test_a_chinese_request_asks_for_chinese(make_config):
    d = Daemon(make_config())
    sub = d.submit_task("doctor", "做 PDF", "把这三张照片做成一个 PDF，叫 假期.pdf")
    rule = orch.language_rule(d.s, sub["task_id"])
    assert "Simplified Chinese" in rule and "简体中文" in rule


def test_another_language_is_named_by_the_users_own_words(make_config):
    d = Daemon(make_config())
    sub = d.submit_task("doctor", "PDF", "Mets ces trois photos dans un seul PDF appelé vacances.pdf")
    rule = orch.language_rule(d.s, sub["task_id"])
    assert "Mets ces trois photos" in rule and "Simplified Chinese" not in rule


def test_the_hidden_context_is_not_taken_for_the_users_words(make_config):
    d = Daemon(make_config())
    sub = d.submit_task("doctor", "PDF", "Make one PDF\n\n<<lumen:context>>\n工具说明：中文的隐藏说明")
    rule = orch.language_rule(d.s, sub["task_id"])
    assert "Simplified Chinese" not in rule and "隐藏" not in rule
