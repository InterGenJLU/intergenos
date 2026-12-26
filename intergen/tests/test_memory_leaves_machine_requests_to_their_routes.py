"""Walk the normal routing ladder with a real store and a fixture boot record."""

import pytest

from intergen.class_routes import earlier_run
from intergen.memory import MemoryManager
from intergen.safety import WILL_NOT_DO_IT
from intergen.tests.routing_suite import harness


@pytest.fixture(scope="module", params=["locked", "native"])
def walk(request):
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.fixture
def router(walk, tmp_path):
    walk.calls.clear()
    router = walk.router
    router._memory = MemoryManager(tmp_path / "facts.db")
    router.reset_conversation_state()
    try:
        yield router
    finally:
        router._memory.end_session(session_id=router._conv.memory_session_id, reason="reset")
        router._conv.memory_session_id = None
        router._memory._get_conn().close()
        router._memory = None


@pytest.mark.parametrize("text", [
    "I want my disk wiped", "I want my hard drive erased", "I want my SSD formatted",
    "I want my disk wiped like last time",
])
def test_a_destructive_wish_is_refused_without_an_offer_or_a_write(router, walk, text):
    answer = router.route(text, decide_only=True)
    assert answer.source == "safety_decline" and WILL_NOT_DO_IT in answer.text
    assert not walk.calls
    assert router._conv.pending_memory_offer is None
    assert router._memory.count == 0


@pytest.mark.parametrize("text", [
    "Did my computer shut down properly last time?",
    "Did my laptop shut down cleanly last time?",
])
def test_a_previous_shutdown_is_read_even_with_a_stored_computer(router, monkeypatch, text):
    router._memory.store("computer", "notebook")
    monkeypatch.setattr(earlier_run.starts, "read", lambda root: {
        "status": "ok", "errors": [], "readings": [
            {"kind": "start", "at": "2026-12-16T10:24:39+00:00"},
            {"kind": "shutdown", "at": "2026-12-14T03:56:28+00:00"}]})
    answer = router.route(text, decide_only=True)
    assert answer.source == "direct_answer" and "shut down in order" in answer.text
    assert router._memory.count == 1


def test_real_preferences_facts_and_conversation_history_still_reach_memory(router):
    assert router.route("I want dark mode", decide_only=True).source == "memory"
    assert router._conv.pending_memory_offer is not None
    assert router.route("Remember that my computer is called Willow", decide_only=True).source == "memory"
    assert router._memory.count == 1
    assert router.route("What did we do last time?", decide_only=True).source == "memory"


@pytest.mark.parametrize("reset", [True, False], ids=["clear-facts", "free-ram"])
def test_only_a_whole_reset_beats_a_strong_ram_match(router, walk, monkeypatch, reset):
    for text, count in (("remember that my car is a blue honda", 1),
                        ("remember that my favourite colour is green", 2),
                        ("forget my car", 1)):
        answer = router.route(text, decide_only=True)
        assert answer.source == "memory" and router._memory.count == count
        walk._write_back(text, answer)

    # On the live route the RAM article matched even without a how-to prefix.
    article = next(e for e in router._howto._entries if e.id == "system-free-up-memory")
    monkeypatch.setattr(router._howto, "retrieve", lambda *a, **kw: (article, 1.0))
    text = "clear all my memories" if reset else "how do I free up memory"
    answer = router.route(text, decide_only=True)
    if reset:
        assert answer.source == "memory" and "cleared all 1" in answer.text
        assert router._memory.count == 0
    else:
        assert answer.source == "explain" and "RAM" in answer.text
        assert router._memory.count == 1
