# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A second independent question does not inherit a sibling's answer."""
from unittest.mock import Mock

import pytest

from intergen.interfaces.types import MessageRole
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("first, second", [
    ("How do I check disk usage", "in which month does spring start?"),
    ("How do I update software", "from which language does algebra come?"),
    ("how do I check the firewall", "what's the capital of France?"),
    ("how do I set up NFS sharing between two InterGenOS machines", "how tall is Mount Everest?"),
])
def test_the_model_only_sees_the_second_question(first, second, locked):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "A separate answer for this question.", locked=locked)
    router._tools.execute = Mock(side_effect=AssertionError("unexpected dispatch"))
    asked = []
    for name in ("chat", "stream_with_tools"):
        original = getattr(router._llm, name)

        def keep(messages, _call=original, **kwargs):
            asked.append([(m.role, m.content) for m in messages])
            return _call(messages, **kwargs)
        setattr(router._llm, name, keep)

    question = first + ", and " + second
    with this_machine(router, route=True):
        router._append_history("Earlier conversation", "Earlier answer")
        result = router.route(question)
    assert result.source == "decomposed"
    assert asked[-1][-1] == (MessageRole.USER, second)
    assert not any(first in text for _, text in asked[-1])
    assert (MessageRole.ASSISTANT, "Earlier answer") in asked[-1]
    assert router._conv.transcript == [
        ("Earlier conversation", "Earlier answer"), (question, result.text)]
