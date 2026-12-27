"""A saved session and an explicitly remembered name are separate records."""

import sqlite3
from unittest.mock import patch

import pytest

from intergen.interfaces.types import HardwareTierLevel
from intergen.memory import MemoryManager
from intergen.tests.test_truth_screens import _router
from intergen.tests.tool_process_fixture import the_program_is_started_here


@pytest.fixture(scope="module", params=[True, False], ids=["locked", "native"])
def desktop(request):
    tier = HardwareTierLevel.TIER_1 if request.param else HardwareTierLevel.TIER_2
    with the_program_is_started_here():
        yield _router(locked=request.param, tier=tier)


@pytest.fixture
def router(desktop, tmp_path, monkeypatch):
    # Reset writes a session. The shared router must never reset against
    # a previous test's store after pytest has removed its directory.
    monkeypatch.setattr(desktop, "_memory", MemoryManager(db_path=tmp_path / "facts.db"))
    monkeypatch.setattr(desktop._conv, "memory_session_id", None)
    desktop.reset_conversation_state()
    return desktop


def answer(router, question):
    reply = router.route(question)
    assert reply.handled and not reply.used_llm and not reply.tool_calls
    assert not router._conv.pending_action_offer
    return reply.text


@pytest.mark.parametrize("question", [
    "what did we talk about yesterday?",
    "what did I ask you earlier?",
    "do you remember our last conversation?",
    "what did we talk about last week?",
    "can you see my old chats?",
    "show me our previous conversations",
    "Where can I find my chat history?",
    "Can we pick up our last chat?",
    "How do I reopen an earlier session?",
    "Do you remember what we talked about earlier today?",
    "What did we discuss the other day?",
    "Can I read our conversations from yesterday?",
    "What was my last question?",
    "Can you remember things from previous conversations?",
    "Where are my saved chats?",
    "What did I say last time?",
])
def test_show_how_to_return_without_claiming_a_topic(router, question):
    router._memory.store("name", "Robin")
    text = answer(router, question)
    assert "Sessions" in text and "sessions" in text and "on this machine" in text
    assert "Robin" not in text
    assert "discussed" not in text


def test_session_list_does_not_require_a_fact_store(router):
    router._memory = None
    assert "Sessions" in answer(router, "show me our previous conversations")
    assert "unavailable" in answer(router, "do you remember my name?").lower()


@pytest.mark.parametrize("question", [
    "do you remember my name?", "Do you know my name?", "What's my name?",
    "Can you tell me my name?", "What is my name?", "Have you saved my name?",
])
def test_my_name_is_the_exact_live_fact(router, question):
    router._memory.store("dog's name", "Pepper")
    empty = answer(router, question)
    assert "Remember that my name is" in empty and "Pepper" not in empty
    assert "Robin" in answer(router, "Remember that my name is Robin")
    named = answer(router, question)
    assert "Robin" in named and "Pepper" not in named
    answer(router, "Forget my name")
    assert "Remember that my name is" in answer(router, question)
    assert router._memory.get("dog's name") == "Pepper"


def test_broken_store_is_not_an_empty_store(router):
    with patch.object(router._memory, "_get_conn", side_effect=sqlite3.OperationalError("read failed")):
        text = router._memory.format_saved_name()
    assert "couldn't read" in text and "Remember that" not in text


def test_an_unrelated_question_lapses_a_pending_offer(router):
    router._conv.pending_memory_offer = ("preference", "editor", "vim", "I like vim")
    assert "Sessions" in answer(router, "what did we talk about yesterday?")
    assert router._conv.pending_memory_offer is None
    assert router._memory.get("editor") is None


def test_the_last_name_saved_wins_despite_capitalization(router):
    answer(router, "Remember that my name is Lee")
    answer(router, "Remember that my Name is Sam")
    assert "Sam" in answer(router, "do you remember my name?")
    answer(router, "Remember that my name is Robin")
    assert "Robin" in answer(router, "do you remember my name?")


@pytest.mark.parametrize("question", [
    "remember our last conversation", "delete my previous conversations",
    "what did I install yesterday?", "is my name in that file?",
    "write a story about our last conversation", "show me my old photos",
    "remember my name is Pat", "translate 'do you remember my name?'",
    "how can I access my last terminal session?", "what did my dog say?",
    "what is my computer's name?", "open my old chats and email them",
])
def test_different_subject_or_action(question):
    from intergen.class_routes.the_assistant import recall_question
    assert recall_question(question) is None
