# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Plain upgrade requests reach the package tool with the requested target.

The keyword-stage recorder is the consumer boundary: it records the call
without running any command or raising a review card. Questions about an
upgrade must remain outside the action pattern.
"""
import pytest

from intergen.tests.test_the_keyword_builders_hand_each_tool_its_object import (
    _no_wiki_index, stage,  # noqa: F401
)


@pytest.mark.parametrize("request_,arguments", [
    ("upgrade htop", {"action": "update", "package": "htop"}),
    ("upgrade my system", {"action": "update"}),
    ("upgrade all my packages", {"action": "update"}),
    ("upgrade the system please", {"action": "update"}),
    ("update htop", {"action": "update", "package": "htop"}),
    ("update everything", {"action": "update"}),
])
def test_plain_upgrade_reaches_the_package_tool(stage, request_, arguments):
    router, calls, _launcher = stage
    router._turn_typed_text = request_  # the turn's text as typed, as a routed turn holds it
    result = router._try_keyword_match(request_)
    assert result.handled
    assert result.source == "keyword"
    assert not result.used_llm
    assert calls == [("manage_packages", arguments)]


@pytest.mark.parametrize("request_", [
    "how do I upgrade htop",
    "should I upgrade htop",
    "why upgrade htop",
    "what happens when I upgrade htop",
])
def test_a_question_about_upgrading_is_not_an_upgrade_request(stage, request_):
    router, calls, _launcher = stage
    router._try_keyword_match(request_)
    assert not any(name == "manage_packages" for name, _arguments in calls)
