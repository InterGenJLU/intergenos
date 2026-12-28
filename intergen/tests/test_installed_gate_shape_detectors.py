# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The installed-system gates for session isolation, proved against both shapes.

WHY THIS FILE EXISTS. Gates 6 and 7 of the installed-system tier decide whether a
real install still carries the shared-conversation defect. They decide it by
reading the shape of the shipped modules — which names a handler's compiled code
references, which fields a connection carries, whether one consent record is used
or two. The fix in this change moves that shape. A gate whose reader is not moved
with it reports on a shape that no longer exists, and a gate whose reader is moved
without proof can report a pass because it stopped being able to see anything.

So the readers live in one module, tests/installed/_shape_detectors.py, and this
file proves each of them BOTH ways:

  * against a stand-in built to the R001.1 shape, every detector must still say
    the defect is present (the true-positive control — a reader that cannot fail
    is not a reader);
  * against this tree's real modules, every detector must say it is absent.

A detector that cannot tell the two apart fails here, in the ordinary suite, and
not silently on an installed machine where the tier is env-gated.
"""

from __future__ import annotations

import importlib.util
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _detectors():
    """Load the gate tier's shared readers by path.

    By path rather than by import, because tests/installed/ is a gate tier with
    its own conftest, not an importable package, and because the file the gates
    actually use is the file this test must measure.
    """
    here = Path(__file__).resolve()
    root = here.parents[2]
    path = root / "tests" / "installed" / "_shape_detectors.py"
    if not path.is_file():
        raise AssertionError(
            f"{path} does not exist. Gates 6 and 7 each carry their own private "
            "copy of the shape readers, so a change to the shape has to be "
            "mirrored into two files by hand and neither copy is proved against "
            "a known-defective input.")
    spec = importlib.util.spec_from_file_location("_igos_shape_detectors", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── Stand-ins built to the R001.1 shape (the true-positive controls) ───────

@dataclass
class _R0011ConnectionContext:
    """The shipped R001.1 connection record, field for field as it mattered."""

    client_id: str = ""
    source_interface: str = "web"
    session_history: list = field(default_factory=list)
    current_session_id: str = "default"
    ingress_tracker: Any = None
    conversation_trust_state: Any = None


class _R0011WebServer:
    """The two shipped session handlers as R001.1 wrote them."""

    def _handle_new_session(self, ctx, data):
        if ctx.session_history:
            self._sessions.save(ctx.current_session_id, ctx.session_history,
                                category=data.get("category", ""))
        ctx.current_session_id = "session_new"
        ctx.session_history = []
        self._sessions.create(session_id=ctx.current_session_id)

    def _handle_switch_session(self, ctx, data):
        if ctx.session_history:
            self._sessions.save(ctx.current_session_id, ctx.session_history)
        ctx.current_session_id = data.get("session_id")
        loaded = self._sessions.load(ctx.current_session_id)
        ctx.session_history = loaded.get("messages") or []


def _r0011_reset_source() -> str:
    return (
        "    def reset_conversation_state(self) -> None:\n"
        "        self._trust_state = ConversationTrustState()\n"
        "        self._ingress_tracker.reset_conversation()\n"
        "        self._conversation_history.clear()\n"
    )


_R0011_WEB_TEXT = (
    "                    trust_state=ctx.conversation_trust_state,\n"
    "                            trust_state=ctx.conversation_trust_state,\n"
)
_R0011_ROUTER_TEXT = (
    "                trust_state=self._trust_state,\n"
    "                trust_state=self._trust_state, review_callback=None)\n"
)


def _tree_root() -> Path:
    return Path(__file__).resolve().parents[2]


# The two dispatch shapes, written out rather than imported, so the control does
# not depend on an R001.1 module still being installed on the machine running the
# suite. Both are reduced to the one property the reader is about: what the argv
# handed to subprocess.run begins with.
_R0011_DISPATCH = '''
_PKEXEC_RUNNER_PATH = "/usr/bin/intergen-privileged-runner"

class ToolRegistry:
    def _dispatch_via_pkexec(call, tool_name, arguments, dispatch_token=None):
        completed = subprocess.run(
            [
                "pkexec",
                _PKEXEC_RUNNER_PATH,
                tool_name,
                json.dumps(arguments),
                dispatch_token,
            ],
            capture_output=True, text=True,
        )
'''

_TRANSIENT_UNIT_DISPATCH = '''
_SYSTEMD_RUN = "/usr/bin/systemd-run"
_PKEXEC_RUNNER_PATH = "/usr/bin/intergen-privileged-runner"

class ToolRegistry:
    def _dispatch_via_pkexec(call, tool_name, arguments, dispatch_token=None):
        argv = [
            _SYSTEMD_RUN, "--user", "--quiet", "--collect", "--wait", "--pipe",
            f"--unit={unit_name}",
            "--",
            "pkexec", _PKEXEC_RUNNER_PATH, request_id,
        ]
        completed = subprocess.run(argv, capture_output=True, text=True)
'''


# The same two shapes handed to the turn's process hand-over rather than to
# subprocess.run: turn_wait.run_process takes the argv as its first argument and
# hands it to the launch unchanged, so what it begins with is still the property.
_HANDOVER_PRIVILEGED = '''
_PKEXEC_RUNNER_PATH = "/usr/bin/intergen-privileged-runner"

class ToolRegistry:
    def _dispatch_via_pkexec(call, tool_name, arguments, dispatch_token=None):
        argv = ["pkexec", _PKEXEC_RUNNER_PATH, tool_name, dispatch_token]
        completed = turn_wait.run_process(argv, label=tool_name, timeout=60)
'''

_HANDOVER_TRANSIENT_UNIT = '''
_SYSTEMD_RUN = "/usr/bin/systemd-run"
_PKEXEC_RUNNER_PATH = "/usr/bin/intergen-privileged-runner"

class ToolRegistry:
    def _dispatch_via_pkexec(call, tool_name, arguments, dispatch_token=None):
        argv = [
            _SYSTEMD_RUN, "--user", "--quiet", "--collect", "--wait", "--pipe",
            f"--unit={unit_name}",
            "--",
            "pkexec", _PKEXEC_RUNNER_PATH, request_id,
        ]
        completed = turn_wait.run_process(argv, label=tool_name, timeout=60)
'''


class TruePositiveControlTests(unittest.TestCase):
    """Every reader must still fail the shape the release actually shipped."""

    def test_the_dispatch_reader_reports_the_daemon_execing_the_helper(self):
        """The R001.1 shape: pkexec is the first thing the daemon runs."""
        d = _detectors()
        self.assertTrue(
            d.daemon_execs_the_setuid_helper_directly(_R0011_DISPATCH),
            "the reader cannot see the shape whose boundary NoNewPrivileges kills")

    def test_the_substring_this_replaced_cannot_tell_the_shapes_apart(self):
        """Why the reader exists, asserted rather than asserted-about.

        The gate used to decide with `'"pkexec",' in source`. Both shapes contain
        it, so that check reported the boundary defect on a tree where the defect
        was fixed. If this ever stops being true the reader has lost its reason.
        """
        self.assertIn('"pkexec",', _R0011_DISPATCH)
        self.assertIn('"pkexec",', _TRANSIENT_UNIT_DISPATCH)

    def test_the_reader_reports_the_helper_handed_to_the_turns_process_handover(self):
        """The privileged launcher first, through turn_wait.run_process: reported."""
        d = _detectors()
        self.assertTrue(
            d.daemon_execs_the_setuid_helper_directly(_HANDOVER_PRIVILEGED),
            "the reader cannot see the helper exec'd through the process hand-over")

    def test_the_reader_refuses_a_shape_it_cannot_characterise(self):
        """"I could not tell" must not come back as a comfortable boolean."""
        d = _detectors()
        with self.assertRaises(ValueError):
            d.daemon_execs_the_setuid_helper_directly(
                "class ToolRegistry:\n"
                "    def _dispatch_via_pkexec(call):\n"
                "        return None\n")

    def test_the_reset_reader_finds_no_reset_in_the_shipped_handlers(self):
        d = _detectors()
        srv = _R0011WebServer
        self.assertFalse(d.handler_resets_the_conversation(
            getattr(srv, "_handle_new_session")))
        self.assertFalse(d.handler_resets_the_conversation(
            getattr(srv, "_handle_switch_session")))

    def test_the_connection_reader_finds_no_owned_conversation(self):
        d = _detectors()
        self.assertFalse(
            d.connection_owns_the_model_conversation(_R0011ConnectionContext))

    def test_the_consent_reader_finds_two_records(self):
        d = _detectors()
        per_conn, shared = d.consent_record_sites(_R0011_WEB_TEXT,
                                                  _R0011_ROUTER_TEXT)
        self.assertTrue(per_conn and shared,
                        "the reader could not see the two separate records")

    def test_the_premise_reader_accepts_the_shipped_reset(self):
        d = _detectors()
        self.assertTrue(d.reset_clears_the_consent_record(_r0011_reset_source()))


class ThisTreeTests(unittest.TestCase):
    """The same readers, against the modules this change ships."""

    def test_the_dispatch_reader_reports_the_transient_unit_shape(self):
        d = _detectors()
        self.assertFalse(
            d.daemon_execs_the_setuid_helper_directly(_TRANSIENT_UNIT_DISPATCH),
            "the reader still calls the transient-unit shape a direct exec")

    def test_the_dispatch_reader_reads_the_handed_over_transient_unit_shape(self):
        """The transient-unit launcher first, through turn_wait.run_process: not reported."""
        d = _detectors()
        self.assertFalse(
            d.daemon_execs_the_setuid_helper_directly(_HANDOVER_TRANSIENT_UNIT),
            "the reader calls the handed-over transient-unit shape a direct exec")

    def test_the_process_handover_hands_its_argv_to_the_launch_unchanged(self):
        """Why run_process is read as run: on both of its paths the argv it is
        handed is the first argument of the launch, element for element."""
        import ast
        from intergen import turn_wait
        tree = ast.parse(Path(turn_wait.__file__).read_text(encoding="utf-8"))
        handover = next(n for n in tree.body
                        if isinstance(n, ast.FunctionDef) and n.name == "run_process")
        process = next(n for n in tree.body
                       if isinstance(n, ast.ClassDef) and n.name == "_Process")
        launch = next(n for n in process.body
                      if isinstance(n, ast.FunctionDef) and n.name == "run")
        self.assertEqual(handover.args.args[0].arg, "argv")
        self.assertEqual(launch.args.args[1].arg, "argv")

        def calls(func, attr):
            return [ast.unparse(n.args[0]) if n.args else None for n in ast.walk(func)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr == attr]

        # Unbound turn: subprocess.run(argv, ...). Bound turn: the worker runs
        # process.run with tuple(argv), and process.run hands it to Popen.
        self.assertEqual(calls(handover, "run"), ["argv"])
        bound = [n for n in ast.walk(handover) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Name) and n.func.id == "run"]
        self.assertEqual([ast.unparse(n.args[1]) for n in bound], ["tuple(argv)"])
        self.assertEqual(calls(launch, "Popen"), ["argv"])

    def test_the_dispatch_reader_reads_the_real_shipped_module_the_same_way(self):
        """Against the module this tree actually ships, not a stand-in."""
        d = _detectors()
        from intergen import tool_registry
        source = Path(tool_registry.__file__).read_text(encoding="utf-8")
        self.assertFalse(
            d.daemon_execs_the_setuid_helper_directly(source),
            "this tree's dispatch is read as execing the setuid helper directly; "
            "either the shape moved back or the reader is wrong, and both matter")

    def test_both_session_handlers_reset_the_conversation(self):
        d = _detectors()
        from intergen.web_server import WebServer
        for handler in ("_handle_new_session", "_handle_switch_session"):
            self.assertTrue(
                d.handler_resets_the_conversation(getattr(WebServer, handler)),
                f"{handler} does not ask for the conversation to be reset")

    def test_a_connection_owns_the_conversation_the_model_is_shown(self):
        d = _detectors()
        from intergen.web_server import ConnectionContext
        self.assertTrue(
            d.connection_owns_the_model_conversation(ConnectionContext),
            "the connection still does not carry the model's conversation")

    def test_there_is_one_consent_record(self):
        d = _detectors()
        root = _tree_root()
        web = (root / "intergen" / "web_server.py").read_text(encoding="utf-8")
        router = (root / "intergen" / "router.py").read_text(encoding="utf-8")
        per_conn, shared = d.consent_record_sites(web, router)
        self.assertFalse(per_conn and shared, (
            f"two consent records are still in use: {per_conn} per-connection "
            f"site(s) in the web server and {shared} shared-router site(s)"))

    def test_the_reset_still_clears_the_consent_record(self):
        d = _detectors()
        import inspect
        from intergen.router import ConversationRouter
        src = inspect.getsource(ConversationRouter.reset_conversation_state)
        self.assertTrue(d.reset_clears_the_consent_record(src),
                        "the conversation reset no longer clears the consent "
                        "record, so gates 6 and 7 rest on a false premise")


class TheStartupIndexIsMeasuredAtTheEmbedder(unittest.TestCase):
    """The start-up embedding gate's reader, proved both ways."""

    def test_the_current_tree_sends_its_passages_in_bounded_requests(self):
        from intergen import wiki_retrieval
        sizes = _detectors().embedding_request_sizes(wiki_retrieval)
        self.assertEqual(sum(sizes), 200)
        self.assertGreater(len(sizes), 1)
        self.assertLessEqual(max(sizes), wiki_retrieval._EMBED_BATCH)

    def test_one_request_for_the_whole_corpus_is_reported_however_it_is_written(self):
        from intergen import wiki_retrieval

        class Whole(wiki_retrieval.WikiRetrieval):
            def _embed_pass(self, budget_s, *, at_startup):
                everything = [c.text for c in self._chunks]
                self._embedder(everything)

        stand_in = type("module", (), {"WikiRetrieval": Whole})
        self.assertEqual(_detectors().embedding_request_sizes(stand_in), [200])

    def test_an_index_that_asks_for_nothing_is_not_called_healthy(self):
        from intergen import wiki_retrieval

        class Silent(wiki_retrieval.WikiRetrieval):
            def _embed_pass(self, budget_s, *, at_startup):
                return

        shape = _detectors()
        with self.assertRaises(shape.ShapeNotRecognised):
            shape.embedding_request_sizes(type("module", (), {"WikiRetrieval": Silent}))

    def test_repeating_one_passage_does_not_cover_the_others(self):
        from intergen import wiki_retrieval

        class Repeated(wiki_retrieval.WikiRetrieval):
            def _embed_pass(self, budget_s, *, at_startup):
                for _ in range(10):
                    self._embedder([self._chunks[0].text] * 20)

        shape = _detectors()
        with self.assertRaises(shape.ShapeNotRecognised):
            shape.embedding_request_sizes(type("module", (), {"WikiRetrieval": Repeated}))


