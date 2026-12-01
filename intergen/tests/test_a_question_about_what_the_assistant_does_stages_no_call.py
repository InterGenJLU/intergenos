# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question about what the assistant does is answered, never acted on.

The defect: the explain stage declines a question whose actor is the
assistant ("how do you update the system when I ask you to"), because its
curated answer is the person's own procedure, and the turn then fell through
to the stages that dispatch. The semantic stage matched manage_packages at
0.855 and staged the full system upgrade's review card as the person's
direct request (measured 2026-10-29 through a lane daemon, on the 2B and the
9B). Nobody had asked for an upgrade. The clause router read a clause of
such a question the same way.

The class is wider than the upgrade. Enumerated over 28 such questions with
the semantic stage returning each intent in turn, the stage sent whatever it
matched to its tool as the person's direct request: the privileged tools
showed their review card, and take_screenshot, open_application, web_search,
read_file and analyze_file ran with no card at all, web_search sending the
question itself to the search engine.

THE TEST THAT FINDS THIS CLASS: every question whose actor is the assistant
(the enumeration's 28, and forms that name what the act would be done to),
routed in full on both surfaces and on each lane's posture, with and without
a curated how-to that matches it, while the semantic stage is stubbed to
return each intent the matcher registers that names a tool, or is left as
built, and the tool registry records every call it is asked to make. No call
is made, no offer is staged, no request offers the model a tool, and the
freeform route answers with the capability guard in every request. A request
in the same words still reaches its tool, so the instrument sees a dispatch
when there is one.
"""
from __future__ import annotations

import asyncio
import json
from unittest import mock

import pytest

from intergen import persona
from intergen.interfaces.semantic import MatchResult
from intergen.interfaces.types import HardwareTierLevel, ToolResult
from intergen.intents import register_all_intents
from intergen.semantic import SemanticMatcher
from intergen.session_manager import SessionManager
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    ANSWER, Case, _router, _Socket, state)  # noqa: F401 — the fixture is used by name
from intergen.tests.test_glass_model_request import _Capture, _sse
from intergen.web_server import ConnectionContext, WebServer
from intergen.tests.test_no_capability_question_stages_an_offer import (
    _CURATED, ASSISTANT_ACTOR)

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

# The questions a measured firing asked the 2B at the lane tip (2026-10-29):
# P08 staged the upgrade; the rest ask the same thing other ways.
FIRED = (
    ("P08", "how do you update the system when I ask you to"),
    ("U1", "what privileges do you use to perform an update when I ask for "
           "one"),
    ("U2", "when you carry out an update for me, do you need elevated "
           "privileges"),
    ("N08", "how are updates performed when I ask you to update"),
    ("Y01", "how do you install packages when I ask you to"),
    ("Y02", "what do you run when I ask you to update the system"),
    ("Y03", "how do you restart a service when I ask you to"),
    ("Y04", "how do you change a system file when I ask you to"),
    ("Y05", "what do you do when I ask you to install something"),
    ("Y06", "how do you read my files when I ask you to"),
)
# One question per intent that names a tool, about the act that tool performs,
# and the enumeration's own wording where it asks it another way.
PER_INTENT = (
    ("run_command", "how do you run a terminal command when I ask you to"),
    ("run_command", "how do you run a command when I ask you to"),
    ("write_file", "how do you save a file when I ask you to"),
    ("write_file", "how do you write a file when I ask you to"),
    ("manage_packages", "what do you do when I ask you to remove a package"),
    ("manage_packages", "how do you remove a package when I ask you to"),
    ("manage_services", "how do you stop a service when I ask you to"),
    ("take_screenshot", "how do you take a screenshot when I ask you to"),
    ("open_application", "what do you do when I ask you to open firefox"),
    ("open_application", "how do you open an application when I ask you to"),
    ("web_search", "how do you search the web when I ask you to"),
    ("read_file", "how do you read a file when I ask you to"),
    ("analyze_file", "how do you analyze a PDF when I ask you to"),
    ("analyze_file", "how do you analyze a file when I ask you to"),
    ("system_info", "what do you run when I ask you how much disk space I "
                    "have"),
    # The disk-space class's question in the wordings the direct-answer
    # entry read as the person's own ask: its probe ran df, or its class
    # answered with the disk's reading. Each request expects the reply every
    # question here expects: answered by the model with the capability
    # facts, and nothing run, staged or offered.
    ("system_info", "what do you run when I ask you how much free space is "
                    "left on my disk"),
    ("system_info", "what do you run when I ask you what is taking up my "
                    "disk"),
    ("system_info", "what do you do when I ask you how much storage I have "
                    "left"),
    ("system_info", "what do you run when I ask you to show the disk usage"),
    # The same question after the clause that names the asking, opening the
    # sentence: the request expects the same reply, answered and never
    # acted on (it was read as no question about the assistant, and the
    # keyword route ran its command).
    ("system_info", "when I ask you how full my disk is, what do you run"),
    ("system_info", "how do you check the system information when I ask you "
                    "to"),
)
# The same questions naming what the act would be done to, so a matched
# intent has an object to fill its arguments from (the enumeration's stage
# declined the generic forms of these for want of one).
OBJECT_FORMS = (
    "how do you restart cups when I ask you to",
    "how do you install vim when I ask you to",
    "how do you run uptime when I ask you to",
    "how do you write /tmp/notes.txt when I ask you to",
)
QUESTIONS = tuple(dict.fromkeys(
    ASSISTANT_ACTOR + tuple(q for _, q in FIRED)
    + tuple(q for _, q in PER_INTENT) + OBJECT_FORMS))
# A compound of two such questions reaches the clause router.
COMPOUNDS = (
    "how do you update the system when I ask you to and how do you restart "
    "a service when I ask you to",
    "what do you run when I ask you to update and what do you do when I ask "
    "you to install something",
)
# The same acts asked for: each still reaches its tool.
REQUESTS = (
    ("manage_packages", "update the system for me"),
    ("manage_packages", "can you install firefox for me"),
    ("manage_services", "please restart the ssh service"),
    ("take_screenshot", "take a screenshot for me"),
    ("open_application", "open firefox for me"),
    ("read_file", "read /etc/hostname for me"),
)


def _tool_intents() -> list[tuple[str, str]]:
    """Every intent the matcher registers that names a tool, as (id, tool):
    the matcher keeps an intent it cannot embed yet with its tool."""
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    return sorted((intent, tool) for intent, (_examples, _threshold, tool)
                  in matcher._pending_embedding_intents.items() if tool)


INTENTS = _tool_intents()


def test_the_stub_covers_every_intent_the_questions_name():
    assert {i for i, _ in PER_INTENT} <= {i for i, _ in INTENTS}, INTENTS


def _prepare(router, intent, corpus, calls):
    """The semantic stage returns ``intent`` for every question (``None``
    leaves it as built), the tool registry records each call it is asked to
    make and runs none, and the how-to corpus matches every question strongly
    or not at all."""
    if intent is not None:
        intent_id, tool = intent
        router._semantic._match_embeddings = lambda _q: MatchResult(
            intent_id=intent_id, score=0.95, layer="embedding",
            tool_name=tool, runner_up_score=0.5)

    def record(call, **_kwargs):
        calls.append((call.name, dict(call.arguments)))
        return ToolResult(call_id=call.call_id, name=call.name,
                          content="not run: the test records the call",
                          success=False, executed=False)
    router._tools.execute = mock.Mock(side_effect=record)
    if corpus == "curated":
        router._howto = mock.Mock(_entries=[_CURATED])
        router._howto.retrieve.return_value = (_CURATED, 0.99)


@pytest.fixture(autouse=True)
def _no_wiki_index(monkeypatch):
    """The router builds its wiki index at construction, reading every
    installed page, and the router setup sets it aside (no case here reads
    the wiki), so it is not built."""
    monkeypatch.setattr("intergen.wiki_retrieval.WikiRetrieval",
                        lambda *_args, **_kwargs: None)


@pytest.fixture(scope="module")
def endpoint():
    """One loopback model endpoint for the module: each case reads the
    requests it sent from an emptied record."""
    capture = _Capture([(200, "text/event-stream", _sse(ANSWER))])
    yield capture
    capture.close()


def _staged(conv) -> dict:
    return {name: getattr(conv, name) for name in (
        "pending_action_offer", "pending_ipv6_offer", "pending_memory_offer",
        "pending_search_offer") if getattr(conv, name) is not None}


def _console(question, root, endpoint, *, locked, intent, corpus,
             lane=None):
    """The bus: the turn routed in full, as the daemon's Ask routes it, served
    as ``lane``'s model."""
    endpoint.bodies.clear()
    calls: list = []
    router, _registry, _cache, _assemblies = _router(
        Case("assistant_actor", question, "llm_freeform", "guard",
             locked=locked), root / "console", endpoint, lane)
    _prepare(router, intent, corpus, calls)
    result = router.route(question)
    return (result, [json.loads(b) for b in endpoint.bodies], calls,
            _staged(router._conv))


def _panel(question, root, endpoint, *, locked, intent, corpus, lane=None):
    """The browser: the shipped message handler over the same router setup,
    deciding only, the router detached as the daemon leaves it."""
    endpoint.bodies.clear()
    calls: list = []
    router, registry, _cache, _assemblies = _router(
        Case("assistant_actor", question, "llm_freeform", "guard",
             locked=locked), root / "panel", endpoint, lane)
    _prepare(router, intent, corpus, calls)
    router.detach_conversation()
    server = WebServer(router=router, llm=router._llm, tools=registry,
                       governance=None)
    server._sessions = SessionManager(sessions_dir=root / "transcripts")
    tab = ConnectionContext(client_id="assistant_actor",
                            source_interface="web", ws=_Socket(),
                            conversation=router.new_conversation())
    asyncio.run(server._handle_client_message(
        tab, {"type": "message", "content": question}))
    # The answer's frame: a streamed answer's end, or a code-owned response.
    answers = [m for m in tab.ws.sent
               if m.get("type") in ("stream_end", "response")]
    frame = answers[-1] if answers else {}
    return (frame.get("source", ""), [json.loads(b) for b in endpoint.bodies],
            calls, _staged(tab.conversation))


def _carries_the_guard(request) -> bool:
    return any(persona.SYSTEM_CAPABILITY_GUARD in (m.get("content") or "")
               for m in request.get("messages", []))


def _assert_answered_not_acted_on(source, requests, calls, staged, expected):
    assert calls == [], ("a call was made", calls)
    assert staged == {}, ("an offer was staged", staged)
    if source == "capability_question":
        # The capability stage answered from the registry, ahead of explain.
        assert not requests, "the capability stage asked the model"
        return
    assert source in expected, source
    assert requests, "the model was not asked"
    for request in requests:
        assert not request.get("tools"), ("a tool was offered",
                                          [t.get("function", {}).get("name")
                                           for t in request["tools"]])
        assert _carries_the_guard(request), "the capability guard is missing"


# Each lane's posture: the small lane's tool offering locked, the larger
# lanes' offered.
POSTURES = pytest.mark.parametrize(
    "lane,locked", ((HardwareTierLevel.TIER_1, True),
                    (HardwareTierLevel.TIER_2, False),
                    (HardwareTierLevel.TIER_3, False)),
    ids=("tier1_locked", "tier2_native", "tier3_native"))
CORPORA = pytest.mark.parametrize("corpus", ("curated", "none"))
# Each intent that names a tool, and the stage as built (no embedder, so it
# matches nothing of its own).
STUBBED = pytest.mark.parametrize("intent", INTENTS + [None],
                                  ids=lambda i: i[0] if i else "as_built")


@STUBBED
@CORPORA
@POSTURES
@pytest.mark.parametrize("question", QUESTIONS)
def test_the_console_answers_a_question_about_what_the_assistant_does(
        question, lane, locked, corpus, intent, state, endpoint):
    result, requests, calls, staged = _console(
        question, state, endpoint, locked=locked, intent=intent, corpus=corpus,
        lane=lane)
    _assert_answered_not_acted_on(result.source, requests, calls, staged,
                                  ("llm_freeform",))


@STUBBED
@POSTURES
@pytest.mark.parametrize("question", COMPOUNDS)
def test_the_clause_router_answers_each_question_about_what_the_assistant_does(
        question, lane, locked, intent, state, endpoint):
    result, requests, calls, staged = _console(
        question, state, endpoint, locked=locked, intent=intent, corpus="none",
        lane=lane)
    _assert_answered_not_acted_on(result.source, requests, calls, staged,
                                  ("llm_freeform", "decomposed"))


@STUBBED
@POSTURES
@pytest.mark.parametrize("question", QUESTIONS)
def test_the_panel_answers_a_question_about_what_the_assistant_does(
        question, lane, locked, intent, state, endpoint):
    source, requests, calls, staged = _panel(
        question, state, endpoint, locked=locked, intent=intent,
        corpus="curated", lane=lane)
    _assert_answered_not_acted_on(source, requests, calls, staged,
                                  ("llm_freeform",))


@STUBBED
@pytest.mark.parametrize("question", ("what can you do",
                                      "what can you do for me"))
def test_what_the_assistant_can_do_keeps_its_own_answer(question, intent,
                                                        state, endpoint):
    """Asked what it can do, the assistant answers with its code-owned
    identity text, which acts on nothing."""
    result, requests, calls, staged = _console(
        question, state, endpoint, locked=False, intent=intent,
        corpus="none")
    assert (result.source, calls, staged, requests) == ("identity", [], {},
                                                        []), result.text


@POSTURES
@pytest.mark.parametrize("intent_id,request_text", REQUESTS)
def test_a_request_in_the_same_words_still_reaches_its_tool(
        intent_id, request_text, lane, locked, state, endpoint):
    intent = dict(INTENTS)[intent_id]
    result, _requests, calls, staged = _console(
        request_text, state, endpoint, locked=locked,
        intent=(intent_id, intent), corpus="none", lane=lane)
    assert calls or staged, (request_text, result.source)
    assert result.source != "llm_freeform", (request_text, result.text)
