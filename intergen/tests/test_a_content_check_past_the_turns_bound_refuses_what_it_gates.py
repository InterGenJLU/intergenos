# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A content check that does not answer inside the turn's bound refuses what it gates.

The content scanner's deep tier waits twice on a turn: on its request to its own
model server, and on that server's start-up through the manager. A turn's tool
hand-over scans in three places (the outbound arguments of an external call, a
tool's result, and a picture a tool produced), each on the turn's own thread.
Both waits are the turn's lower waits: the turn's bound ends them and the turn's
owner closes the turn. The content the check was gating is refused, never passed
unscanned, and the person is told in plain words what was not used.

The server's start belongs to the scanner, never to a turn: it runs once on its
own thread however many scans ask for it, carries on after a turn stops waiting,
and serves the next scan.

Every cell holds the wait open with an owned fixture (a loopback server that
keeps its reply coming, or the real manager's start held at its server lookup,
before any process is launched) and releases it after the turn's bound, so a
tree whose wait the bound cannot end fails the cell in about a second and a half
instead of hanging.
"""

from __future__ import annotations

import ast
import contextlib
import http.server
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from intergen import image_ingress, turn_wait, turn_work
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.scanner import ScanDisposition
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.llama_manager import LlamaManager
from intergen.llm import TurnStop, bind_turn_stop, unbind_turn_stop
from intergen.scanner.local_qwen import LocalQwenScanner
from intergen.scanner.policy import ScanDepth, ScannerPolicy
from intergen.tool_registry import CallOrigin, ToolRegistry
from intergen.tools.read_file import ReadFileTool

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

BOUND_S = 0.05      # the turn's working time where a cell sets none
GRACE_S = 0.01
HOLD_S = 1.5        # when the owned fixture lets go if nothing else ended the wait
ANSWERED_BY_S = 1.0  # the owner must have answered by then: well inside the hold
CONTENT = "the tool's own words, never passed unscanned"
PICTURE = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="


@contextlib.contextmanager
def owner(seconds=BOUND_S, grace=GRACE_S):
    """The turn's owner as the surfaces bind it: its stop, its working time."""
    stop = TurnStop()
    work = turn_work.TurnWork()
    work.configure_waits(stop, turn_work.TurnBudget(work, seconds), grace)
    wt, st = turn_work.bind(work), bind_turn_stop(stop)
    try:
        yield stop
    finally:
        stop.set()
        unbind_turn_stop(st)
        turn_work.unbind(wt)


def settled(predicate, seconds=3.0):
    end = time.monotonic() + seconds
    while not predicate() and time.monotonic() < end:
        time.sleep(0.005)
    return predicate()


class _Trickle:
    """An owned loopback model server that answers by trickling its reply.

    The socket is never idle long enough for its per-operation timeout, so only
    the turn's bound can end the wait. It records whether the far end closed the
    connection while the reply was still being held."""

    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.closed_while_held = threading.Event()
        peer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                try:
                    self.wfile.write(b" ")
                    self.wfile.flush()
                    peer.entered.set()
                    while not peer.release.wait(0.02):
                        self.wfile.write(b" ")
                        self.wfile.flush()
                    self.wfile.write(json.dumps({"choices": [{"message": {"content": json.dumps({
                        "disposition": "allow", "reason": "owned fixture", "score": 0.0,
                        "categories": []})}}]}).encode())
                    self.wfile.flush()
                except OSError:
                    if not peer.release.is_set():
                        peer.closed_while_held.set()

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(3)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_port}/v1/chat/completions"


class _HeldStart(LlamaManager):
    """The real manager, its start held where it looks for the server binary:
    after the model check, before any process is launched. Not found, the
    start fails, and the scan fails closed."""

    def __init__(self, release: threading.Event):
        super().__init__()
        self.release = release
        self.entered = threading.Event()
        self.lookups = []

    def _find_server(self, *args, **kwargs):
        self.lookups.append(threading.get_ident())
        self.entered.set()
        self.release.wait(HOLD_S * 2)
        return None


