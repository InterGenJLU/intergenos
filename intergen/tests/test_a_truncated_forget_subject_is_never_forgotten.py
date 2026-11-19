# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A forget subject ends at a sentence's end, and a truncated subject is never forgotten.

THE DEFECT, read on the tree in intergen/memory.py. A forget pattern's capture runs to the end of the message, so
"forget my car. what's my ip" captured "my car. what's my ip" as ONE subject: the parser's verdict said the request was
the forget alone, the hold for a forget joined to a request could not see the second request, an entry above the
memory entry answered the request with the forget dropped, or the memory entry answered that no memory matched "my
car. what's my ip" while the car stayed stored. The reset phrase's subject was read the same way ("clear all my facts
about my car. what's my ip").

THE RULE these cases hold the parser to. A subject that runs past a sentence's end (a full stop, a question mark, an
exclamation mark or an ellipsis, then more words) is more than the forget: the verdict is the declined one, naming
the subject in front of the end and the request behind it, and nothing is forgotten.

THE INVARIANT. A truncated subject is NEVER forgotten: every wording ends as the forget of its whole subject or as the
declined verdict with its clause. A full stop that ends no sentence (a title, an initial, a.m. and p.m., a decimal,
an address, a version) leaves the subject whole; a full stop the parser cannot tell from a sentence's end is
declined, never cut and forgotten.

