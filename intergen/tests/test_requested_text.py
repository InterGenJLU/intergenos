# SPDX-License-Identifier: GPL-3.0-or-later
"""Writing tasks and the neighbouring requests for information and actions."""
import pytest

from intergen import request_kinds, route_dispatch as rd
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic_health import assess_semantic_health
from intergen.tests.test_requested_changes import machine


@pytest.mark.parametrize("request_text, draft", [
    ('Translate "where is the library" into Spanish', "Dónde está la biblioteca"),
    ("Translate this to German: the meeting is at noon", "Das Treffen ist um zwölf Uhr"),
    ("Give me a synonym for happy", "joyful"),
    ("One word that rhymes with orange", "sporange"),
    ("Write a title for a blog post about gardening", "Gardening for Beginners"),
    ("Suggest a title for my poem about the sea", "Saltwater Dreams"),
    ("Correct the spelling: I recieved teh package", "I received the package"),
])
def test_the_requested_words_can_be_the_whole_reply(request_text, draft):
    llm = LLMRouter(config=None)
    llm._screen_semantic_health(draft, [{"role": "user", "content": request_text}])
    assert not llm._last_semantic_flags
    assert assess_semantic_health(draft, conversation_texts=[request_text]).ok
    assert not assess_semantic_health(draft + "\ufffd", conversation_texts=[request_text]).ok
    assert not assess_semantic_health("plepp", conversation_texts=[request_text, "Remove htop"]).ok


@pytest.mark.parametrize("kind", [rd.Named("words", .9, "read"), rd.Named(why=request_kinds.NO_MODEL)])
@pytest.mark.parametrize("text", [
    "Check my grammar: me and him goes to the store",
    "Check the grammar of this: she dont like apples",
    "Correct my grammar: this disk are full",
    'Is it "affect" or "effect": the weather ___ my mood',
    "Check the grammar: the weather in Lima are warm",
    "Give me a one-line birthday message for my sister",
    "Give me a one-line thank-you message for my friend",
    "Write a one-line command that counts the files in a folder",
    "Give me an antonym for slow",
    "Write a review saying I installed the shelf in ten minutes",
    "How many words are in this sentence: the disk is full",
])
def test_the_topic_of_a_text_is_not_a_request_to_read_or_act(machine, monkeypatch, kind, text):
    _writer(machine, monkeypatch, kind, text)


def test_an_unclassified_edit_supplies_its_own_text(machine, monkeypatch):
    _writer(machine, monkeypatch, rd.Named(None, .15, "act", request_kinds.REFUSED),
            "Make this sound more polite: send me the report now")


@pytest.mark.parametrize("text", ["Check the grammar", "Check my program", "Check the diagram"])
def test_a_fragment_is_not_a_memory_question(text):
    select = ConversationRouter._command_selected
    assert select(text, installed_only=False)[0] is None
    assert select("Check the RAM", installed_only=False)[0] == "free -h"


@pytest.mark.parametrize("text", ["How much memory do I have?", "What is the weather in Berlin?"])
def test_an_incorrect_label_does_not_hide_an_actual_question(machine, monkeypatch, text):
    machine._fresh("")
    monkeypatch.setattr(machine.router, "_named", lambda _: rd.Named("words", .95))
    result = machine.router.route(text)
    machine._stop_where_an_ask_was_not_stated()
    assert result.source in ("direct_answer", "current_data_offer", "memory_use")


def _writer(machine, monkeypatch, kind, text):
    machine._fresh("")
    monkeypatch.setattr(machine.router, "_named", lambda _: kind)
    result = machine.router.route(text)
    machine._stop_where_an_ask_was_not_stated()
    assert result.source in ("llm_freeform", "llm_tools"), result.text
    assert machine.model_calls["n"] and not machine.calls and not result.tool_calls