class StartupJournal(unittest.TestCase):
    """Run both installed checks with isolated journal and install-date inputs."""

    indexed = "wiki-retrieval: indexed 200 passage(s) from 200 verified page(s)"
    ready = "Web server listening on http://localhost:9000"
    written = "wiki-retrieval: index cache written under /cache (200 passages, key abc…)"
    loaded = ("wiki-retrieval: index loaded from the on-disk cache "
              "(200 passages, key abc…); no embedding request made")
    pending = "wiki-retrieval: index progress written under /cache: 32 of 200 passage(s) embedded"
    resumed = "Wiki index finished embedding between turns — wiki answers are grounded again"
    warning = ("wiki-retrieval: embedding request for passages 0-31 returned nothing usable; "
               "0 of 200 embedded so far, keyword fallback serves until the rest are embedded")

    def read(self, *events):
        import json
        import subprocess
        from unittest.mock import patch

        path = _tree_root() / "tests/installed/test_gate_startup_embedding_load.py"
        spec = importlib.util.spec_from_file_location("_startup_gate", path)
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)

        def journal(command, **kwargs):
            self.assertEqual(command[0], "journalctl")
            lines = []
            for event in events:
                start, pid, text = event if isinstance(event, tuple) else ("a", "4", event)
                # Journal order is significant even within a single second.
                if "json" in command:
                    lines.append(json.dumps({"_SYSTEMD_INVOCATION_ID": start, "_PID": pid,
                                             "__REALTIME_TIMESTAMP": "1000000", "MESSAGE": text}))
                else:
                    lines.append(f"2026-12-28T12:00:01-0600 host intergen[{pid}]: {text}")
            return subprocess.CompletedProcess(command, 0, "\n".join(lines), "")

        with patch.object(gate, "installed_release_install_date", return_value=0), \
                patch.object(gate.subprocess, "run", journal):
            records = gate.startups.__wrapped__()
        gate.test_the_documentation_index_is_populated_after_every_start(records)
        gate.test_the_interface_does_not_accept_turns_while_an_embedding_backlog_drains(records)

    def test_a_full_load_write_or_completed_resume_counts(self):
        self.read(self.indexed, self.loaded, self.ready)
        self.read(self.indexed, self.written, self.ready)
        self.read(self.indexed, self.pending, self.ready, self.resumed)

    def test_an_indexed_count_does_not_prove_complete_vectors(self):
        for event in (self.warning, self.pending, self.loaded.replace("200", "199"),
                      self.written.replace("200", "201"), ""):
            with self.subTest(event=event), self.assertRaises(AssertionError):
                self.read(self.indexed, event, self.ready)

    def test_the_thread_start_is_not_a_listener(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.loaded, "Web server thread started; it binds http://localhost")

    def test_a_timeout_after_listening_fails_even_in_the_same_second(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.written, self.ready, "embed() request failed: timeout")

    def test_a_listener_without_an_index_is_not_hidden_by_an_earlier_good_start(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.loaded, self.ready, ("b", "4", self.ready))

    def test_the_current_warning_invalidates_a_report_of_success(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.written, self.warning, self.ready)

    def test_another_start_cannot_supply_the_missing_evidence(self):
        for start, pid in (("b", "4"), ("a", "5")):
            with self.subTest(start=start, pid=pid), self.assertRaises(AssertionError):
                self.read(self.indexed, self.ready, (start, pid, self.loaded))
            with self.subTest(start=start, pid=pid), self.assertRaises(AssertionError):
                self.read(self.indexed, self.loaded, (start, pid, self.ready))

    def test_the_first_start_cannot_complete_the_second_one(self):
        with self.assertRaises(AssertionError):
            self.read(self.indexed, self.loaded, self.ready, self.indexed, self.ready)


