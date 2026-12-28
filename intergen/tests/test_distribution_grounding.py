# SPDX-License-Identifier: GPL-3.0-or-later
"""Check what both model routes receive, including an already verified page."""

import pytest

from intergen.tests.test_truth_screens import _router


@pytest.fixture(scope="module", params=[True, False], ids=["locked", "native"])
def router(request):
    return _router(locked=request.param)


PAGE = ("A verified page on the desktop.", "Desktop guide", "GNOME desktop")
ORIGIN = "Linux From Scratch 13.0"


@pytest.mark.parametrize("tools", [True, False])
@pytest.mark.parametrize("supplied", [True, False])
def test_selected_facts_precede_the_page_and_keep_its_citation(router, monkeypatch, tools, supplied):
    def lookup(question):
        assert not supplied
        return PAGE

    monkeypatch.setattr(router, "_wiki_grounding", lookup)
    question = "Which desktop does this distribution use?"
    if supplied:
        block, kind, citation, passage = router._grounding_of(question, for_tools=tools, page=PAGE)
    elif tools:
        block, kind, citation, passage = router._tool_route_grounding(question, to="test")
    else:
        given = router._try_llm_freeform(question, decide_only=True).handed_on
        block, kind = given.grounding, given.grounding_kind
        citation, passage = given.citation, given.passage
    assert (kind, citation, passage) == ("wiki", *PAGE[1:])
    assert block.endswith(PAGE[0])
    assert ORIGIN in block and "Wayland" in block and "rolling" in block
    assert "Chronicle" not in block and "LUKS" not in block


def test_without_a_page_only_sourced_facts_are_added(router, monkeypatch):
    monkeypatch.setattr(router, "_wiki_grounding", lambda q: (None, None, None))
    text, kind, citation, passage = router._grounding_of("Does it ship with an office suite?")
    assert kind == "the_distribution" and citation is passage is None
    assert "LibreOffice" in text and "guess" in text and "nftables" not in text


@pytest.mark.parametrize("question", [
    "How do I get the desktop on this OS?", "How do I update InterGenOS?",
    "Is Fedora a rolling distribution?", "Does Firefox have a forum?",
    "Does my laptop support secure boot?", "Who maintains my package repository?",
    "What does this file say about InterGenOS?", "What version of InterGenOS am I running?",
    "Which CPU is in this system?", "What is the memory usage on this system?",
    "Write a summary of this distribution", "Does this game support Linux?",
    "What is the default shell in Ubuntu?", "Does this app support systemd?",
    "Which browser am I using on InterGenOS?", "Can you look up this distro?",
])
def test_other_subjects_and_instructions_keep_the_page_alone(router, question):
    assert router._grounding_of(question, page=PAGE) == (PAGE[0], "wiki", *PAGE[1:])


@pytest.mark.parametrize("question", [
    "Does it use GNOME?", "Is it Debian?", "Who makes it?", "What licence does it use?",
    "Does this have a firewall?", "Is there a support forum?",
])
def test_it_cannot_take_the_place_of_an_earlier_subject(router, monkeypatch, question):
    monkeypatch.setattr(router, "_turn_previous_ask", "Tell me about a spreadsheet program")
    assert router._grounding_of(question, page=PAGE) == (PAGE[0], "wiki", *PAGE[1:])
    block, *_ = router._grounding_of("Does this operating system use GNOME?", page=PAGE)
    assert ORIGIN in block


def test_the_assistants_own_turn_keeps_priority(router, monkeypatch):
    from intergen.class_routes import the_assistant
    monkeypatch.setattr(router, "_turn_is_of_the_assistant", True)
    monkeypatch.setattr(the_assistant, "told_to_the_model", lambda r, q: "Assistant facts")
    assert router._grounding_of("Who makes it?") == ("Assistant facts", "the_assistant", None, None)


def test_a_tentative_assistant_label_does_not_hide_the_named_os(router, monkeypatch):
    from intergen.class_routes import the_assistant

    question = "Who is responsible for developing this OS?"
    monkeypatch.setattr(router, "_turn_is_of_the_assistant", True)
    assert the_assistant.told_to_the_model(router, question) is None
    block, kind, citation, passage = router._grounding_of(question, page=PAGE)
    assert "InterGenJLU leads" in block and block.endswith(PAGE[0])
    assert (kind, citation, passage) == ("wiki", *PAGE[1:])
