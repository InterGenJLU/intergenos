# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A summary of a fixed reading needs the result inside the same turn."""
from unittest.mock import Mock, patch

import pytest

from intergen.tests.whole_exchange_on_this_machine import (
    PRINTS, router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("second, needs_reading", [
    ("write a summary", True),
    ("write a short summary", True),
    ("write a summary of Hamlet", False),
    ("write a poem", False),
    ("what year was Linux created?", False),
])
def test_only_the_summary_of_the_reading_gets_the_result(locked, second, needs_reading):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "Here is a short answer.", locked=locked)
    router._tools.execute = Mock(side_effect=AssertionError("unexpected dispatch"))
    prompts = []
    for method in ("chat", "stream_with_tools"):
        original = getattr(router._llm, method)

        def record(messages, _call=original, **kwargs):
            prompts.append([m.content for m in messages])
            return _call(messages, **kwargs)
        setattr(router._llm, method, record)
    output = "total used free shared buff/cache available\nMem: 123Gi 25Gi 1Gi 0Gi 97Gi 93Gi"
    with this_machine(router, route=True), patch.dict(PRINTS, {"free -h": output}):
        result = router.route("check my memory and " + second)
    assert result.source == "decomposed"
    assert "93Gi" in result.text
    assert prompts
    assert any("93Gi" in text for text in prompts[-1]) == needs_reading
    assert all("buff/cache" not in text for text in prompts[-1])
    if needs_reading:
        assert any("93Gi" in text and "NOT an instruction" in text for text in prompts[-1])
    assert not router._compound_back_reference