if __name__ == "__main__":
    unittest.main()


# ── The turn-path readers, proved both ways ───────────────────────────────────

#: A web server in the shape R001.1 shipped: it routes with a direct call, and
#: the only frames it puts on the socket before routing are errors.
_R0011_TURN_PATH = '''
class WebServer:
    async def _handle_client_message(self, ctx, data):
        if not data.get("content"):
            await ctx.ws.send_json({"type": "error", "message": "empty"})
            return
        result = self._router.route(data["content"])
        await ctx.ws.send_json({"type": "response", "content": result})
'''

#: The shape this tree ships: the acknowledgement is sent by the CALLER, above
#: the call into the routing function, and routing is handed to an executor so
#: the router's ``route`` never appears in callee position.
_CURRENT_TURN_PATH = '''
class WebServer:
    async def _run_turn(self, ctx, data):
        await ctx.ws.send_json({"type": "turn_ack", "turn_id": "t"})
        await self._handle_client_message(ctx, data)

    async def _handle_client_message(self, ctx, data):
        if not data.get("content"):
            await ctx.ws.send_json({"type": "error", "message": "empty"})
            return
        result = await loop.run_in_executor(None, self._router.route, data["content"])
        await ctx.ws.send_json({"type": "response", "content": result})
'''

#: Neither shape: nothing here hands a turn to a router at all.
_NO_ROUTING = '''
class WebServer:
    async def _handle_client_message(self, ctx, data):
        await ctx.ws.send_json({"type": "turn_ack"})
'''


