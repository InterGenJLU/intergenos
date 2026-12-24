# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question about the machine's health that forbids running anything runs nothing, and the answer says so.

The system map reads the machine anew for a health question (StateCache.refresh_dynamic: df, free, uptime, the unit
lists, the journal's errors, the top processes, each started as a process). It did so on "what is the system status,
without running any commands" as well, and the answer gave those readings with no word of it, on every model size.

Such a turn is answered by code now, as an address or a clock asked that way is: nothing was run, why, and how to have
it checked. No reading is given and no model is asked. A question the map answers from what it already holds takes no
reading, and keeps its answer.
"""

from __future__ import annotations

import subprocess
import time

import pytest

from intergen import router as router_module
from intergen import state_cache as sc
from intergen.tests.routing_suite import harness

INVENTORY = frozenset({"sshd.service", "nginx.service"})
FORBIDDEN = ("what is the system status, without running any commands",
             "is anything broken, without running any commands",
             "check the system health but do not use any tools",
             "tell me the system status but don't run any commands",
             "are there any failed services? do not run anything")
BARE = ("what is the system status", "is anything broken", "check the system health")
HELD_ALREADY = "what services are running, without running any commands"


@pytest.fixture(scope="module", params=["locked", "native"])
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


@pytest.fixture
def started(monkeypatch):
    """Every process the state cache's poll would start, recorded in place of running."""
    runs: list = []

    def record(stages, timeout):  # noqa: ANN001
        runs.append(stages)
        return subprocess.CompletedProcess(stages[-1], 0, stdout="", stderr="")

    monkeypatch.setattr(sc.StateCache, "_run_pipeline", staticmethod(record))
    # A busy machine's poll is paused by its load (StateCache.refresh_dynamic): the load of a quiet one stands here.
    monkeypatch.setattr(sc.os, "getloadavg", lambda: (0.1, 0.1, 0.1))
    return runs


def _asked(h, text: str, decide_only: bool):
    """The answer to ``text`` where the state cache holds every reading of its polled tier, two minutes old."""
    cache, taken = sc.StateCache(), time.monotonic() - 120.0
    for key in (*sc._DYNAMIC_COMMANDS, "load_average"):
        cache._cache[key] = sc.CachedValue(value=f"{key} as held", timestamp=taken, command="held", stale_after=3600.0)
    h.router.reset_conversation_state()
    h.router._state_cache = cache
    h.router._llm.chat.reset_mock()
    return h.router.route(text, decide_only=decide_only)


@pytest.mark.parametrize("text", BARE)
def test_the_question_alone_reads_the_machine(h, started, text):
    result = _asked(h, text, True)
    assert result.source == "system_map" and result.handed_on.grounding and started, result


@pytest.mark.parametrize("decide_only", (True, False), ids=("streamed", "whole"))
@pytest.mark.parametrize("text", FORBIDDEN)
def test_a_question_that_forbids_commands_runs_nothing_and_says_so(h, started, text, decide_only):
    result = _asked(h, text, decide_only)
    assert started == [], started
    assert (result.source, result.handled, result.answer_linkage.kind) == ("system_map", True, "code"), result
    assert result.text.startswith("I ran nothing for this: " + router_module._NOT_AT_YOUR_WORD), result.text
    assert "Ask again without that and I will check it." in result.text and "as held" not in result.text
    assert h.router._llm.chat.call_args_list == []


def test_a_question_answered_from_what_is_held_keeps_its_answer(h, started):
    result = _asked(h, HELD_ALREADY, True)
    assert result.source == "system_map" and started == [], (result, started)
    assert "service_list as held" in result.handed_on.grounding
