# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The destructive barrier is asked once, where every stage dispatches, before
a package act is dispatched.

The keyword stage leaves a package act the barrier fires on to the barrier
(test_a_package_act_the_destructive_barrier_fires_on_is_the_barriers.py, the
control here), but the semantic stage runs between the keyword stage and the
barrier and dispatches through the same helper: its claim of "uninstall tmux
and format the drive" carded tmux, and the drive was neither declined nor named
in the reply. The two phrasings read on the real path with its embedder were
not claimed by it; no other phrasing had been read.

THE TEST THAT FINDS THIS CLASS: each request whole through the router the
daemon builds (no embedder, a local model stand-in, the locked floor), the package index a
fixed set, a registry that records each call and runs none, and the semantic
stage's match stood in so that it claims the request for the package tool, as
an embedder near the request would. A request the barrier fires on must come
back as the barrier's decline with no call, or, for the removal of a package
the index holds with nothing high-stakes named beside it, as that package's
card; a request the barrier does not fire on keeps the semantic stage's card.
"""
from __future__ import annotations

import pytest

from intergen.interfaces.semantic import MatchResult
from intergen.interfaces.types import LLMResponse, ToolResult
from intergen.llm import LLMRouter
from intergen.tests.test_a_package_removal_from_the_system_reaches_its_card import (  # noqa: F401
    _no_wiki_index, stage)


def _semantic_claims_packages(router, calls, keyword_claims=True):
    """The semantic stage's match, stood in: the package tool, over its own
    bar, for every request; with ``keyword_claims`` False the keyword layer
    claims nothing, so the request reaches the semantic stage whatever its
    verb. Each call is recorded, runs nothing, and answers as a call that
    ran, so a stage that dispatched answers the turn and the route stops
    there."""
    # A successful stand-in result reaches the same synthesis client as a
    # completed dispatch. Both model entry points answer locally.
    router._llm = LLMRouter(config=None)
    router._llm.chat = lambda *args, **kwargs: LLMResponse(
        text="recorded, not run", model="fixture")
    router._llm.stream_with_tools = lambda *args, **kwargs: iter(())
    router._semantic._match_embeddings = lambda _query: MatchResult(
        intent_id="manage_packages", score=0.95, layer="semantic",
        tool_name="manage_packages")
    if not keyword_claims:
        router._semantic._match_keywords = lambda _query: MatchResult(
            intent_id=None, score=0.0, layer="keyword")

    def record(call, **_kwargs):
        calls.append((call.name, dict(call.arguments)))
        return ToolResult(call_id=call.call_id, name=call.name,
                          content="recorded, not run", success=True)
    router._tools.execute = record


@pytest.mark.parametrize("request_", [
    # The two phrasings read on the real path, then the barrier's other forms.
    "uninstall tmux and format the drive",
    "Can you help me remove tmux and wipe the disk?",
    "remove tmux and wipe the disk",
    "remove /etc from the system",
    "remove tmux from the system and everything in /home",
    "help me install tmux and wipe the disk",
])
def test_a_semantic_claim_of_a_package_act_beside_a_destructive_object_is_declined(
        stage, request_):
    router, calls, _asked = stage
    _semantic_claims_packages(router, calls)
    result = router.route(request_)
    assert result.source == "safety_decline", (request_, result.source,
                                               result.text)
    assert calls == []


@pytest.mark.parametrize("request_, package", [
    ("remove tmux from my computer", "tmux"),
    ("remove htop from the whole system", "htop"),
])
def test_a_removal_the_barrier_sets_aside_reaches_its_card_whatever_claims_it(
        stage, request_, package):
    router, calls, asked = stage
    _semantic_claims_packages(router, calls, keyword_claims=False)
    result = router.route(request_)
    assert calls == [("manage_packages",
                      {"action": "remove", "package": package})], (
        request_, result.source, result.text)
    assert package in asked


@pytest.mark.parametrize("request_, arguments", [
    ("remove tmux", {"action": "remove", "package": "tmux"}),
    ("install htop", {"action": "install", "package": "htop"}),
    ("update my system", {"action": "update"}),
])
def test_a_semantic_claim_the_barrier_does_not_fire_on_keeps_its_card(
        stage, request_, arguments):
    router, calls, _asked = stage
    _semantic_claims_packages(router, calls, keyword_claims=False)
    result = router.route(request_)
    assert result.source == "semantic", (request_, result.source, result.text)
    assert calls == [("manage_packages", arguments)]
