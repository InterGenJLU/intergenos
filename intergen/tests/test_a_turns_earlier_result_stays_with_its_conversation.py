"""A turn's working notes stay with its own conversation, on the bus and the panel.

THE DEFECT, read on the tree in intergen/router.py. One router serves every
browser connection and the desktop bus, and the bus's ask() routes beside the
panel's turns: the panel's route lock serializes only the panel's own route()
calls. A compound request keeps what its earlier part's command returned for a
later part that asks about it (_handle_compound), and it kept it on the router
itself, where _build_messages read it for whatever turn was building its prompt.
While the panel's second part ran, an unrelated question asked on the bus was
sent to the model with the panel's result, introduced as "the earlier part of
this request".

THE CLASS is every working note the router keeps for the turn it is serving:
the earlier result, the object an earlier clause named, the re-offer tail and
its reminder, the effective input, the query type, the turn's own reading of
whether it asks what the assistant does, the review callback the frontend
handed the turn, the route trail, the keyword stage's decline reason, the
referent gap and the synthesis rejection. Each one was a plain attribute of the
shared router, so a turn of one conversation read, and overwrote, another's.

THE RULE these cells hold the router to. A turn's working notes are kept on the
conversation the turn is serving (ConversationState.turn), read and written
through the router's own names for them, the way the conversation's history and
offers are. The panel's prompt, screens and regenerations run on other threads
after route() and bind the same conversation, so they read the notes route()
wrote; another conversation, served at the same time or later on a reused
thread, never does. No lock is taken: the turns still run side by side.

The router is a real one (test_truth_screens._router: the real registry, intents
and how-to corpus); the model and the tool registry are stubbed, nothing runs on
this machine, and every model endpoint is a refused port. The bus is the
daemon's ask() and the panel is the web server's message handler, over the one
router, wired as the daemon wires them: the router's own conversation detached,
the bus holding a conversation of its own, each browser connection its own.
"""
from __future__ import annotations

import asyncio
import json
import threading
import unittest
from types import SimpleNamespace

from intergen.dbus_daemon import InterGenDaemon
from intergen.interfaces.types import ToolResult
from intergen.tests.test_the_decomposed_answer_says_what_it_does import (
    EARLIER_HEADER,
    PRINTED,
)
from intergen.tests.test_truth_screens import _RecordingWS, _router
from intergen.web_server import ConnectionContext, WebServer

REFUSED = "http://127.0.0.1:9/v1/chat/completions"
UNRELATED = "what year was Linux created?"
WAIT = 20  # seconds; a cell that waits this long has failed


def _review(*_args, **_kwargs):
    return "deny"


# Every working note the router keeps for the turn it serves, and the value one
# conversation's turn writes into it.
TURN_FIELDS = {
    "_compound_back_reference": 'Part 1, "list my printers", ran run_command, which returned:\nOUT-A',
    "_compound_referent": "htop",
    "_reoffer_tail": "and what about the logs",
    "_reoffer_reminder": "(By the way — that offer to run `df -h` is still standing.)",
    "_effective_input": "and what about the logs",
    "_current_query_type": "howto",
    "_turn_asks_what_the_assistant_does": True,
    "_review_callback": _review,
    "_route_trail": [{"stage": "keyword", "outcome": "won"}],
    "_last_dispatch_decline_reason": "service_unit_not_known",
    "_referent_gap": "it",
    "_last_synthesis_rejection": "the synthesis named no figure the tool printed",
}


def _other(value):
    """A value of the same kind as `value` that is not equal to it."""
    if value is True:
        return False
    if callable(value):
        return lambda *a, **k: "allow_once"
    if isinstance(value, list):
        return [{"stage": "semantic", "outcome": "won"}]
    return f"{value} (the other conversation)"


OTHER_FIELDS = {name: _other(value) for name, value in TURN_FIELDS.items()}


def _detached():
    router = _router()
    router._llm._endpoint = REFUSED
    router.detach_conversation()
    return router


