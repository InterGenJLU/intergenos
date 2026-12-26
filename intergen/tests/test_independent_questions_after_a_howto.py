# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question after instructions keeps its own words and its own answer."""
from unittest.mock import Mock, patch

import pytest

from intergen.decomposer import analyze_query
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("second", [
    "at what temperature does water boil?",
    "in which year was Linux created?",
    "in which mountain range is Everest?",
    "by what name is Venus known?",
])
def test_two_questions(second):
    first = "how do I install software"
    parts = analyze_query(first + ", and " + second, HardwareTierLevel.TIER_1, record=False)
    assert parts.sub_queries == [first, second]
    assert "two questions" in parts.response_prefix


@pytest.mark.parametrize("question", [
    "how do I set a timer and at what time?",
    "how do I install Firefox and in which folder is it stored?",
    "where and at what time does the train arrive?",
    "who wrote Hamlet and in what year?",
    "how do I set a backup and at what time should it run?",
    "who painted the Mona Lisa and in which museum is it displayed?",
    'write a note saying "who sang it and in what year was the album released?"',
])
def test_no_second_request(question):
    assert not analyze_query(question, HardwareTierLevel.TIER_1, record=False).needs_decomposition


@pytest.mark.parametrize("locked", [True, False])
def test_ready_answer_leaves_the_second_question_intact(locked):
    router = router_without_a_model(locked=locked)
    router._tools.execute = Mock(side_effect=AssertionError("teaching cannot run a tool"))
    the_model_drafts(router, "Water boils at 100 degrees Celsius at sea level.", locked=locked)
    first = "how do I install software"
    second = "at what temperature does water boil?"
    howto = router._try_explain
    seen = []

    def explain(text, **kwargs):
        seen.append(text)
        if text.startswith(first):
            from intergen.interfaces.types import RouteResult
            return RouteResult(text="Use pkm install.", source="explain", handled=True), True
        return howto(text, **kwargs)

    model = "chat" if locked else "stream_with_tools"
    with this_machine(router, route=True), patch.object(router, "_try_explain", explain), \
            patch.object(router._llm, model, wraps=getattr(router._llm, model)) as asked:
        answer = router.route(first + ", and " + second)
    assert answer.source == "decomposed"
    assert first in seen
    assert "pkm install" in answer.text
    assert "100 degrees" in answer.text
    assert asked.call_args.args[0][-1].content == second
    router._tools.execute.assert_not_called()
