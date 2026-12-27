# SPDX-License-Identifier: GPL-3.0-or-later
"""A problem without a subject calls for the subject before any diagnosis."""

import pytest

from intergen.tests.test_requested_changes import machine


@pytest.mark.parametrize("text", [
    "It won't work", "That doesn't work!", "It’s not working", "This is broken.",
    "Help, it stopped working", "It will not work.", "Please help, it keeps failing",
])
def test_ask_first(machine, text):
    machine._fresh("")
    result = machine.router.route(text)
    assert result.answer_linkage.kind == "clarify"
    assert "What" in result.text and "?" in result.text
    assert not (machine.model_calls["n"] or machine.calls or result.tool_calls)


@pytest.mark.parametrize("stream", [False, True])
def test_the_person_names_the_problem(machine, stream):
    machine._fresh("")
    first = machine.router.route("It won't work", decide_only=stream)
    assert first.answer_linkage.kind == "clarify"
    reply = machine.router.route("My printer won't work", decide_only=stream)
    assert "Printers" in reply.text and "lpstat" in reply.text
    assert not (machine.calls or machine.model_calls["n"])


def test_the_subject_already_stands_in_the_question(machine):
    machine._fresh("")
    result = machine.router.route("My printer won't work")
    assert "Printers" in result.text
    assert result.source == "explain"