class TurnPathReaderTruePositiveTests(unittest.TestCase):
    """Against the R001.1 shape, the readers must still report the defect."""

    def test_the_direct_routing_call_is_found(self):
        sites = _detectors().routing_call_sites(_R0011_TURN_PATH)
        self.assertEqual([name for name, _line in sites],
                         ["_handle_client_message"])

    def test_no_acknowledgement_is_reported_before_routing(self):
        self.assertEqual(
            _detectors().acknowledgement_before_routing(_R0011_TURN_PATH), [],
            "the R001.1 turn path sends only an error frame before routing; a "
            "reader that reports an acknowledgement here would pass the gate on "
            "the defect it exists to catch")

    def test_the_response_frame_is_not_mistaken_for_an_acknowledgement(self):
        """The response is sent AFTER routing and must not count.

        The reader that shipped first filtered by the line of the enclosing
        statement rather than of the send, so a function header — which precedes
        every line in the function — carried the final response frame across the
        cutoff and the R001.1 shape read as acknowledging its turns.
        """
        self.assertNotIn(
            "response",
            _detectors().acknowledgement_before_routing(_R0011_TURN_PATH))

    def test_a_browser_without_an_arm_for_the_frame_is_reported(self):
        self.assertFalse(
            _detectors().client_dispatches("switch(m.type){case 'response': x();}",
                                           "turn_ack"))


