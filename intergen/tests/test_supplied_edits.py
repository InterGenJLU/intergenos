# SPDX-License-Identifier: GPL-3.0-or-later
"""An edit of supplied prose must be distinguished from a change to a local object."""
import pytest

from intergen import route_dispatch as rd
from intergen.tests.test_requested_changes import machine
from intergen.words_asked import verb_on_words


@pytest.mark.parametrize("question", [
    "change this to past tense: I walk to school",
    "Could you change this to the present tense: I walked home",
    'change this to future tense "I walk home"',
    'Change "I walk home" to past tense',
    "Please change ‘I walk home’ to the past tense.",
])
def test_a_name_in_the_example_does_not_get_a_card(machine, monkeypatch, question):
    machine._fresh("")
    monkeypatch.setattr(machine.router, "_subject_names", lambda: ({"program": {"walk", "walked"}}, ""))
    monkeypatch.setattr(machine.router, "_named", lambda _: rd.Named("words", .9))
    result = machine.router.route(question)
    machine._stop_where_an_ask_was_not_stated()
    assert result.source in ("llm_freeform", "llm_tools"), result.text
    assert not machine.calls and not result.tool_calls
    assert verb_on_words(question) == "change"


@pytest.mark.parametrize("question", [
    "Change this to past tense", "change my password to this: blue", "change this to dark: evening",
    "change this to past tense: ", 'change "firefox" to the default browser',
    "change this to past tense: I walk home and restart nginx", 'change "notes.txt" to past tense',
    'change "I walk home" to past tense and save it', 'change this to past tense "I walk home" and reboot',
])
def test_the_edit_needs_a_passage_and_cannot_contain_a_second_act(question):
    assert not verb_on_words(question)