class EveryWorkingNoteIsHeldByItsConversationTests(unittest.TestCase):
    """Two conversations on one router, each bound the way its frontend binds
    it (bind_conversation: the browser's _bound, and route(conversation=) on
    the bus, take the same per-thread binding)."""

    def test_two_conversations_served_at_once_each_read_their_own(self):
        router = _detached()
        mine, theirs = router.new_conversation(), router.new_conversation()
        wrote, read_back = threading.Event(), threading.Event()
        seen = {}

        def panel():
            with router.bind_conversation(mine):
                for name, value in TURN_FIELDS.items():
                    setattr(router, name, value)
                wrote.set()
                read_back.wait(WAIT)
                seen.update({name: getattr(router, name, None) for name in TURN_FIELDS})

        worker = threading.Thread(target=panel)
        worker.start()
        self.assertTrue(wrote.wait(WAIT))
        with router.bind_conversation(theirs):
            before = {name: getattr(router, name, None) for name in TURN_FIELDS}
            for name in TURN_FIELDS:
                setattr(router, name, OTHER_FIELDS[name])
        read_back.set()
        worker.join(WAIT)
        for name, value in TURN_FIELDS.items():
            with self.subTest(field=name):
                self.assertIsNot(before[name], value,
                                 f"{name}: the bus's turn read the panel's note")
                self.assertNotEqual(before[name], value,
                                    f"{name}: the bus's turn read the panel's note")
                self.assertEqual(seen[name], value,
                                 f"{name}: the panel's turn read the bus's note")

    def test_a_turn_abandoned_at_the_deadline_writes_only_into_its_own(self):
        # The browser's turn stops waiting at its deadline and its worker runs
        # on: what it writes after that must land in its own conversation.
        router = _detached()
        abandoned, served = router.new_conversation(), router.new_conversation()
        with router.bind_conversation(served):
            for name in TURN_FIELDS:
                setattr(router, name, OTHER_FIELDS[name])
        late = threading.Thread(target=lambda: self._write_all(router, abandoned))
        late.start()
        late.join(WAIT)
        with router.bind_conversation(served):
            for name, value in TURN_FIELDS.items():
                with self.subTest(field=name):
                    self.assertEqual(getattr(router, name, None), OTHER_FIELDS[name])

    def test_a_later_turn_on_a_reused_thread_reads_none_of_an_ended_one(self):
        # The browser's route workers come from a pool and the bus serves on
        # one thread: a turn of another conversation runs where an ended one
        # ran.
        router = _detached()
        ended, later = router.new_conversation(), router.new_conversation()
        self._write_all(router, ended)
        with router.bind_conversation(later):
            for name, value in TURN_FIELDS.items():
                with self.subTest(field=name):
                    self.assertNotEqual(getattr(router, name, None), value)
            self.assertEqual(router._resolved_referent(), "",
                             "an object another conversation's clause named "
                             "resolved this conversation's 'it'")

    def test_a_note_its_own_turn_never_set_reads_as_before(self):
        # The router's readers give their own defaults for a note no turn has
        # set ("general" for the query type); a conversation starts with none.
        router = _detached()
        with router.bind_conversation(router.new_conversation()):
            self.assertEqual(getattr(router, "_current_query_type", "general"), "general")
            self.assertEqual(getattr(router, "_compound_back_reference", ""), "")
            self.assertIsNone(router._reoffer_tail)
            self.assertIsNone(router._review_callback)
            self.assertEqual(router._referent_gap, "")

    @staticmethod
    def _write_all(router, conversation):
        with router.bind_conversation(conversation):
            for name, value in TURN_FIELDS.items():
                setattr(router, name, value)


def _wired():
    """The bus and the panel over one router, its model and tools stubbed: the
    router, the daemon, the web server, each command's output and each model
    request's (thread, prompt)."""
    router = _detached()
    outputs, prompts = [], []

    def execute(call, **_):
        out = f"OUT-{call.name}-{len(outputs) + 1}"
        outputs.append(out)
        return ToolResult(call_id=call.call_id or "c1", name=call.name,
                          success=True, executed=True, content=out)

    def record(messages):
        prompts.append((threading.current_thread().name,
                        "\n".join(str(getattr(m, "content", "")) for m in messages)))

    def chat(messages, **_):
        record(messages)
        return SimpleNamespace(text=f"DRAFT-{len(prompts)}", semantic_flags=[],
                               quality_passed=True, local=True, model="local",
                               tokens_prompt=0, tokens_completion=0, code_owned="")

    def stream_with_tools(messages, **_):
        record(messages)
        yield f"DRAFT-{len(prompts)}"

    router._tools.execute = execute
    router._llm.chat = chat
    router._llm.stream_with_tools = stream_with_tools
    daemon = InterGenDaemon()
    daemon._router = router
    daemon._conversation = router.new_conversation()
    daemon._review_callback_override = _review
    server = WebServer(router=router, llm=router._llm, tools=None, governance=None)

    async def _no_persist(ctx):
        return None
    server._persist_and_list = _no_persist
    return router, daemon, server, outputs, prompts


def _panel(server, router, ask):
    """One browser connection's turn through the panel's message handler."""
    ctx = ConnectionContext(client_id="c1", source_interface="web", ws=_RecordingWS(),
                            conversation=router.new_conversation())
    asyncio.run(server._handle_client_message(ctx, {"content": ask}))
    return ctx


