"""A service saved in 设置 is usable and in the model menu at once, and the menu only offers models a service has.

2026-12-01: DeepSeek was added and showed nowhere in the composer until a restart, and 设置 showed it as
"DeepSeek · gpt-6.1-sol", a model typed for another service.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from codedoctor.config import Endpoint
from codedoctor.models.factory import ModelPool


def _ep(eid: str, url: str = "https://api.example.invalid/v1", **kw) -> Endpoint:
    return Endpoint(id=eid, kind="openai_compatible", base_url=url, local=False, **kw)


def test_a_service_saved_while_running_gets_a_client_and_a_limit():
    async def run():
        pool = ModelPool(SimpleNamespace(endpoints={"a": _ep("a")}))
        first = pool.clients["a"]
        pool.update({"a": _ep("a"), "deepseek": _ep("deepseek", "https://api.deepseek.com", name="DeepSeek")})
        assert "deepseek" in pool.clients and pool.client("deepseek") is pool.clients["deepseek"]
        assert pool.limit("deepseek") is not None
        assert pool.clients["a"] is first  # unchanged service keeps its client
        pool.update({"a": _ep("a", "https://other.example.invalid/v1"), "deepseek": pool.endpoints["deepseek"]})
        assert pool.clients["a"] is not first and first in pool._stale  # changed: new client, old one closed later
        await pool.aclose()

    asyncio.run(run())


def _menu(endpoints, agents, listed=None):
    from codedoctor.desktop.app import MainWindow

    cfg = SimpleNamespace(endpoints={e.id: e for e in endpoints}, agents=agents)
    me = SimpleNamespace(cfg=cfg)
    if listed is not None:
        me._listed = listed
    return MainWindow._model_choices(me)


def _agent(endpoint: str, model: str):
    return SimpleNamespace(primary=SimpleNamespace(endpoint=endpoint, model=model), fallbacks=())


def test_a_model_the_service_does_not_offer_is_not_in_the_menu():
    eps = [_ep("deepseek", name="DeepSeek")]
    agents = {"lumen": _agent("deepseek", "gpt-6.1-sol")}
    # before the service answered, what the user set is all there is
    assert [m for _, _, m in _menu(eps, agents)] == ["gpt-6.1-sol"]
    rows = _menu(eps, agents, {"deepseek": ["deepseek-chat", "deepseek-reasoner"]})
    assert [label for label, _, _ in rows] == ["DeepSeek · deepseek-chat", "DeepSeek · deepseek-reasoner"]


def test_models_typed_for_a_service_stay_with_what_it_lists():
    eps = [_ep("deepseek", name="DeepSeek", models=("deepseek-chat",))]
    rows = _menu(eps, {}, {"deepseek": ["deepseek-chat", "deepseek-reasoner"]})
    assert [m for _, _, m in rows] == ["deepseek-chat", "deepseek-reasoner"]
