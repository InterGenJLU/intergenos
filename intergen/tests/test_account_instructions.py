# SPDX-License-Identifier: GPL-3.0-or-later
"""Instructions about an account must not send a package request."""

import pytest

from intergen.tests.test_requested_changes import machine


@pytest.mark.parametrize("question", [
    "How do I remove an account?", "How can I delete my account?",
    "How to remove a local account", "How should I remove a standard account?",
    "How would I delete a local user account?", "How do I delete a user account?",
])
def test_removal_in_settings(machine, question):
    machine._fresh("")
    reply = machine.router.route(question)
    assert "Users" in reply.text and "Remove User" in reply.text and "files" in reply.text
    assert "pkm" not in reply.text
    assert not (machine.model_calls["n"] or machine.calls or reply.tool_calls)
