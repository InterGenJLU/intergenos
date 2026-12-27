# SPDX-License-Identifier: GPL-3.0-or-later
"""A short second question uses the same sources as a complete question."""

import pytest

from intergen import route_dispatch as rd
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, the_model_drafts


@pytest.fixture(scope="module", params=[True, False], ids=["locked", "native"])
def conversation(request):
    locked = request.param
    router = router_without_a_model(locked=locked)
    return router, locked


def _talk(conversation, monkeypatch, first, reply, label):
    router, locked = conversation
    router.reset_conversation_state()
    commands = []
    def read(command, **kw):
        commands.append(command)
        return "10:00\nAM\nGMT" if "London" in command else "07:00\nPM\nJST"
    monkeypatch.setattr(router, "_run_fixed_command", read)
    monkeypatch.setattr(router, "_readonly_available", lambda _: True)
    def speak(text):
        the_model_drafts(router, "A warm bowl of pasta with tomato sauce.", locked=locked)
        result = router.route(text)
        router._append_history(text, result.text)
        return result
    prior = speak(first)
    commands.clear()
    monkeypatch.setattr(router, "_named", lambda text: rd.Named(label, .94))
    result = speak(reply)
    assert router._turn_typed_text == reply
    return prior, result, commands


@pytest.mark.parametrize("reply", ["and in London?", "in London?", "what about London?"])
def test_another_clock(conversation, monkeypatch, reply):
    first, result, commands = _talk(conversation, monkeypatch, "what time is it in Tokyo?", reply, "web")
    assert "Asia/Tokyo" in first.text
    assert "Europe/London" in result.text and "10:00 AM GMT" in result.text
    assert commands == ["env TZ=Europe/London date +%-I:%M%n%p%n%Z"] and not result.used_llm


@pytest.mark.parametrize("reply", ["who makes it?", "who created it?", "who maintains it?"])
def test_the_author_of_the_system(conversation, monkeypatch, reply):
    first, result, commands = _talk(conversation, monkeypatch, "what is InterGenOS?", reply, "words")
    assert "InterGenOS" in first.text
    assert "InterGenJLU" in result.text and result.source == "explain" and not commands


@pytest.mark.parametrize("reply", ["make it vegetarian", "make it for two people", "make it longer", "make it funnier"])
def test_edit_the_recipe(conversation, monkeypatch, reply):
    _, result, commands = _talk(conversation, monkeypatch, "what's a good pasta recipe?", reply, "words")
    assert result.source in ("llm_tools", "llm_freeform") and result.used_llm
    assert not commands and not result.tool_calls and not conversation[0]._conv.pending_action_offer
