# SPDX-License-Identifier: GPL-3.0-or-later
"""A local clock question, including a request worded as an imperative."""

import pytest

from intergen.tests.test_requested_changes import machine


@pytest.mark.parametrize("text", ["Give me the time", "Do you know the time?",
                                  "Give me the time right now, please."])
def test_clock(machine, text):
    machine._fresh("")
    result = machine.router.route(text)
    assert result.source == "direct_answer"
    assert machine.calls == [["run_command", {"command": "date '+%-I:%M %p %Z'"}]]
    assert not machine.model_calls["n"]