Each row's verdict is in its case's name.
"""
from __future__ import annotations

import pytest

from intergen.memory import MemoryManager, _FORGET_DECLINED, _RESET_RE
from intergen.tests.routing_suite import harness

# A subject that runs past a sentence's end: the declined verdict with its clause (the subjects named in front of
# the end, the rest of the request beside the forget).
DECLINED_WITH_ITS_CLAUSE = (
    pytest.param("forget my car. what's my ip", ("my car",), "what's my ip",
                 id="a_full_stop_then_a_request_is_declined_with_its_clause"),
    pytest.param("forget my car? what time is it", ("my car",), "what time is it",
                 id="a_question_mark_then_a_request_is_declined_with_its_clause"),
    pytest.param("forget my car! what's my hostname", ("my car",), "what's my hostname",
                 id="an_exclamation_mark_then_a_request_is_declined_with_its_clause"),
    pytest.param("forget my car... actually never mind", ("my car",), "actually never mind",
                 id="an_ellipsis_then_more_words_is_declined_with_its_clause"),
    pytest.param("forget my car… actually never mind", ("my car",), "actually never mind",
                 id="an_ellipsis_character_then_more_words_is_declined_with_its_clause"),
    pytest.param("forget the server at 192.0.2.5. what's my ip", ("the server at 192.0.2.5",), "what's my ip",
                 id="an_address_then_a_full_stop_and_a_request_is_declined_with_its_clause"),
    pytest.param("forget my car. what's my ip. who am i", ("my car",), "what's my ip. who am i",
                 id="two_sentences_behind_the_forget_are_declined_as_one_clause"),
    pytest.param("forget my car and my editor. what's my ip", ("my car", "my editor"), "what's my ip",
                 id="two_subjects_then_a_full_stop_are_declined_naming_both"),
    pytest.param("tell me a joke and forget my car. what's my ip", ("my car",), "tell me a joke; what's my ip",
                 id="a_clause_on_each_side_is_declined_naming_both_clauses"),
    pytest.param("forget it. what's my ip", (), "what's my ip",
                 id="a_subject_naming_nothing_then_a_request_is_declined_with_its_clause"),
    pytest.param("delete the memory about my car. who am i", ("my car",), "who am i",
                 id="the_delete_form_then_a_request_is_declined_with_its_clause"),
    pytest.param("clear all my facts about my car. what's my ip", ("my car",), "what's my ip",
                 id="the_reset_phrase_subject_behind_then_a_request_is_declined_with_its_clause"),
    pytest.param("about my car. what's my ip, clear all my facts", ("my car",), "what's my ip",
                 id="the_reset_phrase_subject_in_front_then_a_request_is_declined_with_its_clause"),
)

# A full stop that ends no sentence, or closes the request: the forget of the whole subject.
FORGOTTEN_WHOLE = (
    pytest.param("forget my appointment with dr. smith", "my appointment with dr. smith",
                 id="a_title_dr_smith_is_the_forget_of_the_whole_subject"),
    pytest.param("forget j. smith's phone number", "j. smith's phone number",
                 id="an_initial_j_smith_is_the_forget_of_the_whole_subject"),
    pytest.param("forget my 9 a.m. meeting", "my 9 a.m. meeting",
                 id="a_m_is_the_forget_of_the_whole_subject"),
    pytest.param("forget the meeting at 3 p.m. tomorrow", "the meeting at 3 p.m. tomorrow",
                 id="p_m_is_the_forget_of_the_whole_subject"),
    pytest.param("forget the server at 192.0.2.5", "the server at 192.0.2.5",
                 id="an_address_is_the_forget_of_the_whole_subject"),
    pytest.param("forget that i use python v2.0", "i use python v2.0",
                 id="a_version_is_the_forget_of_the_whole_subject"),
    pytest.param("forget that my screen is 15.6 inches", "my screen is 15.6 inches",
                 id="a_decimal_is_the_forget_of_the_whole_subject"),
    pytest.param("forget my u.s. address", "my u.s. address",
                 id="dotted_letters_are_the_forget_of_the_whole_subject"),
    pytest.param("forget my car...", "my car",
                 id="an_ellipsis_closing_the_request_is_the_forget_of_the_whole_subject"),
    pytest.param("forget my car.", "my car",
                 id="a_full_stop_closing_the_request_is_the_forget_of_the_whole_subject"),
    pytest.param("forget my car. thanks", "my car",
                 id="a_courtesy_behind_the_full_stop_is_the_forget_of_the_whole_subject"),
    pytest.param("clear all my facts about my car.", "my car",
                 id="the_reset_phrase_subject_closing_the_request_is_the_forget_of_the_whole_subject"),
    pytest.param("about my car, clear all my facts", "my car",
                 id="the_reset_phrase_subject_in_front_is_the_forget_of_the_whole_subject"),
)

# Every wording of 268's table, with the full-stop joins in both orders, and each forget on its own.
REQUESTS = ("what's my ip", "who am i", "what time is it", "what's my hostname", "how do i check disk space",
            "is sshd running", "what kernel am i running")
FORGETS = ("forget my car", "forget my favorite color", "clear my memories")
JOINS = (" and ", ", and ", " and also ", ". ", "? ", "! ", "... ")


def _corpus():
    for request in REQUESTS:
        for forget in FORGETS:
            for join in JOINS:
                yield f"{request}{join}{forget}"
                yield f"{forget}{join}{request}"
    yield from FORGETS
    for row in DECLINED_WITH_ITS_CLAUSE + FORGOTTEN_WHOLE:
        yield row.values[0]


CORPUS = tuple(_corpus())

_CLOSING = ".!?,;: \t"
_COURTESY = ("please", "thanks", "thank you")


def _request_closed(text: str) -> str:
    """The request without the closing marks and courtesy it ends with, read independently of the parser."""
    text = text.lower()
    while True:
        last = text
        text = text.rstrip(_CLOSING)
        for word in _COURTESY:
            if text.endswith(word) and (len(text) == len(word) or not text[-len(word) - 1].isalnum()):
                text = text[:-len(word)]
        if text == last:
            return text


def _truncated(text: str, verdict) -> bool:
    """True when the verdict forgets a subject that more of the request runs on behind: only the request's closing
    marks and courtesy may follow a subject named last, and only the reset phrase one named in front of it."""
    if verdict is None or verdict == _FORGET_DECLINED or verdict == "__ALL__":
        return False
    lower, subject = text.lower(), verdict.lower()
    at = lower.rfind(subject)
    if at < 0:
        return True
    after = lower[at + len(subject):]
    if _request_closed(after) == "":
        return False
    rest = after.lstrip()
    return not (rest[:1] in (",", ";", ":") and _RESET_RE.search(rest) is not None)


@pytest.mark.parametrize("text, subjects, beside", DECLINED_WITH_ITS_CLAUSE)
def test_the_declined_verdict_with_its_clause(text, subjects, beside):
    verdict = MemoryManager.is_forget_request(text)
    assert verdict == _FORGET_DECLINED, (text, verdict)
    assert getattr(verdict, "subjects", None) == subjects, (text, getattr(verdict, "subjects", None))
    assert getattr(verdict, "beside", None) == beside, (text, getattr(verdict, "beside", None))


@pytest.mark.parametrize("text, subject", FORGOTTEN_WHOLE)
def test_the_forget_of_the_whole_subject(text, subject):
    verdict = MemoryManager.is_forget_request(text)
    assert verdict == subject and verdict != _FORGET_DECLINED, (text, verdict)


def test_no_wording_forgets_a_truncated_subject():
    truncated = [(text, MemoryManager.is_forget_request(text)) for text in CORPUS
                 if _truncated(text, MemoryManager.is_forget_request(text))]
    assert truncated == []
    assert len(CORPUS) == 7 * 3 * 7 * 2 + 3 + len(DECLINED_WITH_ITS_CLAUSE) + len(FORGOTTEN_WHOLE)


def test_the_invariant_check_sees_a_truncated_subject():
    """The control: the check above flags a forget of a cut subject, and passes the whole one."""
    assert _truncated("forget my appointment with dr. smith", "my appointment with dr")
    assert _truncated("forget my car. what's my ip", "my car")
    assert not _truncated("forget my appointment with dr. smith", "my appointment with dr. smith")
    assert not _truncated("forget my car. thanks", "my car")
    assert not _truncated("about my car, clear all my facts", "my car")


# The reply, read through the router at both floors, with a store of the case's own: the reset phrase's subject
# (the parser's second reading of a subject) is held like the named forget's, and nothing is forgotten.
FACTS = (("car", "a red hatchback"), ("favorite color", "blue"))
RESET_WITH_A_CLAUSE = ("clear all my facts about my car. what's my ip",
                       "about my car. what's my ip, clear all my facts")
INVENTORY = frozenset({"sshd.service", "nginx.service"})


@pytest.fixture(scope="module", params=sorted(harness.FLOORS))
def h(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, INVENTORY)
    try:
        yield made
    finally:
        made.close()


@pytest.mark.parametrize("text", RESET_WITH_A_CLAUSE)
def test_the_reset_phrase_subject_with_a_clause_is_declined_by_name_and_nothing_is_forgotten(
        h, monkeypatch, tmp_path, text):
    h._fresh("")
    store = MemoryManager(db_path=tmp_path / "facts.db")
    for key, value in FACTS:
        store.store(key, value)
    monkeypatch.setattr(h.router, "_memory", store)
    monkeypatch.setattr(h.router._conv, "memory_session_id", None)
    result = h.router.route(text, decide_only=True)
    assert result.source == "memory", (text, result.source, result.text)
    module = h.router_module
    split = module.analyze_query(module.read_request_frame(text).text, h.router._hardware_tier).needs_decomposition
    verdict = MemoryManager.is_forget_request(text)
    assert result.text == store.format_forget_response(_FORGET_DECLINED if split else verdict), (text, split)
    assert "what's my ip" in result.text or split, result.text
    assert {fact.key for fact in store.list_all()} == {key for key, _value in FACTS}
