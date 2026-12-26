# SPDX-License-Identifier: GPL-3.0-or-later
"""A change without a supported action or a unique target needs a concrete next step."""

from unittest.mock import Mock

import pytest

from intergen.state_cache import StateCache
from intergen.tests.routing_suite import harness


@pytest.fixture(scope="module", params=harness.FLOORS)
def machine(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        made.router._state_cache = StateCache()
        made.router._state_cache.get_system_map_data = Mock(return_value="Memory used by a program: 1 MB")
        made.router._state_cache.refresh_dynamic = Mock()
        yield made
    finally:
        made.close()


@pytest.mark.parametrize("stream", [False, True])
def test_ending_an_unspecified_program_is_no_memory_reading(machine, stream):
    machine._fresh("")
    result = machine.router.route("Kill whatever's eating my memory.", decide_only=stream)
    assert result.source == "erasure_caution"
    assert "System Monitor" in result.text and "haven't stopped" in result.text
    assert not machine.calls and not machine.model_calls["n"]
    machine._fresh("")
    inquiry = machine.router.route("Which process is eating memory?", decide_only=True)
    assert inquiry.source == "direct_answer"
