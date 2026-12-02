# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A turn the person stops, or its time limit ends, sends nothing more.

Each case is one whole exchange: the person's request ("Search the web for
..."), the call it makes, the Stop (or the time limit) while the search
request is in flight, the words the person reads, and what the machine sent.
The call is dispatched as the registry dispatches a tool
(turn_wait.run(tool.execute, ..., may_complete=True) inside
turn_work.under_way), under a turn bound as the desktop bus binds one. The
search services are loopback stand-ins that answer only after the reply; the
result page's name resolves, by a patched lookup, to a documentation address
the test classes as public, whose connection is redirected to a loopback
stand-in, so a page request is seen on the far side and nothing leaves the
machine.

The control case has no Stop: the page request is seen, which is what shows
an absence in the other cases is a measurement. One case stops the turn while
the page connection is still being made: its far side holds a full listen
queue, so the connection's first packet goes unanswered until the queue is
emptied after the reply, and a connection still being made would then
complete; the far side records every connection it accepts.

Two cases stop the turn from inside the action, at a point a person's Stop
reaches only by chance: once a request's socket is the action's and before
its connection begins (the search request's, made through
http_deadline.open_url, and the page's). Their far side accepts every
connection at once and records the bytes each one receives.

Two cases stop the turn during a TLS handshake, the search request's and the
page's: their far side hears the TLS opening and never answers, so the
handshake waits; the connection must still be open when the stop comes (the
control) and end at once after it. One case stops the turn once the search
request's connection is made and before its first bytes are sent, with the
turn's owner held from closing the action until the far side hears something
or a second passes, which the owner's own poll of the stop allows.

The model's own connections are held the same way. A model turn ("Describe a
quiet river in one sentence.") is served two ways: as the desktop bus serves
an ask (the daemon's ask, the turn's waits configured, so the model request
goes through turn_wait's transport), and as a caller that binds only a stop
calls the model (the router's chat(), so the request goes through llm.py's own
connection). Each is stopped while the model's connection is being made (its
far side holds a full listen queue, emptied 0.3 s after the stop, after which
a connection still being made would complete) and during a TLS handshake (its
far side hears the TLS opening and never answers); the reply comes at once,
and the connection never completes or ends at once.

The frontier call is held the same way. The person asks their frontier model
("Ask my frontier model: what is the stopped call probe's answer?") and has
consented; the call is made as the web surface's frontier request makes it
(EscalationManager.escalate on a worker whose context binds the frame's stop),
to a loopback TLS far side whose certificate a CA made for the test signs. The
far side records every byte it receives with its time and holds the handshake
until it is released: the person's Stop comes while it is held, the far side
answers the handshake 0.3 s later, and it must hear nothing after the Stop,
neither the request (its POST line, the key, the person's words) nor the rest
of the handshake. Its controls: no Stop, where the far side hears the request
whole and its answer reaches the person; a Stop before the call, where no
connection is made; and a redirect, which is not followed.
"""

import contextvars
import ipaddress
import json
import shutil
import socket
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from intergen import http_deadline, llm, turn_wait, turn_work
from intergen.cloud import http_adapter
from intergen.dbus_daemon import InterGenDaemon
from intergen.escalation import EscalationManager
from intergen.interfaces.cloud import ProviderConfig
from intergen.interfaces.types import (
    EscalationMode, HardwareTierLevel, Message, MessageRole)
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry
from intergen.tools import web_search

PAGE_HOST = "page.test"
# A documentation address (RFC 5737), classed as public for this test only, as
# test_m8_web_search_ux.py does: the page fetch accepts only public addresses.
PUBLIC_STAND_IN = ("192.0.2.10", 80)
REQUEST = "Search the web for stopped turn probe words"
CALL = {"query": "stopped turn probe words", "num_results": 1}

#: Where a connection to the page's public stand-in address goes (the loopback
#: port of the page stand-in, or of a case's own far side), and the event set
#: as that connection begins.
_PAGE_TARGET = {}


class _StandIn:
    """A loopback HTTP service that records each request with its time and
    answers only once released (the page stand-in answers at once)."""

    def __init__(self, body, *, code=200, hold=True):
        self.body = body
        self.requests = []
        self.received = threading.Event()
        self.release = threading.Event()
        if not hold:
            self.release.set()
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _serve(self):
                length = int(self.headers.get("Content-Length") or 0)
                payload = self.rfile.read(length) if length else b""
                stand_in.requests.append(
                    (time.monotonic(), self.command, self.path, payload))
                stand_in.received.set()
                stand_in.release.wait(15)
                data = stand_in.body.encode("utf-8")
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass  # the caller shut its connection: nothing to answer

            do_GET = _serve
            do_POST = _serve

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


class _SlowToAccept:
    """A loopback far side whose listen queue is full (one connection made
    before the call, never accepted), so a further connection's first packet
    goes unanswered and that connection is still being made; open() empties
    the queue, after which such a connection completes at its next try. Every
    connection accepted after open() is recorded with its time."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(0)
        self.port = self.sock.getsockname()[1]
        self._filler = socket.socket()
        self._filler.connect(("127.0.0.1", self.port))
        self.accepted = []

    def open(self):
        filler, _ = self.sock.accept()
        filler.close()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        self.sock.settimeout(0.2)
        while True:
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.accepted.append(time.monotonic())
            conn.close()

    def close(self):
        self.sock.close()
        self._filler.close()


class _Recording:
    """A loopback far side that accepts every connection at once, answers
    nothing, and records each with the time it was accepted, the bytes it then
    received, and the time its caller ended it (None while it is open, or when
    this side gave up after `read_timeout` of silence); `heard` is set by the
    first bytes."""

    def __init__(self, read_timeout=1.0):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.read_timeout = read_timeout
        self.accepted = []
        self.heard = threading.Event()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        self.sock.settimeout(0.2)
        while True:
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            row = [time.monotonic(), b"", None]
            self.accepted.append(row)
            threading.Thread(target=self._read, args=(conn, row), daemon=True).start()

    def _read(self, conn, row):
        conn.settimeout(self.read_timeout)
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    row[2] = time.monotonic()
                    return
                row[1] += data
                self.heard.set()
        except socket.timeout:
            return
        except OSError:
            row[2] = time.monotonic()
            return
        finally:
            conn.close()

    def close(self):
        self.sock.close()


RESULTS_PAGE =('<div><a class="result__a" href="http://%s/article">Probe result</a>'
                '<a class="result__snippet">A probe snippet.</a></div>' % PAGE_HOST)
ARTICLE = "<html><body><p>The probe page's body text.</p></body></html>"


@pytest.fixture
def services(monkeypatch):
    """The search stand-ins, the page stand-in and the redirected lookup."""
    made = {"ddg": _StandIn(RESULTS_PAGE),
            "serper": _StandIn('{"error": "stand-in failure"}', code=500),
            "page": _StandIn(ARTICLE, hold=False)}
    original_addresses = http_deadline._addresses
    original_connect = socket.socket.connect

    def addresses(host, port, remaining):
        if host == PAGE_HOST:
            _PAGE_TARGET["looked_up"].set()
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", PUBLIC_STAND_IN)]
        if host != "127.0.0.1":
            raise OSError("this test refuses a real lookup of %r" % host)
        return original_addresses(host, port, remaining)

    # Every connection a socket makes, whoever made the socket: the page's
    # public stand-in address (at either page port) goes to loopback, anything
    # else not loopback is refused.
    def connect(sock, address):
        if address[0] == PUBLIC_STAND_IN[0]:
            _PAGE_TARGET["connecting"].set()
            return original_connect(sock, ("127.0.0.1", _PAGE_TARGET["port"]))
        if address[0] != "127.0.0.1":
            raise OSError("this test refuses a real connection to %r" % (address,))
        return original_connect(sock, address)

    monkeypatch.setitem(_PAGE_TARGET, "port", made["page"].port)
    monkeypatch.setitem(_PAGE_TARGET, "connecting", threading.Event())
    monkeypatch.setitem(_PAGE_TARGET, "looked_up", threading.Event())
    monkeypatch.setattr(http_deadline, "_addresses", addresses)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(ipaddress, "ip_address", lambda value: SimpleNamespace(
        is_global=value == PUBLIC_STAND_IN[0]))
    monkeypatch.setattr(web_search, "DDG_URL", "http://127.0.0.1:%d/html/" % made["ddg"].port)
    monkeypatch.setattr(web_search, "SERPER_URL",
                        "http://127.0.0.1:%d/search" % made["serper"].port)
    yield made
    for stand_in in made.values():
        stand_in.close()


def _stop_inside(monkeypatch, point, stop_now, hold_close_until=None):
    """Stop the turn from inside its action, once, at `point`: "search" is
    the first socket the action adopts (the search request's, made through
    http_deadline.open_url), "page" the page's socket, each once it is the
    action's and before its connection begins; the worker is held there until
    the turn's owner has closed the action, so the stop falls between the
    socket's adoption and its first packet. "first-send" is the search
    request's connection once it is made (http_deadline.contacted) and before
    its first bytes are sent; there the turn's owner is held from closing the
    action until `hold_close_until` is set or a second has passed."""
    fired = threading.Event()
    closed = threading.Event()
    original_close = http_deadline.StartedAction.close
    original_adopt = http_deadline.StartedAction.adopt
    original_contacted = http_deadline.contacted

    def close(action):
        if hold_close_until is not None:
            hold_close_until.wait(1.0)
        original_close(action)
        closed.set()

    def adopt(action, sock):
        original_adopt(action, sock)
        if fired.is_set() or (point == "page" and not _PAGE_TARGET["looked_up"].is_set()):
            return
        fired.set()
        stop_now()
        closed.wait(10)

    def contacted(host):
        original_contacted(host)
        if not fired.is_set():
            fired.set()
            stop_now()

    monkeypatch.setattr(http_deadline.StartedAction, "close", close)
    if point == "first-send":
        monkeypatch.setattr(http_deadline, "contacted", contacted)
    else:
        monkeypatch.setattr(http_deadline.StartedAction, "adopt", adopt)


def _exchange(services, monkeypatch, *, ending, serper, stop_when=None, far=None,
              stop_inside=None, hold_close_until=None, page_wait=12):
    """Serve the call under a bound turn; end it with `ending` once the first
    search request has arrived, or, with `stop_when`, once that event is set
    and the connection it marks has had time to send its first packet (the
    search then answers at once), or, with `stop_inside`, from inside the
    action at the point it names (see _stop_inside); release the services
    after the reply, and then empty `far`'s listen queue."""
    if serper:
        monkeypatch.setenv("SERPER_API_KEY", "stand-in-key")
    else:
        monkeypatch.delenv("SERPER_API_KEY", raising=False)
    tool = web_search.WebSearchTool()
    stop = llm.TurnStop()
    work = turn_work.TurnWork()
    work.configure_waits(stop, turn_work.TurnBudget(work, 300))
    seen = {}
    stopped_at = []
    if stop_inside is not None:
        _stop_inside(monkeypatch, stop_inside, lambda: (
            stopped_at.append(time.monotonic()), stop.cancel(ending)), hold_close_until)

    def owner():
        turn_work.bind(work)
        llm.bind_turn_stop(stop)
        try:
            with turn_work.under_way("web_search", tool.run_bound_s(CALL)):
                result = turn_wait.run(tool.execute, dict(CALL),
                                       label="web_search", may_complete=True)
            seen["words"] = result.content
            seen["success"] = result.success
        except turn_wait.WaitEnded as ended:
            # As the route and the desktop bus deliver it, and as the panel
            # delivers it (the turn's wait text, else the stop's own words).
            seen["words"] = turn_wait.reply_words(ended, stop.text)
            seen["panel_words"] = work.wait_text or stop.text
        seen["reply_at"] = time.monotonic()

    first = services["serper"] if serper else services["ddg"]
    serving = threading.Thread(target=owner, daemon=True)
    if ending is None or stop_when is not None or stop_inside is not None:
        services["ddg"].release.set()
    serving.start()
    stop_at = None
    if stop_inside is not None:
        serving.join(30)
        assert stopped_at, "the action never reached the point named for the stop"
        stop_at = stopped_at[0]
    else:
        if stop_when is not None:
            assert stop_when.wait(10), "the page connection never began"
            time.sleep(0.2)
        else:
            assert first.received.wait(10), "the first search request never arrived"
        if ending is not None:
            stop_at = time.monotonic()
            stop.cancel(ending)
    serving.join(30)
    assert not serving.is_alive(), "no reply was given"
    if ending is not None:
        time.sleep(0.3)
        for stand_in in services.values():
            stand_in.release.set()
    if far is not None:
        far.open()
    if stop_inside is None:
        services["page"].received.wait(page_wait)
    time.sleep(0.5)
    sent = [(name, t, method, path) for name, stand_in in services.items()
            for (t, method, path, _payload) in stand_in.requests]
    return seen, stop_at, sorted(sent, key=lambda row: row[1])


def test_the_control_sees_the_page_request_when_no_stop_comes(services, monkeypatch):
    seen, _stop_at, sent = _exchange(services, monkeypatch, ending=None, serper=False)
    assert seen.get("success") is True, (REQUEST, seen)
    assert [name for name, *_ in sent] == ["ddg", "page"], (REQUEST, sent)


@pytest.mark.parametrize("ending,serper,opening", [
    ("stopped-by-user", False, "Stopped at your request."),
    ("timeout", False, "This turn reached its time limit."),
    ("stopped-by-user", True, "Stopped at your request."),
], ids=["stop-during-the-search", "time-limit-during-the-search",
        "stop-during-the-first-service-that-then-fails"])
def test_a_stopped_search_sends_nothing_more_and_says_so(services, monkeypatch,
                                                        ending, serper, opening):
    seen, stop_at, sent = _exchange(services, monkeypatch, ending=ending, serper=serper)
    exchange = {"request": REQUEST, "call": CALL, "ending": ending,
                "words": seen.get("words"), "panel_words": seen.get("panel_words"),
                "sent": [(name, round(t - stop_at, 3), method, path)
                         for name, t, method, path in sent]}
    # What the machine sent: the one request already in flight, nothing after the stop.
    after = [row for row in sent if row[1] > stop_at]
    assert not after, exchange
    # The worker it started is not left running.
    deadline = time.monotonic() + 1.0
    while turn_wait.worker_counts()["active"] and time.monotonic() < deadline:
        time.sleep(0.01)
    assert turn_wait.worker_counts()["active"] == 0, exchange
    # The words: how the turn ended, that the action was stopped with nothing
    # more sent, and what had already been sent; never that it finished.
    for words in (seen.get("words"), seen.get("panel_words")):
        assert words.startswith(opening), exchange
        assert "The action that was running was stopped, and nothing more was sent from it." in words, exchange
        assert "Before the stop it had already contacted 127.0.0.1." in words, exchange
        assert "finished" not in words, exchange


def test_a_page_connection_still_being_made_at_the_stop_never_completes(services, monkeypatch):
    far = _SlowToAccept()
    monkeypatch.setitem(_PAGE_TARGET, "port", far.port)
    try:
        seen, stop_at, sent = _exchange(services, monkeypatch, ending="stopped-by-user",
                                        serper=False, stop_when=_PAGE_TARGET["connecting"],
                                        far=far)
    finally:
        far.close()
    exchange = {"request": REQUEST, "call": CALL, "ending": "stopped-by-user",
                "words": seen.get("words"), "panel_words": seen.get("panel_words"),
                "sent": [(name, round(t - stop_at, 3), method, path)
                         for name, t, method, path in sent],
                "page_connections_after_the_stop": [round(t - stop_at, 3) for t in far.accepted]}
    # What the machine sent: the search, before the stop; the page connection
    # still being made when the stop came is never completed.
    assert not far.accepted, exchange
    assert not [row for row in sent if row[1] > stop_at], exchange
    deadline = time.monotonic() + 1.0
    while turn_wait.worker_counts()["active"] and time.monotonic() < deadline:
        time.sleep(0.01)
    assert turn_wait.worker_counts()["active"] == 0, exchange
    for words in (seen.get("words"), seen.get("panel_words")):
        assert words.startswith("Stopped at your request."), exchange
        assert "The action that was running was stopped, and nothing more was sent from it." in words, exchange
        assert "Before the stop it had already contacted 127.0.0.1." in words, exchange
        assert "finished" not in words, exchange


@pytest.mark.parametrize("point", ["search", "page"], ids=[
    "the-search-request-between-its-sockets-adoption-and-its-connection",
    "the-page-between-its-sockets-adoption-and-its-connection"])
def test_a_stop_between_a_sockets_adoption_and_its_connection_connects_nothing(
        services, monkeypatch, point):
    far = _Recording()
    if point == "search":
        monkeypatch.setattr(web_search, "DDG_URL", "http://127.0.0.1:%d/html/" % far.port)
    else:
        monkeypatch.setitem(_PAGE_TARGET, "port", far.port)
    try:
        seen, stop_at, sent = _exchange(services, monkeypatch, ending="stopped-by-user",
                                        serper=False, stop_inside=point)
    finally:
        far.close()
    exchange = {"request": REQUEST, "call": CALL, "ending": "stopped-by-user", "stop": point,
                "words": seen.get("words"), "panel_words": seen.get("panel_words"),
                "sent": [(name, round(t - stop_at, 3), method, path)
                         for name, t, method, path in sent],
                "far_side": [(round(t - stop_at, 3), data[:240]) for t, data, _end in far.accepted]}
    # What the machine sent after the stop: nothing, not even a connection.
    assert not far.accepted, exchange
    assert not [row for row in sent if row[1] > stop_at], exchange
    deadline = time.monotonic() + 1.0
    while turn_wait.worker_counts()["active"] and time.monotonic() < deadline:
        time.sleep(0.01)
    assert turn_wait.worker_counts()["active"] == 0, exchange
    # The words: the stop, the action stopped with nothing more sent, and the
    # hosts it had contacted before the stop, only those.
    for words in (seen.get("words"), seen.get("panel_words")):
        assert words.startswith("Stopped at your request."), exchange
        assert "The action that was running was stopped, and nothing more was sent from it." in words, exchange
        if point == "search":
            assert "contacted" not in words, exchange
        else:
            assert "Before the stop it had already contacted 127.0.0.1." in words, exchange
            assert PAGE_HOST not in words, exchange
        assert "finished" not in words and "may still complete" not in words, exchange


def _far_side(far, stop_at):
    return [(round(t - stop_at, 3), data[:240], None if end is None else round(end - stop_at, 3))
            for t, data, end in far.accepted]


def _stopped_words(seen, exchange, contacted):
    deadline = time.monotonic() + 1.0
    while turn_wait.worker_counts()["active"] and time.monotonic() < deadline:
        time.sleep(0.01)
    assert turn_wait.worker_counts()["active"] == 0, exchange
    for words in (seen.get("words"), seen.get("panel_words")):
        assert words.startswith("Stopped at your request."), exchange
        assert "The action that was running was stopped, and nothing more was sent from it." in words, exchange
        assert "Before the stop it had already contacted %s." % contacted in words, exchange
        assert "finished" not in words and "may still complete" not in words, exchange


@pytest.mark.parametrize("point", ["search", "page"], ids=[
    "the-search-request-through-open_url", "the-page-fetch"])
def test_a_stop_during_a_tls_handshake_ends_the_connection_at_once(services, monkeypatch, point):
    far = _Recording(read_timeout=6.0)
    if point == "search":
        monkeypatch.setattr(web_search, "DDG_URL", "https://127.0.0.1:%d/html/" % far.port)
    else:
        monkeypatch.setitem(_PAGE_TARGET, "port", far.port)
        monkeypatch.setattr(services["ddg"], "body", RESULTS_PAGE.replace("http://", "https://"))
    try:
        seen, stop_at, sent = _exchange(services, monkeypatch, ending="stopped-by-user",
                                        serper=False, stop_when=far.heard, page_wait=0)
    finally:
        far.close()
    exchange = {"request": REQUEST, "call": CALL, "ending": "stopped-by-user", "stop": point,
                "words": seen.get("words"), "panel_words": seen.get("panel_words"),
                "sent": [(name, round(t - stop_at, 3), method, path)
                         for name, t, method, path in sent],
                "far_side": _far_side(far, stop_at)}
    # The far side heard the TLS opening (a handshake record) on the one
    # connection before the stop, and that connection was still open when the
    # stop came: the control, the handshake waiting on an answer that never
    # comes. The stop then ended it at once.
    assert len(far.accepted) == 1, exchange
    _accepted_at, data, ended_at = far.accepted[0]
    assert data[:1] == b"\x16", exchange
    assert ended_at is not None and ended_at > stop_at, exchange
    assert ended_at - stop_at <= 0.5, exchange
    assert not [row for row in sent if row[1] > stop_at], exchange
    _stopped_words(seen, exchange, "127.0.0.1" if point == "search" else "127.0.0.1 and page.test")


def test_a_stop_once_a_connection_is_made_sends_none_of_the_request(services, monkeypatch):
    far = _Recording()
    monkeypatch.setattr(web_search, "DDG_URL", "http://127.0.0.1:%d/html/" % far.port)
    try:
        seen, stop_at, sent = _exchange(services, monkeypatch, ending="stopped-by-user",
                                        serper=False, stop_inside="first-send",
                                        hold_close_until=far.heard)
    finally:
        far.close()
    exchange = {"request": REQUEST, "call": CALL, "ending": "stopped-by-user", "stop": "first-send",
                "words": seen.get("words"), "panel_words": seen.get("panel_words"),
                "sent": [(name, round(t - stop_at, 3), method, path)
                         for name, t, method, path in sent],
                "far_side": _far_side(far, stop_at)}
    # The connection was made before the stop; none of the request is sent on it.
    assert len(far.accepted) == 1, exchange
    assert far.accepted[0][1] == b"", exchange
    assert not [row for row in sent if row[1] > stop_at], exchange
    _stopped_words(seen, exchange, "127.0.0.1")


MODEL_ASK = "Describe a quiet river in one sentence."
SURFACES = pytest.mark.parametrize("surface", ["bus", "model"], ids=[
    "the-bus-ask-through-turn_waits-transport", "chat-through-llms-own-connection"])


def _model_turn(surface, far, scheme, stop_when):
    """Serve one model turn as `surface` serves it, its model at `far` over
    `scheme`: "bus" is the daemon's ask as the desktop bus serves it, under a
    TurnStop bound as the bus binds one (the ask configures the turn's waits);
    "model" is the router's chat() under a bound stop and no configured waits.
    The person's Stop comes 0.2 s after `stop_when` is set; a far side that
    holds a full listen queue (_SlowToAccept) has it emptied 0.3 s later."""
    endpoint = "%s://127.0.0.1:%d/v1/chat/completions" % (scheme, far.port)
    model = llm.LLMRouter({"endpoint": endpoint, "request_timeout": 5,
                           "turn_budget_seconds": 300})
    daemon = None
    if surface == "bus":
        daemon = InterGenDaemon()
        daemon._llm = model
        daemon._tools = ToolRegistry()
        daemon._router = ConversationRouter(
            tool_registry=daemon._tools, semantic_matcher=SemanticMatcher(embedder=None),
            llm=model, hardware_tier=HardwareTierLevel.TIER_1, lock_dispatch=True)
        daemon._conversation = daemon._router.new_conversation()
        daemon._router.detach_conversation()
        daemon._review_callback_override = lambda *args, **kwargs: "deny"
    stop = llm.TurnStop()
    seen = {"daemon": daemon}

    def serve():
        token = llm.bind_turn_stop(stop)
        try:
            if surface == "bus":
                seen["reply"] = json.loads(daemon.ask(MODEL_ASK))
            else:
                seen["reply"] = model.chat([Message(role=MessageRole.USER, content=MODEL_ASK)])
        except BaseException as error:  # the exchange records whatever ended it
            seen["error"] = repr(error)
        finally:
            seen["reply_at"] = time.monotonic()
            llm.unbind_turn_stop(token)

    serving = threading.Thread(target=serve, daemon=True)
    serving.start()
    assert stop_when.wait(10), "the model's connection never began"
    time.sleep(0.2)
    stop_at = time.monotonic()
    stop.cancel("stopped-by-user")
    if isinstance(far, _SlowToAccept):
        time.sleep(0.3)
        far.open()
    serving.join(10)
    assert not serving.is_alive(), "no reply was given"
    return model, seen, stop_at


def _model_exchange(surface, seen, stop_at, far):
    reply = seen.get("reply")
    if isinstance(reply, llm.LLMResponse):
        reply = {"text": reply.text, "model": reply.model}
    far_side = (_far_side(far, stop_at) if isinstance(far, _Recording)
                else [round(t - stop_at, 3) for t in far.accepted])
    return {"request": MODEL_ASK, "surface": surface, "ending": "stopped-by-user",
            "reply": reply, "error": seen.get("error"),
            "reply_after_the_stop": round(seen.get("reply_at", stop_at) - stop_at, 3),
            "far_side": far_side}


def _model_stopped(model, surface, seen, stop_at, exchange):
    # The reply came at once, and it is the person's stop with nothing of an
    # answer: as the bus delivers it and records it, or chat()'s answer for a
    # turn that ended, never a transport failure.
    assert "error" not in seen, exchange
    assert seen["reply_at"] - stop_at <= 0.5, exchange
    if surface == "bus":
        assert seen["reply"]["source"] == "stopped-by-user", exchange
        assert seen["reply"]["response"] == (
            "Stopped at your request. Any action already running finished at its "
            "next safe boundary."), exchange
        transcript = seen["daemon"]._conversation.transcript
        assert transcript[-1] == (MODEL_ASK, seen["reply"]["response"]), exchange
    else:
        assert seen["reply"].text == "" and seen["reply"].model == "local", exchange
        assert model.transport_error is None, exchange
    deadline = time.monotonic() + 1.0
    while turn_wait.worker_counts()["active"] and time.monotonic() < deadline:
        time.sleep(0.01)
    assert turn_wait.worker_counts()["active"] == 0, exchange
    assert model._model_slot.acquire(blocking=False), exchange
    model._model_slot.release()


@SURFACES
def test_a_stop_while_the_models_connection_is_being_made_ends_it_there(monkeypatch, surface):
    far = _SlowToAccept()
    connecting = threading.Event()
    original_connect = socket.socket.connect

    def connect(sock, address):
        if address[1] == far.port:
            connecting.set()
        return original_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    try:
        model, seen, stop_at = _model_turn(surface, far, "http", connecting)
        # The queue was emptied 0.3 s after the stop: a connection still being
        # made completes at its next try (a second, then three, after it began).
        deadline = time.monotonic() + 3.5
        while not far.accepted and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        far.close()
    exchange = _model_exchange(surface, seen, stop_at, far)
    # What the machine sent after the stop: the model's connection, still being
    # made when the stop came, never completed.
    assert not far.accepted, exchange
    _model_stopped(model, surface, seen, stop_at, exchange)


@SURFACES
def test_a_stop_during_the_models_tls_handshake_ends_the_connection_at_once(monkeypatch, surface):
    far = _Recording(read_timeout=6.0)
    try:
        model, seen, stop_at = _model_turn(surface, far, "https", far.heard)
        deadline = time.monotonic() + 6.5
        while not (far.accepted and far.accepted[0][2] is not None) and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        far.close()
    exchange = _model_exchange(surface, seen, stop_at, far)
    # The far side heard the TLS opening on the one connection, which was open
    # when the stop came (the handshake waiting on an answer that never comes);
    # the stop ended it at once.
    assert len(far.accepted) == 1, exchange
    _accepted_at, data, ended_at = far.accepted[0]
    assert data[:1] == b"\x16", exchange
    assert ended_at is not None and ended_at > stop_at, exchange
    assert ended_at - stop_at <= 0.5, exchange
    _model_stopped(model, surface, seen, stop_at, exchange)


FRONTIER_ASK = "Ask my frontier model: what is the stopped call probe's answer?"
FRONTIER_KEY = "PROBE-FRONTIER-KEY"
FRONTIER_ANSWER = "The stopped call probe's answer, from the far side."
FRONTIER_STOPPED = ("Phone-a-friend stopped: the conversation it was asked from ended, "
                    "so no answer was kept.")


@pytest.fixture(scope="module")
def frontier_certificate(tmp_path_factory):
    """A CA made for this test, and the far side's certificate for localhost
    and 127.0.0.1 that it signs: (the CA's file, the certificate's, its key's)."""
    openssl = shutil.which("openssl")
    assert openssl, "the frontier cases make their certificate with the openssl command"
    made = tmp_path_factory.mktemp("frontier-tls")

    def run(*args):
        subprocess.run([openssl, *args], cwd=made, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "ca.key", "-out", "ca.pem",
        "-days", "1", "-subj", "/CN=frontier-test-ca",
        "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign")
    run("req", "-newkey", "rsa:2048", "-nodes", "-keyout", "far.key", "-out", "far.csr",
        "-subj", "/CN=localhost")
    (made / "far.ext").write_text("subjectAltName=DNS:localhost,IP:127.0.0.1\n")
    run("x509", "-req", "-in", "far.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial",
        "-out", "far.pem", "-days", "1", "-extfile", "far.ext")
    return str(made / "ca.pem"), str(made / "far.pem"), str(made / "far.key")


def _whole(request):
    """Whether `request` holds an HTTP request's head and all of its body."""
    head, end, body = request.partition(b"\r\n\r\n")
    if not end:
        return False
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"content-length":
            return len(body) >= int(value)
    return True


class _HeldHandshake:
    """A loopback TLS far side for one frontier call. It records every chunk
    it receives with the time it came. Once the TLS opening is in, `opened` is
    set and the handshake is held, the connection still read, until `release`
    is set; it then answers the handshake, reads the request whole (decrypted
    into `request`) and answers it with `answer` when one is given. `ended` is
    when its caller ended the connection; `failure` is what ended its part."""

    def __init__(self, certificate, answer=None):
        _ca, cert, key = certificate
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(cert, key)
        self.answer = answer
        self.accepted = threading.Event()
        self.opened = threading.Event()
        self.release = threading.Event()
        self.chunks = []
        self.request = b""
        self.ended = None
        self.failure = None
        self._done = threading.Event()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        self.sock.settimeout(10)
        try:
            conn, _ = self.sock.accept()
        except OSError:
            self._done.set()
            return
        self.accepted.set()
        incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
        tls = self.context.wrap_bio(incoming, outgoing, server_side=True)

        def receive(wait, waiting_for=None):
            conn.settimeout(wait)
            try:
                data = conn.recv(65536)
            except socket.timeout:
                if waiting_for is not None:
                    raise TimeoutError("no %s within %g s" % (waiting_for, wait))
                return
            if not data:
                self.ended = time.monotonic()
                raise ConnectionError("the caller ended the connection")
            self.chunks.append((time.monotonic(), data))
            incoming.write(data)

        def flush():
            pending = outgoing.read()
            if pending:
                conn.sendall(pending)

        try:
            receive(5, "TLS opening")
            self.opened.set()
            while not self.release.is_set():
                receive(0.01)
            while True:
                try:
                    tls.do_handshake()
                    break
                except ssl.SSLWantReadError:
                    flush()
                    receive(5, "handshake answer")
            flush()
            while not _whole(self.request):
                try:
                    self.request += tls.read(65536)
                except ssl.SSLWantReadError:
                    receive(5, "whole request")
            if self.answer is not None:
                tls.write(self.answer)
                flush()
            while True:
                receive(5, "end of the connection")
        except OSError as error:  # ssl.SSLError and the ends above among them
            self.failure = repr(error)
        finally:
            conn.close()
            self._done.set()

    def finish(self, wait=6.0):
        if not self.accepted.is_set():
            self.sock.close()
        self._done.wait(wait)
        self.sock.close()


def _frontier_exchange(monkeypatch, certificate, far, *, stop="never"):
    """The person's consented frontier request, made as the web surface makes
    it: EscalationManager.escalate on a worker whose context binds the frame's
    stop, to `far` through the shipped adapter. `stop` is when the person's
    Stop comes: "handshake", 0.2 s after the far side has the TLS opening, its
    handshake released 0.3 s after the Stop; "before", before the call;
    "never", no Stop, the handshake released at once."""
    ca, _cert, _key = certificate
    monkeypatch.setenv("SSL_CERT_FILE", ca)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    monkeypatch.setattr(http_adapter, "lookup_secret", lambda keyring_id: FRONTIER_KEY)
    provider = ProviderConfig(name="probe", adapter="openai", model="probe-model",
                              api_key_keyring_id="probe",
                              base_url="https://localhost:%d/v1" % far.port)
    manager = EscalationManager(mode=EscalationMode.ASK, providers=[provider])
    frame_stop = threading.Event()
    context = contextvars.copy_context()
    context.run(llm.bind_turn_stop, frame_stop)
    seen = {}

    def serve():
        try:
            seen["reply"] = context.run(
                manager.escalate, [Message(role=MessageRole.USER, content=FRONTIER_ASK)],
                reason="user-invoked phone-a-friend (test)", user_consented=True)
        except BaseException as error:  # the exchange records whatever ended it
            seen["error"] = repr(error)
        finally:
            seen["reply_at"] = time.monotonic()

    if stop == "before":
        frame_stop.set()
    if stop != "handshake":
        far.release.set()
    worker = threading.Thread(target=serve, daemon=True)
    worker.start()
    stop_at = None
    if stop == "handshake":
        assert far.opened.wait(10), "the frontier call's TLS opening never came"
        time.sleep(0.2)
        stop_at = time.monotonic()
        frame_stop.set()
        time.sleep(0.3)
        far.release.set()
    worker.join(15)
    assert not worker.is_alive(), "no reply was given"
    far.finish()
    return seen, stop_at


def _frontier_record(seen, stop_at, far):
    reply = seen.get("reply")
    at = stop_at if stop_at is not None else 0.0
    return {"request": FRONTIER_ASK, "consented": True, "stop_at": stop_at,
            "reply": None if reply is None else (type(reply).__name__, reply.text),
            "error": seen.get("error"),
            "reply_after_the_stop": (None if stop_at is None
                                     else round(seen["reply_at"] - stop_at, 3)),
            "far_side": {"accepted": far.accepted.is_set(),
                         "chunks": [(round(t - at, 3), len(data), data[:1]) for t, data in far.chunks],
                         "request_head": far.request.partition(b"\r\n\r\n")[0][:300],
                         "ended": None if far.ended is None else round(far.ended - at, 3),
                         "failure": far.failure}}


def test_the_frontier_control_hears_the_request_whole_and_its_answer_is_read(
        monkeypatch, frontier_certificate):
    body = json.dumps({"choices": [{"message": {"role": "assistant", "content": FRONTIER_ANSWER}}],
                       "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode()
    far = _HeldHandshake(frontier_certificate, answer=(
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n"
        b"Connection: close\r\n\r\n" % len(body)) + body)
    seen, _ = _frontier_exchange(monkeypatch, frontier_certificate, far)
    exchange = _frontier_record(seen, None, far)
    # The instrument's control: with no Stop the far side hears the request
    # whole (its POST line, the key and the person's words), and its answer is
    # what the person reads.
    assert far.request.startswith(b"POST /v1/chat/completions "), exchange
    assert FRONTIER_KEY.encode() in far.request, exchange
    assert FRONTIER_ASK.encode() in far.request, exchange
    assert "error" not in seen, exchange
    assert seen["reply"].text == FRONTIER_ANSWER, exchange


def test_a_stop_during_the_frontier_calls_tls_handshake_sends_nothing_more(
        monkeypatch, frontier_certificate):
    far = _HeldHandshake(frontier_certificate)
    seen, stop_at = _frontier_exchange(monkeypatch, frontier_certificate, far, stop="handshake")
    exchange = _frontier_record(seen, stop_at, far)
    # Before the Stop the far side had the TLS opening on the call's one
    # connection. After it the far side heard nothing, neither the rest of the
    # handshake nor any of the request, and the connection was ended at the Stop.
    assert far.accepted.is_set() and far.chunks, exchange
    assert far.chunks[0][1][:1] == b"\x16", exchange
    heard = {"chunks after the Stop (seconds after it, bytes)": [
                 (round(t - stop_at, 3), len(data)) for t, data in far.chunks if t > stop_at],
             "the POST line": far.request.startswith(b"POST "),
             "the key": FRONTIER_KEY.encode() in far.request,
             "the person's words": FRONTIER_ASK.encode() in far.request,
             "ended at the Stop": far.ended is not None and 0 < far.ended - stop_at <= 0.25}
    assert heard == {"chunks after the Stop (seconds after it, bytes)": [],
                     "the POST line": False, "the key": False, "the person's words": False,
                     "ended at the Stop": True}, exchange
    # The person reads, at once, that the call stopped with their conversation.
    assert "error" not in seen, exchange
    assert type(seen["reply"]).__name__ == "EscalationNotSent", exchange
    assert seen["reply"].text == FRONTIER_STOPPED, exchange
    assert seen["reply_at"] - stop_at <= 0.5, exchange


def test_a_frontier_call_stopped_before_it_begins_makes_no_connection(
        monkeypatch, frontier_certificate):
    far = _HeldHandshake(frontier_certificate)
    seen, _ = _frontier_exchange(monkeypatch, frontier_certificate, far, stop="before")
    exchange = _frontier_record(seen, None, far)
    assert not far.accepted.is_set() and far.chunks == [], exchange
    assert type(seen["reply"]).__name__ == "EscalationNotSent", exchange
    assert seen["reply"].text == FRONTIER_STOPPED, exchange


def test_a_frontier_redirect_is_not_followed(monkeypatch, frontier_certificate):
    elsewhere = _Recording()
    far = _HeldHandshake(frontier_certificate, answer=(
        b"HTTP/1.1 302 Found\r\nLocation: https://localhost:%d/v1/chat/completions\r\n"
        b"Content-Length: 0\r\nConnection: close\r\n\r\n" % elsewhere.port))
    try:
        seen, _ = _frontier_exchange(monkeypatch, frontier_certificate, far)
    finally:
        elsewhere.close()
    exchange = dict(_frontier_record(seen, None, far), elsewhere=_far_side(elsewhere, 0.0))
    # The request reached the provider's address once; the redirect's target
    # never heard from the call, and the person reads that the frontier model
    # could not be reached, the redirect named.
    assert far.request.startswith(b"POST /v1/chat/completions "), exchange
    assert elsewhere.accepted == [], exchange
    assert type(seen["reply"]).__name__ == "EscalationNotSent", exchange
    assert seen["reply"].text.startswith("Frontier model unreachable: "), exchange
    assert "HTTP 302" in seen["reply"].text, exchange
