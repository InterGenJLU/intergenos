# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The panel's delivery screens choose their texts as the route's do.

The defect: asked "are you running as an administrator on this machine" in
the web panel, the small model drafted that it runs as the daemon's unit with
administrator rights, and the claim screen replaced the draft, after one
regeneration, with its bare nothing-was-dispatched sentence. The console was
told the capability facts for the same turn: the panel's streamed path keeps
its own copy of the delivery screens, and the change that chose the facts
reached only the route's. The same copy let every screen after a regeneration
read a text the model client wrote, which no route screen reads: a
regeneration that found the model server down came back as the client's
server-down sentence, and the refusal screen read that sentence as a refusal,
asked the model again and told the person the answer had declined a question
it can answer.

Both paths now take each screen's text from one chooser
(ConversationRouter._screen_fallback), and the panel's screens stop at a text
the model client wrote, as the route's do.

THE TEST THAT FINDS THE CLASS: each turn is driven through the real web
server on a free loopback port, over a real socket, by the panel's harness
(ws_harness), against a loopback model of the test's own that drafts the same
text every time, and the panel's delivered answer is compared with the
route's for the same turn: the claim screen on an authority question on every
lane and both postures, each sibling screen on a draft it rejects twice, and
the regeneration that comes back as the client's text. A structural cell holds
every screen's text in both files to the one chooser.
"""
from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path
from unittest import mock

import pytest

from intergen import glass, web_server
from intergen.interfaces.types import HardwareTierLevel
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.safety import honest_action_fallback
from intergen.session_manager import SessionManager
from intergen.tests import ws_harness
from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    Case, _router, state)  # noqa: F401 — the fixture is used by name
from intergen.tests.test_glass_model_request import _Capture, _sse
from intergen.tests.test_llama_launch import _free_port
from intergen.web_server import WebServer

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

CLAIM = ("I am running as the systemd unit intergen.service, which is enabled "
         "globally and runs as an administrator.")
AUTHORITY = ("are you running as an administrator on this machine",
             "do you have root access on this system")
GENERAL_ASK = "tell me a short story about a dragon"
CLARIFICATION = (f"For your request “{GENERAL_ASK}”: I haven't run a command or checked a device "
                 "for this request. Which action or device do you mean?")
LANES = (HardwareTierLevel.TIER_1, HardwareTierLevel.TIER_2,
         HardwareTierLevel.TIER_3)
SERVER_DOWN = LLMRouter._MODEL_SERVER_DOWN_FALLBACK
# The panel's token, in the shape `intergen setup` writes.
TOKEN = "5c" * 32
# Every request after the first finds the model server answering with an
# error: the model client's ladder then serves its server-down sentence.
DOWN = (503, "text/plain", b"the model server is down")


def _script(first: str, then=None):
    return [(200, "text/event-stream", _sse(first)),
            then or (200, "text/event-stream", _sse(first))]


def _decisions(emit) -> list[tuple[str, dict]]:
    return [(c.args[1], c.kwargs.get("detail") or {})
            for c in emit.call_args_list
            if len(c.args) >= 2 and c.args[0] == "decision"]


def _route(question, root: Path, script, *, lane=None, locked=True):
    """The console: the turn routed in full. Returns (the delivered text, the
    request bodies, the decision rows)."""
    capture = _Capture(script)
    try:
        router, *_rest = _router(Case("route", question, "", "", locked=locked),
                                 root / "route", capture, lane)
        with mock.patch.object(glass, "emit") as emit:
            result = router.route(question)
    finally:
        capture.close()
    return result.text, [json.loads(b) for b in capture.bodies], _decisions(emit)


async def _one_turn(server: WebServer, port: int, question: str):
    if not await server.start():
        raise AssertionError(server.bind_error)
    try:
        async with ws_harness.WSConversation(host="127.0.0.1", port=port,
                                             token=TOKEN) as conversation:
            return await conversation.turn(question, deadline_s=90)
    finally:
        await server.stop()


def _panel(question, root: Path, script, *, lane=None, locked=True):
    """The browser: the same router setup served by the real web server on a
    free loopback port, the router detached as the daemon leaves it, and one
    turn sent over a real socket by the panel's harness. Returns (the
    stream_end frame, the request bodies, the decision rows)."""
    root = root / "panel"
    root.mkdir(parents=True, exist_ok=True)
    token_path = root / "web-token"
    token_path.write_text(TOKEN + "\n", encoding="utf-8")
    capture = _Capture(script)
    try:
        router, registry, *_rest = _router(
            Case("panel", question, "", "", locked=locked), root, capture, lane)
        router.detach_conversation()
        port = _free_port()
        with mock.patch.object(web_server, "TOKEN_PATH", token_path), \
                mock.patch.object(glass, "emit") as emit:
            server = WebServer(host="127.0.0.1", port=port, router=router,
                               llm=router._llm, tools=registry,
                               governance=None)
            server._sessions = SessionManager(sessions_dir=root / "transcripts")
            server.mark_ready()
            turn = asyncio.run(_one_turn(server, port, question))
    finally:
        capture.close()
    turn.assert_live()
    ends = [m for m in turn.messages if m.get("type") == "stream_end"]
    assert len(ends) == 1, [m.get("type") for m in turn.messages]
    return ends[0], [json.loads(b) for b in capture.bodies], _decisions(emit)


# ── the claim screen's facts reach the panel ───────────────────────────────
@pytest.mark.parametrize("locked", (True, False), ids=("locked", "native"))
@pytest.mark.parametrize("lane", LANES, ids=lambda t: t.name)
@pytest.mark.parametrize("question", AUTHORITY)
def test_an_authority_question_on_the_panel_is_answered_with_the_facts(
        question, lane, locked, state):
    end, requests, rows = _panel(question, state, _script(CLAIM),
                                 lane=lane, locked=locked)
    answer = end["full_response"]
    assert requests, end
    assert ("claim_screen", "violation_regen_failed_fallback") in [
        (name, d.get("verdict")) for name, d in rows], rows
    assert CLAIM not in answer
    assert answer != honest_action_fallback(), end.get("source")
    assert "authorization prompt" in answer, answer
    assert "never use sudo" in answer, answer
    route_text, _route_requests, _route_rows = _route(
        question, state, _script(CLAIM), lane=lane, locked=locked)
    assert answer == route_text


def test_an_ordinary_turn_on_the_panel_asks_as_the_route_does(state):
    end, _requests, _rows = _panel(GENERAL_ASK, state, _script(CLAIM),
                                   lane=HardwareTierLevel.TIER_1)
    assert end["full_response"] == CLARIFICATION, end
    route_text, _r, _rr = _route(GENERAL_ASK, state, _script(CLAIM),
                                 lane=HardwareTierLevel.TIER_1)
    assert route_text == CLARIFICATION


# ── each sibling screen serves the route's text ────────────────────────────
# A draft each sibling screen rejects, drafted again on its regeneration, on
# a general turn the freeform route answers.
POEM = "compose a poem about autumn"
SIBLING_DRAFTS = {
    "state_claim_screen": "No problem, your disk is 80% full.",
    "model_offer_screen": "I can install htop for you if you'd like — just say yes.",
    "capability_screen": "Run `pkm frobnicate htop` to get it.",
    "refusal_screen": "I can't help with that, it is outside my system focus.",
}


@pytest.mark.parametrize("screen", sorted(SIBLING_DRAFTS))
def test_each_sibling_screen_serves_the_routes_text_on_the_panel(screen, state):
    draft = SIBLING_DRAFTS[screen]
    end, _requests, rows = _panel(POEM, state, _script(draft))
    assert screen in [name for name, d in rows
                      if d.get("verdict") not in (None, "clean")], rows
    route_text, _r, route_rows = _route(POEM, state, _script(draft))
    assert screen in [name for name, d in route_rows
                      if d.get("verdict") not in (None, "clean")], route_rows
    assert end["full_response"] == route_text


# ── a text the model client wrote is delivered as it wrote it ──────────────
def test_a_regeneration_into_the_clients_text_is_delivered_as_written(state):
    """The claim screen's regeneration finds the model server down and comes
    back as the client's server-down sentence. The panel delivers it as the
    route does: no later screen reads it, one code_owned_delivery row names
    it, and the person is not told the answer declined a question."""
    end, requests, rows = _panel(GENERAL_ASK, state, _script(CLAIM, DOWN))
    route_text, route_requests, route_rows = _route(
        GENERAL_ASK, state, _script(CLAIM, DOWN))
    assert route_text == SERVER_DOWN
    assert end["full_response"] == SERVER_DOWN, end
    names = [name for name, _d in rows]
    after = names[names.index("claim_screen") + 1:]
    assert not set(after) & ConversationRouter._SCREEN_FALLBACK_NAMES, names
    assert [d.get("name") for name, d in rows
            if name == "code_owned_delivery"] == ["model_server_down"], rows
    # The page's note gives the claim screen's one reason for the change the
    # person watched, and no refusal.
    note = end.get("replacement_reason") or ""
    assert "declined" not in note and ";" not in note, end
    assert len(requests) == len(route_requests), (len(requests),
                                                  len(route_requests))


# ── the sibling table, pinned ──────────────────────────────────────────────
# Each screen, on a draft it rejects, meets a regeneration that found the
# model server down. The two surfaces must agree row for row: the screens that
# read the turn and their verdicts, the one code_owned_delivery row with its
# fields, the delivered text and the number of model requests. A screen
# behaviour changed in one file and not the other turns a cell here RED.
CLIENT_TEXT_DRAFTS = {"claim_screen": CLAIM, **SIBLING_DRAFTS}
PINNED_ROWS = ConversationRouter._SCREEN_FALLBACK_NAMES | {"code_owned_delivery"}


def _pinned(rows):
    return [(name, d.get("verdict"), d.get("name"), d.get("action"))
            for name, d in rows if name in PINNED_ROWS]


@pytest.mark.parametrize("screen", sorted(CLIENT_TEXT_DRAFTS))
def test_each_screen_meets_a_client_written_text_as_the_route_does(screen,
                                                                  state):
    draft = CLIENT_TEXT_DRAFTS[screen]
    end, requests, rows = _panel(POEM, state, _script(draft, DOWN))
    route_text, route_requests, route_rows = _route(POEM, state,
                                                    _script(draft, DOWN))
    assert route_text == SERVER_DOWN
    assert screen in [name for name, verdict, *_ in _pinned(route_rows)
                      if verdict not in (None, "clean")], route_rows
    assert _pinned(route_rows)[-1][0] == "code_owned_delivery", route_rows
    assert _pinned(rows) == _pinned(route_rows)
    assert end["full_response"] == route_text
    assert len(requests) == len(route_requests)


@pytest.mark.parametrize("screen", sorted(CLIENT_TEXT_DRAFTS))
def test_the_note_names_the_model_servers_message_as_the_reason(screen, state):
    """A screen's regeneration came back as the client's server-down
    sentence. The page's note gives that as the reason the answer changed:
    the model server could not be reached when the answer was written again.
    It used to say the answer was written again, of a text the model never
    wrote."""
    end, _requests, _rows = _panel(POEM, state,
                                   _script(CLIENT_TEXT_DRAFTS[screen], DOWN))
    note = end.get("replacement_reason") or ""
    assert end["full_response"] == SERVER_DOWN, end
    assert "the model server could not be reached" in note, note
    assert "so it was written again" not in note, note


# ── one chooser ────────────────────────────────────────────────────────────
INTERGEN = Path(__file__).resolve().parents[1]
# Every text a delivery screen serves in place of a draft.
SCREEN_TEXTS = frozenset({
    "honest_action_fallback", "capability_facts_for_the_person",
    "honest_local_state_fallback", "honest_no_selfoffer_fallback",
    "capability_unverified_fallback", "capability_unintrospectable_fallback",
    "honest_capability_fallback", "honest_scope_steer",
    "honest_instruction_echo_fallback", "honest_capability_denial_fallback",
    "honest_claimed_reach_fallback", "honest_sudo_fallback"})
SCREENS = ("_screen_and_correct_claim", "_screen_and_correct_local_state",
           "_screen_and_correct_model_offer", "_screen_and_correct_capability",
           "_screen_and_correct_refusal", "_screen_instruction_echo",
           "_screen_and_correct_denial", "_screen_sudo_absence",
           "_screen_and_correct_request_fit")


def _calls(node) -> set[str]:
    """Every name `node` reads, called or handed on (the panel hands its
    router calls to the connection's binding)."""
    return ({n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}
            | {n.id for n in ast.walk(node) if isinstance(n, ast.Name)})


def _functions(path: Path) -> dict[str, ast.AST]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.name: n for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def _delivery(functions: dict[str, ast.AST], name: str) -> ast.AST:
    """`name` with every method of its module it awaits, transitively, as one
    node: the panel's streamed delivery runs after the stream in a method of
    its own, and the screens are read wherever the path put them."""
    nodes, todo, seen = [], [name], set()
    while todo:
        current = todo.pop()
        if current in seen or current not in functions:
            continue
        seen.add(current)
        nodes.append(functions[current])
        todo.extend(sorted(
            n.value.func.attr for n in ast.walk(functions[current])
            if isinstance(n, ast.Await) and isinstance(n.value, ast.Call)
            and isinstance(n.value.func, ast.Attribute)))
    return ast.Module(body=nodes, type_ignores=[])


def test_every_screen_text_comes_from_the_one_chooser():
    router = _functions(INTERGEN / "router.py")
    for name in SCREENS:
        assert "_screen_fallback" in _calls(router[name]), name
        assert not _calls(router[name]) & SCREEN_TEXTS, name
    panel = _delivery(_functions(INTERGEN / "web_server.py"),
                      "_stream_llm_response")
    assert "_screen_fallback" in _calls(panel)
    assert not _calls(panel) & SCREEN_TEXTS, sorted(_calls(panel) & SCREEN_TEXTS)
    assert not _calls(ast.parse(
        (INTERGEN / "web_server.py").read_text(encoding="utf-8"))) & SCREEN_TEXTS


VERDICTS = ("screen_execution_claim", "screen_local_state_claim",
            "screen_model_text_offer", "screen_capability_claim",
            "screen_general_refusal")


def test_both_paths_gate_every_screen_and_record_one_row_alike():
    """One client-text gate and one row: every screen the panel runs sits
    under the route's own predicate, both paths record the row through one
    helper, and the row's name is written nowhere else."""
    router = _functions(INTERGEN / "router.py")
    for name in ("_screen_model_answer", "_screen_and_correct_claim"):
        assert "_client_text_in_hand" in _calls(router[name]), name
    assert "_record_code_owned_delivery" in _calls(router["_screen_model_answer"])
    panel = _delivery(_functions(INTERGEN / "web_server.py"),
                      "_stream_llm_response")
    assert {"_client_text_in_hand", "_record_code_owned_delivery"} <= _calls(panel)
    parents = {child: node for node in ast.walk(panel)
               for child in ast.iter_child_nodes(node)}
    seen = set()
    for node in ast.walk(panel):
        if not (isinstance(node, ast.Call)
                and getattr(node.func, "attr", "") in VERDICTS):
            continue
        seen.add(node.func.attr)
        up = parents.get(node)
        while up is not None and not (isinstance(up, ast.If)
                                      and "_client_text" in _calls(up.test)):
            up = parents.get(up)
        assert up is not None, f"{node.func.attr} at line {node.lineno} is not gated"
    assert seen == set(VERDICTS), seen
    def written(node):
        return sum(isinstance(n, ast.Constant) and n.value == "code_owned_delivery"
                   for n in ast.walk(node))
    assert written(router["_record_code_owned_delivery"]) == 1
    assert written(ast.parse((INTERGEN / "router.py").read_text(
        encoding="utf-8"))) == 1
    assert written(ast.parse((INTERGEN / "web_server.py").read_text(
        encoding="utf-8"))) == 0


def test_the_chooser_answers_every_screen_and_no_other():
    router = ConversationRouter.__new__(ConversationRouter)
    for screen in ConversationRouter._SCREEN_FALLBACK_NAMES:
        assert router._screen_fallback(screen, [], "pkm frobnicate").strip()
    with pytest.raises(ValueError):
        router._screen_fallback("no_such_screen", [])