class _Wait:
    """One of the scanner's two waits, held open by an owned fixture."""

    def __init__(self, kind, tmp_path):
        self.kind = kind
        self.release = threading.Event()
        self._stack = contextlib.ExitStack()
        if kind == "request":
            self.peer = self._stack.enter_context(_Trickle())
            self.release = self.peer.release
            peer = self.peer
            manager = SimpleNamespace(is_running=lambda: True, get_endpoint=lambda: peer.url,
                                      start=lambda *a, **k: True, stop=lambda: None,
                                      headers_for=lambda _url: {})
            self.scanner = LocalQwenScanner(model_path="owned-fixture", manager=manager,
                                            request_timeout=0.5)
            self.entered = self.peer.entered
        else:
            model = tmp_path / "scanner-model-presence-fixture"
            model.write_bytes(b"presence fixture; never loaded")
            self.manager = _HeldStart(self.release)
            self.scanner = LocalQwenScanner(model_path=str(model), manager=self.manager)
            self.entered = self.manager.entered
        self.policy = ScannerPolicy(deep_scanner=self.scanner, default_depth=ScanDepth.DEEP)
        self._timer = threading.Timer(HOLD_S, self.release.set)

    def __enter__(self):
        self._timer.start()
        return self

    def __exit__(self, *args):
        self.release.set()
        self._timer.cancel()
        self._stack.close()

    def closed_by_its_owner(self):
        """The owner, not the fixture, ended the wait."""
        if self.kind == "request":
            return self.peer.closed_while_held.wait(2.0)
        # The start is the scanner's: it is never run on the turn's thread.
        return bool(self.manager.lookups) and threading.get_ident() not in self.manager.lookups


class _FileRead(ReadFileTool):
    def __init__(self, image_data=None):
        self._image = image_data

    def run_bound_s(self, arguments):
        return None

    def execute(self, arguments):
        return ToolResult(call_id="", name="read_file", content=CONTENT, success=True,
                          image_data=self._image)


def _expire(run, wait):
    """Run one hand-over on a turn whose bound ends the moment its check begins
    to wait (its stop cancelled for time, as a surface's deadline cancels it);
    return what ended the turn and how long the owner took to answer after."""
    with owner(seconds=HOLD_S * 4) as stop:
        def deadline():
            if wait.entered.wait(HOLD_S * 2):
                times["ended"] = time.monotonic()
                stop.cancel("timeout")

        times = {}
        expiry = threading.Thread(target=deadline, daemon=True)
        expiry.start()
        with pytest.raises(turn_wait.WaitEnded) as ended:
            run()
        answered = time.monotonic()
        expiry.join(HOLD_S * 3)
    return ended.value, answered - times.get("ended", answered)


WAITS = ("request", "start-up")


@pytest.mark.parametrize("kind", WAITS)
def test_a_tools_result_is_withheld_when_its_check_outlasts_the_turn(kind, tmp_path):
    """Ingress (tool_registry: the result scan): nothing the tool returned enters."""
    with _Wait(kind, tmp_path) as wait:
        registry = ToolRegistry(scanner_policy=wait.policy)
        registry.register(_FileRead())
        call = ToolCall(name="read_file", arguments={"path": str(tmp_path / "notes.txt")},
                        call_id="owned", source_of_request=Provenance.USER_DIRECT)
        ended, elapsed = _expire(lambda: registry.execute(call, origin=CallOrigin.CODE), wait)
        assert wait.entered.is_set(), "the bound ended before the check began waiting"
        assert elapsed < ANSWERED_BY_S, f"the owner answered only after {elapsed:.2f} s"
        assert wait.closed_by_its_owner()
        assert "read_file returned" in ended.text and "withheld" in ended.text, ended.text
        assert CONTENT not in ended.text


@pytest.mark.parametrize("kind", WAITS)
def test_an_external_call_is_not_made_when_its_check_outlasts_the_turn(kind, tmp_path):
    """Egress (tool_registry: the outbound scan): nothing leaves."""
    sent = []
    with _Wait(kind, tmp_path) as wait:
        registry = ToolRegistry(scanner_policy=wait.policy)
        registry.register_external(name="mcp_srv_tool", schema=None,
                                   handler=lambda args: sent.append(args) or "done",
                                   system_prompt_rule="external echo tool")
        call = ToolCall(name="mcp_srv_tool", arguments={"q": CONTENT}, call_id="owned",
                        source_of_request=Provenance.USER_IMPLIED)
        ended, elapsed = _expire(lambda: registry.execute(call), wait)
        assert wait.entered.is_set(), "the bound ended before the check began waiting"
        assert elapsed < ANSWERED_BY_S, f"the owner answered only after {elapsed:.2f} s"
        assert wait.closed_by_its_owner()
    assert sent == [], "the call's arguments left the machine unscanned"
    assert "mcp_srv_tool" in ended.text and "nothing was sent" in ended.text, ended.text
    assert CONTENT not in ended.text


