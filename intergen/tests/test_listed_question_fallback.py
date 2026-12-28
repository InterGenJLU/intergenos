# SPDX-License-Identifier: GPL-3.0-or-later
"""An exact unanswered request can still have a page in the manual."""
import pytest

from intergen.howto import HowtoCorpus
from intergen.tests.howto_content_helpers import DATA
from intergen.tests.test_requested_changes import machine  # noqa: F401


@pytest.fixture(scope="module")
def manual():
    return HowtoCorpus(data_dir=DATA, embedder=None)


@pytest.mark.parametrize("question, key", [
    ("What does it mean to mount a disk?", "disk-mount-meaning"),
    ("what is a mounted drive", "disk-mount-meaning"),
    ("is the microphone always on", "desktop-is-anything-listening"),
    ("what does home mean in files", "files-home-directory"),
    ("what goes in the home folder", "files-home-directory"),
    ("how many packages are available", "pkm-catalog"),
    ("how do I check on the web server", "svc-status"),
    ("where can I see how much space a package takes", "pkm-package-size"),
    ("how much storage do the intergen models need", "igos-model-space"),
    ("status shows a different model than recommended", "self-why-recommendation-differs"),
])
@pytest.mark.parametrize("deferred", [False, True])
def test_listed_text_before_generation(machine, manual, monkeypatch, question, key, deferred):
    machine._fresh("")
    router = machine.router
    monkeypatch.setattr(router, "_howto", manual)
    entry = next(e for e in manual._entries if e.id == key)
    result = router.route(question, decide_only=deferred)
    assert result.source == "explain" and entry.answer in result.text, (question, result.source)
    assert result.handled and not machine.model_calls["n"]
    assert not machine.calls and not router._conv.pending_action_offer


@pytest.mark.parametrize("question", [
    "get my files back from Chronicle", "open an xlsx spreadsheet",
    "my microphone is too quiet", "show package details",
])
def test_only_the_last_lookup_includes_requests(manual, question):
    assert manual.own_question(question) is None
    assert manual.own_question(question, include_requests=True)
    for extra in (" on the other machine", " and then open a browser", " in notes.txt"):
        assert manual.own_question(question + extra, include_requests=True) is None


@pytest.mark.parametrize("question", ["what processor do I have", "what graphics do I have"])
def test_hardware_still_has_a_reader(machine, manual, monkeypatch, question):
    machine._fresh("")
    monkeypatch.setattr(machine.router, "_howto", manual)
    machine.router.route(question)
    assert any("lspci" in str(call) or "lscpu" in str(call) for call in machine.calls)


def test_fallback_cites_the_verified_page_and_does_not_offer_an_action(machine, manual, monkeypatch):
    from types import SimpleNamespace

    machine._fresh("")
    router = machine.router
    monkeypatch.setattr(router, "_howto", manual)
    text = "get my files back from Chronicle"
    entry = manual.own_question(text, include_requests=True)
    assert entry.action is not None
    citation = "Source: verified page"
    monkeypatch.setattr(router, "_cite_source", lambda origin: citation if origin == entry.doc_source else None)
    turn = SimpleNamespace(
        original_input=text, user_input=text, at_risk=None, carried_subject=False,
        has_safety_trigger=False, refused_offer=None, offer_stood=False, change_step=None,
        forget_in_compound=False, live_beside=False, web_clauses=(),
        decomposition=SimpleNamespace(needs_decomposition=False), t0=0.0,
        span=SimpleNamespace(set_attribute=lambda *args: None))
    for act in ("act_card_answer", "keyword_route", "semantic_route", "follow_up_action"):
        assert router._listed_before_generation(turn, act) is None
    for flag in ("at_risk", "carried_subject", "offer_stood", "has_safety_trigger", "refused_offer"):
        with monkeypatch.context() as patch:
            patch.setattr(turn, flag, True)
            assert router._listed_before_generation(turn, "llm_tools_decision") is None
    result = router._listed_before_generation(turn, "llm_tools_decision")
    assert result.text == entry.answer + "\n\n" + citation
    assert not router._conv.pending_action_offer and not machine.calls


def test_only_the_whole_request_can_take_the_fallback(manual):
    question = "what is my home directory"
    assert manual.own_question("What is my home directory?", include_requests=True)
    for extra in (" and then open it", " on my other machine", " in project.txt"):
        assert manual.own_question(question + extra, include_requests=True) is None