class TheEarlierResultStaysWithItsConversationTests(unittest.TestCase):
    """Each way round: a compound's second part holds its earlier result while
    the other surface answers an unrelated question on the same router."""

    @staticmethod
    def _hold_the_second_part(router, held, resume):
        single, calls = router._route_single, {"n": 0}

        def route_single(sub_query, *args, **kwargs):
            if kwargs.get("trail_scope") == "sub_query:2":
                calls["n"] += 1
                held.set()
                resume.wait(WAIT)
            return single(sub_query, *args, **kwargs)
        router._route_single = route_single
        return calls

    def _cross(self, compound_on):
        router, daemon, server, outputs, prompts = _wired()
        held, resume = threading.Event(), threading.Event()
        calls = self._hold_the_second_part(router, held, resume)
        if compound_on == "panel":
            first = threading.Thread(target=_panel, args=(server, router, PRINTED),
                                     name="panel")
        else:
            first = threading.Thread(target=lambda: daemon.ask(PRINTED), name="bus")
        first.start()
        try:
            self.assertTrue(held.wait(WAIT), "the compound's second part never ran")
            before = len(prompts)
            if compound_on == "panel":
                json.loads(daemon.ask(UNRELATED))
            else:
                _panel(server, router, UNRELATED)
            unrelated = prompts[before:]
        finally:
            resume.set()
            first.join(WAIT)
        self.assertEqual(calls["n"], 1)
        self.assertTrue(outputs, "the compound's first part ran nothing")
        self.assertTrue(unrelated, "the unrelated question reached no model request")
        for _thread, prompt in unrelated:
            self.assertNotIn(EARLIER_HEADER, prompt)
            for out in outputs:
                self.assertNotIn(out, prompt, "another conversation's result reached this request")
        own = [p for _t, p in prompts[before + len(unrelated):] if EARLIER_HEADER in p]
        self.assertTrue(own, "the compound's own second part lost its earlier result")
        self.assertIn(outputs[0], own[0])

    def test_the_panels_earlier_result_never_reaches_the_bus(self):
        self._cross("panel")

    def test_the_buss_earlier_result_never_reaches_the_panel(self):
        self._cross("bus")


class TheConfidenceAPanelTurnIsSentWithIsItsOwnTests(unittest.TestCase):
    """The panel sends each turn's routing confidence with its frame, after the
    turn's route() has returned on its worker. A bus turn routed in between
    matched with a score of its own; the frame carries the panel turn's.

    Each of the panel's three frames: the fast path's response, the response of
    a route the panel does not stream (the fallback), and the stream's end."""

    # (the panel's question, the frame it ends in, the bus's question): the
    # router with no embedding backend scores an explanation 1.0, a turn that
    # reaches the model 0.0, and a deterministic route not at all (None).
    FRAMES = {
        "fast path": ("who are you", "response", "how do I install a package"),
        "fallback": ("how do I install a package", "response", "who are you"),
        "stream end": (UNRELATED, "stream_end", "how do I install a package"),
    }

    def _frame_beside_a_bus_turn(self, panel_ask, frame_type, bus_ask):
        router, daemon, server, _outputs, _prompts = _wired()
        routed, resume = threading.Event(), threading.Event()
        scores = {}
        route = router.route

        def route_then_hold(text, *args, **kwargs):
            result = route(text, *args, **kwargs)
            surface = "panel" if kwargs.get("decide_only") else "bus"
            with router.bind_conversation(kwargs["conversation"]):
                scores[surface] = getattr(router, "_last_semantic_score")
            if surface == "panel":
                routed.set()
                resume.wait(WAIT)
            return result
        router.route = route_then_hold
        found = {}
        panel = threading.Thread(
            target=lambda: found.setdefault("ctx", _panel(server, router, panel_ask)),
            name="panel")
        panel.start()
        try:
            self.assertTrue(routed.wait(WAIT), "the panel's turn never routed")
            json.loads(daemon.ask(bus_ask))
        finally:
            resume.set()
            panel.join(WAIT)
        frames = found["ctx"].ws.of_type(frame_type)
        self.assertEqual(len(frames), 1, found["ctx"].ws.sent)
        self.assertNotEqual(scores["bus"], scores["panel"],
                            "the two turns matched alike: the cell proves nothing")
        return frames[0], scores

    def test_each_frame_carries_the_panel_turns_own_confidence(self):
        for frame_name, (panel_ask, frame_type, bus_ask) in self.FRAMES.items():
            with self.subTest(frame=frame_name):
                frame, scores = self._frame_beside_a_bus_turn(panel_ask, frame_type, bus_ask)
                self.assertIn("confidence", frame)
                self.assertEqual(frame["confidence"], scores["panel"],
                                 f"the {frame_name} frame carried the bus turn's "
                                 f"confidence ({scores['bus']!r})")


if __name__ == "__main__":
    unittest.main()