@pytest.mark.parametrize("kind", WAITS)
def test_a_picture_is_refused_when_its_check_outlasts_the_turn(kind, tmp_path, monkeypatch):
    """The picture gate (image_ingress, reached from the registry): it is not admitted."""
    with _Wait(kind, tmp_path) as wait:
        gate = image_ingress.ImageIngressGate(
            transcriber=lambda data: "a sign that says opening hours nine to six",
            scanner=wait.policy)
        monkeypatch.setattr(image_ingress, "GATE", gate)
        registry = ToolRegistry(scanner_policy=wait.policy)
        registry.register(_FileRead(image_data=PICTURE))
        call = ToolCall(name="read_file", arguments={"path": str(tmp_path / "shot.png")},
                        call_id="owned", source_of_request=Provenance.USER_DIRECT)
        ended, elapsed = _expire(lambda: registry.execute(call, origin=CallOrigin.CODE), wait)
        assert wait.entered.is_set(), "the bound ended before the check began waiting"
        assert elapsed < ANSWERED_BY_S, f"the owner answered only after {elapsed:.2f} s"
        assert wait.closed_by_its_owner()
    assert image_ingress.admitted(PICTURE) is None, "the picture was admitted unscanned"
    assert "picture" in ended.text and "refused" in ended.text, ended.text


@pytest.mark.parametrize("kind", WAITS)
def test_the_turns_working_time_alone_ends_the_checks_wait(kind, tmp_path):
    """No stop is cancelled: the turn's working time runs out while the check
    waits, and the owner answers inside the hold."""
    with _Wait(kind, tmp_path) as wait:
        started = time.monotonic()
        with owner(0.3), pytest.raises(turn_wait.WaitEnded) as ended:
            wait.policy.scan(CONTENT, _ingress_context())
        elapsed = time.monotonic() - started
        assert wait.entered.is_set(), "the bound ended before the check began waiting"
        assert elapsed < ANSWERED_BY_S, f"the owner answered only after {elapsed:.2f} s"
        assert wait.closed_by_its_owner()
    assert "this request's time limit" in ended.value.text and "withheld" in ended.value.text


def test_one_start_serves_every_scan_that_asks_for_it(tmp_path):
    """Two turns asking for the scanner's server while it starts: one start."""
    with _Wait("start-up", tmp_path) as wait:
        ended = []

        def turn():
            with owner(0.3):  # the working time alone ends each turn's wait
                try:
                    wait.policy.scan(CONTENT, _ingress_context())
                except turn_wait.WaitEnded as stopped:
                    ended.append(stopped)

        turns = [threading.Thread(target=turn) for _ in range(2)]
        for t in turns:
            t.start()
        for t in turns:
            t.join(HOLD_S * 3)
        assert len(ended) == 2, "a turn was not closed by its own bound"
        assert len(wait.manager.lookups) == 1, \
            f"{len(wait.manager.lookups)} starts of the one server were begun"


def test_the_start_carries_on_and_serves_the_next_scan(tmp_path):
    """A turn that stopped waiting leaves the start running; the next scan uses
    the server it brought up and starts nothing."""
    release = threading.Event()
    state = {"running": False, "starts": 0}

    def start(model_path, **kwargs):
        state["starts"] += 1
        release.wait(HOLD_S * 2)
        state["running"] = True
        return True

    manager = SimpleNamespace(is_running=lambda: state["running"], start=start,
                              get_endpoint=lambda: "http://owned.invalid/v1/chat/completions",
                              headers_for=lambda _url: {}, stop=lambda: None)
    verdict = {"choices": [{"message": {"content": json.dumps({
        "disposition": "allow", "reason": "owned fixture", "score": 0.0, "categories": []})}}]}
    model = tmp_path / "scanner-model-presence-fixture"
    model.write_bytes(b"presence fixture")
    scanner = LocalQwenScanner(model_path=str(model), manager=manager,
                               http_post=lambda url, payload, timeout: verdict)
    policy = ScannerPolicy(deep_scanner=scanner, default_depth=ScanDepth.DEEP)
    timer = threading.Timer(0.3, release.set)
    timer.start()
    try:
        with owner(), pytest.raises(turn_wait.WaitEnded):
            policy.scan(CONTENT, _ingress_context())
    finally:
        release.set()
        timer.cancel()
    assert settled(lambda: state["running"]), "the start did not carry on after the turn stopped waiting"
    assert policy.scan(CONTENT, _ingress_context()).disposition is ScanDisposition.ALLOW
    assert state["starts"] == 1


