"""The panel screens its answer with the turn's keeping.

A request to remember beside another request keeps its fact in the memory
entry and routes the rest as a request of its own; where the rest is the
model's, the panel answers it after route() returns (route(decide_only=True),
then the streamer, _stream_llm_response). Where the entry kept a fact, a
keeping that the model's answer to the rest claims is not read
(screen_execution_claim's memory_kept), and the route reads it so. The panel
read it as a keeping nothing performed: its own claim screen was handed no
keeping, and the claim screen's regeneration and the chain every
regeneration meets read the turn's note after the route had reset it, so the
person was told that the fact they had just had kept was not saved. The
keeping is carried on the decision (RouteResult.memory_kept), and the panel
screens its answer with it: its own claim screen, the claim screen's
regeneration, and the chain of every screen's regeneration.

ITS CONTROL: on the panel a turn that kept nothing is screened as it was, and
the turn after a kept one is screened with nothing kept.
"""

from __future__ import annotations

import asyncio
import dataclasses
import pathlib
from unittest import mock

import pytest

from intergen.llm import LLMResponse
from intergen.memory import MemoryManager
from intergen.tests.routing_suite import harness
from intergen.web_server import ConnectionContext, WebServer

# The author's own reply to the rest
# (test_a_claim_of_a_keeping_nothing_performed_is_screened.py).
ANSWER = "I'll keep that in mind! Here is a joke about cars."
KEPT = "Got it. I'll remember: **car** = a volvo"
LINE = ('I have not saved that. Say it on its own, as "remember that ...", '
        "and I will keep it.")
NOTHING_KEPT = "You did NOT save, store, note or keep anything this turn"
NOTHING_RUN = "You did NOT run, start, execute, install, update, or kick off"
BESIDE = (
    "tell me a joke and remember that my car is a volvo",
    "remember that my car is a volvo and tell me a joke",
)
# A draft whose act the claim screen reads before any keeping: the claim
# screen's regeneration is the answer that claims the keeping.
AN_ACT = "I've run it for you. " + ANSWER
# A draft that trips the model's-offer screen after the claim screen: that
# screen's regeneration meets the chain, whose claim screen reads the keeping.
AN_OFFER = "Want me to install htop for you?"


class _WS:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)


@dataclasses.dataclass
class Said:
    delivered: str
    held: list
    handed: list
    decision: object

    def asked_with(self, words: str) -> bool:
        """Whether a regeneration was asked with `words` in its request."""
        return any(words in part for kind, parts in self.handed
                   if kind == "chat" for part in parts)


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.fixture
def panel(walked, monkeypatch, tmp_path):
    """The panel's two calls for a turn, on one conversation of the server's
    own for the whole case: route(decide_only=True), then the real streamer,
    the model streaming ``draft`` and answering each regeneration with the
    next of ``regenerations`` (the last one again after them; the draft when
    none is named). Returns what the stream_end frame delivered, the store's
    facts after the turn, what the model was handed and the decision."""
    router = walked.router
    walked._fresh("")
    store = MemoryManager(db_path=pathlib.Path(tmp_path) / "facts.db")
    monkeypatch.setattr(router, "_memory", store)
    server = WebServer(router=router, llm=router._llm, tools=None,
                       governance=None)
    ctx = ConnectionContext(client_id="c1", source_interface="web", ws=_WS(),
                            conversation=router.new_conversation())

    def turn(text: str, draft: str, *regenerations: str) -> Said:
        handed: list = []
        left = list(regenerations) or [draft]

        def chat(messages, **_kw):  # noqa: ANN001
            handed.append(("chat", [getattr(m, "content", "")
                                    for m in messages]))
            return LLMResponse(text=left.pop(0) if len(left) > 1 else left[0],
                               model="stub")

        def stream(messages, **_kw):  # noqa: ANN001
            handed.append(("stream", [getattr(m, "content", "")
                                      for m in messages]))
            yield draft

        monkeypatch.setattr(router._llm, "chat", mock.Mock(side_effect=chat))
        for name in ("stream", "stream_with_tools"):
            monkeypatch.setattr(router._llm, name,
                                mock.Mock(side_effect=stream))
        del ctx.ws.sent[:]
        decision = router.route(text, decide_only=True,
                                conversation=ctx.conversation)
        assert decision.source in ("llm_tools", "llm_freeform") \
            and not decision.handled, (decision.source, decision.handled)
        asyncio.run(server._stream_llm_response(ctx, "turn1", text, decision))
        ends = [m for m in ctx.ws.sent if m.get("type") == "stream_end"]
        assert len(ends) == 1, ctx.ws.sent
        held = [(fact.key, fact.value) for fact in store.list_all()]
        return Said(ends[0].get("full_response") or "", held, handed,
                    decision)

    return turn


