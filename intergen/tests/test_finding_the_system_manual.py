"""The manual has an offline front page and an online edition."""

import pytest

from intergen.howto import named_outright
from intergen.interfaces.types import HardwareTierLevel
from intergen.tests.test_truth_screens import _router
from intergen.tests.tool_process_fixture import the_program_is_started_here


@pytest.fixture(scope="module", params=[True, False], ids=["locked", "native"])
def desktop(request):
    tier = HardwareTierLevel.TIER_1 if request.param else HardwareTierLevel.TIER_2
    with the_program_is_started_here():
        yield _router(locked=request.param, tier=tier)


@pytest.fixture
def router(desktop):
    desktop.reset_conversation_state()
    return desktop


def guide(router, text):
    reply = router.route(text)
    assert reply.source == "explain" and not reply.tool_calls and not reply.used_llm
    assert not router._conv.pending_search_offer
    assert not router._conv.pending_action_offer
    return reply.text


@pytest.mark.parametrize("question", [
    "is there a manual for this system?",
    "where can I read more about this system?",
    "Where can I read about this system?",
    "Where is the InterGenOS manual?",
    "Where can I find the wiki?",
    "Is there an offline manual?",
    "How do I open the user guide?",
    "Does InterGenOS have a manual?",
    "Where do I find documentation for this OS?",
    "Is there a user manual for this computer?",
    "Where can I learn more about InterGenOS?",
    "Where is the documentation for this operating system?",
    "How can I read the manual offline?",
])
def test_both_editions(router, question):
    text = guide(router, question)
    assert "/usr/share/doc/intergenos/wiki/index.html" in text
    assert "https://wiki.intergenos.org/" in text


@pytest.mark.parametrize("followup", [
    "look it up in the manual", "Can you check the manual for that?",
    "What does the manual say about that?",
])
def test_printer_setup_and_its_manual_followup(router, followup):
    first = guide(router, "how do I set up a printer?")
    assert "Add Printer" in first
    second = guide(router, followup)
    assert "Add Printer" in second
    assert "https://wiki.intergenos.org/" in second


@pytest.mark.parametrize("question", [
    "where can I read more about this system service?",
    "how do I open the manual for grep?", "is there a manual for this printer?",
    "where can I read the manual for this system's boot loader?",
    "write a user manual for this system", "delete the offline manual",
    "tell me how to check my printer", "where can I find the wiki for Firefox?",
])
def test_the_named_subject_stays_with_its_owner(question):
    assert named_outright(question) not in {"igos-learn", "net-how-do-i-add-a-printer"}


def test_a_manual_followup_requires_just_the_visible_guide(router):
    corpus = router._howto
    setup = guide(router, "how do I set up a printer?")
    assert "Enable Print Services" in setup
    again = "look it up in the manual"
    assert corpus.setup_followup(again, "") is None
    assert corpus.setup_followup(again, setup + "\n\nA different subject.") is None
    assert corpus.setup_followup("look that up on the web", setup) is None
    assert corpus.setup_followup("look it up in the manual and print it", setup) is None
    entry = corpus.setup_followup(again, setup)
    assert entry.doc_source == "wiki desktop/peripherals.md"
    assert corpus.setup_followup(again, entry.answer) == entry
    cited = entry.answer + "\n\nSource: [Printing](file:///tmp/book.html) · [online](https://wiki.intergenos.org/)"
    assert corpus.setup_followup(again, cited) == entry
    assert corpus.setup_followup(again, cited + "\nAnother request.") is None