def test_without_a_bound_turn_a_scan_waits_for_its_start_and_request(tmp_path):
    """A caller that binds no turn's waits keeps the wait it always had."""
    state = {"running": False, "starts": 0}

    def start(model_path, **kwargs):
        state["starts"] += 1
        time.sleep(0.1)
        state["running"] = True
        return True

    manager = SimpleNamespace(is_running=lambda: state["running"], start=start,
                              get_endpoint=lambda: "http://owned.invalid/v1/chat/completions",
                              headers_for=lambda _url: {}, stop=lambda: None)
    model = tmp_path / "scanner-model-presence-fixture"
    model.write_bytes(b"presence fixture")
    scanner = LocalQwenScanner(
        model_path=str(model), manager=manager,
        http_post=lambda url, payload, timeout: {"choices": [{"message": {"content": json.dumps({
            "disposition": "flag", "reason": "owned fixture", "score": 0.6, "categories": []})}}]})
    verdict = ScannerPolicy(deep_scanner=scanner, default_depth=ScanDepth.DEEP).scan(
        CONTENT, _ingress_context())
    assert verdict.disposition is ScanDisposition.FLAG
    assert state == {"running": True, "starts": 1}


def _ingress_context():
    from intergen.interfaces.scanner import ScanContext, ScanDirection
    return ScanContext(surface="read_file", direction=ScanDirection.INGRESS, tool_name="read_file")


# ── The escalation's own scan: no surface reaches it unconsented ────────────

_TREE = Path(__file__).resolve().parents[2]


def unbound_unconsented_escalations(sources: dict[str, str]) -> list[str]:
    """Every call that reaches EscalationManager.escalate with user_consented
    not True, from a function that does not bind the turn's waits.

    The escalation scans (escalation.py, the guard on user_consented) only when
    the person did not consent; its waits are then the turn's only where the
    surface binds them (TurnWork.configure_waits). A call is the daemon's own
    escalate method, not the manager's, when it is handed the one message and
    nothing else, as that method's signature takes it."""
    found = []
    for rel, text in sorted(sources.items()):
        tree = ast.parse(text)
        for func in ast.walk(tree):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            binds = any(isinstance(n, ast.Attribute) and n.attr == "configure_waits"
                        for n in ast.walk(func))
            for call in ast.walk(func):
                if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                        and call.func.attr == "escalate"):
                    continue
                consent = next((k.value for k in call.keywords if k.arg == "user_consented"), None)
                if isinstance(consent, ast.Constant) and consent.value is True:
                    continue
                if consent is None and not call.keywords and len(call.args) == 1:
                    continue  # the daemon's own escalate(message)
                if binds:
                    continue
                found.append(f"{rel}:{call.lineno} {ast.unparse(call.func)}")
    return found


def test_no_surface_reaches_the_escalations_scan_without_binding_the_turns_waits():
    sources = {str(p.relative_to(_TREE)): p.read_text(encoding="utf-8")
               for p in sorted((_TREE / "intergen").rglob("*.py"))
               if "tests" not in p.relative_to(_TREE).parts}
    assert unbound_unconsented_escalations(sources) == []
    # The premises the reader rests on, read rather than assumed.
    daemon = ast.parse(sources["intergen/dbus_daemon.py"])
    own = [f for f in ast.walk(daemon) if isinstance(f, ast.FunctionDef) and f.name == "escalate"]
    assert own and all([a.arg for a in f.args.args] == ["self", "message"] for f in own)
    assert "if self._scanner is not None and not user_consented:" in sources["intergen/escalation.py"]


def test_the_escalation_reader_reports_an_unconsented_call_from_an_unbound_surface():
    """The reader's true positives and its negatives, so a zero means something."""
    base = ("def surface(manager, messages, work):\n"
            "    {bind}\n"
            "    return manager.escalate(messages, reason='x'{consent})\n")
    cases = {
        ("pass", ""): True,
        ("pass", ", user_consented=False"): True,
        ("pass", ", user_consented=consented"): True,
        ("pass", ", user_consented=True"): False,
        ("work.configure_waits(None, None)", ""): False,
        ("work.configure_waits(None, None)", ", user_consented=False"): False,
    }
    for (bind, consent), reported in cases.items():
        found = unbound_unconsented_escalations(
            {"surface.py": base.format(bind=bind, consent=consent)})
        assert bool(found) is reported, (bind, consent, found)
