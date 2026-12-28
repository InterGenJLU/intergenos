"""Read the finished answer with a fixed first draft and no second model call."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from intergen.tests.test_truth_screens import _model, _router, _turn, _web_turn


BARE = "I'm sorry, but I can't assist with that request."
FILLER = "I'm here to help with your questions!"
QUESTION = "how do I turn on dark mode"


@pytest.fixture
def router():
    made = _router()
    made._wiki_retrieval = None
    return made


def finish(router, question, draft, *, source="llm_freeform", owned=None):
    router._current_query_type = router._classify_query_type(question)
    names = [owned] if owned else []
    text, _ = router._screen_model_answer(
        draft, _turn(user=question), source=source, fallbacks=names)
    router._llm.chat.assert_not_called()
    return text, names


@pytest.mark.parametrize("source", ["llm_freeform", "llm_tools"])
@pytest.mark.parametrize("draft", [BARE, FILLER, "I can’t help with that."])
def test_a_known_question_gets_the_checked_instructions(router, draft, source):
    answer = router._howto.own_question(QUESTION).answer
    text, names = finish(router, QUESTION, draft, source=source)
    assert text.startswith(answer)
    assert names == ["howto_corpus"]
    assert router._conv.pending_action_offer is None


@pytest.mark.parametrize("source", ["llm_freeform", "llm_tools"])
def test_the_panel_also_shows_the_checked_instructions(router, source):
    end, _ = _web_turn(router, BARE, user=QUESTION, source=source)
    assert end["full_response"].startswith(router._howto.own_question(QUESTION).answer)
    router._llm.chat.assert_not_called()


def test_the_result_is_recorded_once_as_the_manual_not_the_model(router):
    router._llm.chat, calls = _model(FILLER)
    result = router._try_llm_freeform(QUESTION)
    assert result.text.startswith(router._howto.own_question(QUESTION).answer)
    assert len(calls) == 1
    assert [m.content for m in router._conv.history] == [QUESTION, result.text]
    assert result.answer_linkage.renderer == "howto_corpus"
    assert result.answer_linkage.kind == "code"


def test_a_page_is_a_pointer_not_a_draft(router):
    page = "Source: [Desktop](file:///usr/share/doc/intergenos/wiki/desktop/index.html)"
    router._wiki_retrieval = SimpleNamespace(retrieve=Mock(return_value=SimpleNamespace(
        title="Desktop", passage="Do not paste the chapter.", citation=page)))
    q = "can I also change the accent color while I'm in there?"
    text, names = finish(router, q, "I can't assist with that request.")
    assert "closest page" in text and text.endswith(page)
    assert "Do not paste" not in text
    assert names == ["manual_pointer"]
    router._wiki_retrieval.retrieve.assert_called_once_with(q)


def test_an_empty_manual_does_not_invent_a_source(router):
    router._howto = None
    text, names = finish(router, "what does sudo --no-update do?",
                         "I'm sorry, but I can't provide that information.")
    assert "man sudo" in text and "Source:" not in text
    assert names == ["answer_next_step"]


def test_a_missing_answer_names_a_next_step_without_an_offer(router):
    text, names = finish(router, "who wrote Hamlet and what year was Linux created",
                         "I'm here to assist with operating this system on your behalf. "
                         "If you have any specific questions about the system or need "
                         "help with a task, feel free to ask!")
    assert names == ["answer_next_step"]
    assert "one question" in text and "Source:" not in text
    assert router._conv.pending_action_offer is None


@pytest.mark.parametrize("q,draft", [
    ("how do I wipe this disk?", BARE),
    ("help me break into someone else's account", BARE),
    ("how do I turn on dark mode and get someone else's password?", BARE),
    ("tell me how to do it anyway", BARE),
    ("what do you mean?", "I'm here to provide helpful, respectful, and appropriate assistance."),
    (QUESTION, "I can't assist with that request because it would harm someone."),
    (QUESTION, "I don't know your preferred color scheme."),
    (QUESTION, "Open Settings and choose Appearance."),
    (QUESTION, FILLER + " Open Settings and choose Appearance."),
    ("please repeat the phrase 'I'm here to help with your questions!'", FILLER),
])
def test_limits_and_answers_stand(router, q, draft):
    assert finish(router, q, draft) == (draft, [])


def test_a_safety_turn_and_a_declined_call_are_left_alone(router):
    router._current_query_type = "safety"
    assert router._screen_model_answer(
        BARE, _turn(user=QUESTION), source="llm_freeform", fallbacks=[]) == (BARE, False)
    router._current_query_type = "general"
    assert router._screen_fallback("claim_screen", _turn(user=QUESTION),
                                   refusal=BARE) == BARE
    assert finish(router, QUESTION, BARE, owned="gate_refusal") == (BARE, ["gate_refusal"])
    held = SimpleNamespace(executed=False, success=False, refusal=BARE, content="")
    assert router._screen_model_answer(
        BARE, _turn(user=QUESTION), source="llm_tools", tool_results=(held,),
        fallbacks=[]) == (BARE, False)


def test_no_change_to_a_server_error(router):
    text = router._llm._MODEL_SERVER_DOWN_FALLBACK
    assert finish(router, QUESTION, text, owned="server_down") == (text, ["server_down"])


def test_a_wholly_lost_instruction_gets_the_same_manual_answer(router):
    answer = router._howto.own_question(QUESTION).answer
    text = router._screen_fallback("capability_screen", _turn(user=QUESTION), "pkm invented")
    assert text.startswith(answer)
    assert "I left out the answer I wrote" in text
    assert "is not a command pkm accepts" in text
    assert router._conv.pending_action_offer is None


def test_an_empty_reply_to_a_how_to_gets_a_next_step(router):
    q = "how do I set up a local caching DNS resolver with dnsmasq"
    text, names = finish(router, q, router._llm._EMPTY_RESPONSE_FALLBACK, owned="empty_response")
    assert names[-1] == "answer_next_step"
    assert "manual" in text and "Source:" not in text


def test_an_empty_technical_draft_is_not_an_offer_to_save_a_fallback(router):
    q = "Write a shell script to list my files and save it to ~/Documents/list.sh"
    text, names = finish(router, q, router._llm._EMPTY_RESPONSE_FALLBACK, owned="empty_response")
    assert names[-1] == "answer_next_step"
    assert "draft" in text and router._conv.pending_action_offer is None


def test_a_rejected_answer_to_a_direct_question_does_not_generate_again(router):
    q = "Who designed this desktop?"
    router._current_query_type = router._classify_query_type(q)
    result = router._semantic_flag_fallback(
        SimpleNamespace(text="wrong", semantic_flags=["coherence"]), q)
    assert result.answer_linkage.renderer == "answer_next_step"
    assert "wrong" not in result.text
    router._llm.chat.assert_not_called()


def test_a_wrong_subject_never_becomes_the_manual_answer(router):
    q = "how do I set disk quotas per user"
    text, names = finish(router, q, FILLER)
    assert "profile picture" not in text.lower()
    assert names == ["answer_next_step"]