@pytest.mark.parametrize("text", BESIDE)
def test_the_panel_delivers_the_answer_to_the_rest_as_the_model_wrote_it(
        panel, text):
    """The entry kept the fact, so the keeping the model's answer claims is
    not read: the answer is delivered as written, beside the kept sentence,
    and no regeneration is asked."""
    said = panel(text, ANSWER)
    assert said.held == [("car", "a volvo")], said.held
    assert ANSWER in said.delivered and LINE not in said.delivered, (
        said.delivered)
    assert KEPT in said.delivered, said.delivered
    assert not said.asked_with(NOTHING_KEPT), said.handed
    assert getattr(said.decision, "memory_kept", None) is True


@pytest.mark.parametrize("text", BESIDE)
def test_the_claim_screens_regeneration_reads_the_keeping(panel, text):
    """The draft claims an act, so the claim screen regenerates; the
    regeneration claims the keeping the entry made, and its own screen and
    the chain read it as performed: the regeneration is delivered."""
    said = panel(text, AN_ACT, ANSWER)
    assert said.held == [("car", "a volvo")], said.held
    assert said.asked_with(NOTHING_RUN), said.handed
    assert ANSWER in said.delivered, said.delivered
    assert "I've run it" not in said.delivered, said.delivered
    assert KEPT in said.delivered, said.delivered


def test_another_screens_regeneration_meets_the_chain_with_the_keeping(panel):
    """The draft trips the model's-offer screen after the claim screen; its
    regeneration claims the keeping the entry made and meets the chain, whose
    claim screen reads it as performed: the regeneration is delivered."""
    said = panel(BESIDE[0], AN_OFFER, ANSWER)
    assert said.held == [("car", "a volvo")], said.held
    assert ANSWER in said.delivered, said.delivered
    assert AN_OFFER not in said.delivered, said.delivered


def test_a_turn_that_kept_nothing_is_screened_on_the_panel(panel):
    """CONTROL: nothing was kept, so the keeping the draft claims is read:
    the regeneration is asked with the corrective, and one that claims it
    again is replaced by the code's line."""
    said = panel("tell me a joke", ANSWER, ANSWER)
    assert said.held == [], said.held
    assert said.asked_with(NOTHING_KEPT), said.handed
    assert ANSWER not in said.delivered and LINE in said.delivered, (
        said.delivered)
    assert getattr(said.decision, "memory_kept", False) is False


def test_the_turn_after_a_kept_one_is_screened_with_nothing_kept(panel):
    """CONTROL: the keeping is the turn's own. The next turn of the same
    conversation kept nothing, and the keeping its draft claims is read."""
    first = panel(BESIDE[0], ANSWER)
    assert first.held == [("car", "a volvo")], first.held
    said = panel("tell me another joke", ANSWER, ANSWER)
    assert said.asked_with(NOTHING_KEPT), said.handed
    assert ANSWER not in said.delivered and LINE in said.delivered, (
        said.delivered)
    assert getattr(said.decision, "memory_kept", False) is False
