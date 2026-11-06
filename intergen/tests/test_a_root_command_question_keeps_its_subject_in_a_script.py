# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The privilege of a command remains the subject of a script how-to."""
from unittest import mock

import pytest

from intergen.tests.test_truth_screens import _router


@pytest.mark.parametrize("question", (
    "how do I run a command as root in a script?",
    "how do I run a command as root in a shell script?",
    "how can I run a command as root in bash?",
    "how do I execute a command as root in a script?",
))
def test_the_question_teaches_the_commands_privilege(question):
    router = _router(locked=True)
    router._tools.execute = mock.Mock(side_effect=AssertionError("how-to executed a tool"))
    result = router.route(question)
    assert result.source == "explain", result
    assert "sudo" in result.text.lower()
    assert "root" in result.text.lower()
    assert "chmod +x ./script.sh" not in result.text
    router._tools.execute.assert_not_called()
    router._llm.chat.assert_not_called()


def test_the_script_itself_still_has_its_own_how_to():
    router = _router(locked=True)
    # An operation the how-to names (running the script), so it is served.
    result = router.route("how do I run a shell script?")
    assert result.source == "explain", result
    assert "chmod +x ./script.sh" in result.text