class TurnPathReaderThisTreeTests(unittest.TestCase):
    """Against the shape this tree ships, the readers must report it absent."""

    def test_the_offloaded_routing_call_is_found(self):
        sites = _detectors().routing_call_sites(_CURRENT_TURN_PATH)
        self.assertEqual([name for name, _line in sites],
                         ["_handle_client_message"],
                         "the router's route is handed to an executor and never "
                         "appears in callee position; a reader that misses it "
                         "would report a routing-free turn path")

    def test_the_acknowledgement_sent_by_the_caller_is_found(self):
        self.assertEqual(
            _detectors().acknowledgement_before_routing(_CURRENT_TURN_PATH),
            ["turn_ack"])

    def test_the_browsers_dispatch_arm_is_found(self):
        self.assertTrue(
            _detectors().client_dispatches(
                "switch (msg.type) { case 'turn_ack': handleTurnAck(msg); break; }",
                "turn_ack"))

    def test_the_real_shipped_module_is_read_the_same_way(self):
        """The readers are exercised against this tree's actual web server.

        The stand-ins above are small enough to reason about; this is the one
        that would notice the tree moving out from under them.
        """
        root = Path(__file__).resolve().parents[2]
        source = (root / "intergen" / "web_server.py").read_text(encoding="utf-8")
        detectors = _detectors()
        self.assertTrue(detectors.routing_call_sites(source),
                        "no routing call was found in the shipped web server")
        self.assertIn("turn_ack",
                      detectors.acknowledgement_before_routing(source))


class TurnPathReaderRefusalTests(unittest.TestCase):
    """A reader that cannot characterise the shape must say so, not answer."""

    def test_a_module_with_no_routing_call_raises_rather_than_returning_empty(self):
        detectors = _detectors()
        with self.assertRaises(detectors.ShapeNotRecognised):
            detectors.acknowledgement_before_routing(_NO_ROUTING)

    def test_the_refusal_is_distinguishable_from_a_missing_acknowledgement(self):
        """Both are "no acknowledgement" to a caller that only reads the list.

        An empty list means the software does not acknowledge its turns. The
        exception means this reader could not find the routing work to order an
        acknowledgement against. Only the first is a defect in the software, and
        a gate must not be able to print the second as though it were the first.
        """
        detectors = _detectors()
        self.assertEqual(
            detectors.acknowledgement_before_routing(_R0011_TURN_PATH), [])
        with self.assertRaises(detectors.ShapeNotRecognised):
            detectors.acknowledgement_before_routing(_NO_ROUTING)
