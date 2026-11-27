"""A condition beside a request to remember reaches the model that answers.

A request to remember beside another request keeps its clause where the
store keeps a fact from it and routes the rest as a request of its own. The
clause can be a condition of the rest rather than a fact to keep ("what
should I cook tonight? keep in mind I'm allergic to peanuts"): handed the
rest alone, the model that answered it was asked the question without the
condition, on the route and on the panel, in either order. A model stage that
answers the rest is handed the whole turn as it was typed; the route is still
the rest's own, and a code answer to the rest is the code's.

ITS CONTROL: a code answer to the rest stays the code's; a fact kept beside
an unrelated rest is kept, and the rest takes the route it takes alone; a
turn that ends while its rest is routed hands no text on to the next turn.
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

LINE = "I couldn't extract a fact from that"
ANSWER = "An answer."
CONDITIONED = (
    ("what should I cook tonight? keep in mind I'm allergic to peanuts",
     "peanut"),
    ("keep in mind I'm allergic to peanuts. what should I cook tonight",
     "peanut"),
)
STREAMED = ("llm_tools", "llm_freeform", "system_map")


class _WS:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)


@dataclasses.dataclass
class Said:
    source: str
    delivered: str
    held: list
    handed: list

    def handed_the_word(self, word: str) -> bool:
        """Whether any request the model was sent holds `word`."""
        return any(word in part.lower() for parts in self.handed
                   for part in parts)


@pytest.fixture(scope="module", params=harness.FLOORS)
def walked(request):
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield made
    finally:
        made.close()


@pytest.fixture
def said(walked, monkeypatch, tmp_path):
    """One turn on a store of the case's own, the model answering ANSWER: by
    the route (route(decide_only=False), the bus service's call) or by the
    panel (route(decide_only=True) on a conversation of the server's own,
    then the real streamer for a streamed decision)."""
    router = walked.router
    store = MemoryManager(db_path=pathlib.Path(tmp_path) / "facts.db")
    monkeypatch.setattr(router, "_memory", store)
    server = WebServer(router=router, llm=router._llm, tools=None,
                       governance=None)

    def turn(text: str, path: str = "route") -> Said:
        walked._fresh("")
        store.clear_all()
        handed: list = []

        def chat(messages, **_kw):  # noqa: ANN001
            handed.append([str(getattr(m, "content", "")) for m in messages])
            return LLMResponse(text=ANSWER, model="stub")

        def stream(messages, **_kw):  # noqa: ANN001
            handed.append([str(getattr(m, "content", "")) for m in messages])
            yield ANSWER

        monkeypatch.setattr(router._llm, "chat", mock.Mock(side_effect=chat))
        for name in ("stream", "stream_with_tools"):
            monkeypatch.setattr(router._llm, name,
                                mock.Mock(side_effect=stream))
        if path == "route":
            result = router.route(text, decide_only=False)
            delivered = result.text or ""
        else:
            ctx = ConnectionContext(client_id="c1", source_interface="web",
                                    ws=_WS(),
                                    conversation=router.new_conversation())
            result = router.route(text, decide_only=True,
                                  conversation=ctx.conversation)
            if result.source in STREAMED and not result.handled:
                asyncio.run(server._stream_llm_response(
                    ctx, "turn1", text, result))
                ends = [m for m in ctx.ws.sent if m.get("type") == "stream_end"]
                delivered = (ends[-1].get("full_response") or "") if ends \
                    else ""
            else:
                delivered = result.text or ""
        held = [(fact.key, fact.value) for fact in store.list_all()]
        return Said(str(result.source), delivered, held, handed)

    return turn


@pytest.mark.parametrize("path", ("route", "panel"))
@pytest.mark.parametrize("text, word", CONDITIONED)
def test_the_model_that_answers_the_rest_is_handed_the_condition(
        said, text, word, path):
    """The model is asked the rest with its condition; nothing is kept from
    a condition, and the reply says so beside the answer."""
    turn = said(text, path)
    assert turn.handed, (turn.source, turn.delivered)
    assert turn.handed_the_word(word), turn.handed
    assert turn.held == [], turn.held
    assert ANSWER in turn.delivered and LINE in turn.delivered, (
        turn.delivered)


def test_the_keyword_routes_synthesis_is_handed_the_condition(said):
    """The keyword route runs its tool for the rest, and the model that
    writes the reply from the tool's output is asked with the condition."""
    turn = said("what cpu do i have, and keep in mind I'm a complete beginner")
    alone = said("what cpu do i have")
    assert turn.source == alone.source == "keyword", (turn.source,
                                                      alone.source)
    assert turn.handed_the_word("beginner"), turn.handed


def test_a_code_answer_to_the_rest_stays_the_codes(said):
    """CONTROL: the rest is answered by code, as it is asked alone, and no
    model is asked."""
    turn = said("what time is it and keep in mind I'm a complete beginner")
    alone = said("what time is it")
    assert turn.source == alone.source, (turn.source, alone.source)
    assert turn.handed == alone.handed == [], (turn.handed, alone.handed)
    assert LINE in turn.delivered, turn.delivered


@pytest.mark.parametrize("path", ("route", "panel"))
def test_a_fact_kept_beside_an_unrelated_rest_keeps_its_route(said, path):
    """CONTROL: the fact is kept and the rest takes the route it takes asked
    alone; the model that answers it is handed the whole turn."""
    turn = said("tell me a joke and remember that my car is a volvo", path)
    alone = said("tell me a joke", path)
    assert turn.held == [("car", "a volvo")], turn.held
    assert turn.source == alone.source, (turn.source, alone.source)
    assert turn.handed_the_word("volvo"), turn.handed


def test_a_turn_that_ends_while_its_rest_is_routed_hands_nothing_on(
        walked, monkeypatch, tmp_path):
    """CONTROL: where routing the rest raises, the text handed to a model
    stage is taken back, so no later turn is asked with this turn's words."""
    router = walked.router
    walked._fresh("")
    monkeypatch.setattr(router, "_memory", MemoryManager(
        db_path=pathlib.Path(tmp_path) / "facts.db"))
    walk = router._route_impl

    def failing(text, *args, **kwargs):  # noqa: ANN001
        if text == "what should I cook tonight":
            raise RuntimeError("the rest's routing failed")
        return walk(text, *args, **kwargs)

    monkeypatch.setattr(router, "_route_impl", failing)
    with pytest.raises(RuntimeError):
        router.route(CONDITIONED[0][0], decide_only=False)
    assert getattr(router, "_effective_input", None) is None
