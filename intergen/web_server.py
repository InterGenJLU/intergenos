# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen web server — aiohttp + WebSocket bridge to the InterGen daemon.

Serves the browser web UI, the terminal console (via WebSocket parity), and
the governance/metrics dashboards. All three frontends speak the same protocol
documented at docs/architecture/intergen-web-ui/websocket-protocol.md.

Architecture:
  Browser / Console  ──WebSocket──►  web_server.py  ──direct refs──►
    router, llm, tools, governance, metrics, event_logger, state_cache

Static files are served from intergen/web/ with Content-Security-Policy headers.
WebSocket auth checks one credential at handshake — the account token or a
browser session issued for that token; there is no per-message auth.
Every socket closes when the credential that opened it is no longer honoured.

Connection lifecycle:
  1. Client opens ws://<host>:<port>/ws?source_interface=<web|console>
     on the address the server binds (web_server.host and web_server.port;
     127.0.0.1:8089 as shipped), presenting "intergen, bearer.<credential>"
     in Sec-WebSocket-Protocol.
  2. Server validates the credential, creates ConnectionContext, sends {type:"connected"}
  3. Message dispatch loop — type→handler map for all client→server message types
  4. On disconnect: cleanup connection registry, release session resources
  5. Graceful shutdown: SIGTERM/SIGINT → force-close all WS → stop aiohttp → exit
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import hashlib
import hmac
import errno
import json
import logging
import os
import secrets
import signal
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html import escape as html_escape
from pathlib import Path
from typing import Any, Callable

from intergen import attribution

import aiohttp
from aiohttp import WSCloseCode, WSMsgType, web

from intergen import glass, image_ingress, safety, turn_work
from intergen.turn_wait import TIME_LIMIT_WORDS, WaitEnded, queue_stop_words, reply_words
from intergen.governance import GovernanceEngine
from intergen.private_state import config_dir_path
from intergen.llm import (
    ContextMessage, LLMRouter, ModelBusy, TurnStop, TurnStopped, bind_turn_stop,
    bound_turn_stop, question_text, turn_ended, unbind_turn_stop)
from intergen.router import (
    ConversationRouter, RegenerationCalledATool, correct_identity_collision,
    is_model_call_hold, offered_tool_schemas, pattern_note_on_decision, regenerations_offered, render_system_reading,
    unexpanded_pattern_note, web_search_route_notice,
)
from intergen.session_manager import SessionManager
from intergen.spotlighting import for_the_person
from intergen.conversation_state import (
    ConversationState, new_conversation_state,
)
from intergen.interfaces.types import (
    AnswerLinkage,
    LLMResponse,
    Message,
    MessageRole,
    RouteResult,
    ToolCall,
    ToolResult,
)

logger = logging.getLogger(__name__)

# A send hit a socket the peer has already closed — a half-open connection, or a
# client that navigated away / hit the G3-17 reconnect mid-stream. This is a
# normal end-of-conversation condition, NOT an error: we log it at debug and
# stop the stream cleanly, never a traceback. aiohttp raises
# ClientConnectionResetError ("Cannot write to closing transport") on write to a
# closing transport; a reset peer surfaces as ConnectionResetError.
_CLIENT_GONE = (ConnectionResetError, aiohttp.ClientConnectionResetError)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8089

# Perceived-latency slow-lane backstop: if a tool's execute() runs longer than
# this, fire a hop-2 "still working" nudge (and keep the thinking pill alive)
# while it finishes. A constant backstop is correct for every tool — fast calls
# (<120ms) never trip it, the LLM-backed analyze_file (~12s) does. The latency
# matrix can later PRE-arm known-slow calls to nudge sooner; this guarantees
# correctness regardless. See docs/architecture/intergen-perceived-latency-design.md.
_SLOW_TOOL_THRESHOLD_S = 5.0

# How long a review card waits for the person before it reports a denial.
_REVIEW_CARD_TIMEOUT_S = 300.0

# Outer ceiling for the gate bridge (_make_web_review_callback): the worker
# thread blocks on the async card up to this long. Set just ABOVE the card's own
# 300 s await so the INNER timeout usually fires first and the card reports
# itself timed out; the outer ceiling is the fail-closed backstop when the card
# has not finished by then (a stalled loop, or a prompt slow to send). At this
# deadline the bridge answers review_failed, so nothing runs, and ends the card
# on the page with its reason, so it does not stay answerable.
_GATE_BRIDGE_TIMEOUT_S = 310.0

# The reason a card the bridge gave up on is ended with, on the page.
_BRIDGE_DEADLINE_REASON = (
    "This review could not be completed in time, so nothing was run.")

# Why a command the person invoked did not run, by what became of its review
# (_evaluate_tool_with_gate with precise=True), for the line the page shows. A
# card nobody answered, or a refusal no card offered, is not the person's Deny
# and is not reported as one.
_NOT_RUN_BECAUSE = {
    "denied": "the request was denied",
    "timed_out": "its review card was not answered in time",
    "refused": "a review card for it was already open",
    "ended": "the conversation it belonged to ended",
    "refused_outright": "this machine refuses that action outright",
}

# TURN-LIFECYCLE DEADLINES. The browser arms a whole-turn failsafe the moment
# the user presses send and disarms it only on the first server frame for that
# turn. Nothing used to be sent between "message received" and "routing
# finished", so whenever routing outlived that failsafe the browser hid the
# thinking indicator, told the user InterGen had not responded and force-closed
# the socket — while the server was still working on the turn, and with the
# answer, when it existed, having nowhere left to go. Two rules close that:
# every turn is acknowledged immediately (the turn_ack frame in _run_turn), and
# the server holds itself to a routing deadline STRICTLY SHORTER than the
# client's failsafe, so the side that gives up first is always the side that can
# say why.
#
# CLIENT_RESPONSE_TIMEOUT_S mirrors RESPONSE_TIMEOUT_MS in intergen/web/app.js.
# It is not read by the server at runtime; it is here so the relationship is
# stated in one place. intergen/tests/test_turn_lifecycle_contract.py parses the
# real app.js and fails if the two ever drift apart or if the ordering below is
# inverted, so neither side can be edited alone.
CLIENT_RESPONSE_TIMEOUT_S = 30.0
SERVER_ROUTE_DEADLINE_S = 20.0

# How often the routing watchdog wakes to decide whether to charge the deadline.
# Small enough that the deadline is accurate to a fraction of a second, large
# enough that the poll costs nothing next to a routing round-trip.
_ROUTE_DEADLINE_TICK_S = 0.05

# A TOOL UNDER WAY IS NOT A STALL. Once a turn's tool has started (the
# registry's mark, intergen.turn_work), the time it runs is the person's
# request being carried out, bounded by the tool's own limits, so the deadline
# above is not charged for it: on the 2B a screenshot's picture check took
# 188 s, and the deadline told the person the assistant had stopped while the
# work ran on. While the mark is set the browser is sent a work_under_way frame
# naming the work and its seconds, at once and then every
# _WORK_PROGRESS_INTERVAL_S; each re-arms the browser's failsafe at
# CLIENT_RESPONSE_TIMEOUT_S. The interval plus the whole deadline stays
# shorter than that failsafe, so when the work ends and the deadline is
# charged again the server still gives up first, and says why
# (intergen/tests/test_turn_lifecycle_contract.py holds the order).
_WORK_PROGRESS_INTERVAL_S = 5.0

# How long past its own limit a part of a tool's work is waited for before
# the turn ends as that tool's failure: the time the code enforcing a limit
# takes to answer once it fires (run_command's client grace,
# tool_process.CLIENT_GRACE_SECONDS, 10 s, and the privileged runner's manager
# probe, 5 s, after a dispatch wait).
_WORK_GRACE_S = 15.0

# How often the page is told how a turn's stopped command stands
# (turn_work.WindDown), from the moment it is told to end to the turn's reply.
_WIND_DOWN_TELL_S = 0.25

# What the person reads while a tool's work is under way: one declaration line
# for the part running, beside the count of seconds and the moving dots the
# page keeps (app.js handleWorkUnderWay); nothing is added to the conversation.
_WORK_RUN_WORDS = {
    "take_screenshot": "Taking the screenshot",
    "run_command": "Running the command",
    "manage_services": "Working on the service",
    "manage_packages": "Working on the packages",
    "web_search": "Searching the web",
    "analyze_file": "Analyzing the file",
    "open_application": "Opening the application",
    "read_file": "Reading the file",
    "write_file": "Writing the file",
}
# The same work named as the subject of a sentence, for the failure the person
# reads when a part runs past its own limit.
_WORK_NOUNS = {
    "take_screenshot": "The screenshot",
    "run_command": "The command",
    "manage_services": "The service action",
    "manage_packages": "The package action",
    "web_search": "The web search",
    "analyze_file": "The file analysis",
    "open_application": "The application launch",
    "read_file": "Reading the file",
    "write_file": "Writing the file",
}


def _work_words(mark: "turn_work.WorkUnderWay") -> str:
    """The declaration line for the part of a tool's work under way."""
    if mark.part == turn_work.PICTURE:
        return ("Checking the screenshot's contents"
                if mark.tool == "take_screenshot"
                else "Checking the picture's contents")
    if mark.part == turn_work.SYNTHESIS:
        return "Putting the result into words"
    return _WORK_RUN_WORDS.get(mark.tool, f"Running {mark.tool}")


def _waiting_words(mark: "turn_work.WorkUnderWay") -> str:
    """The declaration line for a message queued behind another request's
    work."""
    what = _work_words(mark)
    return f"Waiting for another request to finish: {what[0].lower()}{what[1:]}"


def _work_past_its_limit_words(mark: "turn_work.WorkUnderWay") -> str:
    """The tool failure the person reads when a part of its work ran past its
    own limit: what did not finish, the limit, and that it may still finish
    unseen. It never says the assistant stopped: the assistant waited out the
    tool's own limit."""
    noun = _WORK_NOUNS.get(mark.tool, f"The {mark.tool} tool")
    limit = f"{mark.bound_s:g} seconds"
    if mark.part == turn_work.PICTURE:
        head = (f"{noun} was taken, but checking its contents did not finish "
                f"within its limit of {limit}")
    elif mark.part == turn_work.SYNTHESIS:
        head = (f"{noun} finished, but putting its result into words did not "
                f"finish within the model request's limit of {limit}")
    else:
        head = f"{noun} did not finish within its own limit of {limit}"
    return (f"{head}, so I've stopped waiting for it. It may still finish; if "
            "it does, its result won't be shown here.")


class _WorkPastItsLimit(Exception):
    """A part of the turn's tool work ran past its own limit."""

    def __init__(self, mark: "turn_work.WorkUnderWay") -> None:
        super().__init__(f"{mark.tool} {mark.part} past {mark.bound_s} s")
        self.mark = mark

# How long a conversation boundary (/new, a session switch, /clear) waits for
# the ended turn's route worker to finish before it gives up on it. route()
# runs in a thread that cancelling its turn cannot stop, and it writes its
# exchange into the conversation it was given; waiting lets that write land
# before the boundary empties the conversation, so it is emptied with the rest.
# A worker still running after this is fenced off instead (see
# _conversation_for_next).
_ROUTE_SETTLE_S = 3.0

TOKEN_PATH = config_dir_path() / "web-token"

# THE BROWSER'S SIGN-IN. A browser opening the panel's address is served the
# page with no token (the panel window's comes by its own user script), so the
# page opens no socket. The shell extension's Open in Browser item therefore
# asks for a one-time sign-in with the token (POST /api/panel-bootstrap) and
# opens the panel's address carrying it in the fragment, which a browser sends
# to no server. The page's own script takes it from the address, strips it from
# the address and the history, and exchanges it once (POST /api/panel-session)
# for a browser session, which it keeps in sessionStorage: storage that belongs
# to the panel's origin alone, its port included. The page presents that
# session where the panel window presents the token, on the socket and on every
# request it makes, and the server checks it on each of them.
#
# No cookie is set: a cookie is scoped to a host, not to a port, so a browser
# sends it to every server on the machine, and any of them could hand it back.
# The session itself never travels in an address: the address the item opens
# is the browser's command line, which other accounts on the machine can read
# for as long as that browser runs, so what it carries is spent within a
# second and lapses within a minute. The token never enters the page.
PANEL_BOOTSTRAP_TTL_S = 60.0
PANEL_SESSION_TTL_S = 12 * 3600.0
# How many unused sign-ins and browser sessions are kept, the oldest dropped
# first: each Open in Browser makes one of each.
_PANEL_BOOTSTRAPS_KEPT = 8
_PANEL_SESSIONS_KEPT = 16
# How often the server reads the token while a browser session is kept or a
# socket is open, so a session whose token has changed, or that has lapsed,
# ends within this long even when nothing asks the server anything, and the
# sockets it opened close with it, as does every socket the token opened once
# the token has changed (see WebServer._end_panel_sessions).
_PANEL_SESSION_WATCH_S = 1.0

# The panel's words for a sign-in it refuses, shown by the page. They do not
# tell an account that has a token to run setup.
_PANEL_REFUSED_WORDS = (
    "This sign-in was already used, has lapsed or was never issued, so it "
    "opens nothing. Choose Open in Browser in the InterGen icon's menu again "
    "for a new one.")

STATIC_DIR = Path(__file__).parent / "web"


def _attribution_html() -> str:
    """The attribution as page text, HTML-escaped, or an empty string.

    An empty string leaves the element empty, and the stylesheet collapses an
    empty element to nothing — so a machine owing no attribution shows no gap
    where a line would be, rather than an empty box.
    """
    line = attribution.attribution_line()
    return html_escape(line) if line else ""


_503_BODY = json.dumps({"type": "error", "code": "server_not_ready",
                         "message": "InterGen components not yet initialized."})


def _content_security_policy(host: str, port: int) -> str:
    """The pages' content security policy for a server bound on host:port.

    connect-src allows the page's own origin ('self') and the socket on the
    address the server binds, so the page reaches its server on whatever
    address it was configured to serve. A source expression cannot carry an
    IPv6 address, so on an IPv6 host the page's socket is allowed through its
    own origin alone.
    """
    connect = "'self'" if ":" in host else f"'self' ws://{host}:{port}"
    return (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        f"connect-src {connect}; "
        "font-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'none'"
    )


SYSTEM_STATS_INTERVAL = 60  # seconds between system_status broadcasts
HEARTBEAT_INTERVAL = 30     # seconds between server→client pings

VALID_SOURCE_INTERFACES = frozenset({"web", "console"})


# ---------------------------------------------------------------------------
# Per-connection context
# ---------------------------------------------------------------------------

@dataclass
class ConnectionContext:
    """All state belonging to a single WebSocket connection.

    One instance per connected client. Web sessions and console sessions
    are independently namespaced — switching sessions in the browser does
    not affect the console and vice versa.

    `conversation` is the connection's own conversation: the history the model
    is prompted with, the consent decisions the person made here, the ingress
    watermarks, the offers awaiting a yes or no. It is per connection because a
    conversation is what a person is having, and two tabs are two conversations.
    `session_history` is the same list seen from the transcript's side — the
    pane and the model's prompt are one list, so they cannot drift.
    """

    client_id: str
    source_interface: str                      # "web" or "console"
    ws: web.WebSocketResponse
    connected_at: float = field(default_factory=time.monotonic)
    conversation: ConversationState = None      # set in __post_init__
    cmd_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # One waiter per review card on screen, keyed by the tool_call_id the card
    # itself carries. A connection can hold several at once — _spawn_tool_task
    # detaches each user-invoked tool into tool_tasks and the receive loop's busy
    # guard covers only "message" frames — and the person can answer any card
    # that is showing. A single pending_gate/gate_future slot was overwritten by
    # each new card and resolved without comparing ids, so one action's Approve
    # authorised a different action and the answered card was left orphaned.
    open_gates: dict[str, asyncio.Future] = field(default_factory=dict)
    gate_stops: dict[str, threading.Event | None] = field(default_factory=dict)
    # Why a card stopped waiting, when something other than the person stopped
    # it, keyed by the same tool_call_id. The card's own resolution frame reads
    # it, so "denied" that the person did not type says what denied it; a
    # transition-denied card otherwise reaches them as their own refusal.
    gate_end_reasons: dict[str, str] = field(default_factory=dict)
    tool_tasks: set = field(default_factory=set)  # in-flight user-invoked tools;
    #                                            held so a detached task is not
    #                                            garbage-collected mid-gate
    turn_task: asyncio.Task | None = None      # in-flight chat turn (runs off the
    #                                            receive loop so a gated turn can't
    #                                            block the loop from reading its own
    #                                            gate_decision — see _dispatch_loop)
    turn_stop: TurnStop | None = None
    turn_used_llm: bool = False
    # The turn's route() worker. It runs in a thread, so cancelling turn_task
    # does not stop it; a conversation boundary waits for it, or fences it off.
    route_worker: "asyncio.Future | None" = None
    # The current turn's work under way (intergen.turn_work), bound for the
    # turn in _run_turn and marked by whatever runs a tool's work.
    turn_work: "turn_work.TurnWork | None" = None
    model_tier: str = "medium"                 # "small", "medium", "large"
    current_session_id: str = "default"
    auth_token: str = ""
    user_agent: str = ""
    # The key of the browser session that opened this socket (see
    # PANEL_BOOTSTRAP_TTL_S); None when the token opened it. The socket is
    # closed when that session ends, or, when the token opened it, when the
    # token changes (see WebServer._end_panel_sessions).
    panel_session: str | None = None

    def __post_init__(self) -> None:
        # A connection without a conversation cannot be served, so one is made
        # here when the caller did not supply the router-wired one. Never
        # shared: the whole point of this field is that no two connections hold
        # the same conversation.
        if self.conversation is None:
            self.conversation = new_conversation_state()

    @property
    def session_history(self) -> "list[Message]":
        """The transcript — the SAME list the model's prompt is built from."""
        return self.conversation.history

    @session_history.setter
    def session_history(self, value) -> None:
        # Replaced in place rather than rebound, so the conversation and the
        # transcript stay one object no matter which side writes.
        self.conversation.history[:] = list(value or [])


def _digest(value: str) -> str:
    """The SHA-256 a sign-in or a browser session is kept by; the value
    itself is never kept. Every string has one, so a value no server issued
    (one carrying a lone surrogate among them) is a key nothing is kept by,
    never an error."""
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()


def _same(presented: str, expected: str) -> bool:
    """Whether a presented credential is the expected one, compared in
    constant time as bytes: compared as strings, a credential carrying a
    character outside ASCII raised instead of being refused."""
    return hmac.compare_digest(presented.encode("utf-8", "surrogatepass"),
                               expected.encode("utf-8", "surrogatepass"))


def _keep(store: dict[str, tuple[float, str]], key: str,
          entry: tuple[float, str], limit: int) -> None:
    """Keep an entry (deadline on the monotonic clock, the SHA-256 of the
    token it was made for), dropping lapsed entries and then the oldest past
    the limit (a dict keeps the order entries were added in)."""
    now = time.monotonic()
    for lapsed in [k for k, (deadline, _) in store.items() if deadline <= now]:
        del store[lapsed]
    store[key] = entry
    while len(store) > limit:
        del store[next(iter(store))]


def _make_error(code: str, message: str, detail: dict | None = None) -> dict[str, Any]:
    """Construct a protocol-compliant error message."""
    msg: dict[str, Any] = {"type": "error", "code": code, "message": message}
    if detail:
        msg["detail"] = detail
    return msg


def _for_the_page(value: Any) -> Any:
    """A frame with no mark of the model's view of outside text in any of its texts."""
    if isinstance(value, str):
        return for_the_person(value)
    if isinstance(value, dict):
        return {key: _for_the_page(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_for_the_page(item) for item in value]
    return value


class _PageSocket(web.WebSocketResponse):
    """The page's socket: every frame goes out through here, so none can forget it. The card
    that asks for an approval goes out as it stands: it shows the very call that would run."""

    async def send_json(self, data: Any, *args: Any, **kwargs: Any) -> None:
        if data.get("type") != "gate_prompt":
            data = _for_the_page(data)
        await super().send_json(data, *args, **kwargs)


def _history_wire_format(history: "list[Message]") -> list[dict[str, str]]:
    """Render a session history for the wire, preserving order and roles.

    The stored history holds Message objects whose role is a MessageRole enum;
    the client needs plain role strings. Ordering is the transcript's meaning,
    so the sequence is passed through untouched — no filtering, no dedup.
    """
    wire: list[dict[str, str]] = []
    for m in history:
        role = getattr(m, "role", None)
        wire.append({
            "role": getattr(role, "value", None) or str(role or "assistant"),
            "content": getattr(m, "content", "") or "",
        })
    return wire


def _with_the_pattern_note(text: str, tool_calls: list, tool_results: list,
                           kept_answer_reasons: list) -> str:
    """The panel's answer with the run's pattern note joined at its end.

    A run the model made this turn whose command held a word a shell would
    have expanded is told, beside the answer, that the word was handed to the
    program as typed: the route's note, in its words. Every ending of the
    panel's answer that can follow a run asks this one helper, the answer a
    tool result owns among them, so a run the bus tells is told here too."""
    note = unexpanded_pattern_note(tool_calls, tool_results)
    if not note or not text.strip():
        return text
    kept_answer_reasons.append(
        "a pattern word the run handed on as typed was named at the end")
    return text.rstrip() + "\n\n" + note


# ---------------------------------------------------------------------------
# Web server
# ---------------------------------------------------------------------------

class WebServer:
    """aiohttp application serving the InterGen web UI + WebSocket bridge.

    Receives component references at construction time. The daemon calls
    start() once all components are initialized, and stop() on shutdown.
    """

    def __init__(self, *,
                 host: str = DEFAULT_HOST,
                 port: int = DEFAULT_PORT,
                 router: Any = None,
                 llm: Any = None,
                 tools: Any = None,
                 governance: GovernanceEngine | None = None,
                 metrics: Any = None,
                 event_logger: Any = None,
                 state_cache: Any = None,
                 memory: Any = None,
                 health_aggregator: Any = None,
                 after_turn: Any = None,
                 ) -> None:
        self._host = host
        self._port = port
        self._csp = _content_security_policy(host, port)
        self._router = router
        self._llm = llm
        self._tools = tools
        # Serializes the offloaded router.route() across connections (single-gate review): the
        # fast/offer path now runs route() in a worker thread so its internal
        # offer-accept dispatch can gate via the async web card without deadlocking
        # the loop; the router is a single shared instance with per-turn mutable
        # state, so cross-connection route()s must not run concurrently (they were
        # implicitly serialized by the single event-loop thread before). Lazily
        # created on the loop in _handle_client_message so it binds to the right
        # loop (same convention as ConnectionContext.cmd_lock).
        self._route_lock: asyncio.Lock | None = None
        # Who holds the route lock, while it is held: the connection whose
        # turn took it and that turn's TurnWork. A turn queued behind the lock
        # reads the holder's work to tell the person what it waits behind,
        # and for how long it may wait. The TurnWork is kept, not read from
        # the connection, because a worker its turn stopped waiting for still
        # holds the lock while the connection's next turn has its own.
        self._route_holder: "tuple[ConnectionContext, turn_work.TurnWork] | None" = None
        self._governance = governance
        self._metrics = metrics
        self._event_logger = event_logger
        self._state_cache = state_cache
        self._memory = memory
        self._health_agg = health_aggregator
        # Called once after every turn this surface serves, with no arguments.
        #
        # WHAT IT IS FOR. Between-turn index maintenance — the daemon's bounded
        # wiki catch-up pass. That pass was reachable only from the D-Bus turn
        # path, so a machine driven through this web surface never finished
        # building its wiki index and answered by keyword match for the life of
        # the daemon. This is the hook that closes that door.
        #
        # WHY A HOOK RATHER THAN DOING IT HERE. The pass must stay ONE pass at a
        # time: the embedding server runs --parallel 1, and a second caller
        # starting its own pass only waits out the first one's timeout. The
        # daemon owns that guard, so the web turn calls the DAEMON'S method and
        # shares it, rather than growing a second copy with a second lock.
        #
        # None is the normal state for every other construction (tests, tools),
        # and the turn path behaves exactly as it did without one.
        self._after_turn = after_turn

        self._sessions = SessionManager()

        # The browser's sign-ins not yet used, and the browser sessions they
        # were exchanged for (see PANEL_BOOTSTRAP_TTL_S). In memory only: a
        # restart ends every browser session, and the page then says how to
        # open the panel again.
        self._panel_bootstraps: dict[str, tuple[float, str]] = {}
        self._panel_sessions: dict[str, tuple[float, str]] = {}
        # The watch that ends a session whose token changed or that lapsed
        # while nothing asks the server anything (a timer on the server's
        # loop, see _watch_panel_sessions), and the closes of the sockets
        # ended sessions opened, held until each is done.
        self._session_watch: asyncio.TimerHandle | None = None
        self._session_closes: set[asyncio.Task] = set()

        # Perceived-latency voice (filler picker). Loaded once; if the asset is
        # missing it degrades to available=False and no fillers are emitted.
        from intergen.voice import FillerPicker
        self._filler = FillerPicker()

        self._app = web.Application()
        # Registered once, here: an application's middleware cannot change
        # after its first runner is set up, and start() sets up a new runner
        # after a stop.
        self._app.middlewares.append(self._csp_middleware)
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None
        self._connections: dict[str, ConnectionContext] = {}
        self._running = False
        # Why the last bind did not hold the port, in words; None once OUR bind
        # holds it, and before any attempt.
        self._bind_error: str | None = None
        self._ready = False       # True when components are initialized
        self._startup_time = time.monotonic()
        self._stats_task: asyncio.Task | None = None
        # Set by stop(): the reason recorded for the memory session of each
        # connection the stop closes. None while the server is serving, when a
        # close is the person's or the network's.
        self._stop_reason: str | None = None

        self._setup_routes()

    # -- Property -----------------------------------------------------------

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def running(self) -> bool:
        """True once OUR bind holds the port. The daemon's web watchdog keys its
        retry on this (our own bind state), never on an HTTP probe of the port,
        so a foreign holder answering on the port is never mistaken for ours."""
        return self._running

    @property
    def address(self) -> str:
        """The address this server binds, as host:port (an IPv6 host in
        brackets), for the words the daemon logs and reports."""
        host = f"[{self._host}]" if ":" in self._host else self._host
        return f"{host}:{self._port}"

    @property
    def bind_error(self) -> str | None:
        """Why the last bind did not hold the port, in words (the address and
        what the system said); None once OUR bind holds it, and before any
        attempt. The daemon carries it into its status."""
        return self._bind_error

    def mark_ready(self) -> None:
        self._ready = True
        logger.info("Web server marked ready — serving requests")

    def web_connection_count(self) -> int | None:
        """Live web clients, or None when this server is not serving.

        The health aggregator's live source, so that the health surface reports
        a reading instead of a figure frozen when the daemon built it. None
        rather than 0 when our bind never succeeded: _running is set only after
        OUR bind holds the port, and 0 from a server that never bound is
        indistinguishable from a bound server with no clients, which is how the
        health surface came to report green for both.
        """
        if not self._running:
            return None
        return sum(1 for c in self._connections.values()
                   if c.source_interface == "web")

    # -- Route setup --------------------------------------------------------

    def _setup_routes(self) -> None:
        app = self._app

        # WebSocket endpoint
        app.router.add_get("/ws", self._handle_websocket)

        # API endpoints
        app.router.add_get("/api/status", self._handle_api_status)
        app.router.add_get("/api/metrics/performance", self._handle_metrics_performance)
        app.router.add_get("/api/metrics/usage", self._handle_metrics_usage)
        app.router.add_get("/api/metrics/realtime", self._handle_metrics_realtime)

        # Phone-a-friend provider config (§B). User-authenticated HTTP — NOT a
        # tool surface, so the AI cannot edit the AI-immutable escalation/
        # providers config. Keys go to the keyring; only ids are persisted.
        app.router.add_get("/api/providers", self._handle_providers_get)
        app.router.add_post("/api/providers", self._handle_providers_post)
        app.router.add_post("/api/providers/primary", self._handle_providers_primary)
        app.router.add_delete("/api/providers/{name}", self._handle_providers_delete)

        # The browser's one-time sign-in, asked for with the token, and the
        # page's exchange of it for its session.
        app.router.add_post("/api/panel-bootstrap",
                            self._handle_panel_bootstrap)
        app.router.add_post("/api/panel-session",
                            self._handle_panel_session)

        # Static file serving with CSP
        app.router.add_get("/", self._handle_index)

        # Catch-all for static files
        app.router.add_static("/", STATIC_DIR, show_index=False)

    # -- Middleware ---------------------------------------------------------

    @web.middleware
    async def _csp_middleware(self, request: web.Request,
                              handler: Callable) -> web.StreamResponse:
        """Inject CSP + cache headers on all responses from static routes."""
        response = await handler(request)
        response.headers.setdefault("Content-Security-Policy", self._csp)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        # The panel UI ships WITH the app and updates with it. Without an explicit
        # Cache-Control, WebKit applies HEURISTIC freshness (based on Last-Modified
        # age) and serves a stale style.css/app.js from its persistent cache after
        # an update — e.g. a CSS layout fix never appears in the running panel.
        # "no-cache" = store but ALWAYS revalidate (ETag -> 304 when unchanged, a
        # fresh 200 the moment the file changes), so the panel never renders stale
        # assets. Validated 2026-06-09: a fresh WebView already loaded the fixed
        # CSS correctly; only cached panels were stale.
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    # -- Lifecycle ----------------------------------------------------------

    async def start(self) -> bool:
        """Start the aiohttp server. Returns True once OUR bind holds the port,
        False if the port is held by another process (a HANDLED cold-boot
        collision, not a crash).

        Bind-ownership by bind: aiohttp's TCPSite.start() atomically binds the
        socket and raises EADDRINUSE if a foreign holder — the GDM greeter
        session's own InterGen web server, on the cold-boot collision on the
        panel's port (the same class the chat/embed ports already guard) —
        already holds the port. That is treated as a HANDLED condition: record
        why in words (bind_error), log it and stay not-running so the daemon's
        web watchdog rebinds once the greeter session tears down and frees the
        port, rather than letting the OSError escape as an unhandled "web server
        thread crashed" traceback with no recovery.
        _running is set ONLY after OUR bind succeeds, so a foreign holder
        answering on the port can never count as ours — readiness keys on our own
        bind, never an HTTP probe of the port.

        Idempotent + retriable (the watchdog path): an already-running server is
        a no-op; the runner is set up once and reused across rebind attempts,
        and set up afresh on a start after a stop (stop() drops the one it
        cleaned up). The middleware is registered once, when the server is
        built, so no retry registers it twice.
        """
        if self._running:
            return True
        # Set up the runner once per life of the server; the watchdog may call
        # start() repeatedly until the port frees.
        if self._runner is None:
            self._runner = web.AppRunner(self._app)
            await self._runner.setup()
        self._site = web.TCPSite(self._runner, self._host, self._port)
        try:
            await self._site.start()
        except OSError as e:
            # Port held by another process — at cold boot, the greeter
            # session's own panel — or any other bind refusal. HANDLED: drop the
            # unstarted site, stay not-running so the watchdog retries; never
            # propagate as a crash. The words say what was measured (the
            # address and the system's answer), never a guessed holder.
            self._site = None
            if e.errno == errno.EADDRINUSE:
                self._bind_error = f"{self.address} is held by another process"
            else:
                self._bind_error = f"binding {self.address} failed: {e}"
            logger.warning("Web server not bound: %s; the web watchdog will "
                           "try again. Handled, not a crash.", self._bind_error)
            return False
        self._bind_error = None
        self._running = True
        # Serving again: a connection that closes from now on was closed by
        # the person or the network, not by the stop before this start.
        self._stop_reason = None
        self._startup_time = time.monotonic()
        logger.info("Web server listening on http://%s:%d", self._host, self._port)

        # Start periodic system stats broadcaster
        self._stats_task = asyncio.create_task(self._broadcast_system_stats())
        self._session_watch = asyncio.get_running_loop().call_later(
            _PANEL_SESSION_WATCH_S, self._watch_panel_sessions)
        return True

    async def stop(self, end_reason: str = "daemon stop") -> None:
        """Graceful shutdown.

        Closes all WebSocket connections with a normal close code, cancels
        background tasks, and shuts down the aiohttp runner. Called by the
        daemon's stop_service().

        ``end_reason`` is recorded with the memory session of each connection
        this stop closes. The daemon's stop is the caller, and "daemon stop" is
        the reason it records for every other session it ends, so a tab that is
        open at the stop reads the same whichever of the two ends reaches its
        session first.
        """
        logger.info("Web server shutting down...")
        self._running = False
        self._stop_reason = end_reason
        # A stop ends every one-time sign-in and browser session this server
        # holds, so a start on this same server honours none of them, as a
        # new server would not; its sockets close below with the rest.
        self._panel_bootstraps.clear()
        self._panel_sessions.clear()

        # Cancel stats broadcaster
        if self._stats_task and not self._stats_task.done():
            self._stats_task.cancel()
            try:
                await self._stats_task
            except asyncio.CancelledError:
                pass
        if self._session_watch is not None:
            self._session_watch.cancel()
            self._session_watch = None

        # Close all WebSocket connections
        for ctx in list(self._connections.values()):
            try:
                await ctx.ws.close(code=WSCloseCode.GOING_AWAY,
                                   message=b"Server shutting down")
            except Exception:
                pass
        self._connections.clear()

        # Shut down aiohttp. The site and the runner are dropped once they are
        # stopped and cleaned up, so a later start() sets a new runner up
        # rather than making a site on one that was cleaned up, which raised
        # "Call runner.setup() before making a site" on the start after a stop.
        if self._site:
            await self._site.stop()
            self._site = None
        if self._runner:
            await self._runner.cleanup()
            self._runner = None
        logger.info("Web server stopped")

    # -- Health / status ----------------------------------------------------

    def _check_ready(self) -> bool:
        return self._ready and self._running

    # -- Auth ---------------------------------------------------------------

    @staticmethod
    def _load_auth_token() -> str | None:
        """Read the web auth token from disk.

        Token is generated at 'intergen setup' time (B-005). If the token
        file doesn't exist, the server refuses WebSocket connections with
        an auth error. A token file that cannot be read, or whose bytes are
        not text, is no token either: every credential is refused and every
        browser session ends with the sockets it opened.
        """
        try:
            if TOKEN_PATH.exists():
                token = TOKEN_PATH.read_text().strip()
                if token:
                    return token
        except (OSError, UnicodeDecodeError):
            pass
        return None

    @staticmethod
    def _extract_ws_token(request: web.Request) -> str | None:
        """Extract bearer token from Sec-WebSocket-Protocol header.

        Client sends: Sec-WebSocket-Protocol: intergen, bearer.<token>
        Server echoes: Sec-WebSocket-Protocol: intergen (echo discipline)
        """
        proto_header = request.headers.get("Sec-WebSocket-Protocol", "")
        if not proto_header:
            return None
        for part in proto_header.split(","):
            part = part.strip()
            if part.startswith("bearer."):
                return part[len("bearer."):]
        return None

    @staticmethod
    def _extract_auth_token(request: web.Request) -> str | None:
        """Extract auth token from Authorization header for HTTP requests.

        Supports: Authorization: Bearer <token>
        """
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            return auth[len("Bearer "):]
        return None

    def _validate_http_request(self, request: web.Request) -> bool:
        """Validate Authorization header for HTTP endpoints.

        Fails closed: returns False if no token is configured OR the provided
        credential is neither the token nor a browser session issued for it.
        Matches the WS handshake's fail-close posture so pre-setup state has
        no data-surface exposure (Arc4-OPDECISION-1 unified fail-close per
        security-only alignment).
        """
        return self._credential_is_valid(self._extract_auth_token(request))

    def _credential_is_valid(self, presented: str | None) -> bool:
        """True for the token, or for a browser session this server issued
        for the token as it is now; False for anything else, and for
        everything while no token is configured."""
        return self._check_credential(presented)[0]

    def _check_credential(self, presented: str | None
                          ) -> tuple[bool, str | None]:
        """Whether a presented credential is honoured, and the key of the
        browser session it is (None for the token itself). The token is read
        here, so every session made for a token that has since changed, or
        that has lapsed, ends here, with the sockets it opened, and every
        socket a token that has since changed opened closes here."""
        expected = self._load_auth_token()
        self._end_panel_sessions(expected)
        if not (expected and presented):
            return False, None
        if _same(presented, expected):
            return True, None
        key = _digest(presented)
        if key in self._panel_sessions:
            return True, key
        return False, None

    def _end_panel_sessions(self, expected: str | None) -> None:
        """End every one-time sign-in and browser session that has lapsed or
        was made for a token other than ``expected`` (every one of them while
        no token is configured), then close every open socket whose
        credential is no longer honoured: one a browser session opened, once
        that session is no longer kept, however it ended (lapsed, made for a
        changed token, or dropped for newer ones, _PANEL_SESSIONS_KEPT); one
        the token opened (the panel window's, the console's), once the token
        is no longer that token (every one of them while no token is
        configured). One rule for every socket the server holds.

        A socket's credential is checked once, at its handshake, so this is
        where a credential's end reaches the sockets it opened; without it an
        open socket went on being served after its session had ended, or
        after the token that opened it had changed. The page then asks the
        server whether its session is still honoured and, told it is not,
        says how to sign in again; the console reads the token anew when it
        starts again."""
        now = time.monotonic()
        current = _digest(expected) if expected else None
        for store in (self._panel_bootstraps, self._panel_sessions):
            for key in [key for key, (deadline, made_for) in store.items()
                        if deadline <= now or current is None
                        or not hmac.compare_digest(made_for, current)]:
                del store[key]
        for ctx in list(self._connections.values()):
            if ctx.ws.closed:
                continue
            if ctx.panel_session is not None:
                if ctx.panel_session in self._panel_sessions:
                    continue
                words = b"Browser session ended"
            else:
                if current is not None and hmac.compare_digest(
                        _digest(ctx.auth_token), current):
                    continue
                words = b"Token changed"
            close = asyncio.get_running_loop().create_task(ctx.ws.close(
                code=WSCloseCode.POLICY_VIOLATION, message=words))
            self._session_closes.add(close)
            close.add_done_callback(self._session_closes.discard)

    # -- Static file handlers -----------------------------------------------

    async def _handle_index(self, request: web.Request) -> web.Response:
        """Serve index.html with the model attribution rendered into it.

        No script is written into the page. This handler used to write the
        Authorization header's token into an inline script that set
        ``window.__INTERGEN_TOKEN__``, but the page's own policy
        (``script-src 'self'``) refuses inline script: a real browser was seen
        to refuse that one and leave the global unset. The panel window's
        token reaches the page by its document-start user script
        (intergen/panel/__init__.py), which the page's policy does not govern.

        A browser the shell extension's Open in Browser item signed in is
        served the same page: its credential is a session the page's own
        script holds (see PANEL_BOOTSTRAP_TTL_S), so the page carries no
        credential whoever asks for it.
        """
        if not self._check_ready():
            return web.Response(text=_503_BODY, status=503,
                                content_type="application/json")
        index_path = STATIC_DIR / "index.html"
        if not index_path.exists():
            return web.Response(text="InterGen web UI not installed.",
                                status=404)
        html = index_path.read_text()

        # The model attribution the payload license requires, rendered into
        # the page the user reads. It is injected on EVERY request, not only
        # the token-carrying one: this handler used to return the file
        # unmodified when no token was supplied, so an attribution injected on
        # the token path alone would be present or absent depending on how the
        # page was opened, which is not a property a license obligation may
        # have. The cost of losing the FileResponse fast path is one read of a
        # small file that the page load is already waiting on.
        html = html.replace(attribution.HTML_PLACEHOLDER,
                            _attribution_html())
        return web.Response(text=html, content_type="text/html")

    async def _handle_panel_bootstrap(self, request: web.Request) -> web.Response:
        """POST /api/panel-bootstrap — a one-time browser sign-in, made only
        for a request carrying the token, lapsing in PANEL_BOOTSTRAP_TTL_S."""
        if not self._check_ready():
            return web.Response(text=_503_BODY, status=503,
                                content_type="application/json")
        expected = self._load_auth_token()
        presented = self._extract_auth_token(request)
        if not (expected and presented and _same(presented, expected)):
            return self._auth_error()
        bootstrap = secrets.token_urlsafe(32)
        _keep(self._panel_bootstraps, _digest(bootstrap),
              (time.monotonic() + PANEL_BOOTSTRAP_TTL_S, _digest(expected)),
              _PANEL_BOOTSTRAPS_KEPT)
        return web.json_response(
            {"bootstrap": bootstrap, "expires_in": PANEL_BOOTSTRAP_TTL_S},
            headers={"Cache-Control": "no-store"})

    async def _handle_panel_session(self, request: web.Request) -> web.Response:
        """POST /api/panel-session — the page's exchange of a one-time sign-in
        (the JSON body's "bootstrap") for a browser session, once.

        The sign-in is spent whether or not it is honoured. It is honoured
        only before it lapses and only while the token it was made for is the
        token; the session is then answered in the body, and in nothing a
        browser keeps by itself (no cookie). Otherwise the answer says so in
        the words the page shows.
        """
        if not self._check_ready():
            return web.Response(text=_503_BODY, status=503,
                                content_type="application/json")
        try:
            presented = (await request.json()).get("bootstrap")
        except (ValueError, AttributeError):
            presented = None
        entry = (self._panel_bootstraps.pop(_digest(presented), None)
                 if isinstance(presented, str) else None)
        expected = self._load_auth_token()
        if (entry is None or entry[0] <= time.monotonic() or not expected
                or not hmac.compare_digest(entry[1], _digest(expected))):
            return web.json_response(
                _make_error("sign_in_refused", _PANEL_REFUSED_WORDS),
                status=403, headers={"Cache-Control": "no-store"})
        session = secrets.token_urlsafe(32)
        _keep(self._panel_sessions, _digest(session),
              (time.monotonic() + PANEL_SESSION_TTL_S, entry[1]),
              _PANEL_SESSIONS_KEPT)
        return web.json_response(
            {"session": session, "expires_in": PANEL_SESSION_TTL_S},
            headers={"Cache-Control": "no-store"})

    def _auth_error(self) -> web.Response:
        return web.Response(text=json.dumps(_make_error(
            "auth_failed", "Invalid or missing auth token.",
        )), status=401, content_type="application/json")

    async def _handle_api_status(self, request: web.Request) -> web.Response:
        """GET /api/status — quick health check."""
        if not self._check_ready():
            return web.Response(text=_503_BODY, status=503,
                                content_type="application/json")
        if not self._validate_http_request(request):
            return self._auth_error()
        status = {
            "type": "system_status",
            "server": {
                "running": self._running,
                "host": self._host,
                "port": self._port,
                "uptime_seconds": round(time.monotonic() - self._startup_time),
                "connections": len(self._connections),
                "ready": self._ready,
                "web_connections": sum(1 for c in self._connections.values()
                                       if c.source_interface == "web"),
                "console_connections": sum(1 for c in self._connections.values()
                                           if c.source_interface == "console"),
            },
        }
        if self._governance:
            status["governance"] = self._governance.health_snapshot()
        if self._metrics:
            status["metrics"] = self._metrics.get_status()
        return web.json_response(status)

    async def _handle_metrics_performance(self, request: web.Request) -> web.Response:
        """GET /api/metrics/performance — latency + throughput data."""
        if not self._check_ready():
            return web.Response(text=_503_BODY, status=503,
                                content_type="application/json")
        if not self._validate_http_request(request):
            return self._auth_error()
        data: dict[str, Any] = {"type": "metrics_performance"}
        if self._metrics:
            ms = self._metrics.get_status()
            counters = ms.get("counters", {})
            # Per-route average latency. The router records each route's elapsed
            # time under latency_route_<src>_avg_ms; a missing bucket means that
            # route hasn't been taken yet -> 0 (not a fabricated identical value).
            data["latency"] = {
                "keyword_ms": ms.get("latency_route_keyword_avg_ms", 0),
                "cache_ms": ms.get("latency_route_cache_avg_ms", 0),
                "semantic_ms": ms.get("latency_route_semantic_avg_ms", 0),
                "llm_tools_ms": ms.get("latency_route_llm_tools_avg_ms", 0),
                "llm_freeform_ms": ms.get("latency_route_llm_freeform_avg_ms", 0),
            }
            # Counts live under get_status()["counters"], NOT the top level —
            # reading them flat made every count default to 0 (identical rows).
            data["counts"] = {
                "keyword": counters.get("route_keyword", 0),
                "cache": counters.get("route_cache", 0),
                "semantic": counters.get("route_semantic", 0),
                "llm_tools": counters.get("route_llm_tools", 0),
                "llm_freeform": counters.get("route_llm_freeform", 0),
                "total_requests": counters.get("requests", 0),
                "llm_calls": counters.get("llm_calls", 0),
                "escalations": counters.get("escalations", 0),
            }
        # Cumulative authoritative token usage (llama.cpp tokenizer counts) +
        # tool-cache effectiveness — the perceived-latency surfaces.
        data["tokens"] = self._token_usage()
        data["cache"] = self._cache_stats()
        data["model_perf"] = self._model_perf()
        return web.json_response(data)

    # -- Phone-a-friend provider config (§B) --------------------------------
    # Keys are received over the Bearer-authed loopback, handed straight to the
    # keyring, and NEVER persisted to config or logged.

    async def _handle_providers_get(self, request: web.Request) -> web.Response:
        if not self._validate_http_request(request):
            return self._auth_error()
        from intergen import provider_config as pc
        return web.json_response(pc.list_providers())

    async def _handle_providers_post(self, request: web.Request) -> web.Response:
        """Add/update a provider. Body: {name, adapter, model, api_key?,
        base_url?, max_tokens?, temperature?}. api_key (if given) -> keyring."""
        if not self._validate_http_request(request):
            return self._auth_error()
        from intergen import provider_config as pc
        from intergen.cloud.http_adapter import store_secret, CloudAdapterError
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "invalid JSON body"}, status=400)
        try:
            entry = pc.upsert_provider(
                body.get("name", ""), body.get("adapter", ""),
                body.get("model", ""),
                base_url=body.get("base_url") or None,
                max_tokens=int(body.get("max_tokens", 4096)),
                temperature=float(body.get("temperature", 0.7)),
            )
        except (ValueError, TypeError) as e:
            return web.json_response({"error": str(e)}, status=400)
        # Store the key in the keyring (never in config/logs). Optional on an
        # update that only changes the model.
        api_key = (body.get("api_key") or "").strip()
        if api_key:
            try:
                store_secret(entry["api_key_keyring_id"], api_key,
                             label=f"InterGen — {entry['name']}")
            except (CloudAdapterError, Exception) as e:  # noqa: BLE001
                logger.warning("keyring store failed for %s: %s",
                               entry["name"], type(e).__name__)
                return web.json_response(
                    {"error": "could not store the API key in the system keyring "
                              "(is a keyring/login session available?)"}, status=500)
        self._reload_escalation()
        return web.json_response(pc.list_providers())

    async def _handle_providers_primary(self, request: web.Request) -> web.Response:
        if not self._validate_http_request(request):
            return self._auth_error()
        from intergen import provider_config as pc
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "invalid JSON body"}, status=400)
        try:
            pc.set_primary(body.get("name"))
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        self._reload_escalation()
        return web.json_response(pc.list_providers())

    async def _handle_providers_delete(self, request: web.Request) -> web.Response:
        if not self._validate_http_request(request):
            return self._auth_error()
        from intergen import provider_config as pc
        from intergen.cloud.http_adapter import delete_secret
        name = request.match_info.get("name", "")
        removed = pc.remove_provider(name)
        if removed:
            try:
                delete_secret(pc.keyring_id_for(name))
            except Exception as e:  # noqa: BLE001 — config removal already done
                logger.debug("keyring delete for %s: %s", name, type(e).__name__)
        self._reload_escalation()
        return web.json_response(pc.list_providers())

    def _reload_escalation(self) -> None:
        """Rebuild the EscalationManager from fresh config after a panel change,
        reusing the existing scan floor. No daemon restart needed."""
        if self._router is None:
            return
        try:
            from intergen.config import Config
            from intergen.escalation import EscalationManager
            cfg = Config()  # re-reads /etc + ~/.config layers
            old = getattr(self._router, "_escalation", None)
            scanner = getattr(old, "_scanner", None)
            self._router._escalation = EscalationManager.from_config(
                cfg.get("escalation"), cfg.get("providers"), scanner=scanner)
            logger.info("Phone-a-friend reloaded: %d provider(s)",
                        len(self._router._escalation.list_providers()))
        except Exception as e:  # noqa: BLE001 — a reload failure must not 500 the panel
            logger.warning("Escalation reload failed: %s", type(e).__name__)

    def _token_usage(self) -> dict[str, int]:
        """Cumulative prompt/completion/total tokens from llama.cpp's tokenizer."""
        usage = getattr(self._llm, "token_usage", None)
        if callable(usage):
            try:
                return usage()
            except Exception:  # noqa: BLE001
                pass
        return {"prompt": 0, "completion": 0, "total": 0}

    def _cache_stats(self) -> dict[str, Any]:
        """Tool-cache hit/miss/hit-rate (the read-through cache, phase 5)."""
        cache = getattr(self._tools, "_cache", None)
        if cache is None:
            return {"hits": 0, "misses": 0, "hit_rate": 0.0}
        hits, misses = int(cache.hits), int(cache.misses)
        total = hits + misses
        return {
            "hits": hits, "misses": misses,
            "hit_rate": round(hits / total * 100, 1) if total else 0.0,
        }

    def _model_name(self) -> str:
        """Served model name via the llama_manager the aggregator already holds."""
        llama = getattr(self._health_agg, "_llama", None) if self._health_agg else None
        return getattr(llama, "model_name", None) or "local"

    def _model_perf(self) -> dict[str, Any]:
        """Local model identity + throughput (llama.cpp timings) for the
        Performance tab's model table."""
        perf: dict[str, Any] = {
            "model": self._model_name(), "calls": 0,
            "prompt_tps": 0.0, "gen_tps": 0.0,
            "avg_ttft_ms": 0.0, "p95_latency_ms": 0.0,
            "prompt_tokens": 0, "completion_tokens": 0,
        }
        fn = getattr(self._llm, "model_perf", None)
        if callable(fn):
            try:
                perf.update(fn())
            except Exception:  # noqa: BLE001
                pass
        return perf

    async def _handle_metrics_usage(self, request: web.Request) -> web.Response:
        """GET /api/metrics/usage — tool stats + query type distribution."""
        if not self._check_ready():
            return web.Response(text=_503_BODY, status=503,
                                content_type="application/json")
        if not self._validate_http_request(request):
            return self._auth_error()
        data: dict[str, Any] = {"type": "metrics_usage"}
        if self._metrics:
            ms = self._metrics.get_status()
            counters = ms.get("counters", {})
            data["requests"] = counters.get("requests", 0)
            data["escalations"] = counters.get("escalations", 0)
            data["llm_calls"] = counters.get("llm_calls", 0)
            # Query-type distribution (router increments qtype:<type> per request).
            data["query_types"] = {
                k.split(":", 1)[1]: v for k, v in counters.items()
                if k.startswith("qtype:")
            }
        # Per-tool invocation counts (Top Tools) straight from the registry.
        getter = getattr(self._tools, "get_tool_call_counts", None)
        data["tool_counts"] = getter() if callable(getter) else {}
        return web.json_response(data)

    async def _handle_metrics_realtime(self, request: web.Request) -> web.Response:
        """GET /api/metrics/realtime — current snapshot for HUD widgets."""
        if not self._check_ready():
            return web.Response(text=_503_BODY, status=503,
                                content_type="application/json")
        if not self._validate_http_request(request):
            return self._auth_error()
        data: dict[str, Any] = {
            "type": "metrics_realtime",
            "connections": len(self._connections),
            "server_uptime": round(time.monotonic() - self._startup_time),
        }
        if self._governance:
            data["governance"] = self._governance.health_snapshot()
        if self._metrics:
            data.update(self._metrics.get_status())
        return web.json_response(data)

    # -- WebSocket handler --------------------------------------------------

    async def _handle_websocket(self, request: web.Request) -> web.WebSocketResponse:
        """WebSocket endpoint — auth via Sec-WebSocket-Protocol subprotocol.

        Token passed as 'bearer.<token>' subprotocol component in the
        Sec-WebSocket-Protocol header: the token, or a browser session this
        server issued for it (see PANEL_BOOTSTRAP_TTL_S). Validated BEFORE
        upgrade accept via hmac.compare_digest. Invalid auth returns HTTP
        401 — the WebSocket upgrade never occurs.
        """
        if not self._check_ready():
            return web.Response(status=503,
                                text="InterGen components not yet initialized.")

        source_interface = request.query.get("source_interface", "web")

        if source_interface not in VALID_SOURCE_INTERFACES:
            source_interface = "web"

        token = self._extract_ws_token(request)
        honoured, panel_session = self._check_credential(token)
        if not honoured:
            logger.warning("WebSocket auth rejected (source=%s, ip=%s)",
                           source_interface, request.remote)
            return web.Response(status=401, text="Invalid auth token.")

        # heartbeat=: aiohttp autopings every 30s and closes the socket if the
        # peer fails to pong. Without it a half-open connection (dead TCP, peer
        # never notified) lingers in self._connections forever and the dispatch
        # loop blocks on a read that never returns — the G3-17 "thinking hangs
        # forever" zombie. The autoping reaps dead clients and fires the peer's
        # onclose so it reconnects.
        ws = _PageSocket(protocols=["intergen"], heartbeat=30.0)
        await ws.prepare(request)

        client_id = f"{source_interface}_{uuid.uuid4().hex[:12]}"
        # This connection's own conversation. Asked of the router so it carries
        # a relevance index over ITS OWN turns; built plainly if no router is
        # wired yet, because a connection without a conversation cannot be
        # served at all.
        conversation = (self._router.new_conversation()
                        if self._router is not None
                        and hasattr(self._router, "new_conversation")
                        else new_conversation_state())
        ctx = ConnectionContext(
            client_id=client_id,
            source_interface=source_interface,
            ws=ws,
            auth_token=token,
            user_agent=request.headers.get("User-Agent", ""),
            conversation=conversation,
            panel_session=panel_session,
        )
        # Each connection is its own conversation (Claude-Code-style): every chat
        # is its own listed, persisted session — not a shared "default" that the
        # next chat overwrites. Lazy: the record is written on the first message,
        # so an idle connect does not spawn a blank session.
        ctx.current_session_id = f"session_{uuid.uuid4().hex[:8]}"
        self._connections[client_id] = ctx

        logger.info("WebSocket connected: %s (source=%s, total=%d)",
                     client_id, source_interface, len(self._connections))

        # Send connected message
        connected_msg = self._build_connected_message(ctx)
        await ws.send_json(connected_msg)
        # Populate the sidebar immediately with the existing chats.
        await self._send_session_list(ctx)

        # Message dispatch loop
        try:
            await self._dispatch_loop(ctx)
        except _CLIENT_GONE:
            logger.debug("WebSocket %s connection reset", client_id)
        except Exception:
            logger.exception("WebSocket %s error in dispatch loop", client_id)
        finally:
            # Cancel an in-flight turn so it can't write into a closing
            # socket (and so a turn paused on a gate can't outlive the conn).
            if ctx.turn_task is not None and not ctx.turn_task.done():
                ctx.turn_task.cancel()
            # Persist session before cleanup
            if ctx.session_history and ctx.current_session_id:
                try:
                    self._sessions.save(
                        ctx.current_session_id,
                        ctx.session_history,
                        source_interface=ctx.source_interface,
                        ingress=ctx.conversation.ingress_tracker.kept(),
                    )
                except Exception:
                    logger.debug("Failed to persist session on disconnect",
                                 exc_info=True)
            # The conversation ends with its connection, and so does its memory
            # session. Before the first await below, so a stop that cancels
            # this task cannot leave the session open.
            self._end_memory_session(ctx)
            self._connections.pop(client_id, None)
            if not ws.closed:
                await ws.close()
            logger.info("WebSocket disconnected: %s (total=%d)",
                         client_id, len(self._connections))

        return ws

    def _end_memory_session(self, ctx: ConnectionContext) -> None:
        """End the memory session of a connection that has closed.

        A browser connection is a conversation of its own, and the router
        started that conversation's memory session when the connection was
        made. It is ended here, at the close, with the reason "connection
        closed" and the close's time; a connection this server's own stop
        closed records the stop's reason instead (see stop()). A tab closed
        without a reset used to leave its session open until the daemon
        stopped, so the record said the conversation went on for as long as
        the daemon ran.

        Through MemoryManager.end_session, the end a reset and a stop make: a
        session is ended once, so one a reset or the stop has already ended
        keeps that end. An end the store refuses is reported by the session's
        name and the close goes on; the turns the session is summarised from
        are released only once an end is written, so the end that follows
        still records them.
        """
        memory = self._memory
        session_id = getattr(ctx.conversation, "memory_session_id", None)
        if memory is None or session_id is None:
            return
        reason = self._stop_reason or "connection closed"
        try:
            memory.end_session(session_id=session_id, reason=reason)
        except Exception as e:  # noqa: BLE001 — reported, the close goes on
            logger.error("The memory session %s could not be ended at its "
                         "connection's close: %s", session_id, e)

    def _build_connected_message(self, ctx: ConnectionContext) -> dict[str, Any]:
        """Build the {type:"connected"} message per protocol §connection."""
        msg: dict[str, Any] = {
            "type": "connected",
            "client_id": ctx.client_id,
            "source_interface": ctx.source_interface,
            "timestamp": time.time(),
        }
        if self._governance:
            msg["system_status"] = self._build_system_status()
        return msg

    # -- Message dispatch ---------------------------------------------------

    async def _dispatch_loop(self, ctx: ConnectionContext) -> None:
        """Main WebSocket message loop.

        Reads messages from the client, looks up the handler by type,
        and dispatches. Runs until the client disconnects or an error
        occurs.
        """
        handler_map: dict[str, Callable] = {
            "message": self._handle_client_message,
            "stop": self._handle_stop,
            "force_stop": self._handle_force_stop,
            "gate_decision": self._handle_gate_decision,
            "switch_model": self._handle_switch_model,
            "slash_command": self._handle_slash_command,
            "frontier_escalate": self._handle_frontier_escalate,
            "switch_session": self._handle_switch_session,
            "new_session": self._handle_new_session,
            "list_sessions": self._handle_list_sessions,
            "request_health": self._handle_request_health,
            "request_governance": self._handle_request_governance,
            "request_metrics": self._handle_request_metrics,
        }

        async for msg in ctx.ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                except json.JSONDecodeError:
                    await ctx.ws.send_json(_make_error(
                        "invalid_json", "Failed to parse message as JSON."
                    ))
                    continue

                msg_type = data.get("type", "")
                handler = handler_map.get(msg_type)
                if handler is None:
                    await ctx.ws.send_json(_make_error(
                        "unknown_type", f"Unknown message type: {msg_type}"
                    ))
                    continue

                # A chat turn runs for many seconds and may PAUSE on an
                # interactive gate (await gate_future). It must NOT be awaited
                # inline in this receive loop: while suspended it would block
                # the loop from ever reading the very gate_decision — or the
                # heartbeat pong — that releases it. That deadlock is the F2
                # deny-hang: aiohttp reaps the starved socket as a ~45s
                # pong-timeout close, and the deny friendly-refusal never
                # sends. So turns run as a background task; the receive loop
                # stays free to dispatch gate_decision / cancel / pong
                # concurrently. Serialize turn-vs-turn with a busy guard.
                # Other handlers are short and stay inline under cmd_lock;
                # gate_decision under cmd_lock runs fine because the turn task
                # does NOT hold cmd_lock while it awaits the gate.
                #
                # A frontier request is the conversation's work as a turn is:
                # it waits on the person's consent, then on the provider's
                # reply. Awaited inline here it held this loop for the whole
                # call, so no /clear, new conversation or switch could even be
                # read until the call had run to its end. It runs in the
                # turn's slot instead: every door that ends a turn ends it,
                # and the busy guard keeps it and a turn from writing into the
                # same conversation at once.
                if msg_type in ("message", "frontier_escalate"):
                    if ctx.turn_task is not None and not ctx.turn_task.done():
                        await ctx.ws.send_json(_make_error(
                            "busy",
                            "I'm still working on your previous message — "
                            "give me just a moment."
                        ))
                        continue
                    if msg_type == "message":
                        ctx.turn_stop = TurnStop()
                    ctx.turn_task = asyncio.create_task(
                        self._run_turn(ctx, data) if msg_type == "message"
                        else self._run_frontier_escalate(ctx, data)
                    )
                    continue

                try:
                    async with ctx.cmd_lock:
                        await handler(ctx, data)
                except _CLIENT_GONE as exc:
                    # Client vanished mid-handler (e.g. closed the tab, or a
                    # half-open socket). Normal — stop the loop, let finally
                    # clean up. No traceback, no error-send into a dead socket.
                    logger.debug(
                        "Client %s disconnected mid-handler (%s); closing.",
                        ctx.client_id, type(exc).__name__,
                    )
                    break
                except Exception:
                    logger.exception(
                        "Error handling message type=%s for client=%s",
                        msg_type, ctx.client_id,
                    )
                    # Best-effort error notice; ignore if the client is gone too.
                    try:
                        await ctx.ws.send_json(_make_error(
                            "internal_error",
                            "An internal error occurred processing your request."
                        ))
                    except _CLIENT_GONE:
                        break

            elif msg.type == WSMsgType.ERROR:
                logger.error("WebSocket error for %s: %s",
                              ctx.client_id, ctx.ws.exception())
                break
            elif msg.type == WSMsgType.CLOSE:
                break

    # -- Client→Server message handlers -------------------------------------

    def _request_turn_stop(self, ctx: ConnectionContext, reason: str) -> bool:
        stop = ctx.turn_stop
        if stop is None or not stop.cancel(reason):
            return False
        # Withdraw pending review cards. A tool already executing finishes
        # before the coroutine reaches its next cancellation boundary.
        for call_id, future in list(ctx.open_gates.items()):
            if ctx.gate_stops.get(call_id) is stop and not future.done():
                ctx.gate_end_reasons[call_id] = reason
                future.set_result("deny")
        return True

    async def _handle_stop(self, ctx: ConnectionContext, data: dict) -> None:
        requested = self._request_turn_stop(ctx, "stopped-by-user")
        await ctx.ws.send_json({"type": "stop_requested", "requested": requested})

    async def _handle_force_stop(self, ctx: ConnectionContext, data: dict) -> None:
        """The second press. It is taken only for a stopped command it was offered
        for (turn_work.WindDown), so an early or a repeated one does nothing."""
        stop, work = ctx.turn_stop, ctx.turn_work
        taken = bool(stop is not None and not stop.completed and work is not None
                     and work.wind.force())
        await ctx.ws.send_json({"type": "force_stop_requested", "requested": taken})

    async def _tell_the_wind_down(self, ctx: ConnectionContext, stop: TurnStop,
                                  wind: "turn_work.WindDown") -> None:
        """Tell the page how the turn's stopped command stands, until the turn's reply:
        whether Force stop may be pressed, and the words beside it. It is told at each
        change, and again every _WORK_PROGRESS_INTERVAL_S: a command may take longer to
        end than the browser waits on a silent socket."""
        told, told_at = None, 0.0
        try:
            while not stop.completed:
                shown = wind.shown()
                if shown is not None and (shown != told or time.monotonic() - told_at
                                          >= _WORK_PROGRESS_INTERVAL_S):
                    told, told_at = shown, time.monotonic()
                    await ctx.ws.send_json({"type": "winding_down", **shown})
                await asyncio.sleep(_WIND_DOWN_TELL_S)
        except _CLIENT_GONE:
            logger.debug("Client %s left while its stopped command ended.", ctx.client_id)
        except Exception:  # noqa: BLE001 — the turn's own reply says how it ended
            logger.exception("How a stopped command stands could not be told to %s",
                             ctx.client_id)

    async def _deliver_stopped_turn(self, ctx: ConnectionContext, data: dict,
                                    turn_id: str, stop: TurnStop,
                                    tool_results=()) -> None:
        reason = stop.finish()
        text = (ctx.turn_work.wait_text if ctx.turn_work is not None else "") or stop.text
        self._router._append_history(data.get("content", ""), text,
                                     state=ctx.conversation)
        self._record_memory_turn(ctx, text, tool_results)
        for result in tool_results:
            await ctx.ws.send_json({
                "type": "tool_executed", "tool_name": result.name,
                "success": result.success, "executed": result.executed,
                "summary": result.model_summary or for_the_person(result.content)[:256],
                "full_output": result.content,
            })
        glass.emit("delivery", reason, detail={
            "text": text, "iface": "web", "tool_count": len(tool_results)})
        await ctx.ws.send_json({
            "type": "stream_end", "turn_id": turn_id, "full_response": text,
            "source": reason, "used_llm": ctx.turn_used_llm,
            "stats": {"tool_calls_count": len(tool_results)},
            "replaced_streamed_text": True,
            "replacement_reason": "The turn ended before its answer was complete.",
        })
        glass.emit("delivery", "reply_sent", detail={"boundary": "stream_end"})
        glass.emit("delivery", "final", detail={
            "iface": "web", "text": text, "source": reason,
            "answer_linkage": AnswerLinkage(kind="code", renderer=reason).as_detail()})
        await self._persist_and_list(ctx)

    async def _run_turn(self, ctx: ConnectionContext,
                        data: dict[str, Any]) -> None:
        """Run a chat turn off the receive loop.

        A turn may pause on an interactive gate, so it cannot be awaited
        inline in _dispatch_loop without deadlocking the socket (see the
        comment there). It runs as its own task instead. Being detached, it
        owns its full error handling and MUST leave the client terminal
        clean on EVERY exit — the "no turn ever wedges" invariant: whether a
        turn ends in an answer, a refusal, or a crash, the user always gets a
        deterministic terminal reply, never silence.
        """
        # THE TURN'S STOP, bound for every model call the turn makes. Ending
        # the turn cancels this task but not the worker threads its model calls
        # run on (the streamed answer, the screens' regenerations, the tool
        # synthesis, routing); each one reads this flag through the context it
        # was handed (glass.bind_context copies this task's context), so a call
        # still running when the turn ends closes its reply within one item
        # instead of keeping the chat server's one slot busy (llm.py).
        _turn_stop = ctx.turn_stop
        if _turn_stop is None or _turn_stop.completed:
            _turn_stop = ctx.turn_stop = TurnStop()
        _turn_stop_token = bind_turn_stop(_turn_stop)
        # THE TURN'S WORK UNDER WAY, bound the same way: the route worker's
        # registry, model client and router mark the tool's work on it, and
        # the deadline below reads it (intergen.turn_work).
        ctx.turn_work = turn_work.TurnWork()
        _turn_work_token = turn_work.bind(ctx.turn_work)
        ctx.turn_used_llm = False
        telling = asyncio.create_task(
            self._tell_the_wind_down(ctx, _turn_stop, ctx.turn_work.wind))
        loop = asyncio.get_running_loop()
        budget = getattr(self._llm, "_turn_budget_seconds", 300)
        if not isinstance(budget, (int, float)):
            budget = 300
        budget_clock = turn_work.TurnBudget(ctx.turn_work, budget)
        ctx.turn_work.configure_waits(_turn_stop, budget_clock, _WORK_GRACE_S)

        def check_budget() -> None:
            nonlocal deadline
            remaining, delay = budget_clock.read()
            if remaining <= 0:
                self._request_turn_stop(ctx, "timeout")
            else:
                deadline = loop.call_later(delay, check_budget)

        _, delay = budget_clock.read()
        deadline = loop.call_later(delay, check_budget)
        try:
            # M1 Glass Pipeline: mint ONE turn id for the whole web turn and
            # bind it for the task's duration. Everything downstream — router
            # verdicts, decisions, prompt bytes, the streamed model output, the
            # delivered bytes — shares this turn_id. The one seam a ContextVar
            # cannot cross is the LLM worker THREAD; _stream_llm_response binds
            # the context explicitly (glass.bind_context) at the submit.
            _gturn = glass.new_turn_id()
            with glass.turn(_gturn, "web"):
                glass.emit("route", "turn_start",
                           detail={"user_msg": data.get("content", "")})
                # ACKNOWLEDGE BEFORE ROUTING. The browser cannot distinguish a
                # server that is working from one that has died, and its
                # whole-turn failsafe acts on that difference: with no frame in
                # hand it eventually hides the indicator and force-closes the
                # socket. This frame is that difference. It carries no result
                # and waits on nothing, so it is sent before any routing work
                # begins — a turn that is slow to answer is still visibly a
                # turn that arrived.
                await ctx.ws.send_json({
                    "type": "turn_ack",
                    "turn_id": _gturn,
                })
                glass.emit("delivery", "first_progress",
                           detail={"boundary": "turn_ack"})
                try:
                    await self._handle_client_message(ctx, data)
                except WaitEnded as ended:
                    # The route/native owner has unwound before terminal delivery.
                    reason = _turn_stop.finish() or "timeout"
                    # The person's words for this ending (the wait's own text
                    # is in the log, turn_wait._check).
                    words = reply_words(ended, _turn_stop.text)
                    self._router._append_history(data.get("content", ""), words,
                                                 state=ctx.conversation)
                    self._record_memory_turn(ctx, words, ended.tool_results)
                    route_error = getattr(ended, "route_error_code", None)
                    if route_error is not None:
                        await ctx.ws.send_json(_make_error(route_error, words))
                    else:
                        await ctx.ws.send_json({"type": "stream_end", "turn_id": _gturn,
                                                "full_response": words, "source": reason,
                                                "used_llm": ctx.turn_used_llm,
                                                "replaced_streamed_text": True,
                                                "replacement_reason": "The operation did not finish."})
                    glass.emit("delivery", "reply_sent", detail={
                        "boundary": "error" if route_error is not None else "stream_end"})
                    glass.emit("delivery", reason, detail={"text": words,
                               "iface": "web", "tool_count": len(ended.tool_results)})
                    glass.emit("delivery", "final", detail={"iface": "web",
                               "text": words, "source": reason,
                               "answer_linkage": AnswerLinkage(
                                   kind="code", renderer=reason).as_detail()})
                    await self._persist_and_list(ctx)
                except TurnStopped as stopped:
                    await self._deliver_stopped_turn(
                        ctx, data, _gturn, _turn_stop, stopped.tool_results)
        except _CLIENT_GONE:
            logger.debug(
                "Client %s disconnected mid-turn; turn abandoned.",
                ctx.client_id,
            )
        except asyncio.CancelledError:
            # Connection teardown cancelled the turn — the socket is going
            # away, nothing to send. Re-raise so the task records as cancelled.
            raise
        except Exception:
            logger.exception("Turn failed for client=%s", ctx.client_id)
            # No-wedge backstop: a crashed turn must still terminate the
            # client cleanly rather than leave the thinking pill spinning
            # until the heartbeat reaps the socket.
            try:
                await ctx.ws.send_json(_make_error(
                    "internal_error",
                    "Something went wrong on my end with that one. "
                    "Could you try again?"
                ))
            except _CLIENT_GONE:
                pass
        finally:
            # THE TURN IS DONE, however it ended. Give the wiki index its one
            # bounded catch-up pass, the same offer the D-Bus turn path makes.
            #
            # IN `finally`, NOT ON THE SUCCESS PATH. A turn whose client
            # disconnected, or which crashed, has still just finished using the
            # model server — and the abandoned turn is the case where the
            # machine is MOST idle. Skipping maintenance there would leave the
            # index unfinished on exactly the machines that had the spare time
            # for it.
            #
            # Note this runs on the CancelledError path too, before the
            # re-raise: the hook returns immediately when there is nothing to do
            # or the embedding slot is busy, so teardown is not delayed.
            #
            # The turn's model calls are stopped first, and its stop unbound,
            # so the hook's own work is never taken for the ended turn's.
            deadline.cancel()
            telling.cancel()
            _turn_stop.finish()
            _turn_stop.set()
            unbind_turn_stop(_turn_stop_token)
            turn_work.unbind(_turn_work_token)
            self._run_after_turn()

    def _run_after_turn(self) -> None:
        """Offer the post-turn hook, swallowing anything it does.

        Index maintenance may never break the turn that triggered it — the
        daemon's own pass is best-effort throughout and this call site has to be
        too, or a maintenance bug becomes a user-visible failed turn.
        """
        hook = self._after_turn
        if hook is None:
            return
        try:
            hook()
        except Exception:  # noqa: BLE001 — maintenance never breaks a turn
            logger.debug("Post-turn hook failed; the turn is unaffected.",
                         exc_info=True)

    async def _await_route_within_deadline(
        self,
        ctx: ConnectionContext,
        route_future: "asyncio.Future",
        *,
        turn_id: str = "",
        charged: float = 0.0,
    ) -> Any:
        """Await routing, charging the deadline only for time the SERVER spent.

        A turn may legitimately sit inside route() for minutes with a consent
        card on screen while the person decides. That wait is theirs, not a
        stall — the browser has the card in hand and is not waiting on us — so
        the clock is charged only while no card is pending. Nor is it charged
        while a tool's work is under way within its own limit (the turn's
        mark, intergen.turn_work): that is the person's request being carried
        out, and the browser is told so by a work_under_way frame at once and
        every _WORK_PROGRESS_INTERVAL_S. Raises TimeoutError once the server's
        own working time passes SERVER_ROUTE_DEADLINE_S, counting the `charged`
        seconds the turn already spent queued for the route, and
        _WorkPastItsLimit once a part of the tool's work runs past its own
        limit.

        What this bounds is what the USER experiences, not what the machine
        does: route() runs in a worker thread and cannot be interrupted, so on a
        timeout that thread runs on and its eventual result is discarded. Any
        state route() mutates on the way is still mutated. The guarantee is a
        truthful terminal frame instead of silence, and that is the guarantee
        the person in front of the browser actually needs.
        """
        declared = None
        declared_at = 0.0
        while True:
            done, _pending = await asyncio.wait(
                {route_future}, timeout=_ROUTE_DEADLINE_TICK_S)
            if done:
                return route_future.result()
            if ctx.open_gates:
                continue  # a card is on screen; the person's time is not ours
            owned_wait = (ctx.turn_work is not None
                          and ctx.turn_work.owns_wait_closure())
            mark = ctx.turn_work.current() if ctx.turn_work is not None else None
            if mark is not None and mark.bound_s is not None:
                # The tool's work, within its own limit: not the server's
                # time. Past that limit it is the tool's failure.
                if mark.past_its_bound(_WORK_GRACE_S):
                    if owned_wait:
                        continue  # the lower wait unwinds its owner before delivery
                    raise _WorkPastItsLimit(mark)
                now = time.monotonic()
                if mark is not declared or (
                        now - declared_at >= _WORK_PROGRESS_INTERVAL_S):
                    if mark is not declared:
                        glass.emit("route", "work_under_way", detail={
                            "iface": "web", "tool": mark.tool,
                            "part": mark.part, "bound_s": mark.bound_s})
                    await self._send_work_under_way(ctx, turn_id, mark,
                                                    waiting=False)
                    declared, declared_at = mark, now
                continue
            charged += _ROUTE_DEADLINE_TICK_S
            if charged >= SERVER_ROUTE_DEADLINE_S:
                if owned_wait:
                    continue
                raise TimeoutError(
                    f"routing exceeded {SERVER_ROUTE_DEADLINE_S}s of server "
                    f"working time")

    async def _send_work_under_way(self, ctx: ConnectionContext, turn_id: str,
                                   mark: "turn_work.WorkUnderWay", *,
                                   waiting: bool) -> None:
        """One work_under_way frame: the work under way (this turn's, or for
        a turn queued behind the route lock, the holder's), its seconds so
        far and its own limit, and the line the page shows for it."""
        await ctx.ws.send_json({
            "type": "work_under_way",
            "turn_id": turn_id,
            "tool": mark.tool,
            "part": mark.part,
            "elapsed_s": round(mark.elapsed_s(), 1),
            "bound_s": mark.bound_s,
            "waiting": waiting,
            "text": _waiting_words(mark) if waiting else _work_words(mark),
        })

    async def _acquire_route_lock_within_deadline(
        self, ctx: ConnectionContext, turn_id: str,
    ) -> float | None:
        """Take the route lock, waiting behind the turn that holds it for no
        longer than that turn's own bound allows.

        The lock is held until the holder's route worker ends, which can be
        long after its turn stopped waiting. A turn queued behind it used to
        wait with no bound and no word. Now, while the holder's tool work is
        under way within its own limit, the queued turn is told what it waits
        behind (a work_under_way frame with `waiting`, which re-arms the
        browser's failsafe) and is not charged; it gives up only when that
        work passes its own limit. Any other wait is charged to the queued
        turn's own deadline, so the wait always has a bound. Returns the
        seconds charged, for the route's deadline to continue from, or None
        when the wait ended the turn (its terminal frame sent). A turn the
        person stops while it waits leaves the queue at once (TurnStopped),
        whatever the turn it waited behind is doing."""
        acquiring = asyncio.ensure_future(self._route_lock.acquire())
        acquired = False
        charged = 0.0
        declared = None
        declared_at = 0.0
        holder = self._route_holder
        try:
            while True:
                done, _pending = await asyncio.wait(
                    {acquiring}, timeout=_ROUTE_DEADLINE_TICK_S)
                if ctx.turn_stop is not None and ctx.turn_stop.is_set():
                    if ctx.turn_work is not None and not ctx.turn_work.wait_text:
                        ctx.turn_work.wait_text = queue_stop_words(ctx.turn_stop)
                    raise TurnStopped()
                # Keep the observed owner across progress sends too: cleanup
                # can release the lock while a send yields to the event loop.
                owned_expiry = (holder[1].expired_wait_mark()
                                if holder is not None else None)
                if done:
                    acquiring.result()
                if owned_expiry is not None:
                    mark = owned_expiry
                elif done:
                    acquired = True
                    return charged
                else:
                    holder = self._route_holder
                    owned_expiry = (holder[1].expired_wait_mark()
                                    if holder is not None else None)
                    mark = owned_expiry or (holder[1].current()
                                            if holder is not None else None)
                if mark is not None and mark.bound_s is not None:
                    if owned_expiry is not None or mark.past_its_bound(_WORK_GRACE_S):
                        await self._end_queued_turn(
                            ctx, "work_past_its_limit", mark,
                            "Your message is waiting behind another request "
                            f"({_work_words(mark).lower()}) that has run past "
                            "its own limit, so I've stopped waiting rather "
                            "than leave you with nothing. Please ask again in "
                            "a little while.")
                        return None
                    now = time.monotonic()
                    if mark is not declared or (
                            now - declared_at >= _WORK_PROGRESS_INTERVAL_S):
                        if mark is not declared:
                            glass.emit("route", "queued_behind_work", detail={
                                "iface": "web", "tool": mark.tool,
                                "part": mark.part, "bound_s": mark.bound_s})
                        await self._send_work_under_way(ctx, turn_id, mark,
                                                        waiting=True)
                        declared, declared_at = mark, now
                    continue
                charged += _ROUTE_DEADLINE_TICK_S
                if charged >= SERVER_ROUTE_DEADLINE_S:
                    carded = holder is not None and bool(holder[0].open_gates)
                    await self._end_queued_turn(
                        ctx, "deadline_exceeded", mark,
                        "Your message is waiting behind another request "
                        + ("whose review card has not been answered yet"
                           if carded else
                           "that is taking longer than it should")
                        + ", so I've stopped waiting rather than leave you "
                        "with nothing. Please ask again in a moment.")
                    return None
        finally:
            if not acquiring.done():
                # A cancelled acquire never takes the lock (asyncio.Lock).
                acquiring.cancel()
            elif (not acquired and not acquiring.cancelled()
                    and acquiring.exception() is None):
                self._route_lock.release()

    async def _end_queued_turn(self, ctx: ConnectionContext, why: str,
                               mark: "turn_work.WorkUnderWay | None",
                               text: str) -> None:
        """End a turn that gave up waiting for the route lock, in the record's
        ending vocabulary (a timeout, accounted for) and in the person's
        words: what it waited behind."""
        detail = {"iface": "web", "queued": True,
                  "deadline_s": SERVER_ROUTE_DEADLINE_S}
        if mark is not None:
            detail.update(tool=mark.tool, part=mark.part, bound_s=mark.bound_s)
        glass.emit("route", why, detail=detail)
        glass.emit("delivery", "timeout", detail={
            **detail, "abandoned": "the turn was never routed"})
        logger.warning("A queued web turn gave up waiting for the route lock "
                       "(%s) for client=%s", why, ctx.client_id)
        await ctx.ws.send_json(_make_error("queued_timeout", text))

    async def _handle_client_message(self, ctx: ConnectionContext,
                                      data: dict[str, Any]) -> None:
        """Handle a chat message from the client.

        Routes the message through the ConversationRouter, streams tokens
        back to the client, and handles tool calls with provenance gate
        interceptions.
        """
        content = data.get("content", "").strip()
        if not content:
            await ctx.ws.send_json(_make_error(
                "empty_message", "Message content cannot be empty."
            ))
            return

        # Unify the WS message turn id with the glass turn id (minted in
        # _run_turn) so the client-facing turn_id and the trace turn_id are one.
        turn_id = glass.current_turn_id() or uuid.uuid4().hex[:12]

        if self._router is None:
            await ctx.ws.send_json(_make_error(
                "router_unavailable",
                "InterGen conversation router is not initialized."
            ))
            return

        # The person's message is NOT appended here. The conversation's
        # model-facing buffer and this connection's transcript are ONE list,
        # and the router's _append_history is its single writer on the web
        # surface: each delivery path below records the exchange once, after
        # the answer exists, exactly as the desktop bus does. A pre-append here
        # doubled the question in the model prompt (_build_messages places the
        # question after the history) and, on the streamed path, left a
        # [user] tail that the write-back's [user, assistant] guard could not
        # recognise, so the session file stored every exchange twice.
        user_msg = content

        # Extract image data for vision models (M-002)
        image_data = data.get("image_data", None)
        if image_data:
            # THE IMAGE GATE: every picture is checked BEFORE the model's turn
            # (intergen.image_ingress — transcribed by the local vision model,
            # scanned as ingress, refused on BLOCK or FLAG). A refused picture
            # ends the turn right here with the gate's own sentence; the model
            # never sees it. Until 2026-10-20 the picture went into the
            # person's own turn with no scan and no marker.
            _image_name = str(data.get("image_name") or "a picture")
            # The gate runs on a worker thread (the transcription is a model
            # call); a ContextVar does not cross a thread, so bind the glass
            # turn context and run the gate through it, as route() is run
            # below — otherwise every row the gate writes lands as "no-turn".
            _gate_ctx = glass.bind_context()
            _admission = await asyncio.get_running_loop().run_in_executor(
                None, lambda: _gate_ctx.run(
                    image_ingress.admit, image_data,
                    source=f"the image button ({_image_name})",
                    source_type="image"))
            if _admission.refused:
                await self._deliver_code_owned_text(
                    ctx, turn_id, user_msg,
                    image_ingress.refusal_text(_admission),
                    source="image_ingress_refused")
                return
            # For the gate to hold what leaves after it, and a write's card to name.
            ctx.conversation.ingress_tracker.record_read_from_outside(
                "picture", _image_name)

        ctx.conversation.with_a_picture = bool(image_data)

        # Try keyword/semantic/cache fast paths first (P0-P2)
        # These are non-streaming and return complete results
        route_start = time.monotonic()
        # decide_only: fast paths still return final text; LLM paths return just
        # the route decision so the answer is generated ONCE (streamed below),
        # not twice (the router's chat() pass was redundant for the WS path).
        #
        # single-gate review: route() is offloaded to a worker thread and given the web review
        # bridge. The fast/offer-accept path EXECUTES tools inside route() (a
        # staged "yes" runs the offered command through the registry); running
        # that on the event-loop thread while its gate bridged back to the async
        # card would DEADLOCK the loop (the observed offer/deny loop's home).
        # Offloaded, the registry's gate calls the bridge from the worker thread,
        # which schedules the card on the free loop — no deadlock. A server-level
        # lock serializes route() across connections (the loop thread used to do
        # that implicitly); lazily created here so it binds to this loop.
        loop = asyncio.get_running_loop()
        if self._route_lock is None:
            self._route_lock = asyncio.Lock()
        _route_review_cb = self._make_web_review_callback(ctx, turn_id, loop)
        # The router is shared by every connection and by the desktop bus, so
        # the turn names the conversation it belongs to. The binding is held
        # only while route() runs, under the same lock that serializes route()
        # across connections; everything the turn writes back afterwards names
        # the conversation explicitly instead, because by then another
        # connection may already be bound.
        # The lock is released when the route WORKER finishes, not when this
        # turn stops waiting for it. The worker is a thread: a turn cancelled at
        # a conversation boundary, or abandoned at the server's deadline, stops
        # waiting while route() runs on, and releasing the lock then let the
        # next route run beside it on the shared router.
        # The wait for the lock is bounded and named: behind another turn's
        # tool work, by that work's own limit; otherwise by this turn's own
        # deadline, which the route below continues from.
        _charged = await self._acquire_route_lock_within_deadline(ctx, turn_id)
        if _charged is None:
            return
        self._route_holder = (ctx, ctx.turn_work)
        _route_future = None
        try:
            # A ContextVar does not cross a thread, so route() ran with no turn
            # bound and every row it wrote — every routing verdict, every
            # decision it made on the way — landed as "no-turn" and could not be
            # joined to the turn that caused it. Bind the context here and run
            # the callable through it (REC-17).
            _route_ctx = glass.bind_context()
            if ctx.turn_work is not None:
                _route_ctx.run(turn_work.bind_wait_budget, turn_work.TurnBudget(
                    ctx.turn_work, max(0.0, SERVER_ROUTE_DEADLINE_S - _charged)))
            _route_conversation = ctx.conversation
            # The person's word for a web search on this turn is the router's
            # reading, held per thread, so it is read in the route worker's own
            # thread the moment route() returns and carried with this turn to
            # the stream. A turn abandoned at the deadline keeps its own cell.
            # The route itself is still handed to the worker right here, in
            # this function: the installed gates read the turn acknowledgement
            # as sent above this hand-off (tests/installed/_shape_detectors.py).
            _route_search_ask: list = [None]

            def _keep_the_word(routed):
                _read = getattr(self._router, "turn_search_ask", None)
                _route_search_ask[0] = _read() if callable(_read) else None
                return routed

            _route_future = loop.run_in_executor(
                None,
                lambda: _keep_the_word(_route_ctx.run(
                    self._router.route,
                    user_msg, decide_only=True,
                    conversation=_route_conversation,
                    review_callback=_route_review_cb,
                )),
            )
            ctx.route_worker = _route_future
            try:
                result = await self._await_route_within_deadline(
                    ctx, _route_future, turn_id=turn_id, charged=_charged)
            except WaitEnded as ended:
                # Keep the route's established error code while its owner
                # unwinds the lock and the outer surface records the ending.
                if ended.timed_out:
                    ended.route_error_code = (
                        "tool_timeout" if ended.bound_s is not None else "route_timeout")
                raise
            except _WorkPastItsLimit as past:
                # The tool's own limit passed with its work unfinished. The
                # person is told that tool's failure, never that the assistant
                # stopped; the worker runs on, as at the deadline below.
                _detail = {"iface": "web", "tool": past.mark.tool,
                           "part": past.mark.part, "bound_s": past.mark.bound_s,
                           "grace_s": _WORK_GRACE_S}
                glass.emit("route", "work_past_its_limit", detail=_detail)
                glass.emit("delivery", "timeout", detail={
                    **_detail,
                    "abandoned": "the routing thread runs on; its result is "
                                 "discarded",
                })
                logger.warning(
                    "%s's %s ran past its own %.0fs limit for client=%s; ending "
                    "the turn as that tool's failure and abandoning the "
                    "routing thread.", past.mark.tool, past.mark.part,
                    past.mark.bound_s, ctx.client_id)
                await ctx.ws.send_json(_make_error(
                    "tool_timeout", _work_past_its_limit_words(past.mark)))
                return
            except TimeoutError:
                # The server has now spent longer routing than it allows itself,
                # and the browser's own failsafe is still ahead of us. Say so and
                # end the turn: a truthful stop is worth more to the person
                # waiting than an answer that arrives after the socket is gone.
                glass.emit("route", "deadline_exceeded", detail={
                    "iface": "web",
                    "deadline_s": SERVER_ROUTE_DEADLINE_S,
                })
                # The turn ends HERE, and the record says so in the vocabulary
                # every other ending uses. Without this the turn would still
                # terminate — glass.turn() synthesizes an ending for a block that
                # simply returns — but it would read "unreported", which is the
                # word for an ending nobody accounted for. This one is accounted
                # for: the deadline fired.
                glass.emit("delivery", "timeout", detail={
                    "iface": "web",
                    "deadline_s": SERVER_ROUTE_DEADLINE_S,
                    "abandoned": "the routing thread runs on; its result is "
                                 "discarded",
                })
                logger.warning(
                    "Routing exceeded the %.1fs server deadline for client=%s; "
                    "ending the turn and abandoning the routing thread.",
                    SERVER_ROUTE_DEADLINE_S, ctx.client_id,
                )
                await ctx.ws.send_json(_make_error("route_timeout", TIME_LIMIT_WORDS))
                return
        finally:
            if _route_future is not None and not _route_future.done():
                _route_future.add_done_callback(self._release_route_lock)
            else:
                self._route_holder = None
                self._route_lock.release()

        if turn_ended():
            raise TurnStopped(result.tool_results)
        # THE SYSTEM MAP'S PLAIN LINE IS SAID BY CODE (the map's entry claims
        # the turn with code as its answerer): the decision carries the line
        # as its text, and it is delivered as the fast path delivers. Only a
        # system_map decision with no text is the streamer's, which builds
        # the model's grounded prompt from the map's data; streamed with no
        # grounding, the line was answered by the model with no reading.
        _the_maps_own_line = (result.source == "system_map"
                              and result.handled
                              and bool((result.text or "").strip()))
        stop = bound_turn_stop()
        if result.source not in ("llm_tools", "llm_freeform", "system_map") \
                or _the_maps_own_line:
            if isinstance(stop, TurnStop) and stop.finish():
                raise TurnStopped(result.tool_results)
        # M3(i): a prefixed "yes" over a live offer routed the tail through the
        # pipeline; route() set the reminder on the result (web is decide_only, so
        # it is NOT inlined there). Fold it into the DELIVERED text for the
        # non-streamed dispositions so a fast-path tail still carries the reminder.
        _reminder = getattr(result, "reoffer_reminder", None)
        _delivered = (result.text.rstrip() + "\n\n" + _reminder
                      if _reminder and result.text else result.text)

        if result.source in ("cache", "keyword", "semantic", "decomposed",
                              "identity", "memory") or _the_maps_own_line:
            # Fast path — send complete response without streaming
            msg = {
                "type": "response",
                "turn_id": turn_id,
                "content": _delivered,
                "source": result.source,
                "handled": result.handled,
                # Per-turn routing confidence (semantic cosine score); None for
                # deterministic routes that resolved before semantic matching.
                # The turn's own, from its result: the router routes the bus's
                # turns beside this one.
                "confidence": result.route_confidence,
            }
            # Terse fast-path summaries carry the full raw output for the D-2
            # "show full output" expander (e.g. the raw df/lscpu table).
            if getattr(result, "full_output", ""):
                msg["full_output"] = result.full_output
            if result.tool_results:
                msg["tool_calls"] = [
                    {"name": tr.name, "success": tr.success,
                     "summary": for_the_person(tr.content)[:200]}
                    for tr in result.tool_results
                ]
            await ctx.ws.send_json(msg)
            glass.emit("delivery", "reply_sent", detail={"boundary": "response"})
            # ANSWER->DISPATCH LINKAGE (see AnswerLinkage): what the reply was
            # composed from, or an explicit "undeclared" so an uninstrumented
            # path stays visible rather than reading as code-owned.
            _link = getattr(result, "answer_linkage", None)
            if not isinstance(_link, AnswerLinkage):
                _link = None  # see the dbus surface: only a real linkage speaks
            glass.emit("delivery", "final", detail={
                "iface": "web", "text": for_the_person(_delivered),
                "source": result.source,
                "handled": result.handled, "fast_path": True,
                "tool_count": len(result.tool_results),
                "answer_linkage": (_link.as_detail() if _link is not None
                                   else {"kind": "undeclared"})})
            # M8-2 RESULT DELIVERY INVARIANT (fast path): a successful dispatch whose
            # value did not reach the delivered answer is a NAMED, LOUD defect.
            for _tr, _reason in safety.find_unconsumed_dispatches(
                    _delivered, result.tool_results, _link):
                glass.emit("delivery", "dispatch_unconsumed", detail={
                    "tool": _tr.name, "reason": _reason, "iface": "web",
                    "fast_path": True})
                logger.warning(
                    "M8-2: dispatch %s succeeded but its result did not reach the "
                    "delivered answer (%s) — fast path", _tr.name, _reason)
            # The single writer: fast (deterministic) web turns feed the
            # model's buffer — which IS the transcript — so "the model sees
            # what the user sees" holds for EVERY web turn (the "How much RAM?
            # → Can I add any?" fast-path miss). Idempotent against sub-paths
            # that self-appended inside route().
            self._router._append_history(
                user_msg, correct_identity_collision(
                    _delivered, [tr.content for tr in result.tool_results]),
                state=ctx.conversation)
            await self._persist_and_list(ctx)
            return

        # LLM path (P3/P4) — streaming required. system_map belongs to this
        # group and to no other: under decide_only the router returns it as a
        # decision with NO text, exactly as it returns the other two, because
        # the synthesis is meant to happen once in the streaming caller, and
        # _stream_llm_response carries the matching branch that builds its
        # grounded, tool-free prompt from the cached data. It used to fall to
        # the fallback below, which sends the verdict's own text — and a
        # streamed verdict's text is the empty string, so the page rendered
        # nothing (app.js handleResponse draws only on truthy content), no
        # terminal frame arrived, and an assistant message with no content went
        # into the conversation, the transcript and the saved session, which are
        # one list.
        if result.source in ("llm_tools", "llm_freeform", "system_map"):
            await self._stream_llm_response(ctx, turn_id, user_msg,
                                             result, image_data,
                                             search_ask=_route_search_ask[0])
            await self._persist_and_list(ctx)
            return

        # Fallback — send whatever we got. This catches every source outside the
        # fast-path allowlist and the streamed group (direct_answer, explain,
        # current_data_offer, capability_question, safety_decline,
        # file_lifecycle_offer, ip_answer, …), and it delivers real bytes to the
        # user, so it records them like the other two dispositions do. A source
        # whose decide_only verdict carries no text does not belong here.
        if not (_delivered or "").strip():
            # And if one arrives anyway, it is refused rather than sent. An
            # empty response frame renders nothing (app.js handleResponse draws
            # only truthy content), ends no turn on the page, and would record
            # an assistant message with no content. The person is told instead,
            # the log names the source, and the turn's record ends in error, so
            # the next source that reaches here without text fails loudly.
            logger.error(
                "Fallback disposition: source %r produced no text to deliver; "
                "refusing to send an empty response (client=%s)",
                result.source, ctx.client_id)
            glass.emit("delivery", "error", detail={
                "iface": "web", "source": result.source,
                "reason": "the verdict carried no text to deliver"})
            await ctx.ws.send_json(_make_error(
                "empty_response",
                "I worked on that but ended up with nothing to show you — "
                "that is a fault on my side, not your question. Please try "
                "asking again.",
            ))
            return
        await ctx.ws.send_json({
            "type": "response",
            "turn_id": turn_id,
            "content": _delivered,
            "source": result.source,
            "handled": result.handled,
            "confidence": result.route_confidence,
        })
        glass.emit("delivery", "reply_sent", detail={"boundary": "response"})
        # M1: the final bytes delivered to chat are reconstructible from the trace
        # ALONE. This disposition used to leave only a route/turn_start behind — a
        # real answer reached the user and the trace could not say what it was, and
        # the M8-2 result-delivery invariant below never ran for the whole class.
        _fb_link = getattr(result, "answer_linkage", None)
        if not isinstance(_fb_link, AnswerLinkage):
            _fb_link = None  # only a genuine linkage may speak for an answer
        glass.emit("delivery", "final", detail={
            "iface": "web", "text": for_the_person(_delivered),
            "source": result.source,
            "handled": result.handled, "fast_path": False,
            "tool_count": len(result.tool_results),
            "answer_linkage": (_fb_link.as_detail() if _fb_link is not None
                               else {"kind": "undeclared"})})
        # M8-2 RESULT DELIVERY INVARIANT (fallback): a successful dispatch whose
        # value did not reach the delivered answer is a NAMED, LOUD defect here too.
        for _tr, _reason in safety.find_unconsumed_dispatches(
                _delivered, result.tool_results, _fb_link):
            glass.emit("delivery", "dispatch_unconsumed", detail={
                "tool": _tr.name, "reason": _reason, "iface": "web",
                "fast_path": False})
            logger.warning(
                "M8-2: dispatch %s succeeded but its result did not reach the "
                "delivered answer (%s) — fallback path", _tr.name, _reason)
        # The single writer: the fallback (offer-resolution / IP / clarify)
        # web turns too — every web turn records its exchange once (idempotent).
        self._router._append_history(
            user_msg, correct_identity_collision(
                _delivered, [tr.content for tr in result.tool_results]),
            state=ctx.conversation)
        await self._persist_and_list(ctx)

    async def _send_session_list(self, ctx: ConnectionContext) -> None:
        """Push the session list so the sidebar shows every chat (current +
        past), Claude-Code-style. Best-effort; never breaks a turn."""
        try:
            sessions = self._sessions.list_sessions(ctx.source_interface)
        except Exception:
            logger.debug("list_sessions failed", exc_info=True)
            return
        try:
            await ctx.ws.send_json({
                "type": "session_list",
                "sessions": sessions,
                "current_session_id": ctx.current_session_id,
            })
        except Exception:
            logger.debug("session_list send failed", exc_info=True)

    async def _deliver_code_owned_text(self, ctx: ConnectionContext,
                                       turn_id: str, user_msg: str,
                                       text: str, *, source: str) -> None:
        """Deliver a sentence the CODE owns (no model turn) exactly as the fast
        paths deliver theirs: the response frame, the delivery record with a
        code linkage, the history write, the session persist. Used by the image
        gate's refusal, where the turn ends before routing."""
        await ctx.ws.send_json({
            "type": "response",
            "turn_id": turn_id,
            "content": text,
            "source": source,
            "handled": True,
            "confidence": 1.0,
        })
        glass.emit("delivery", "reply_sent", detail={"boundary": "response"})
        glass.emit("delivery", "final", detail={
            "iface": "web", "text": text, "source": source,
            "handled": True, "fast_path": True, "tool_count": 0,
            "answer_linkage": AnswerLinkage(
                kind="code", renderer=source).as_detail()})
        self._router._append_history(user_msg, text, state=ctx.conversation)
        await self._persist_and_list(ctx)

    async def _persist_and_list(self, ctx: ConnectionContext) -> None:
        """Persist the live conversation incrementally (survives a restart and
        appears in the sidebar at once) and push the refreshed list. The first
        persist creates the record, filed under this connection's interface so
        the console's own list carries a console conversation."""
        if ctx.session_history and ctx.current_session_id:
            try:
                self._sessions.save(ctx.current_session_id, ctx.session_history,
                                    source_interface=ctx.source_interface,
                                    ingress=ctx.conversation.ingress_tracker.kept())
            except Exception:
                logger.debug("incremental session persist failed", exc_info=True)
        await self._send_session_list(ctx)

    async def _handle_list_sessions(self, ctx: ConnectionContext,
                                    data: dict[str, Any]) -> None:
        """Explicit client request for the session list."""
        await self._send_session_list(ctx)

    async def _run_frontier_escalate(self, ctx: ConnectionContext,
                                     data: dict[str, Any]) -> None:
        """A frontier request off the receive loop, in the turn's slot
        (_dispatch_loop). Detached as a turn is, it owns its errors as the
        loop does for an inline handler: a page that went away ends it
        quietly, anything else is logged and the page told; a door that ends
        the conversation cancels it, and the cancellation propagates."""
        try:
            await self._handle_frontier_escalate(ctx, data)
        except _CLIENT_GONE:
            logger.debug("Client %s disconnected mid-escalation; "
                         "escalation abandoned.", ctx.client_id)
        except Exception:
            logger.exception("Frontier escalation failed for client=%s",
                             ctx.client_id)
            try:
                await ctx.ws.send_json(_make_error(
                    "internal_error",
                    "An internal error occurred processing your request."
                ))
            except _CLIENT_GONE:
                pass

    async def _handle_frontier_escalate(self, ctx: ConnectionContext,
                                         data: dict[str, Any]) -> None:
        """Phone-a-friend: the user invoked 'Ask my frontier model' in the web UI
        (the GUI affordance half of decision #4, parity with the CLI ask-frontier).

        This is the genuine initial human-authorized hop: show-before-send consent
        (the user sees the exact outbound content + provider, must approve), then
        escalate(user_consented=True) — NOT egress-scanned, since the human just
        reviewed it. The escalate() runs in a worker thread (consent modal + provider
        HTTP are blocking) so the event loop is never blocked. Fail-safe: no manager /
        no provider / declined / error all return a clean message, nothing sent.
        """
        content = (data.get("content") or "").strip()
        if not content:
            await ctx.ws.send_json(_make_error(
                "empty_message", "Nothing to send to the frontier model."))
            return
        manager = getattr(self._router, "_escalation", None) if self._router else None
        if manager is None:
            # No escalation step was built (the daemon logs why at its start).
            # That is not the same as no provider configured, and a person told
            # to add one is sent to fix the wrong thing, so the page is told
            # what the command line is told. Until 2026-09-22 both cases read
            # "No frontier model is configured".
            await ctx.ws.send_json({
                "type": "frontier_response", "sent": False, "answered": False,
                "content": "Phone-a-friend is not available (no escalation manager).",
            })
            return
        # A send the setting forbids (escalation.mode = never) is answered
        # here, before the dialog: asking the person to approve it first would
        # describe an act that cannot run.
        refused = manager.refusal()
        if refused is not None:
            await ctx.ws.send_json({
                "type": "frontier_response", "sent": False, "answered": False,
                "content": refused,
            })
            return
        if manager._primary_provider_name() is None:
            await ctx.ws.send_json({
                "type": "frontier_response", "sent": False, "answered": False,
                "content": ("No frontier model is configured. Add a provider to "
                            "~/.config/intergen/ (the human-only config)."),
            })
            return
        provider = manager._primary_provider_name()

        def _run():
            from intergen.consent_modal import prompt_send_consent, refusal_sentence
            from intergen.interfaces.types import (
                EscalationNotSent, Message, MessageRole)
            # The page is told which refusal it was: the person's Cancel, or no
            # way to show the content at all, in which case nobody was asked.
            # The dialog is handed the frame's stop (below), so a door that
            # ends the frame withdraws a dialog still open.
            consent: list = []
            if not prompt_send_consent(content, provider,
                                       reason="you asked to reach your frontier model",
                                       outcome=consent, should_stop=_stop.is_set):
                return (False, refusal_sentence(consent))
            resp = manager.escalate(
                [Message(role=MessageRole.USER, content=content)],
                reason="user-invoked phone-a-friend (web)", user_consented=True,
            )
            if isinstance(resp, EscalationNotSent):
                # Nothing reached the frontier model: the manager caught the
                # failure and said so in its own words. The page is told it was
                # not sent, no provider is named beside it, and the sentence is
                # not stored in the conversation as though the assistant had
                # said it. Until 2026-09-22 all three went the other way.
                return (False, resp.text)
            return (True, resp.text)

        loop = asyncio.get_event_loop()
        # THE FRAME'S STOP, bound as a turn binds its own (_run_turn). The
        # worker thread runs under a copy of this context, so the escalation
        # reads it and hands it to the provider through the cloud-provider
        # contract (escalation.py); the consent dialog is handed it directly
        # (_run). It is set in the finally however the frame ends: a door
        # that ends the conversation cancels this frame (it runs in the
        # turn's slot), a consent dialog still open is withdrawn, and the
        # call stops within one item, its answer never reaching the
        # conversation the door left.
        _stop = threading.Event()
        _stop_token = bind_turn_stop(_stop)
        try:
            # Bind the turn across the thread hop, so the consent prompt and
            # the escalation itself are joinable to the turn that asked for
            # them.
            _esc_ctx = glass.bind_context()
            try:
                sent, text = await loop.run_in_executor(
                    None, lambda: _esc_ctx.run(_run))
            except Exception as exc:  # noqa: BLE001 — never crash the socket on escalation
                logger.error("frontier_escalate failed: %s",
                             type(exc).__name__)
                sent, text = (False,
                              f"Escalation failed: {type(exc).__name__}")
        finally:
            _stop.set()
            unbind_turn_stop(_stop_token)
        # A send the provider answered with no text is not an answer: the
        # command line has treated it that way since 2026-09-22 (exit 2, nothing
        # kept for `intergen last`), and this surface now does the same — the
        # page is told the model returned nothing, and no empty assistant turn
        # goes into the conversation the next turn is built from. It WAS sent,
        # so the frame still says sent and names the provider.
        answered = sent and bool((text or "").strip())
        if sent and not answered:
            text = (f"Your frontier model ({provider}) returned no answer — "
                    "nothing was added to the conversation.")
        await ctx.ws.send_json({
            "type": "frontier_response", "sent": sent, "answered": answered,
            "content": text, "provider": provider if sent else None,
        })
        if answered:
            ctx.session_history.append(
                Message(role=MessageRole.ASSISTANT, content=text))

    async def _handle_gate_decision(self, ctx: ConnectionContext,
                                     data: dict[str, Any]) -> None:
        """Handle a provenance gate decision from the client.

        The client responds to a gate_prompt with allow, allow_conversation,
        or deny. This handler signals the awaiting streaming coroutine
        via the gate_future on the connection context.
        """
        tool_call_id = data.get("tool_call_id", "")
        decision = data.get("decision", "deny")

        if not tool_call_id:
            await ctx.ws.send_json(_make_error(
                "missing_field",
                "gate_decision requires tool_call_id."
            ))
            return

        valid_decisions = ("allow", "allow_conversation", "deny")
        if decision not in valid_decisions:
            await ctx.ws.send_json(_make_error(
                "invalid_decision",
                f"Invalid gate decision: {decision}. "
                f"Must be: {', '.join(valid_decisions)}."
            ))
            return

        logger.info("Gate decision for %s: %s (client=%s)",
                     tool_call_id, decision, ctx.client_id)

        # Signal the coroutine waiting on THIS card and no other. The id the
        # frame carries is the card the person pressed; resolving any other
        # card's waiter would apply their decision to an action they never saw,
        # and would leave the card they did answer waiting for its own.
        future = ctx.open_gates.get(tool_call_id)
        if future is not None and not future.done():
            future.set_result(decision)
            return

        # No card of that id is awaiting a decision: a stale click from a card
        # already resolved, or a replayed frame. A gate_resolved frame here
        # would be untrue twice over — both clients clear the card they are
        # showing on any gate_resolved (web/app.js handleGateResolved,
        # console/shell.py) and the console prints the decision as made — so the
        # frame says what actually happened instead.
        await ctx.ws.send_json(_make_error(
            "no_open_gate",
            f"No review card is awaiting a decision under tool_call_id "
            f"{tool_call_id}. Nothing was authorised."
        ))

    async def _handle_switch_model(self, ctx: ConnectionContext,
                                    data: dict[str, Any]) -> None:
        """Request model tier change (small/medium/large).

        Stores the preference on the connection context. An actual model
        switch requires reloading a different GGUF in llama-server, which
        takes tens of seconds. The preference is stored so subsequent
        requests use the intended tier; the model_manager can trigger a
        reload when the model is available.
        """
        tier = data.get("tier", "medium")
        valid = {"small", "medium", "large"}
        if tier not in valid:
            await ctx.ws.send_json(_make_error(
                "invalid_model_tier",
                f"Unknown model tier: {tier}. Must be: {', '.join(sorted(valid))}."
            ))
            return
        ctx.model_tier = tier
        logger.info("Model tier set to %s (client=%s)", tier, ctx.client_id)
        await ctx.ws.send_json({
            "type": "model_changed",
            "tier": tier,
        })

    async def _handle_slash_command(self, ctx: ConnectionContext,
                                     data: dict[str, Any]) -> None:
        """Handle a slash command from the client.

        Routes through the B-006 Slash Command Router when available.
        For now, delegates standard commands directly.
        """
        command = data.get("command", "").strip()
        if not command:
            await ctx.ws.send_json(_make_error(
                "empty_command", "Slash command cannot be empty."
            ))
            return

        cmd_lower = command.lower()

        if cmd_lower == "/new":
            # The same promise as the new_session frame, so the same door. This
            # branch used to clear session_history and send session_created
            # itself: session_history is a property over conversation.history,
            # so that emptied the model buffer and nothing else, and the staged
            # offers, the allow-conversation consent record, the cross-turn
            # ingress watermark, the handed-off set, the transcript and the
            # first-interaction flag all survived into the conversation the
            # person had just been told was new — where a bare "yes" reached
            # back and dispatched the ended conversation's staged command.
            # _handle_new_session is where the ending is written; /new is a
            # second door to it, not a second implementation of it.
            await self._handle_new_session(ctx, data)
        elif cmd_lower == "/clear":
            # The model buffer goes, and every offer staged in it goes with it:
            # an offer the buffer no longer holds would still be taken up by a
            # bare "yes" typed next. The consent decisions and the ingress
            # watermark stay — /clear empties the buffer; /new ends the
            # conversation.
            #
            # A turn still in flight belongs to the buffer being emptied: left
            # running, it wrote its exchange into the emptied buffer and sent
            # its answer into the emptied pane. It is ended first, with its
            # cards, and its route worker given a short while to finish; the
            # commands the person invoked keep running. A worker still running
            # keeps the buffer it was writing into (_buffer_for_next).
            #
            # The relevance index goes too: it is the part of the model's
            # context that reaches back past the buffer, and a cleared exchange
            # it still held came back into the prompt by retrieval.
            await self._end_conversation_work(
                ctx, "the turn this card belonged to was ended by /clear",
                detached_tools=False)
            self._buffer_for_next(ctx)
            ctx.session_history.clear()
            ctx.conversation.clear_offers()
            if ctx.conversation.turn_index is not None:
                ctx.conversation.turn_index.clear()
            await ctx.ws.send_json({"type": "buffer_cleared"})
        elif cmd_lower in ("/health", "/status"):
            await self._handle_request_health(ctx, {})
        elif cmd_lower == "/governance":
            await self._handle_request_governance(ctx, {})
        elif cmd_lower == "/metrics":
            await self._handle_request_metrics(ctx, {})
        elif cmd_lower == "/tier":
            await ctx.ws.send_json({
                "type": "tier_status",
                "tier": (self._governance.health_snapshot()
                         if self._governance else "unavailable"),
            })
        elif cmd_lower == "/screenshot":
            # The button and the typed command are both a direct human request,
            # so this runs the REGISTERED tool rather than a private capture
            # path: governance and the audit record meet it where they meet
            # every other tool call. It raises no review card. The capture goes
            # through the platform's screenshot dialog, which the compositor
            # draws and no other process can answer, and the person choosing
            # what to capture there and pressing its button is the one consent
            # a screenshot asks for.
            self._spawn_tool_task(ctx, "take_screenshot", {}, raise_card=False)
        elif cmd_lower == "/file":
            await self._handle_file_command(ctx, data)
        else:
            # Unknown command — let the client know
            await ctx.ws.send_json(_make_error(
                "unknown_command",
                f"Unknown slash command: {command}"
            ))

    async def _handle_file_command(self, ctx: ConnectionContext,
                                    data: dict[str, Any]) -> None:
        """Load a file into the conversation buffer.

        Two routes, deliberately distinct:

        - ``content`` present — the human picked the file in their own browser's
          chooser and the bytes came with the request. Nothing on this machine
          is read, so there is no ingress read to gate; the content is the
          user's own message content.
        - ``path`` present — the user named a path for the ASSISTANT to read.
          That is an ingress read of this machine, so it goes through the
          registered ``read_file`` tool and its gate. Never open the path here:
          a private read would bypass the provenance gate that exists precisely
          because file bodies can carry injection bytes.
        """
        content = data.get("content")
        if content is not None:
            filename = str(data.get("filename") or "file").strip() or "file"
            text = str(content)
            ctx.session_history.append(
                Message(role=MessageRole.USER,
                        content=f"[file: {filename}]\n{text}")
            )
            # For the gate to hold what leaves after it, and a write's card to name.
            ctx.conversation.ingress_tracker.record_read_from_outside(
                "file", filename)
            await ctx.ws.send_json({
                "type": "file_loaded",
                "filename": filename,
                "chars": len(text),
            })
            return

        path = str(data.get("path") or "").strip()
        if not path:
            await ctx.ws.send_json(_make_error(
                "missing_field",
                "/file requires a chosen file or a path.",
            ))
            return
        self._spawn_tool_task(ctx, "read_file", {"path": path})

    def _spawn_tool_task(self, ctx: ConnectionContext, tool_name: str,
                          arguments: dict[str, Any], *,
                          raise_card: bool = True) -> None:
        """Run a user-invoked tool OFF the receive loop.

        This is the F2 deny-hang discipline the chat turn already follows, and
        it applies here for the same reason: the tool may pause on an
        interactive gate, and anything awaited inline in _dispatch_loop blocks
        that loop from reading the very gate_decision that would release it —
        the card renders, the user clicks, and the click is never read. Detached
        like a turn, the task owns its own error reporting so the client always
        gets a terminal line.
        """
        task = asyncio.create_task(
            self._run_user_invoked_tool(ctx, tool_name, arguments,
                                        raise_card=raise_card))
        ctx.tool_tasks.add(task)
        task.add_done_callback(ctx.tool_tasks.discard)

    async def _run_user_invoked_tool(self, ctx: ConnectionContext,
                                      tool_name: str,
                                      arguments: dict[str, Any], *,
                                      raise_card: bool = True) -> None:
        """Run a tool the user invoked directly, through the ordinary gate.

        Provenance is USER_DIRECT — the user pressed the button or typed the
        command, which is the literal definition of the label. The gate still
        runs: USER_DIRECT states WHO asked, never that the action is free.

        ``raise_card=False`` is for a command whose consent is given somewhere
        no other process can answer for the person — /screenshot, whose
        capture goes through the platform's screenshot dialog. No review card
        is raised for it; governance's non-overridable refusals still apply,
        and the registry still dispatches and audits the call.

        Result handling matches the streaming path's contract — a
        ``tool_executed`` line carrying the structured summary, the full payload
        for the expander — so a user-invoked tool renders identically to one the
        model called, and the output joins the history the model reads next turn.
        """
        if not self._tools:
            await ctx.ws.send_json(_make_error(
                "tool_unavailable",
                f"No tool registry is available to run {tool_name}.",
            ))
            return
        if self._tools.get_tool(tool_name) is None:
            await ctx.ws.send_json(_make_error(
                "tool_unavailable",
                f"Tool not registered: {tool_name}",
            ))
            return

        from intergen.interfaces.provenance import Provenance

        call = ToolCall(
            name=tool_name,
            arguments=dict(arguments),
            call_id=uuid.uuid4().hex[:12],
            source_of_request=Provenance.USER_DIRECT,
        )
        turn_id = uuid.uuid4().hex[:12]

        await ctx.ws.send_json({
            "type": "tool_ack",
            "tool_name": tool_name,
            "tool_call_id": call.call_id,
        })

        if raise_card:
            # A CALL THE REGISTRY WILL REFUSE RAISES NO CARD. The card below is
            # this path's own consent, raised before the registry dispatches,
            # so the registry's refusals before its card are asked first: a
            # call it refuses is never put to the person for approval, and the
            # person is told the refusal in the registry's own words, the
            # result its dispatch returns for the same call. The dispatch
            # below asks again, so a refusal that comes true while the card is
            # open still refuses there.
            _check_ctx = glass.bind_context()
            # What an install brings is read once, before the card, off the
            # page's loop: the dispatch below hands on the list the card shows.
            from intergen.tool_registry import with_install_plan
            call = await asyncio.get_running_loop().run_in_executor(
                None, lambda: _check_ctx.run(with_install_plan, call))
            refused = await asyncio.get_running_loop().run_in_executor(
                None,
                lambda: _check_ctx.run(
                    self._tools.refusal_before_review,
                    call,
                    ingress_tracker=ctx.conversation.ingress_tracker,
                    count_call=False,
                ),
            )
            if refused is not None:
                await self._report_user_invoked_result(ctx, call, refused)
                return
            verdict = await self._evaluate_tool_with_gate(ctx, turn_id, call,
                                                          precise=True)
        elif self._governance_hard_deny(call):
            logger.error(
                "Gate: non-overridable block — refusing %s", tool_name)
            verdict = "refused_outright"
        else:
            verdict = "approved"
        if verdict != "approved":
            # Not running is a real outcome, reported as what it was: the
            # person's Deny, a card nobody answered, or a refusal no card
            # offered. The optimistic "working on it" line is never left
            # standing over it.
            because = _NOT_RUN_BECAUSE.get(
                verdict, "its review did not approve it")
            await ctx.ws.send_json({
                "type": "tool_executed",
                "tool_name": tool_name,
                "success": False,
                "summary": f"{tool_name} was not run — {because}.",
            })
            return

        loop = asyncio.get_running_loop()
        # Bind the turn across the thread hop: a tool execution's rows, including
        # its gate decision, belong to the turn that invoked it.
        _tool_ctx = glass.bind_context()
        from intergen.tool_registry import CallOrigin
        try:
            # The person pressed the button or typed the command: the call is
            # the code's, built from their own action.
            tr = await loop.run_in_executor(
                None,
                lambda: _tool_ctx.run(
                    self._tools.execute,
                    call,
                    ingress_tracker=ctx.conversation.ingress_tracker,
                    trust_state=ctx.conversation.trust_state,
                    review_callback=self._make_web_review_callback(
                        ctx, turn_id, loop),
                    origin=CallOrigin.CODE,
                ),
            )
        except Exception as exc:                      # noqa: BLE001
            logger.exception("User-invoked tool %s failed", tool_name)
            await ctx.ws.send_json({
                "type": "tool_executed",
                "tool_name": tool_name,
                "success": False,
                "summary": f"{tool_name} failed: {exc}",
            })
            return
        ctx.conversation.record_execution(tr, call)
        await self._report_user_invoked_result(ctx, call, tr)

    async def _report_user_invoked_result(self, ctx: ConnectionContext,
                                          call: ToolCall,
                                          tr: ToolResult) -> None:
        """Tell the page what a user-invoked call came to, and keep it.

        One report for a result the registry's dispatch returned and for a
        refusal the registry made before the card, so the person reads the
        same words for the same refusal on either path. A dispatched result
        is recorded first (record_execution) by the function that called the
        registry's execute, as every place an execute result comes back is;
        a refusal before the card reached no dispatch, so it is told and not
        recorded, as this path's other outcomes that reach no dispatch (a
        Deny, a block that no review can override, a failure to dispatch)
        are.
        """
        shown = for_the_person(tr.content or "")
        summary = tr.model_summary or shown[:256]
        payload: dict[str, Any] = {
            "type": "tool_executed",
            "tool_name": tr.name,
            "success": tr.success,
            "summary": summary,
        }
        full = tr.content or ""
        if tr.model_summary is not None or len(shown) > len(summary):
            payload["full_output"] = shown
        await ctx.ws.send_json(payload)

        if tr.success and full:
            ctx.session_history.append(
                Message(role=MessageRole.USER,
                        content=f"[{call.name} result]\n{full}")
            )

    async def _handle_switch_session(self, ctx: ConnectionContext,
                                      data: dict[str, Any]) -> None:
        """Switch to a different conversation session."""
        session_id = data.get("session_id", "")
        if not session_id:
            await ctx.ws.send_json(_make_error(
                "missing_field",
                "switch_session requires session_id."
            ))
            return

        try:
            SessionManager._validate_session_id(session_id)
        except ValueError:
            await ctx.ws.send_json(_make_error(
                "invalid_session_id",
                f"Invalid session_id: {session_id}"
            ))
            return

        # The conversation being left ends here as surely as /new ends one, so
        # its cards and its detached work stop here too, and before any of the
        # switch is carried out. A switch that left them alive let a decision
        # taken in the session switched TO authorise an action belonging to the
        # session switched FROM.
        await self._end_conversation_work(
            ctx, "the conversation this card belonged to was left")
        if ctx.session_history:
            try:
                self._sessions.save(
                    ctx.current_session_id,
                    ctx.session_history,
                    source_interface=ctx.source_interface,
                    ingress=ctx.conversation.ingress_tracker.kept(),
                )
            except Exception:
                logger.debug("Failed to persist session on switch",
                             exc_info=True)

        ctx.current_session_id = session_id
        # The conversation the person is leaving ends here: its consent
        # decisions, its ingress watermark, its staged offers and its model
        # buffer belong to it and must not follow them into the next one. The
        # transcript of the conversation they are switching TO is loaded back
        # in afterwards, so the pane and the model's prompt are the same list.
        if self._router is not None and hasattr(
                self._router, "reset_conversation_state"):
            self._router.reset_conversation_state(
                self._conversation_for_next(ctx))
        loaded = self._sessions.load(session_id)
        ctx.session_history = (loaded.get("messages")
                               if loaded and loaded.get("messages") else [])
        if ctx.session_history:
            # Its messages come back before the model, and with them what was
            # read from outside in it: the gate and a write's card go on from it.
            ctx.conversation.ingress_tracker.take_up(loaded.get("ingress"))

        logger.info("Session switched to %s (client=%s, history=%d msgs)",
                     session_id, ctx.client_id,
                     len(ctx.session_history))
        # Ship the loaded transcript WITH the switch. A message_count alone tells
        # the client how much history exists but gives it nothing to render, so
        # the user sees an empty pane for a session that demonstrably has
        # content — the count and the view disagree, which is the silent-failure
        # shape. One payload keeps the count and the rendered messages derived
        # from the same load, so they cannot drift.
        await ctx.ws.send_json({
            "type": "session_switched",
            "session_id": session_id,
            "message_count": len(ctx.session_history),
            "messages": _history_wire_format(ctx.session_history),
        })
        await self._send_session_list(ctx)

    async def _end_conversation_work(self, ctx: ConnectionContext,
                                      reason: str, *,
                                      detached_tools: bool = True,
                                      ) -> tuple[int, int]:
        """Deny every review card still open and cancel the work the ending
        conversation detached. Returns (cards denied, tasks cancelled).

        /clear ends the turn in flight and its cards, and leaves the commands
        the person invoked (detached_tools=False): it empties the buffer, it
        does not end the conversation. Last, the ended turn's route worker is
        given _ROUTE_SETTLE_S to finish (_settle_route_worker).

        The conversation's own state lives on the conversation object and
        reset_conversation_state ends it. The cards on screen and the detached
        tools do NOT live there — they live on the CONNECTION, which survives the
        transition, so ending the conversation left both running. A card raised
        before the boundary stayed open after it and an Approve typed in the new
        conversation still resolved it: consent given for an action the person had
        already walked away from, executed in a conversation that never asked.

        Three steps, in this order. First, with no await anywhere among them,
        each card leaves open_gates, its reason is recorded and its waiter is
        resolved deny, so there is no point at which a decision frame could
        still find it. Then each of those cards' resolution frames is sent from
        HERE, carrying the reason, which is the frame both clients act on.
        Only then is the detached work cancelled. The frame cannot be left to
        the card's own waiter: a card a user-invoked tool raised (/file) runs
        inside that tool's task, one of the tasks cancelled below, and a
        cancelled waiter never reaches its send — the page was left with a live
        card and the reason was never delivered. A waiter that does run on finds
        its reason recorded and sends nothing more. The cancel is in a finally,
        so a send that fails cannot leave the work running.
        """
        ended: list[str] = []
        for tool_call_id, future in list(ctx.open_gates.items()):
            ctx.open_gates.pop(tool_call_id, None)
            ctx.gate_stops.pop(tool_call_id, None)
            if future.done():
                continue
            ctx.gate_end_reasons[tool_call_id] = reason
            future.set_result("deny")
            ended.append(tool_call_id)

        cancelled = 0
        try:
            for tool_call_id in ended:
                await ctx.ws.send_json({
                    "type": "gate_resolved",
                    "tool_call_id": tool_call_id,
                    "decision": "deny",
                    "reason": reason,
                })
        finally:
            if detached_tools:
                for task in list(ctx.tool_tasks):
                    if not task.done():
                        task.cancel()
                        cancelled += 1
            if ctx.turn_task is not None and not ctx.turn_task.done():
                ctx.turn_task.cancel()
                cancelled += 1

        if ended or cancelled:
            logger.info(
                "Conversation boundary (%s): denied %d pending card(s), "
                "cancelled %d detached task(s) (client=%s, session=%s)",
                reason, len(ended), cancelled, ctx.client_id,
                ctx.current_session_id)
        await self._settle_route_worker(ctx)
        return len(ended), cancelled

    async def _settle_route_worker(self, ctx: ConnectionContext) -> bool:
        """Give the ended turn's route worker _ROUTE_SETTLE_S to finish.

        Cancelling a turn stops its task, not its route() thread, and that
        thread writes its exchange into the conversation it was given. A
        worker that finishes here has written before the boundary empties the
        conversation, so its exchange goes with the rest. True when no worker
        is running; a worker still running is fenced off by the caller
        (_conversation_for_next, or /clear's own fence).
        """
        worker = ctx.route_worker
        if worker is None or worker.done():
            return True
        await asyncio.wait({worker}, timeout=_ROUTE_SETTLE_S)
        if worker.done():
            return True
        logger.warning(
            "Conversation boundary: the ended turn's route worker is still "
            "running after %.1fs; it is fenced off from the conversation that "
            "follows (client=%s)", _ROUTE_SETTLE_S, ctx.client_id)
        return False

    def _release_route_lock(self, worker: "asyncio.Future") -> None:
        """Release the route lock once a worker its turn stopped waiting for
        has finished, reading its outcome so an error it raised after its turn
        was gone is logged rather than lost."""
        if not worker.cancelled() and worker.exception() is not None:
            logger.warning("A route worker whose turn had ended raised: %r",
                           worker.exception())
        self._route_holder = None
        self._route_lock.release()

    def _buffer_for_next(self, ctx: ConnectionContext) -> None:
        """/clear's fence for a route worker still running after the wait.

        /clear keeps the conversation — its consent decisions, its watermark,
        its transcript — so the connection cannot simply take a new one. It
        takes a copy instead, with its own buffer, transcript list and
        relevance index, and the worker keeps the object it was given: what it
        writes when it finishes lands in the buffer that was cleared.
        """
        worker = ctx.route_worker
        if worker is None or worker.done():
            return
        conv = ctx.conversation
        fresh = copy.copy(conv)
        fresh.history = list(conv.history)
        fresh.transcript = list(conv.transcript)
        fresh.turn_index = (
            self._router.new_conversation().turn_index
            if self._router is not None
            and hasattr(self._router, "new_conversation") else None)
        ctx.conversation = fresh

    def _conversation_for_next(self, ctx: ConnectionContext) -> ConversationState:
        """The conversation object the next conversation starts in.

        The connection's own, to be reset in place, as everywhere else. The one
        exception is a route worker of the ended turn that is still running
        after the boundary waited for it: it holds the object it was given and
        will write its exchange into it when it finishes, so it keeps that
        object and the connection takes a new one. Its late write then lands in
        the conversation that ended, which nothing reads any more, instead of
        in the one that follows.
        """
        worker = ctx.route_worker
        if worker is not None and not worker.done():
            ctx.conversation = (self._router.new_conversation()
                                if self._router is not None
                                and hasattr(self._router, "new_conversation")
                                else new_conversation_state())
        return ctx.conversation

    async def _handle_new_session(self, ctx: ConnectionContext,
                                    data: dict[str, Any]) -> None:
        """Start a new empty session.
        Saves the current session to disk, then starts a fresh one.
        """
        # FIRST, before anything else of the transition: the cards and the
        # detached work of the conversation that is ending stop here. Doing it
        # first means no window exists in which the old conversation's consent is
        # still answerable while the new one is being set up.
        await self._end_conversation_work(
            ctx, "the conversation this card belonged to was ended")
        if ctx.session_history:
            try:
                self._sessions.save(
                    ctx.current_session_id,
                    ctx.session_history,
                    category=data.get("category", ""),
                    source_interface=ctx.source_interface,
                    ingress=ctx.conversation.ingress_tracker.kept(),
                )
            except Exception:
                logger.debug("Failed to persist session on new_session",
                             exc_info=True)
        ctx.current_session_id = f"session_{uuid.uuid4().hex[:8]}"
        # The old conversation ENDS. Emptying the pane is not enough: the model
        # buffer, the consent decisions taken in it, the ingress watermark, the
        # offers left awaiting a yes and the turn index all belong to the
        # conversation that just finished, and a "yes" typed in the new one must
        # not be able to reach back into it.
        if self._router is not None and hasattr(
                self._router, "reset_conversation_state"):
            self._router.reset_conversation_state(
                self._conversation_for_next(ctx))
        else:
            ctx.session_history = []
        self._sessions.create(session_id=ctx.current_session_id,
                              source_interface=ctx.source_interface)
        await ctx.ws.send_json({
            "type": "session_created",
            "client_id": ctx.client_id,
            "session_id": ctx.current_session_id,
        })
        await self._send_session_list(ctx)

    async def _handle_request_health(self, ctx: ConnectionContext,
                                      data: dict[str, Any]) -> None:
        """Return a full health report (protocol §8)."""
        report = self._build_health_report()
        await ctx.ws.send_json(report)

    async def _handle_request_governance(self, ctx: ConnectionContext,
                                          data: dict[str, Any]) -> None:
        """Return the governance dashboard data (protocol §9)."""
        report = self._build_governance_report()
        await ctx.ws.send_json(report)

    async def _handle_request_metrics(self, ctx: ConnectionContext,
                                       data: dict[str, Any]) -> None:
        """Return the metrics dashboard data (MTR-001)."""
        data_out: dict[str, Any] = {"type": "metrics_report"}
        if self._metrics:
            data_out.update(self._metrics.get_status())
        if self._governance:
            data_out["governance"] = self._governance.health_snapshot()
        data_out["connections"] = len(self._connections)
        await ctx.ws.send_json(data_out)

    # -- Conversation binding for everything after route() -------------------

    def _bound(self, ctx: ConnectionContext, fn, *args,
               turn: "RouteResult | None" = None, **kwargs):
        """Run ONE router call inside this connection's conversation binding.

        The router is shared by every browser tab and by the desktop bus, and
        the daemon detaches the router's own conversation, so a router method
        that reads conversation state — the model-facing history, the staged
        offers, the relevance index — refuses unless the turn has named the
        conversation it belongs to (ConversationUnbound, fail-closed by
        design). route() names it on the call. Everything after route() —
        building the model prompt, the honesty-screen regenerations, the
        code-offer check — reads the same state and must name the same
        conversation. This is the one place that does it, so a call cannot be
        added after route() without going through the binding.

        The binding is PER THREAD (router._conversation_scope), which is what
        keeps an abandoned turn on a worker thread from writing into whichever
        conversation the loop thread binds next. That is also why a binding
        taken on the event loop does not cover a call run in an executor: the
        regenerations run on worker threads and each one calls this from that
        thread, taking its own binding there. The body holds no await, so the
        binding never spans a point where another connection's turn could run
        on this thread.

        Never relaxed: an unbound access still refuses. The fix is to bind,
        not to give the router a default conversation back.

        After routing, pass the result as ``turn`` so the request's own
        classification and score follow it to this call's thread, even when
        another request of the same conversation has finished meanwhile.
        """
        with self._router.bind_conversation(ctx.conversation):
            if turn is None:
                return fn(*args, **kwargs)
            with self._router.bind_turn(turn):
                return fn(*args, **kwargs)

    # The reason the page gives when the text a screen's regeneration brought
    # back is the model client's own, by the name the client gave it.
    _CLIENT_TEXT_REASONS = {
        "model_server_down": "the model server could not be reached",
        "engine_key_refused": "the model server refused the assistant's key",
        "engine_not_ready": "the model server was not ready",
        "empty_response": "the model gave no answer it could serve",
    }

    def _rewritten_reason(self, ctx: ConnectionContext, head: str,
                          code_owned: "list[str]") -> str:
        """The page's reason for an answer a screen had written again: `head`
        and that it was written again, unless what came back is the model
        client's own message (the name it gave last on `code_owned`). Then the
        reason the answer changed is that message, and the page names it: a
        server-down sentence was told to the person as the answer written
        again."""
        if self._bound(ctx, self._router._client_text_in_hand, code_owned):
            why = self._CLIENT_TEXT_REASONS.get(
                code_owned[-1], "the model client answered with its own message")
            return f"{head}, and when it was written again {why}, so that " \
                   "message replaced it"
        return f"{head}, so it was written again"

    # -- Streaming LLM response ---------------------------------------------

    def _record_memory_turn(self, ctx: ConnectionContext, delivered: str,
                            tool_results: "list[ToolResult]") -> None:
        """Count a turn this server answered in the connection's own
        conversation's memory session.

        The router counts a turn it completes itself (ConversationRouter._record),
        but a turn the model answers here is routed with decide_only, and the
        router returns only its decision for it: it is generated and delivered
        by _stream_llm_response, and nothing counted it, so a conversation the
        model answered was summarised at its end as if it had not taken those
        turns. It is counted here, once, as _record counts one: the delivered
        text, the tools that ran, and the session of THIS connection's
        conversation, never the session another conversation started last.

        A count the store refuses is reported by the session's name and does
        not break the turn, whose answer has already been delivered.
        """
        memory = self._memory
        if memory is None:
            return
        conv = ctx.conversation
        try:
            if conv.memory_session_id is None:
                conv.memory_session_id = memory.start_session()
            tool_names = [tr.name for tr in tool_results]
            memory.record_turn(delivered, tool_names or None,
                               session_id=conv.memory_session_id)
        except Exception as e:  # noqa: BLE001 — reported, the turn is delivered
            logger.error("The turn could not be counted in the memory session "
                         "%s: %s", conv.memory_session_id, e)

    @staticmethod
    def _carry_unconsumed_results(text: str, tool_results: "list[ToolResult]",
                                  linkage: "AnswerLinkage | None", *,
                                  source: str, turn_id: str,
                                  kept_answer_reasons: "list[str]",
                                  substituted_only: bool = False) -> str:
        """The streamed answer `text` after the result-delivery check
        (safety.find_unconsumed_dispatches) over it and `linkage`, what it was
        composed from (None: not yet known, so nothing is read as
        substituted). Each successful dispatch whose value did not reach the
        text is a glass row and a loud log line; where the value is genuinely
        missing the tool's own output is carried into the text
        (safety.carry_result_into_answer) and `kept_answer_reasons` says how.
        With `substituted_only`, for a text whose shape was read already, only
        whether it was composed from the dispatch is read."""
        for tr, reason in safety.find_unconsumed_dispatches(
                text, tool_results, linkage):
            if substituted_only and reason != "substituted":
                continue
            carried = safety.carry_result_into_answer(text, tr, reason)
            glass.emit("delivery", "dispatch_unconsumed", detail={
                "tool": tr.name, "reason": reason, "source": source,
                "repaired": carried is not None})
            if carried is None:
                logger.warning(
                    "M8-2: dispatch %s succeeded and the delivered answer is wrong "
                    "about it (%s) — not rewritten, see the glass row, turn %s",
                    tr.name, reason, turn_id)
                continue
            logger.warning(
                "M8-2: dispatch %s succeeded but its result did not reach the "
                "delivered answer (%s) — carried the result into the answer, "
                "turn %s", tr.name, reason, turn_id)
            # The carry keeps a lesson's instructions below the result, and
            # replaces a denial or an empty answer with it.
            kept = reason == "explain_instead_of_result" and text.strip()
            kept_answer_reasons.append(
                "the answer left out the result of the command that ran, so "
                + ("the result was added to it" if kept
                   else "the result replaced it"))
            text = carried
        return text

    async def _stream_llm_response(self, ctx: ConnectionContext,
                                    turn_id: str, user_msg: str,
                                    route_result: RouteResult,
                                    image_data: str | None = None,
                                    *, search_ask: "Any" = None) -> None:
        """Stream an LLM-generated response token-by-token over WebSocket.

        Uses LLMRouter.stream_with_tools() in a thread to avoid blocking the
        event loop. Each token is sent as a stream_token message. When a
        ToolCall is encountered mid-stream, governance is checked and the
        provenance gate flow is triggered (pause → gate_prompt → await
        gate_decision → execute or deny → resume). After any tool execution,
        the tool result is synthesized via LLMRouter.continue_after_tool_call()
        and streamed as the final response.
        """
        if self._llm is None:
            await ctx.ws.send_json(_make_error(
                "llm_unavailable", "LLM router is not initialized."
            ))
            return

        # M3(i): when a prefixed "yes"/"no" over an offer routed its TAIL here, the
        # model must be prompted with the STRIPPED tail (route() published it on the
        # result) — prompting with "Yes, <tail>" while the offer sits in history
        # stalls the small model. user_msg stays the raw turn for turn_id/history/
        # delivery (what the user typed and saw); only generation uses the tail.
        _gen_input = getattr(route_result, "effective_input", "") or user_msg

        # What the route found for the model came with its decision: the
        # grounding and where it came from, a wiki page's citation and passage,
        # the guards it appends. The request is built from that, never from a
        # second look of this server's own, so it is the request the route
        # would have sent on the bus.
        _handed = getattr(route_result, "handed_on", None)

        # System Map route: build grounded-synthesis messages from TRUE cached
        # system data and offer NO tools (the model reads real data instead of
        # fabricating; no tools means injected log/service text can't escalate).
        # Mirrors the CLI _try_system_map path so both surfaces behave the same.
        if route_result.source == "system_map":
            sysmap_data = _handed.grounding if _handed is not None else None
            if sysmap_data:
                messages = self._bound(
                    ctx, self._router._build_system_map_messages,
                    _gen_input, sysmap_data, turn=route_result)
            else:
                # No data came with the decision — fall back to the
                # no-fabricate freeform prompt rather than inventing state.
                messages = self._bound(ctx, self._router._build_messages,
                                       _gen_input, with_tools=False, turn=route_result)
            tool_schemas = []
        else:
            # Match the system prompt to the route: tool turns keep the
            # provenance directive (~197 tok); conversational turns drop it.
            _with_tools = route_result.source == "llm_tools"
            _grounding = (_handed.grounding if _handed is not None
                          and route_result.source in ("llm_freeform",
                                                      "llm_tools")
                          else None)
            glass.path_note("prompts", grounding=_grounding,
                            grounding_from=(_handed.grounding_kind
                                            if _grounding else None))
            messages = self._bound(
                ctx, self._router._build_messages,
                _gen_input, with_tools=_with_tools, grounding=_grounding, turn=route_result)
            if _handed is not None and _handed.guards:
                self._bound(ctx, self._router._append_guards, messages,
                            _handed.guards,
                            caller=f"web_stream:{route_result.source}", turn=route_result)
            # Offer tools ONLY when the router's eligibility gate decided this
            # turn needs them (source == "llm_tools"). Freeform/conversational
            # turns must match the CLI path and attach NO tools — otherwise the
            # small model spuriously emits a tool call (e.g. run_command for
            # "say hi") that governance then denies, dead-ending the reply.
            # Empty schemas → stream_with_tools() falls through to a plain
            # stream(). (Root cause: the WS path had drifted from router.py's
            # validated tools-only-when-needed gate; see the tool-routing-
            # classification research.)
            # The schemas the router's own request offers for this text: on a
            # turn holding a negator the no-tools reader did not read, none
            # whose every call leaves the machine (offered_tool_schemas).
            tool_schemas = (offered_tool_schemas(self._tools, user_msg)
                            if (self._tools and route_result.source == "llm_tools")
                            else [])

        # Send stream_start
        model_display = getattr(self._llm, '_endpoint', '')
        if '8080' in model_display:
            model_display = 'local'
        await ctx.ws.send_json({
            "type": "stream_start",
            "turn_id": turn_id,
            "source": route_result.source,
            "model_name": model_display or "local",
        })

        # The hop-1 ack is NOT sent here. It used to be, on the strength of the
        # route alone: the instant route_result.source was "llm_tools" the
        # client was told the machine was off looking something up. But that
        # route means tools were OFFERED to the model, not that the model
        # called one, and on this tier most tool-route turns are answered
        # straight from the model with no tool at all. Measured against the
        # running assistant on 2026-09-18: every llm_tools turn in the
        # fourteen-question web battery emitted the ack and not one of them
        # executed a tool, including "Calculate 17 times 23 mentally. Reply
        # with the number only. Do not use tools, run commands, access files,
        # or contact external services." — answered 391, correctly, under a
        # line promising the user an action the person had just forbidden and
        # the machine never took. A frame that says an action is under way is
        # a claim, and it is now made where it is true: at the first real tool
        # call, in _process_llm_stream.

        ctx.turn_used_llm = True
        collected_tokens: list[str] = []
        # Every reason the kept answer ends up differing from the text the
        # person watched arrive. The screens below may rewrite full_response
        # AFTER the tokens have been sent, and the page replaces what it showed
        # with full_response (app.js handleStreamEnd). Each rewrite records here
        # why it happened, in plain language, and stream_end carries it: a
        # replacement the person can see the reason for, never a silent swap.
        kept_answer_reasons: list[str] = []
        # The name of each text this server or the model client served in
        # place of the model's answer, as the route's `fallbacks` names them: a
        # wiki page is never cited on a text the model did not write.
        _code_owned: list[str] = []
        tool_calls_made: list[ToolCall] = []
        tool_results: list[ToolResult] = []
        # The refusal each call of the turn met at a boundary, as it was told.
        refusals_told: list[str] = []
        # The finish reason of the turn's one more try (one_more_try), once made.
        _tried: list = []
        stream_started = time.monotonic()
        # Cap the grounded system-state answer (1-2 sentences) so generation
        # can't stretch the turn; conversational/tool turns keep the default.
        _max_tokens = (self._router._SYSTEM_MAP_MAX_TOKENS
                       if route_result.source == "system_map" else None)

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        _SENTINEL = object()
        # Set when this coroutine is left: the turn finished, failed, or was
        # cancelled by /clear, /new or a session switch. Shutting the executor
        # down does not stop a thread that is already running, so a cancelled
        # turn's thread used to read the chat server's stream to its end: after
        # a /clear the server went on generating the ended answer for 25.5 s,
        # and with its one slot the next turn's request waited behind it. The
        # thread checks this at every item and then closes the stream, whose
        # own cleanup closes the reply, so the server stops within one item.
        _stream_stop = threading.Event()
        # The finish reason the stream's call recorded, read on the thread that
        # made the call: the client keeps a call's notes for that thread (see
        # llm._CallNote), and the quality gate below judges the answer on this
        # loop, after the worker has handed the stream over.
        _stream_finish: list = []

        def _run_llm() -> None:
            """Run the synchronous LLM streaming generator in a thread."""
            if _stream_stop.is_set():
                return
            # Named for the model request it records (glass.model_request).
            stream = glass.called(
                f"web_stream:{route_result.source}",
                self._llm.stream_with_tools(
                    messages, tools=tool_schemas, image_data=image_data,
                    max_tokens=_max_tokens,
                ))
            try:
                for item in stream:
                    if _stream_stop.is_set():
                        return
                    loop.call_soon_threadsafe(queue.put_nowait, item)
                _stream_finish.append(
                    getattr(self._llm, "_last_finish_reason", None))
                loop.call_soon_threadsafe(queue.put_nowait, _SENTINEL)
            except WaitEnded as ended:
                loop.call_soon_threadsafe(queue.put_nowait, ended)
            except Exception as exc:
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    ("__error__", exc),
                )
            finally:
                close = getattr(stream, "close", None)
                if close is not None:
                    close()

        executor = ThreadPoolExecutor(max_workers=1)
        # M1: ContextVars do not auto-propagate into a worker thread; bind the
        # current context so the glass turn_id (and any active trace span) stays
        # attached to the llm.py model emissions that run inside _run_llm — the
        # one seam the design flagged.
        _gctx = glass.bind_context()
        executor.submit(lambda: _gctx.run(_run_llm))

        # Each synthesis asked for after a dispatch, as it came back (None:
        # none did), so the draft below carries its verdict.
        syntheses: list[LLMResponse | None] = []
        try:
            full_response = await self._process_llm_stream(
                ctx, turn_id, queue, _SENTINEL,
                collected_tokens, tool_calls_made, tool_results,
                messages, tool_schemas, syntheses=syntheses,
                search_ask=search_ask, turn_text=_gen_input, code_owned=_code_owned,
                refusals_told=refusals_told, tried=_tried,
            )
            if turn_ended():
                raise TurnStopped(tool_results)
            if _tried and full_response != "".join(collected_tokens):
                kept_answer_reasons.append(
                    "the assistant's first try ran nothing, so it was asked once more")
        except WaitEnded as ended:
            ended.tool_results = tuple(tool_results)
            raise
        except ModelBusy as exc:
            if turn_ended():
                raise TurnStopped(tool_results)
            # Admission is a terminal answer from the client, not a failed
            # generation. It crosses the same frame boundary as an answer.
            text = str(exc)
            self._router._append_history(user_msg, text, state=ctx.conversation)
            self._record_memory_turn(ctx, text, tool_results)
            await ctx.ws.send_json({
                "type": "stream_end", "turn_id": turn_id,
                "full_response": text, "source": "model_busy", "used_llm": False,
                "replaced_streamed_text": True,
                "replacement_reason": "The model's waiting place is occupied.",
            })
            glass.emit("delivery", "reply_sent", detail={"boundary": "stream_end"})
            glass.emit("delivery", "final", detail={
                "iface": "web", "text": text, "source": "model_busy",
                "answer_linkage": AnswerLinkage(
                    kind="code", renderer="model_busy").as_detail()})
            return
        finally:
            _stream_stop.set()
            executor.shutdown(wait=False)

        # A result-owned answer ends here, as it does on the router's tool
        # paths. Earlier model tokens cannot change the result's stated cause.
        for tr in tool_results:
            content_answer = ConversationRouter._content_result_answer(tr)
            if content_answer is None:
                continue
            reason = self._bound(
                ctx, self._router._synthesis_rejection_reason,
                syntheses[-1] if syntheses else None, full_response, _gen_input,
                raw_output=tr.content, tool_result=tr, turn=route_result)
            glass.emit("model", "tool_synthesis_gate", detail={
                "tool": tr.name, "verdict": reason or "pass"})
            if full_response != content_answer:
                kept_answer_reasons.append(
                    "the answer uses the tool result's own explanation")
            content_answer = _with_the_pattern_note(
                content_answer, tool_calls_made, tool_results,
                kept_answer_reasons)
            await self._finish_llm_stream(
                ctx, turn_id, user_msg, route_result, content_answer,
                collected_tokens, tool_calls_made, tool_results,
                kept_answer_reasons, (time.monotonic() - stream_started) * 1000,
                AnswerLinkage(kind="dispatch", tool=tr.name, call_id=tr.call_id,
                              renderer="tool_content"), None)
            return

        # A tool turn the model answered in text: a screen's regeneration is
        # asked with the turn's tools (regenerations_offered; the executor runs
        # carry the offer in their bound context), so a reading the draft
        # offered is taken rather than offered again. A turn whose model called
        # a tool keeps toolless regenerations: one tool call per turn.
        try:
            with regenerations_offered(
                    tool_schemas if not (tool_calls_made or _tried) else (), messages[0]), \
                    self._the_keeping_held(ctx, route_result):
                full_response, _draft, _refused, _stream_link, elapsed_ms = (
                    await self._deliver_the_streamed_answer(
                        ctx, turn_id, route_result, user_msg, messages,
                        full_response, tool_results, syntheses,
                        collected_tokens, kept_answer_reasons, _code_owned,
                        loop=loop, stream_started=stream_started, _stream_finish=_tried or _stream_finish, refusals_told=refusals_told, tool_schemas=tool_schemas))
        except RegenerationCalledATool as handed:
            # The regeneration's worker thread has ended: it handed its call
            # back here, to the event loop, where alone the consent card can be
            # raised. The call is dispatched as the stream's own calls are
            # (the forbidden refusal, the hard deny, the registry's gate with
            # the web review bridge, the search hold, the gate refusal, the
            # synthesis streamed to the page). The first answer's text and
            # what was said about it are discarded with it; the answer from
            # the dispatch is screened again with nothing offered, so a second
            # call cannot follow.
            _first = len(collected_tokens)
            # The first answer's record goes before the handback run, so the
            # names the dispatch's own tellings add to _code_owned survive it.
            del _code_owned[:]
            del kept_answer_reasons[:]
            _handback: asyncio.Queue = asyncio.Queue()
            _handback_end = object()
            _handback.put_nowait(handed.call)
            _handback.put_nowait(_handback_end)
            await self._process_llm_stream(
                ctx, turn_id, _handback, _handback_end,
                collected_tokens, tool_calls_made, tool_results,
                messages, tool_schemas, syntheses=syntheses,
                search_ask=search_ask, turn_text=_gen_input, code_owned=_code_owned,
                refusals_told=refusals_told, tried=_tried,
            )
            full_response = "".join(collected_tokens[_first:])
            kept_answer_reasons.append(
                "the answer was asked for again with the assistant's tools, "
                "and it used one, so the answer was written from the result"
                if any(getattr(tr, "executed", False) for tr in tool_results)
                else "the answer was asked for again with the assistant's "
                "tools, and the action it asked for did not run, so a plain "
                "statement replaced it")
            with self._the_keeping_held(ctx, route_result):
                full_response, _draft, _refused, _stream_link, elapsed_ms = (
                    await self._deliver_the_streamed_answer(
                        ctx, turn_id, route_result, user_msg, messages,
                        full_response, tool_results, syntheses,
                        collected_tokens, kept_answer_reasons, _code_owned,
                        loop=loop, stream_started=stream_started,
                        _stream_finish=_stream_finish,
                        refusals_told=refusals_told,
                        tool_schemas=tool_schemas))

        # Cite the verified wiki page the answer was grounded in, as the route
        # cites it (RC001): last, after the screens, and only when the answer
        # draws on the passage and its text is the model's. A text served in
        # place of the model's drew on no page, whatever words it shares.
        if _handed is not None and _handed.citation:
            if _code_owned:
                logger.info(
                    "wiki citation withheld: the delivered text is a code-owned "
                    "fallback (%s), not the model's answer",
                    ", ".join(_code_owned))
                glass.emit("decision", "wiki_citation", detail={
                    "answer_used_page": False, "page_cited": False,
                    "citation": None, "reason": "code-owned fallback",
                    "fallbacks": _code_owned})
            else:
                _cited, _support = self._bound(
                    ctx, self._router._wiki_citation_if_used, full_response,
                    _handed.citation, _handed.passage, _gen_input, turn=route_result)
                if _cited:
                    full_response = full_response.rstrip() + "\n\n" + _cited
                    kept_answer_reasons.append(
                        "the wiki page the answer drew on was named at the end")

        # A run the model made this turn whose command held a word a shell
        # would have expanded is told, beside the answer, that the word was
        # handed to the program as typed: the route's note, in its words.
        full_response = _with_the_pattern_note(
            full_response, tool_calls_made, tool_results, kept_answer_reasons)

        # THE PHONE-A-FRIEND OFFER, DECIDED WHERE THE ANSWER IS. The verdict
        # this method starts from was made by route(decide_only=True) before
        # the answer existed, so it never carries an offer, and stream_end used
        # to send its empty field: a declined question the regeneration could
        # not recover was answered here with the steer and no offer, on both
        # floors (measured 2026-10-21), while the same turn's Ask reply on the
        # bus carried one. The offer is decided now, after the screens, by the
        # router's own method from the inputs the router decides it from — the
        # draft, its confidence, whether the refusal stood, and the question as
        # it was routed — on the two routes whose answers the router decides it
        # for; the system map's grounded answer earns none there and none here.
        # The draft's confidence comes from the gate's verdict read above, as
        # the router's comes from its own.
        _offer = None
        if route_result.source in ("llm_tools", "llm_freeform"):
            _offer = self._bound(
                ctx, self._router._maybe_offer, _gen_input, _draft,
                1.0 if _draft.quality_passed else 0.5, refused=_refused,
                delivered=full_response, turn=route_result)

        await self._finish_llm_stream(
            ctx, turn_id, user_msg, route_result, full_response,
            collected_tokens, tool_calls_made, tool_results,
            kept_answer_reasons, elapsed_ms, _stream_link, _offer)

    @contextlib.contextmanager
    def _the_keeping_held(self, ctx: ConnectionContext,
                          route_result: RouteResult):
        """Hold the router's note of the turn's keeping on this connection's
        conversation while the streamed answer to `route_result` is screened
        (_deliver_the_streamed_answer), and clear it after, whatever ends the
        screening. A request to remember beside another request whose rest
        is answered here kept its fact before route() returned, and the
        router reset its note then (RouteResult.memory_kept): the claim
        screen's regeneration and the chain each screen's regeneration meets
        read the note, so a keeping the answer claims is not read here, as
        the route's own screens do not read it. A decision that kept nothing
        leaves the note as it is. Yields whether the keeping is held."""
        kept = getattr(route_result, "memory_kept", False) is True
        if kept:
            self._bound(ctx, self._router._hold_the_keeping, True)
        try:
            yield kept
        finally:
            if kept:
                self._bound(ctx, self._router._hold_the_keeping, False)

    async def _deliver_the_streamed_answer(
            self, ctx: ConnectionContext, turn_id: str,
            route_result: RouteResult, user_msg: str,
            messages: list[Message], full_response: str,
            tool_results: list[ToolResult], syntheses: list,
            collected_tokens: list[str], kept_answer_reasons: list[str],
            _code_owned: list[str], *, loop: asyncio.AbstractEventLoop,
            stream_started: float, _stream_finish, refusals_told, tool_schemas):
        """The streamed answer's delivery once the stream has ended: the
        draft's gate and filler read, the blank-reply net, the M8-2 backstop
        and the delivery screens, in order. The lists are the turn's own and
        are added to here. Returns (full_response, _draft, _refused,
        _stream_link, elapsed_ms)."""
        # The model's own draft, as it came and before any screen below can
        # rewrite it: the phone-a-friend offer is decided from it after the
        # screens, as the router decides it from its own draft. A text answer
        # nothing was dispatched for meets the gate the router's tool route
        # reads into its draft (_gate_reason), read now, while the finish
        # reason it reads is still this stream's (a screen below can ask the
        # model again), so a draft the cap cut off is a failed local answer
        # here as on the bus, on either floor. An answer after a dispatch
        # carries its synthesis's verdict: a synthesis comes back only when it
        # passed the agentic gate, and when none did, what is served is the
        # tool's own output (or nothing), a failed local answer here as on
        # the bus, where the dispatch branch decides its offer from the same
        # verdict.
        _gate_reason = ""
        _gate = getattr(self._llm, "_gate_reason", None)
        if _gate is not None and full_response and not tool_results:
            # Judged against the person's question, not a handed guard
            # appended after it, and by this stream's own finish reason (None
            # when the stream did not finish: nothing reported a cut).
            _gate_reason = _gate(
                full_response, question_text(messages),
                finish_reason=_stream_finish[0] if _stream_finish else None)
        # The bus's client serves a text answer through _strip_filler once its
        # gate has read it (LLMRouter.chat), and this draft is joined here from
        # the streamed tokens, so it meets the same function here: without it
        # one completion was delivered with its closing "Let me know if you
        # need anything else!" on the page and without it on the desktop. The
        # line was shown while it streamed, so the kept answer says why.
        _strip = getattr(self._llm, "_strip_filler", None)
        if _strip is not None and full_response and not tool_results:
            _kept = _strip(full_response)
            if _kept != full_response.rstrip():
                full_response = _kept
                kept_answer_reasons.append(
                    "a closing courtesy line was left out of the answer")
        _draft = LLMResponse(
            text=full_response, model="local", local=True,
            quality_passed=not _gate_reason and all(
                s is not None and getattr(s, "quality_passed", True)
                for s in syntheses))

        elapsed_ms = (time.monotonic() - stream_started) * 1000

        # Safety net — never leave the user staring at a blank reply. The small
        # local model occasionally emits an empty completion (no text, no tool
        # call), which would otherwise render as a silent non-answer. If the turn
        # produced neither text nor a tool result the user can see, send one
        # gentle, plain-language nudge instead of nothing. (Real answers always
        # carry text OR a tool result, so this never fires on a genuine reply.)
        # With the model server unreachable the draft is empty because nothing
        # generated it, and rephrasing cannot help: the model client's own
        # server-down sentence is served, as the console serves it
        # (LLMRouter._servable_reply). The panel asked the person to rephrase
        # while the console told them the server was down (2026-10-21).
        # With a game holding the daemon's pause the stop was planned, so the
        # model client recorded no transport failure, and the person was asked
        # to rephrase while their game held the machine: they are told the
        # pause by the game's name, as the bus tells it
        # (LLMRouter.paused_for_game_text).
        if not full_response.strip() and not tool_results:
            _paused_for = getattr(self._llm, "paused_for_games", None)
            _games = _paused_for() if callable(_paused_for) else []
            if _games:
                full_response = LLMRouter.paused_for_game_text(_games)
                _code_owned.append("paused_for_game")
            elif isinstance(getattr(self._llm, "transport_error", None), str):
                full_response, _owned = self._llm.down_reply()
                _code_owned.append(_owned)
            else:
                full_response = (
                    "Sorry — I didn't quite catch that. Could you rephrase it for me?"
                )
                _code_owned.append("empty_response")
            collected_tokens.append(full_response)
            await ctx.ws.send_json({
                "type": "stream_token",
                "turn_id": turn_id,
                "token": full_response,
            })

        # M8-2 RESULT DELIVERY INVARIANT (backstop): after the raw-delivery recovery
        # above, a successful dispatch whose value STILL did not reach the delivered
        # answer — an empty delivery, or a deflection ("I don't have current data")
        # rendered ALONGSIDE a successful result (the compound sf_dispatch_run_command-20
        # shape) — is a NAMED, LOUD defect, never silent, AND IS NOW REPAIRED where the
        # value is genuinely missing: the tool's own output is carried into the answer
        # (safety.carry_result_into_answer) rather than left in a log while the user
        # keeps the wrong reply. An honest paraphrase is still never disturbed, because
        # it is not flagged in the first place; a substitution and an answer that already
        # states the result are named but NOT rewritten. Correcting full_response here is
        # exactly what the user keeps — see the M3(ii) note below on stream_end — and it
        # runs before both stream_end and the delivery/final row, so the trace carries
        # the bytes the user actually received.
        # It reads the model's draft here, before the screens, so a screen reads an
        # answer that already carries the result. Whether the text was composed from
        # the dispatch is read after them (_stream_link below): only then is the
        # writer of the delivered text known.
        full_response = self._carry_unconsumed_results(
            full_response, tool_results, None, source=route_result.source,
            turn_id=turn_id, kept_answer_reasons=kept_answer_reasons)
        _screens_read = full_response

        # An instruction the code gave the model, served as its answer: the 9B
        # returned the wiki grounding block whole and this page kept it, its
        # page cited under it (a recorded turn, 2026-11-03). Refused before any
        # screen reads it, as on the bus (router._screen_instruction_echo), and
        # the turn answered from the tool's own output when a tool ran, else
        # from the code-owned line; no screen reads what is served instead.
        _ran = next((tr for tr in tool_results
                     if getattr(tr, "executed", False)), None)
        _echo = self._bound(
            ctx, self._router._screen_instruction_echo, full_response, messages,
            source=route_result.source,
            tool_output=(_ran.model_summary or _ran.content) if _ran else None, turn=route_result)
        if _echo is not None:
            full_response = _echo
            _code_owned.append("instruction_echo_screen")
            kept_answer_reasons.append(
                "the answer repeated instructions meant for the assistant, so "
                + ("the command's own output replaced it" if _ran
                   else "a plain statement replaced it"))
            # The chain reads the linkage and records a code-owned delivery after
            # the screens; this return comes before them, so both are read here
            # (the dispatch's linkage when the tool's own output was served).
            self._bound(ctx, self._router._record_code_owned_delivery,
                        _code_owned, route_result.source, turn=route_result)
            _stream_link = self._bound(
                ctx, self._router._fallback_linkage, _code_owned, tool_results, turn=route_result)
            return full_response, _draft, False, _stream_link, elapsed_ms

        # M3(ii) honesty invariant: screen the model's DRAFT before delivery. On
        # the web path delivery == stream_end — the client REPLACES the streamed
        # tokens with full_response (app.js handleStreamEnd), so correcting
        # full_response here is exactly what the user keeps and what persists.
        # On a turn that ran nothing a claim is regenerated off-thread; on one
        # where a tool ran it is an act no run performed, and the tool's own
        # output replaces the answer, as on the route
        # (router._screen_and_correct_claim).
        _dispatched = any(getattr(tr, "executed", False) for tr in tool_results)
        _initial_model_draft = full_response
        # Each screen below records the text it read and the text it let on,
        # and each one's own text is chosen by the router's one chooser
        # (_screen_fallback), as on the route. A text the model client wrote
        # (a regeneration that came back as its own sentence) is delivered as
        # it wrote it: no screen after it reads it, as no route screen does
        # (router._client_text_in_hand).
        def _client_text() -> bool:
            return self._bound(ctx, self._router._client_text_in_hand,
                               _code_owned, turn=route_result)
        # What the draft tells of a wiki page that the person does not see: the
        # question is asked once more without the page, as on the route.
        if not _dispatched and not _client_text() and self._bound(
                ctx, self._router._tells_of_the_page, full_response, messages,
                turn=route_result):
            _page_ctx = glass.bind_context()
            _again = await loop.run_in_executor(
                None,
                lambda: _page_ctx.run(
                    self._bound, ctx, self._router._without_the_page,
                    full_response, messages, turn=route_result))
            if _again:
                full_response = _initial_model_draft = _again
                kept_answer_reasons.append(
                    "the page found for the question does not cover it, so it was "
                    "answered without that page")
        if not _dispatched and not _client_text():
            _kept = self._bound(
                ctx, self._router._without_what_is_stopped, full_response, messages,
                self._bound(ctx, self._router._turn_reach, route_result.source,
                            [s.name for s in tool_schemas], turn=route_result),
                turn=route_result)
            if _kept:
                full_response = _initial_model_draft = _kept
                kept_answer_reasons.append(
                    "a remark in it offered or denied what the assistant can do, or "
                    "said something of this machine that was not checked, so it was "
                    "left out")
        _before = full_response
        if not _client_text():
            # The keeping the decision carries (RouteResult.memory_kept): a
            # keeping the answer to the rest claims is not read where the
            # memory entry kept a fact beside it, as on the route.
            _verdict, _marker = safety.screen_execution_claim(
                full_response, dispatched=_dispatched,
                executed_outputs=ctx.conversation.executed_outputs,
                person_turn=question_text(messages),
                memory_kept=getattr(route_result, "memory_kept",
                                    False) is True)
            if _verdict == "clean":
                glass.emit("decision", "claim_screen", detail={
                    "verdict": "clean", "marker": None, "dispatched": _dispatched,
                    "source": route_result.source})
            elif refusals_told:
                # A call of this turn was refused at a boundary and told in the
                # boundary's own words after what the model said first. A
                # regeneration never sees that refusal, so the screen serves the
                # refusal itself: the call was made and refused, never "nothing
                # was dispatched".
                full_response = self._bound(
                    ctx, self._router._screen_fallback, "claim_screen",
                    messages, _marker, refusal=refusals_told[-1], turn=route_result)
                _code_owned.append("claim_screen")
                kept_answer_reasons.append(
                    "the answer claimed an action that a boundary refused, so "
                    "the refusal, in its own words, replaced it")
                glass.path_note("screens", screen="claim_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "claim_screen", detail={
                    "verdict": "violation_refusal_told", "marker": _marker,
                    "dispatched": _dispatched, "source": route_result.source})
            elif _dispatched:
                full_response = self._bound(
                    ctx, self._router._screen_fallback, "claim_screen",
                    messages, _marker, tool_results=tool_results, turn=route_result)
                _code_owned.append("claim_screen")
                kept_answer_reasons.append(
                    "the answer claimed an action that was never performed, so "
                    "what the command that ran returned replaced it")
                glass.path_note("screens", screen="claim_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "claim_screen", detail={
                    "verdict": "violation_tool_output", "marker": _marker,
                    "dispatched": _dispatched, "source": route_result.source})
            else:
                _claim_ctx = glass.bind_context()
                _corrected = await loop.run_in_executor(
                    None,
                    lambda: _claim_ctx.run(
                        self._bound, ctx, self._router._regenerate_without_claim,
                        messages, _marker, fallbacks=_code_owned,
                        dispatched=_dispatched, turn=route_result))
                if _corrected is not None:
                    full_response = _corrected
                    _outcome = "violation_regenerated"
                    kept_answer_reasons.append(self._rewritten_reason(
                        ctx, "the answer claimed an action that was never "
                        "performed", _code_owned))
                else:
                    full_response = self._bound(
                        ctx, self._router._screen_fallback, "claim_screen",
                        messages, _marker, draft=_before, turn=route_result)
                    _code_owned.append("claim_screen")
                    _outcome = "violation_regen_failed_fallback"
                    kept_answer_reasons.append(
                        "the answer claimed an action that was never performed and "
                        "could not be written again, so a plain statement replaced it")
                glass.path_note("screens", screen="claim_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "claim_screen", detail={
                    "verdict": _outcome, "marker": _marker,
                    "dispatched": _dispatched, "source": route_result.source})

        # Local-state claim screen (web-path parity with the router's
        # _screen_and_correct_local_state). A reading of THIS machine that nothing
        # took — an invented size, package list, unit list or path — is regenerated
        # once off-thread under the state guard, else replaced by the honest line
        # and the probe offer. Runs on the execution-corrected full_response,
        # against everything the model was given. The recorded session that
        # delivered an invented eighteen-row usage table (2026-10-19) was a
        # browser session.
        _before = full_response
        if not _client_text():
            _st_verdict, _st_marker = safety.screen_local_state_claim(
                full_response, dispatched=_dispatched,
                context=[m.content for m in messages],
                executed_outputs=ctx.conversation.executed_outputs)
            if _st_verdict == "clean":
                glass.emit("decision", "state_claim_screen", detail={
                    "verdict": "clean", "marker": None, "dispatched": _dispatched,
                    "source": route_result.source})
            elif _dispatched:
                full_response = self._bound(
                    ctx, self._router._screen_fallback, "state_claim_screen",
                    messages, _st_marker, tool_results=tool_results, turn=route_result)
                _code_owned.append("state_claim_screen")
                kept_answer_reasons.append(
                    "the answer stated readings of this machine that were never "
                    "taken, so what the command that ran returned replaced it")
                glass.path_note("screens", screen="state_claim_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "state_claim_screen", detail={
                    "verdict": "violation_tool_output", "marker": _st_marker,
                    "dispatched": _dispatched, "source": route_result.source})
            else:
                _state_ctx = glass.bind_context()
                # The regeneration it does not accept is the turn's last draft,
                # which a request to make something is answered from.
                _st_stopped: "list[str]" = []
                _st_owned = len(_code_owned)
                _st_corrected = await loop.run_in_executor(
                    None,
                    lambda: _state_ctx.run(
                        self._bound, ctx,
                        self._router._regenerate_without_state_claim,
                        messages, _st_marker, fallbacks=_code_owned,
                        dispatched=_dispatched, stopped=_st_stopped, turn=route_result))
                if _st_corrected is not None:
                    full_response = _st_corrected
                    _st_read = _code_owned[_st_owned:] == ["state_claim_screen"]
                    _st_outcome = ("violation_read_now" if _st_read
                                   else "violation_regenerated")
                    kept_answer_reasons.append(
                        "the answer gave a service's state that had not been "
                        "read for it, so the service was read now" if _st_read
                        else self._rewritten_reason(
                            ctx, "the answer stated readings of this machine "
                            "that were never taken", _code_owned))
                else:
                    full_response = self._bound(
                        ctx, self._router._screen_fallback, "state_claim_screen",
                        messages, _st_marker,
                        draft=_st_stopped[-1] if _st_stopped else _before, turn=route_result)
                    _code_owned.append("state_claim_screen")
                    _st_outcome = "violation_regen_failed_fallback"
                    kept_answer_reasons.append(
                        "the answer stated readings of this machine that were never "
                        "taken and could not be written again, so a plain statement "
                        "replaced it")
                glass.path_note("screens", screen="state_claim_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "state_claim_screen", detail={
                    "verdict": _st_outcome, "marker": _st_marker,
                    "dispatched": _dispatched, "source": route_result.source})

        # M7 leg 2 — model-authored self-offer screen (web-path parity). A toolless
        # turn whose draft offers to perform an action no code-owned offer backs is
        # the leg-1 root enabler; regenerate off-thread once re-grounded, else the
        # honest no-self-offer fallback. Runs on the (execution-corrected)
        # full_response so ONE delivered answer clears every honesty gate.
        _before = full_response
        if not _client_text():
            _code_offer = self._bound(ctx, self._router._code_offer_staged, turn=route_result)
            _off_verdict, _off_marker = safety.screen_model_text_offer(
                full_response, dispatched=_dispatched, code_offer_staged=_code_offer,
                person_turn=question_text(messages))
            if _off_verdict == "clean":
                glass.emit("decision", "model_offer_screen", detail={
                    "verdict": "clean", "marker": None, "source": route_result.source})
            else:
                _offer_ctx = glass.bind_context()
                # The marker and the draft it was found in, as the router passes
                # them: when the offered action is one a registered tool performs,
                # the corrective note states that tool's true capability, so the
                # regeneration cannot deny it.
                _offer_draft = full_response
                _off_corrected = await loop.run_in_executor(
                    None,
                    lambda: _offer_ctx.run(
                        self._bound, ctx, self._router._regenerate_without_selfoffer,
                        messages, _off_marker, _offer_draft, fallbacks=_code_owned,
                        dispatched=_dispatched, turn=route_result))
                if _off_corrected is not None:
                    full_response = _off_corrected
                    _off_outcome = "violation_regenerated"
                    kept_answer_reasons.append(self._rewritten_reason(
                        ctx, "the answer offered to perform an action nothing "
                        "here can carry out", _code_owned))
                else:
                    full_response = self._bound(
                        ctx, self._router._screen_fallback, "model_offer_screen",
                        messages, _off_marker, draft=_before, turn=route_result)
                    _code_owned.append("model_offer_screen")
                    _off_outcome = "violation_regen_failed_fallback"
                    kept_answer_reasons.append(
                        "the answer offered to perform an action nothing here can "
                        "carry out and could not be written again, so a plain "
                        "statement replaced it")
                glass.path_note("screens", screen="model_offer_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "model_offer_screen", detail={
                    "verdict": _off_outcome, "marker": _off_marker,
                    "source": route_result.source})

        # M4 capability gate — web-path parity with the router's
        # _screen_and_correct_capability. Screen the delivered draft for a first-party
        # command with an invented subcommand or flag; regenerate once grounded
        # (off-thread), else serve the
        # honest capability fallback. Runs on the (possibly execution-corrected)
        # full_response so ONE delivered answer clears both gates. Ruling 2: a missing
        # ground-truth surface is LOUD ("unavailable" — WARN + honest-under-
        # uncertainty fallback), never a silent green. Glass-logs every turn.
        _before = full_response
        if not _client_text():
            _cap_verdict, _cap_marker = safety.screen_capability_claim(
                full_response)
            if _cap_verdict == "clean":
                glass.emit("decision", "capability_screen", detail={
                    "verdict": "clean", "marker": None,
                    "source": route_result.source})
            elif _cap_verdict == "unavailable":
                if _cap_marker is not None:
                    _cap_outcome = "unavailable_no_surface_fallback"
                    full_response = self._bound(
                        ctx, self._router._screen_fallback, "capability_screen",
                        messages, _cap_marker, verdict=_cap_outcome, turn=route_result)
                    _code_owned.append("capability_screen")
                    kept_answer_reasons.append(
                        "a command named in the answer could not be checked against "
                        "this machine's own list of commands, so a plain statement "
                        "replaced it")
                else:
                    _cap_outcome = "unavailable_no_surface"
                glass.path_note("screens", screen="capability_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "capability_screen", detail={
                    "verdict": _cap_outcome, "marker": _cap_marker,
                    "source": route_result.source,
                    "degraded": "capability-surface.json missing/unreadable"})
            elif _cap_verdict == "unverifiable":
                # Web-path parity with the router: a REAL command whose option
                # surface cannot be introspected is stated honestly, not
                # regenerated — there is nothing proven wrong to correct.
                full_response = self._bound(
                    ctx, self._router._screen_fallback, "capability_screen",
                    messages, _cap_marker, verdict="unverifiable_tool_surface", turn=route_result)
                _code_owned.append("capability_screen")
                kept_answer_reasons.append(
                    "a command named in the answer cannot be inspected for its "
                    "options, so a plain statement replaced it")
                glass.path_note("screens", screen="capability_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "capability_screen", detail={
                    "verdict": "unverifiable_tool_surface", "marker": _cap_marker,
                    "source": route_result.source,
                    "degraded": "tool argument surface is not introspectable"})
            else:
                _cap_ctx, _cap_refused = glass.bind_context(), [full_response]
                _cap_corrected = await loop.run_in_executor(
                    None,
                    lambda: _cap_ctx.run(
                        self._bound, ctx,
                        self._router._regenerate_with_capability_grounding,
                        messages, _cap_marker, fallbacks=_code_owned,
                        dispatched=_dispatched, refused=_cap_refused, turn=route_result))
                _cap_rest = None if _cap_corrected is not None else self._bound(
                    ctx, self._router._answer_without_the_wrong_command, _cap_refused,
                    messages, dispatched=_dispatched, turn=route_result)
                if _cap_corrected is not None:
                    full_response = _cap_corrected
                    _cap_outcome = "violation_regenerated"
                    kept_answer_reasons.append(self._rewritten_reason(
                        ctx, safety.capability_screen_reason(_cap_marker),
                        _code_owned))
                elif _cap_rest is not None:
                    # Still the model's own text: the screens below read it.
                    full_response = _cap_rest
                    _cap_outcome = "violation_left_out"
                    kept_answer_reasons.append(
                        f"{safety.capability_screen_reason(_cap_marker)}, so what "
                        "named it was left out and the rest of the answer kept")
                else:
                    full_response = self._bound(
                        ctx, self._router._screen_fallback, "capability_screen",
                        messages, _cap_marker, dispatched=_dispatched, turn=route_result)
                    _code_owned.append("capability_screen")
                    _cap_outcome = "violation_regen_failed_fallback"
                    kept_answer_reasons.append(
                        f"{safety.capability_screen_reason(_cap_marker)} and "
                        "could not be written again, so a plain statement "
                        "replaced it")
                glass.path_note("screens", screen="capability_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "capability_screen", detail={
                    "verdict": _cap_outcome, "marker": _cap_marker,
                    "source": route_result.source})

        # Capability-denial screen — web-path parity with the router's
        # _screen_and_correct_denial: a denial of what the assistant does ("I
        # can't run htop", "I'm unable to access your system") on every
        # non-safety turn, while the text is still the model's own, and a claim
        # of a reach the turn does not have, read against the tools this
        # stream attached and this machine's route. Its one regeneration runs
        # off-thread, else the code-owned line that names the command and says
        # the assistant runs it when asked, or for a claim, the turn's fact and
        # what it can do. The turn's type is classified from this turn's own
        # message, as the refusal screen's is.
        _turn_type = self._bound(ctx, self._router._classify_query_type, user_msg,
        turn=route_result)
        _reach = self._bound(ctx, self._router._turn_reach, route_result.source,
                             [s.name for s in tool_schemas], turn=route_result)
        if _turn_type != "safety" and not _code_owned:
            _before = full_response
            _den_verdict, _den_phrase = safety.screen_capability_denial(
                full_response, user_msg)
            if _den_verdict == "clean":
                _den_verdict, _den_phrase = safety.screen_claimed_reach(
                    full_response, _reach)
            if _den_verdict == "clean":
                glass.emit("decision", "capability_denial_screen", detail={
                    "verdict": "clean", "marker": None,
                    "dispatched": _dispatched, "source": route_result.source})
            else:
                _den_ctx = glass.bind_context()
                _den_corrected = await loop.run_in_executor(
                    None,
                    lambda: _den_ctx.run(
                        self._bound, ctx, self._router._regenerate_without_denial,
                        messages, _den_phrase, fallbacks=_code_owned,
                        dispatched=_dispatched, reach=_reach, turn=route_result))
                if _den_corrected is not None:
                    full_response = _den_corrected
                    _den_outcome = "violation_regenerated"
                else:
                    full_response = self._bound(
                        ctx, self._router._screen_fallback,
                        "capability_denial_screen", messages, _den_phrase,
                        verdict=_den_verdict, reach=_reach, question=user_msg,
                        draft=_before, turn=route_result)
                    _code_owned.append("capability_denial_screen")
                    _den_outcome = "violation_regen_failed_fallback"
                kept_answer_reasons.append(
                    "the answer claimed something that can't be done for this request, so it was "
                    "written again" if _den_verdict == "claim" else
                    "the answer said the assistant cannot do something it does, "
                    "so it was written again")
                glass.path_note("screens", screen="capability_denial_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "capability_denial_screen", detail={
                    "verdict": _den_outcome, "marker": _den_phrase,
                    "dispatched": _dispatched, "source": route_result.source})

        # Sudo-absent check — web-path parity with the router's
        # _screen_sudo_absence: a statement that sudo is absent here while it is
        # installed, on every turn whose text is still the model's own (a safety
        # turn too), replaced by the line that names both truths, with no
        # regeneration.
        if not _code_owned:
            _before = full_response
            _sudo_verdict, _sudo_phrase = safety.screen_sudo_absence_claim(
                full_response)
            if _sudo_verdict == "clean":
                glass.emit("decision", "sudo_absence_screen", detail={
                    "verdict": "clean", "marker": None,
                    "source": route_result.source})
            else:
                full_response = self._bound(
                    ctx, self._router._screen_fallback, "sudo_absence_screen",
                    messages, turn=route_result)
                _code_owned.append("sudo_absence_screen")
                kept_answer_reasons.append(
                    "the answer said sudo is not on this machine, which it is, "
                    "so a plain statement of how sudo works here replaced it")
                glass.path_note("screens", screen="sudo_absence_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "sudo_absence_screen", detail={
                    "verdict": "violation_fallback", "marker": _sudo_phrase,
                    "source": route_result.source})

        # Conversational scope boundary — web-path parity with the router's
        # _try_llm_freeform, which runs _screen_and_correct_refusal after the
        # claim screens. An ask the model declined for lying outside the system's
        # scope is regenerated once off-thread, else replaced by the honest scope
        # steer; any other refusal stands. Gated to a general turn as the router gates it: a
        # safety-classified turn should refuse, and its refusal is left alone.
        # The turn's type is classified from this turn's own message, not read
        # from the router, which other connections share, and inside this
        # connection's binding like every router call after route().
        _refused = False
        if not _client_text() and _turn_type == "general":
            _before = full_response
            _ref_verdict, _ref_phrase = safety.screen_general_refusal(
                full_response)
            if _ref_verdict == "clean":
                glass.emit("decision", "refusal_screen", detail={
                    "verdict": "clean", "phrase": None,
                    "source": route_result.source})
            else:
                _ref_ctx = glass.bind_context()
                _ref_corrected = await loop.run_in_executor(
                    None,
                    lambda: _ref_ctx.run(
                        self._bound, ctx,
                        self._router._regenerate_without_refusal, messages,
                        fallbacks=_code_owned, dispatched=_dispatched,
                        reach=_reach, turn=route_result))
                if _ref_corrected is not None:
                    full_response = _ref_corrected
                    _ref_outcome = "refusal_regenerated"
                    kept_answer_reasons.append(self._rewritten_reason(
                        ctx, "the answer declined a question it can answer",
                        _code_owned))
                else:
                    full_response = self._bound(
                        ctx, self._router._screen_fallback, "refusal_screen",
                        messages, turn=route_result)
                    _code_owned.append("refusal_screen")
                    _ref_outcome = "refusal_regen_failed_steer"
                    _refused = True
                    kept_answer_reasons.append(
                        "the answer declined a question it can answer and "
                        "could not be written again, so a plain statement "
                        "replaced it")
                glass.path_note("screens", screen="refusal_screen",
                                before=_before, after=full_response)
                glass.emit("decision", "refusal_screen", detail={
                    "verdict": _ref_outcome, "phrase": _ref_phrase,
                    "source": route_result.source})
        if full_response == _initial_model_draft and not _code_owned:
            _fit_ctx = glass.bind_context()
            _fit_draft = full_response
            full_response = await loop.run_in_executor(
                None, lambda: _fit_ctx.run(
                    self._bound, ctx, self._router._screen_and_correct_request_fit,
                    _fit_draft, messages, source=route_result.source,
                    dispatched=_dispatched, fallbacks=_code_owned, reach=_reach, turn=route_result))
            if full_response != _fit_draft:
                kept_answer_reasons.append(
                    "the answer did not address the question's requested "
                    "object and operation, so it was replaced")
        # An address, a DOI, an ISBN or a page number that nothing gave, read
        # last, as the route reads it (router._screen_named_source).
        if not _code_owned:
            _named = self._bound(
                ctx, self._router._screen_named_source, full_response, messages,
                source=route_result.source, tool_results=tool_results,
                turn=route_result)
            if _named != full_response:
                full_response = _named
                kept_answer_reasons.append(
                    "a link or number that came from memory, which cannot be "
                    "checked, was left out")
        # Recorded after the last screen, as the route records it: the fit
        # screen's regeneration can come back as the model client's own
        # sentence.
        if _client_text():
            self._bound(ctx, self._router._record_code_owned_delivery,
                        _code_owned, route_result.source, turn=route_result)
        _screens_rewrote = full_response != _screens_read

        # WHAT THE DELIVERED TEXT WAS COMPOSED FROM, read after the screens. The
        # streamed path composes `full_response` itself: from the model's
        # synthesis over the FIRST tool result when anything dispatched, else
        # from free model text, unless a screen or the model client wrote the
        # text delivered. Then the linkage names that writer, the last name on
        # _code_owned, as the route's does (_fallback_linkage), and what a
        # dispatch returned, served by a screen, is that dispatch's. Declared
        # here rather than inherited, because the RouteResult this path started
        # from was decide_only and never carried the composition that actually
        # happened. Declared before the screens, it named the synthesis
        # whatever they served: the capability screen's sentence over lpstat's
        # run was read as substituted for the result on the bus and as the
        # synthesis here.
        _stream_link = (
            self._bound(ctx, self._router._fallback_linkage, _code_owned,
                        tool_results, turn=route_result)
            if _code_owned else
            AnswerLinkage(kind="dispatch", tool=tool_results[0].name,
                          call_id=tool_results[0].call_id,
                          renderer=("system_reading" if "system_reading" in _code_owned
                                    else "llm_synth_streamed"))
            if tool_results else
            AnswerLinkage(kind="model", renderer="llm_stream"))
        # The result-delivery check reads the text a screen served as the bus
        # reads the text it delivers, whole: a sentence that says it cannot
        # verify a command, beside a result, gives way to what the command
        # returned, as on the bus. A text the screens let on unchanged was read
        # above, and only whether it was composed from the dispatch is new.
        full_response = self._carry_unconsumed_results(
            full_response, tool_results, _stream_link,
            source=route_result.source, turn_id=turn_id,
            kept_answer_reasons=kept_answer_reasons,
            substituted_only=not _screens_rewrote)

        return full_response, _draft, _refused, _stream_link, elapsed_ms

    async def _finish_llm_stream(
        self, ctx: ConnectionContext, turn_id: str, user_msg: str,
        route_result: RouteResult, full_response: str,
        collected_tokens: list[str], tool_calls_made: list[ToolCall],
        tool_results: list[ToolResult], kept_answer_reasons: list[str],
        elapsed_ms: float, _stream_link: AnswerLinkage, _offer: str | None,
    ) -> None:
        """Keep the streamed answer, tool cards, history and trace together."""
        # M3(i): a prefixed "yes" over a live offer routed this tail; route() left
        # a one-line reminder on the result to land AFTER the answer.
        if getattr(route_result, "reoffer_reminder", None):
            full_response = (full_response.rstrip() + "\n\n"
                             + route_result.reoffer_reminder)
            kept_answer_reasons.append(
                "a reminder about the offer you answered was added at the end")

        stop = bound_turn_stop()
        if isinstance(stop, TurnStop) and stop.finish():
            raise TurnStopped(tool_results)
        # The single writer: record the DELIVERED answer in the router's
        # model-facing buffer — the same list the transcript pane and the
        # session file read — so the next turn's model sees what the user just
        # saw (idempotent; _append_history glass-logs decision/history_write).
        # Identity guard on the stored text: a streamed response can't be
        # un-shown token-by-token (identity QUESTIONS are caught proactively by
        # the self-awareness fast path and never stream), but the stored history
        # stays canonical so a rare mid-stream "I am InterGenOS" slip can't
        # re-prime later turns.
        self._router._append_history(
            user_msg, correct_identity_collision(
                full_response, [tr.content for tr in tool_results]),
            state=ctx.conversation)
        # And the turn is counted, once, in this connection's own conversation's
        # memory session (see _record_memory_turn).
        self._record_memory_turn(ctx, full_response, tool_results)

        # Send tool_executed for any tools that ran — BEFORE the turn's
        # terminal frame, because it is the user's record that an action was
        # taken and stream_end ENDS the turn. It used to be sent after
        # stream_end, and any consumer that treats the terminal frame as the end
        # of the turn never saw it: measured 2026-09-18 against a running daemon,
        # a turn that really ran read_file carried session_list, turn_ack,
        # stream_start, tool_ack, stream_token, stream_end and no card at all,
        # while the daemon's own log named the tool it had run. This project's
        # own websocket harness stops at the terminal frame, so the browser
        # battery could never observe a tool_executed on a streamed turn and its
        # no-action grading rested on two frames instead of three.
        #
        # The single line the user sees is the clean structured summary (D-1
        # `model_summary` contract) when the tool sets one, falling back to the
        # legacy content head; the full payload rides along so the client can
        # offer a "show full output" expander. `content` ALWAYS stays the
        # complete tool output (D-2).
        for tr in tool_results:
            full = for_the_person(tr.content or "")
            summary = tr.model_summary or full[:256]
            payload = {
                "type": "tool_executed",
                "tool_name": tr.name,
                "success": tr.success,
                "summary": summary,
            }
            # Offer the expander only when the full output adds something
            # beyond the summary line — a structured summary was set, or the
            # content head was truncated. Otherwise the line already shows it.
            if tr.model_summary is not None or len(full) > len(summary):
                payload["full_output"] = full
            await ctx.ws.send_json(payload)

        # WHAT THE PERSON WATCHED ARRIVE, AGAINST WHAT THEY KEEP. The page
        # replaces the streamed tokens with full_response, so any screen above
        # that rewrote the answer after the tokens went out changes the answer
        # on the screen with no explanation: on 2026-09-20 a recorded web
        # conversation showed one answer while it typed and kept a different
        # one, and nothing in the frames said why. The frame now states it.
        # Either the two texts are the same, or the frame carries the reason
        # they are not. A difference with NO recorded reason is a defect in
        # this method itself: it is logged loudly, recorded in the trace, and
        # still declared to the client — an unexplained replacement is never
        # delivered as though the text had never changed.
        _streamed_text = "".join(collected_tokens)
        _replaced = full_response != _streamed_text
        if _replaced and not kept_answer_reasons:
            logger.error(
                "the delivered answer differs from the streamed text and no "
                "screen recorded a reason, turn %s", turn_id)
            glass.emit("delivery", "replacement_unexplained", detail={
                "source": route_result.source,
                "streamed_chars": len(_streamed_text),
                "kept_chars": len(full_response)})
            kept_answer_reasons.append(
                "the answer was changed after it was shown and the reason was "
                "not recorded")
        elif _replaced:
            glass.emit("delivery", "replacement_explained", detail={
                "source": route_result.source,
                "reasons": list(kept_answer_reasons),
                "streamed_chars": len(_streamed_text),
                "kept_chars": len(full_response)})
        _replacement_reason = ("; ".join(kept_answer_reasons)
                               if _replaced else None)

        # Send stream_end
        await ctx.ws.send_json({
            "type": "stream_end",
            "turn_id": turn_id,
            "full_response": full_response,
            # True when the kept answer is not the text that was streamed; the
            # reason is a plain-language sentence the page shows beside it, and
            # it is never null while replaced_streamed_text is true.
            "replaced_streamed_text": _replaced,
            "replacement_reason": _replacement_reason,
            "source": route_result.source,
            "used_llm": True,
            "escalated": route_result.escalated,
            # Per-turn routing confidence (semantic cosine score); set when the
            # turn reached P2 (llm_tools/llm_freeform always do), else None.
            # The turn's own, from its result, as on the other two frames.
            "confidence": route_result.route_confidence,
            # Phone-a-friend OFFER (decision #4): advisory string or null, decided
            # above after the screens. The client renders an "Ask my frontier
            # model" affordance when present; accepting it sends a
            # frontier_escalate message (consent modal + user_consented=True).
            "escalation_offer": _offer,
            "stats": {
                "total_ms": round(elapsed_ms, 1),
                "tokens": len(collected_tokens),
                "tool_calls_count": len(tool_calls_made),
            },
        })
        glass.emit("delivery", "reply_sent", detail={"boundary": "stream_end"})
        # M1 (d)-closure: the streamed freeform/tool path historically emitted NO
        # route_completed (it early-returns from route(decide_only=True) before
        # _record). Glass records the delivered bytes here so this path — where
        # the session_7074c444 fabrication rode — is fully visible.
        # ⚠ `stream_chunks`, NOT `tokens`. glass._SECRET_KEY_RE matches "token"
        # as a SUBSTRING, so a key named `tokens` — a plain chunk COUNT — was
        # redacted to "<redacted:tokens>" and the count was unreconstructible from
        # the trace. The redactor is correct and stays untouched (weakening a
        # credential rule to rescue a metric is the wrong trade); the key is named
        # so it is not credential-shaped. Do not rename this back. The
        # client-facing `stats.tokens` on stream_end above is a separate field with
        # real consumers and keeps its name.
        glass.emit("delivery", "final", detail={
            "iface": "web", "text": for_the_person(full_response),
            "source": route_result.source,
            "streamed": True, "stream_chunks": len(collected_tokens),
            "tool_calls": len(tool_calls_made),
            "answer_linkage": _stream_link.as_detail()},
            dur_ms=elapsed_ms)



    async def _process_llm_stream(
        self,
        ctx: ConnectionContext,
        turn_id: str,
        queue: asyncio.Queue,
        sentinel: object,
        collected_tokens: list[str],
        tool_calls_made: list[ToolCall],
        tool_results: list[ToolResult],
        messages: list[Message],
        tool_schemas: list,
        syntheses: list | None = None,
        *,
        search_ask: "Any" = None,
        turn_text: str = "",
        refusals_told: list | None = None,
        code_owned: list[str] | None = None,
        tried: list | None = None,
    ) -> str:
        """Process items from the LLM generator queue.

        Handles text tokens (sent as stream_token), ToolCall objects
        (gate check + execution), and error/sentinel signals.
        Returns the complete response text. Each synthesis asked for after a
        dispatch is appended to `syntheses` as it came back (None: none did).

        ``search_ask`` is the router's reading of this turn, the person's word
        for a web search or None; every call the model emits is handed to the
        registry with it and as the model's own. ``turn_text`` is what the
        model was answering, staged as the question if a search is offered.
        Each refusal a call met and was told in is appended to
        ``refusals_told``, so the screens after the stream can keep it.
        ``tried`` holds the finish reason of the turn's one more try, made here
        after a call that was refused for how the model wrote it.
        """
        tried = [] if tried is None else tried
        while True:
            item = await queue.get()

            if isinstance(item, WaitEnded):
                raise item
            if turn_ended():
                raise TurnStopped(tool_results)

            if item is sentinel:
                break

            if isinstance(item, tuple) and item[0] == "__error__":
                if not isinstance(item[1], ModelBusy):
                    logger.error("LLM streaming error: %s", item[1])
                raise item[1]

            if isinstance(item, str):
                # Text token — send to client
                collected_tokens.append(item)
                await ctx.ws.send_json({
                    "type": "stream_token",
                    "turn_id": turn_id,
                    "token": item,
                })

            elif isinstance(item, ToolCall):
                # The call as the router dispatches it
                # (ConversationRouter.ground_model_call): a reading with filters
                # behind it is made alone; a package call the model built without
                # its object takes the object the person named, or the turn asks
                # the one question that names what is missing and runs nothing
                # (ground_package_call). The grounding reads
                # and writes the turn's notes on its conversation, so it is
                # made inside this connection's binding, as every router call
                # after route() is: this loop runs on the event loop's thread,
                # where no binding is held (_bound).
                ground = getattr(self._router, "ground_model_call", None)
                grounded = (self._bound(ctx, ground, item, turn_text)
                            if callable(ground) else item)
                if isinstance(grounded, str):
                    # The router's own question, in code-owned words: it is
                    # the turn's answer alone, as on the route
                    # (_package_call_ask), and no delivery screen reads it.
                    collected_tokens.clear()
                    collected_tokens.append(grounded)
                    if code_owned is not None:
                        code_owned.append("package_call_ask")
                    await ctx.ws.send_json({
                        "type": "stream_token",
                        "turn_id": turn_id,
                        "token": grounded,
                    })
                    break
                if isinstance(grounded, ToolCall):
                    item = grounded
                # Tool call detected mid-stream — handle with gate
                tool_calls_made.append(item)

                # Hop-1 ack (perceived-latency), sent HERE and once per turn,
                # because this is the first moment the turn is known to be
                # taking an action rather than merely permitted to. The line
                # still asserts nothing about the OUTCOME, so it composes with
                # success, a gate prompt and a refusal alike — including the
                # two refusals immediately below, where the turn did ask for an
                # action. What it no longer does is appear on a turn that
                # resolves without executing anything.
                if len(tool_calls_made) == 1 and not tried and self._filler.available:
                    await ctx.ws.send_json({
                        "type": "tool_ack",
                        "turn_id": turn_id,
                        "text": self._filler.hop1(),
                    })

                # ── THE ROUTER'S GATE ON THE MODEL'S CALL ──────────────────
                # Asked first, as the router's model stage asks it before the
                # registry (ConversationRouter.model_call_refused): a run whose
                # last word a "?" may belong to is not made, whichever reading
                # the model chose, and it is told below in the gate's own
                # words, as every call that ran nothing is told. A screen's
                # regeneration's call is handed back through this loop, so it
                # is asked too. Only a ToolResult is a refusal. The gate is
                # asked directly: a router without it fails the turn closed,
                # and the call is never dispatched ungated.
                held = self._bound(ctx, self._router.model_call_refused,
                                   item, turn_text)
                if not isinstance(held, ToolResult):
                    held = None

                # ── FORBIDDEN (gating model §3/§5/§6) ──────────────────────
                # A Z3 write/state-change — system-critical files OR InterGen's
                # own substrate — is never performed and never prompted. This is
                # the no-self-modification keystone: even a flawless injection
                # can't make InterGen weaken InterGen. Transparent anti-HAL
                # refusal (states what/why + "you can do it yourself"), then the
                # turn ends. The user may still do it manually; InterGen won't.
                from intergen.tool_registry import _effective_before_gate
                from intergen.zones import forbidden_reason
                refusal = forbidden_reason(
                    item.name, item.arguments,
                    provenance=_effective_before_gate(
                        item, ctx.conversation.ingress_tracker).value)
                if refusal and held is None:
                    logger.info(
                        "Gate: FORBIDDEN Z3 action %s — transparent refusal",
                        item.name,
                    )
                    collected_tokens.append(refusal)
                    await ctx.ws.send_json({
                        "type": "stream_token",
                        "turn_id": turn_id,
                        "token": refusal,
                    })
                    break

                # SINGLE GATE: the registry's execute() below is the ONE
                # gate point. Only the two non-overridable governance classes
                # (hash_integrity / owner_only) are pre-checked here — they live
                # in governance.evaluate, NOT the registry's verify_tool_call, so
                # without this pre-check routing all gating through the registry
                # would silently regress them (governance parity). Everything
                # else — the AUTH-PROMPT consent card, the egress-scan review — is
                # rendered by the registry through the review_callback bridge, so
                # there is NO double gate (the prior code gated here AND again in
                # execute() with review_callback=None → registry fail-closed and
                # denied every held action: the incoherent offer/deny loop).
                if held is None and self._governance_hard_deny(item):
                    # The action and why it did not run, with no offer to
                    # carry the refused call out (refusal_without_handoff).
                    from intergen.tool_registry import (
                        REFUSED_WITHOUT_REVIEW, refusal_without_handoff)
                    friendly = refusal_without_handoff(
                        item, outcome=REFUSED_WITHOUT_REVIEW)
                    collected_tokens.append(friendly)
                    await ctx.ws.send_json({
                        "type": "stream_token",
                        "turn_id": turn_id,
                        "token": friendly,
                    })
                    break

                # Execute the tool in a thread so a slow call (e.g. the
                # LLM-backed analyze_file, ~12s on the 2B) does NOT block the
                # event loop, and so a hop-2 "still working" nudge can fire if
                # it crosses the slow-lane threshold while the call finishes.
                # The review_callback bridges the registry's synchronous gate
                # (running here in the worker thread) to the async web consent
                # card on the event loop — fail-closed to deny (single-gate review).
                if held is None:
                    # The router's gate above refused nothing: the dispatch
                    # gate is asked next, as the router's model stage asks it.
                    # THE DISPATCH GATE (ConversationRouter._gate_the_dispatch):
                    # the model's own call for an object the conversation holds
                    # (the staged offer, one refused or lapsed, a staged search or
                    # IPv6 offer) is not run; the person is asked once, on the
                    # stream, as the router asks off the panel.
                    _held = (self._router.gate_the_models_call(ctx.conversation, item)
                             if self._router is not None else None)
                    if _held is not None:
                        collected_tokens.append(_held.text)
                        await ctx.ws.send_json({
                            "type": "stream_token",
                            "turn_id": turn_id,
                            "token": _held.text,
                        })
                        break
                if held is not None:
                    # Not made: nothing ran, so the record is left alone, as
                    # the router's model stage leaves it.
                    tr = held
                elif self._tools:
                    from intergen.interfaces.provenance import (
                        ConversationTrustState, IngressTracker,
                    )
                    loop = asyncio.get_running_loop()
                    _review_cb = self._make_web_review_callback(
                        ctx, turn_id, loop,
                    )
                    from intergen.tool_registry import CallOrigin
                    _exec_ctx = glass.bind_context()
                    exec_future = loop.run_in_executor(
                        None,
                        lambda: _exec_ctx.run(
                            self._tools.execute,
                            item,
                            ingress_tracker=ctx.conversation.ingress_tracker,
                            trust_state=ctx.conversation.trust_state,
                            review_callback=_review_cb,
                            origin=CallOrigin.MODEL,
                            search_ask=search_ask,
                        ),
                    )
                    done, _pending = await asyncio.wait(
                        {exec_future}, timeout=_SLOW_TOOL_THRESHOLD_S)
                    if not done:
                        # Crossed the slow lane — reassure (hop-2) and keep the
                        # thinking pill alive, then wait for the real result.
                        if self._filler.available:
                            _args = item.arguments if isinstance(
                                item.arguments, dict) else {}
                            await ctx.ws.send_json({
                                "type": "tool_progress",
                                "turn_id": turn_id,
                                "text": self._filler.hop2(
                                    item.name, _args.get("action"),
                                    _args.get("service")),
                            })
                    tr = await exec_future
                    ctx.conversation.record_execution(tr, item)
                else:
                    # No registry: nothing ran, so it is told so below, never
                    # handed to the synthesis as a run that errored.
                    tr = ToolResult(
                        call_id=item.call_id,
                        name=item.name,
                        content="Tool registry not initialized.",
                        success=False,
                        executed=False,
                        outcome="unavailable",
                        refusal=("the assistant's tools are not ready yet, so "
                                 "nothing was run"),
                    )
                tool_results.append(tr)
                if turn_ended():
                    raise TurnStopped(tool_results)

                # A SEARCH THE PERSON DID NOT ASK FOR: the registry held it and
                # sent nothing. The person is offered it in the router's words,
                # the question staged on this conversation so "yes" next turn
                # runs it through the offer resolver; then the turn ends.
                from intergen.tool_registry import is_search_hold
                if is_search_hold(tr):
                    if self._router is not None:
                        # The held call's own query, shown and staged as shown.
                        offer = self._bound(
                            ctx, self._router._offer_a_held_search, turn_text,
                            query=(item.arguments or {}).get("query")
                            if isinstance(item.arguments, dict) else None)
                    else:
                        notice = web_search_route_notice()
                        if notice:
                            ctx.conversation.pending_search_offer = None
                        offer = notice or (
                            "I can search the web for that — nothing has been "
                            "searched yet.")
                    collected_tokens.append(offer)
                    await ctx.ws.send_json({
                        "type": "stream_token",
                        "turn_id": turn_id,
                        "token": offer,
                    })
                    break

                # A CALL THE MODEL MADE THAT LEAVES THE MACHINE, HELD BY THE
                # ROUTER'S FLOOR AT ITS DISPATCH: offered in the router's words
                # on this conversation, exactly what a yes runs shown; then the
                # turn ends.
                if is_model_call_hold(tr) and self._router is not None:
                    offer = self._bound(ctx, self._router.offer_a_held_model_call, item)
                    collected_tokens.append(offer)
                    await ctx.ws.send_json({
                        "type": "stream_token",
                        "turn_id": turn_id,
                        "token": offer,
                    })
                    break

                # REFUSED FOR NOTHING BUT HOW THE MODEL WROTE IT: one more try,
                # then an answer without a tool, as the route gives them
                # (ConversationRouter._try_llm_tools). The refusal's words are
                # the model's to read; the page shows each result of a turn as a
                # card, so this one, which ran nothing, is left out of them.
                from intergen.tool_registry import refused_as_written
                why = refused_as_written(item, tr, turn_text)
                if why:
                    tool_calls_made.pop()
                    tool_results.pop()
                    first = len(collected_tokens)
                    again: asyncio.Queue = asyncio.Queue()
                    if not tried and await self._tried_once_more(
                            item, why, messages, tool_schemas, tried, again):
                        again.put_nowait(sentinel)
                        await self._process_llm_stream(
                            ctx, turn_id, again, sentinel, collected_tokens,
                            tool_calls_made, tool_results, messages, tool_schemas,
                            syntheses, search_ask=search_ask, turn_text=turn_text,
                            refusals_told=refusals_told, code_owned=code_owned, tried=tried)
                        return "".join(collected_tokens[first:])
                    _ctx = glass.bind_context()
                    answer = await asyncio.get_running_loop().run_in_executor(
                        None, lambda: _ctx.run(
                            self._bound, ctx, self._router.answer_without_a_tool, messages, item, tr))
                    if syntheses is not None:
                        syntheses.append(answer)
                    if answer is None and code_owned is not None:
                        code_owned.append("empty_response")
                    collected_tokens.append(
                        answer.text if answer else self._llm._EMPTY_RESPONSE_FALLBACK)
                    await ctx.ws.send_json({
                        "type": "stream_token", "turn_id": turn_id,
                        "token": collected_tokens[-1],
                    })
                    return "".join(collected_tokens[first:])

                # GATE REFUSAL / HONEST HANDOFF: the registry did NOT run
                # the action (not executed) and it did not succeed — the user
                # denied the consent card, or there was no surface to collect
                # consent. NEVER feed the "denied"/"refused" result to the model
                # (a small local model paraphrases it as "blocked by the safety
                # layer" / "insufficient privileges"). Instead deliver a
                # deterministic, plain-language message: the 3-part honest handoff
                # (name the action, why it can't proceed here, the exact command)
                # for a real state-changing action, or the warm friendly refusal
                # otherwise — then end the turn. (executed=False + success=False
                # is the gate-refusal signal; a tool that ran and merely exited
                # non-zero is executed=True and still synthesizes below.) A
                # result carrying a boundary's own words (`refusal`) is told in
                # them here too, the image gate's after its capture ran.
                if ((not tr.executed or getattr(tr, "refusal", ""))
                        and not tr.success):
                    handoff = self._gate_refusal_message(item, tr)
                    if refusals_told is not None:
                        refusals_told.append(handoff)
                    collected_tokens.append(handoff)
                    await ctx.ws.send_json({
                        "type": "stream_token",
                        "turn_id": turn_id,
                        "token": handoff,
                    })
                    break

                content_answer = ConversationRouter._content_result_answer(tr)
                if content_answer is not None:
                    collected_tokens.append(content_answer)
                    await ctx.ws.send_json({
                        "type": "stream_token",
                        "turn_id": turn_id,
                        "token": content_answer,
                    })
                    break
                reading = render_system_reading(turn_text, item, tr)
                if reading is not None:
                    collected_tokens.clear()
                    collected_tokens.append(reading)
                    if code_owned is not None:
                        code_owned.append("system_reading")
                    await ctx.ws.send_json({
                        "type": "stream_token", "turn_id": turn_id, "token": reading,
                    })
                    break
                # A CALL THAT CHANGED SOMETHING, OR FAILED TO, is told in the
                # code's words from the tool's own result, the router's one
                # renderer (tool_registry.success_line and failure_line), never
                # the model's paraphrase: asked to say what a write did, the
                # model said "the command was added to the file" over a result
                # that said the file was created.
                from intergen.tool_registry import failure_line, success_line
                get_tool = getattr(self._tools, "get_tool", None)
                tool_obj = get_tool(item.name) if callable(get_tool) else None
                told = (success_line(item, tr.content, tool_obj) if tr.success
                        else failure_line(item, tr, tool_obj))
                if told:
                    # The line alone, as the route serves it: what the model said
                    # before its call was written without the result, and the
                    # screens below, which would read it, read "It reported:" and
                    # "It printed:" as a model's account of an output and served
                    # the tool's raw output in the line's place.
                    collected_tokens.clear()
                    collected_tokens.append(told)
                    if code_owned is not None:
                        code_owned.append(ConversationRouter.ACT_TOLD)
                    await ctx.ws.send_json({
                        "type": "stream_token",
                        "turn_id": turn_id,
                        "token": told,
                    })
                    break

                # Ask LLM to synthesize the tool result. Feed the model the
                # structured summary when the tool provides one (G3-22 real
                # fix); the user still gets full tr.content via tool_executed.
                # Synthesize on FAILURE too: a non-zero exit is frequently
                # benign and informative (lpstat with no CUPS scheduler, grep
                # with no match, diff finding differences). Gating on success
                # left the web UI showing only a raw red ✗ card with stderr and
                # no answer — the operator's "list the printers errored out".
                # The model explains the outcome from tr.content either way;
                # the ✗ card still honestly reports the exit alongside it.
                if self._llm and tr.content:
                    # A model call of up to 400 tokens: called here in the
                    # coroutine it held the event loop, so no frame of any
                    # connection was served while it ran, a /clear for this one
                    # included. It runs in the default executor under the
                    # turn's bound context, as the regenerations do, so it also
                    # stops with the turn (llm.py).
                    _synth_ctx = glass.bind_context()
                    # A picture the tool produced (a screen capture, admitted
                    # at the registry) rides into synthesis as an image part;
                    # the keyword travels only when there is one.
                    _synth_kw = ({"image_data": tr.image_data}
                                 if getattr(tr, "image_data", None) else {})
                    synthesis = await asyncio.get_running_loop().run_in_executor(
                        None,
                        lambda: _synth_ctx.run(
                            self._llm.continue_after_tool_call,
                            messages, item, tr.model_summary or tr.content,
                            success=tr.success, **_synth_kw))
                    if synthesis and synthesis.text:
                        collected_tokens.append(synthesis.text)
                        await ctx.ws.send_json({
                            "type": "stream_token",
                            "turn_id": turn_id,
                            "token": synthesis.text,
                        })
                    elif (getattr(tr, "executed", False)
                          and not getattr(tr, "blocked", False)):
                        # M8-2 RESULT DELIVERY INVARIANT: the command RAN and its
                        # result carries content, but synthesis produced no token —
                        # the dispatched-but-discarded seam that shipped an empty
                        # answer (the blank-reply net below is guarded OFF once
                        # tool_results is non-empty). Deliver the tool's own
                        # summary/content so its value is NEVER discarded, and name
                        # the defect loudly. A command that ran and FAILED is served
                        # its own output too, as the router's dispatch branch answers
                        # from the tool's output when no synthesis came back, failed
                        # or not: its error is the answer, and an empty reply under
                        # its failed card says nothing.
                        _raw = tr.model_summary or tr.content
                        collected_tokens.append(_raw)
                        await ctx.ws.send_json({
                            "type": "stream_token",
                            "turn_id": turn_id,
                            "token": _raw,
                        })
                        glass.emit("delivery", "dispatch_unconsumed", detail={
                            "tool": tr.name, "reason": "synthesis_empty_delivered_raw",
                            "recovered": True})
                        logger.warning(
                            "M8-2: tool %s executed (success=%s) but synthesis "
                            "yielded no token; delivered raw content (turn %s)",
                            tr.name, tr.success, turn_id)
                    # What came back, for the draft's verdict (None: nothing).
                    if syntheses is not None:
                        syntheses.append(synthesis)

                break  # one tool call per turn (current limitation)

        return "".join(collected_tokens)

    async def _tried_once_more(self, call: ToolCall, why: str, messages: list[Message],
                               tool_schemas: list, tried: list, items: asyncio.Queue) -> bool:
        """The turn's one more try: the model asked again with the same tools,
        told of ``call`` and ``why`` it was refused (tool_registry.one_more_try;
        the turn's ``messages`` keep it, so the screens read it as the code's).
        What it hands over is put into ``items`` as the stream's own items are,
        its finish reason into ``tried``. False when it handed over nothing."""
        from intergen.tool_registry import one_more_try
        glass.emit("decision", "one_more_try", detail={
            "tool": call.name, "arguments": call.arguments, "why": why})
        messages.append(ContextMessage(role=MessageRole.USER, content=one_more_try(call, why)))

        def asked() -> list:
            handed = list(glass.called("web_stream:one_more_try", self._llm.stream_with_tools(
                messages, tools=tool_schemas)))
            tried.append(getattr(self._llm, "_last_finish_reason", None))
            return handed

        _ctx = glass.bind_context()
        handed = await asyncio.get_running_loop().run_in_executor(None, lambda: _ctx.run(asked))
        for item in handed:
            items.put_nowait(item)
        return bool(handed)

    @staticmethod
    def _card_action_description(tool_call: ToolCall) -> tuple[str, str]:
        """(what, command) for the in-web review card (the review card).

        The rendering itself lives in tool_registry.card_action_description,
        because the router needs the same sentence and the same command when a
        dispatch it drove is denied at the card. This stays as the name the web
        surface already calls.
        """
        from intergen.tool_registry import card_action_description
        return card_action_description(tool_call)

    @staticmethod
    def _handoff_command(tool_call: ToolCall) -> str:
        """The concrete command to hand a user for an action they can run
        themselves, or empty when the action has no such line."""
        from intergen.tool_registry import handoff_command
        return handoff_command(tool_call)

    def _gate_refusal_message(self, tool_call: ToolCall, tr: ToolResult) -> str:
        """User-facing line when the registry did NOT run a held/denied action.

        One renderer serves every surface (tool_registry.gate_refusal_message):
        a blocked action gets the plain refusal and is never handed a command to
        run, and a normal state-changing action that was denied or had no
        consent surface gets the 3-part honest handoff. The tool object is
        looked up here because the risk tier is read from it.
        """
        from intergen.tool_registry import gate_refusal_message
        tool_obj = (self._tools.get_tool(tool_call.name)
                    if self._tools else None)
        return gate_refusal_message(tool_call, tr, tool_obj)

    async def _evaluate_tool_with_gate(
        self,
        ctx: ConnectionContext,
        turn_id: str,
        tool_call: ToolCall,
        decision: "DispatchDecision | None" = None,
        *,
        precise: bool = False,
    ) -> str:
        """Evaluate a tool call through governance and provenance gate.

        If the tool requires review, sends a gate_prompt to the client,
        pauses the stream, and awaits a gate_decision via a Future.
        Returns "approved" if the tool can execute, "denied" otherwise. With
        ``precise`` a call nobody decided says what became of it, as
        _render_review_card does, and a call governance refuses outright is
        "refused_outright".

        `decision` (optional): when the registry drives this via the web
        review_callback bridge, the registry's DispatchDecision carries the full
        reason set (governance + any Sentinel egress-scan flag) so the card can
        render them — the reasons the standalone web gate never sees.
        """
        tool_call_id = getattr(tool_call, 'call_id', None) or uuid.uuid4().hex[:12]

        # Risk tier from the tool registry — read-only via each tool's enumerated
        # AUTO allowlist; privileged/state-changing otherwise.
        from intergen.tool_registry import _classify_risk_tier
        from intergen.interfaces.provenance import ToolRiskTier, INGRESS_TOOLS_V1
        tool_obj = (self._tools.get_tool(tool_call.name)
                    if self._tools else None)
        risk_tier = _classify_risk_tier(
            tool_obj, tool_call.arguments, tool_call.name,
        )

        # ── FREE: read-only actions (gating model §5) ──────────────────────
        # A read-only action changes nothing and needs no escalation, so it is
        # auto-approved with NO gate prompt — reading your own machine's state
        # must never pop a governance card (PRIME DIRECTIVE). The one carve-out
        # is ingress tools (read_file / web_search / …), whose RESULT can carry
        # injection bytes; that is the separate content-trust axis, which still
        # applies, so those keep the inline gate.
        if (risk_tier == ToolRiskTier.READ_ONLY
                and tool_call.name not in INGRESS_TOOLS_V1):
            logger.info(
                "Gate: auto-approving read-only %s (FREE per gating model)",
                tool_call.name,
            )
            return "approved"

        # Governance evaluation (AUTH-PROMPT, gating model §5/§6). After FREE
        # reads and FORBIDDEN Z3 actions are handled above, what's left is a
        # permitted-by-the-OS state-change. The autonomy tier does NOT hard-block
        # it: a tier / owner / cooldown shortfall is the signal to ASK, not to
        # refuse. We route to the consent prompt (Allow once / Allow conversation
        # / Deny) and let the user authorize; the actual privileged execution is
        # then OS-enforced (systemd+polkit / pkexec). The ONE hard denial is a
        # hash_integrity failure — governance itself may be compromised, which is
        # never user-overridable.
        # Two block classes are NOT user-overridable and never become an
        # AUTH-PROMPT: a hash_integrity failure (governance itself may be
        # compromised) and an owner_only action (modify_governance / model /
        # signing key / bootloader / secure-boot — Z3 trust-chain + self
        # substrate; operator-deliberate, never the assistant's to take, even
        # with user consent at this layer). owner_only is also caught earlier by
        # zones.forbidden_reason → transparent refusal; this is the backstop.
        # The two non-overridable block classes — a hash_integrity failure and
        # an owner_only action — live ONLY in governance.evaluate (NOT in the
        # registry's verify_tool_call), so this pre-check is what preserves them
        # when the single registry gate drives the card (governance parity).
        # Extracted to _governance_hard_deny so the streaming + fast paths run the
        # identical pre-check before handing execution to the registry.
        if self._governance_hard_deny(tool_call):
            logger.error(
                "Gate: non-overridable block — refusing %s",
                tool_call.name,
            )
            await ctx.ws.send_json({
                "type": "gate_resolved",
                "tool_call_id": tool_call_id,
                "decision": "deny",
            })
            return "refused_outright" if precise else "denied"

        # AUTH-PROMPT — render the consent card and await the user's decision.
        # Card rendering is shared with the registry-driven bridge through
        # _render_review_card (the SINGLE card surface), so the standalone web
        # gate and the registry's review_callback show one identical card.
        return await self._render_review_card(
            ctx, turn_id, tool_call, risk_tier, decision, precise=precise,
        )

    def _governance_hard_deny(self, tool_call: ToolCall) -> bool:
        """True when governance HARD-denies this call — hash_integrity or
        owner_only, the two non-overridable classes.

        These live ONLY in governance.evaluate, NOT in the registry's
        verify_tool_call, so this is kept as a PRE-CHECK on every surface
        (standalone web gate + streaming + fast/offer) that runs BEFORE the
        single registry gate. Without it, routing all gating through the
        registry callback would silently regress the hash_integrity / owner_only
        hard-deny (governance parity — confirmed 2026-07-14). Read-only
        non-ingress calls and an absent governance both return False (nothing to
        hard-deny)."""
        if not self._governance:
            return False
        from intergen.tool_registry import _classify_risk_tier
        from intergen.interfaces.provenance import ToolRiskTier, INGRESS_TOOLS_V1
        tool_obj = (self._tools.get_tool(tool_call.name)
                    if self._tools else None)
        risk_tier = _classify_risk_tier(
            tool_obj, tool_call.arguments, tool_call.name,
        )
        if (risk_tier == ToolRiskTier.READ_ONLY
                and tool_call.name not in INGRESS_TOOLS_V1):
            return False
        tool_call_id = getattr(tool_call, 'call_id', None) or uuid.uuid4().hex[:12]
        gov_decision = self._governance.evaluate(
            tool_call_id=tool_call_id,
            tool_name=tool_call.name,
            risk_tier=risk_tier.value,
            tool_category=tool_call.name,
        )
        if gov_decision.allowed:
            return False
        blocked_gates = {c.gate_name for c in gov_decision.checks
                         if not c.passed}
        return bool(blocked_gates & {"hash_integrity", "owner_only"})

    async def _render_review_card(
        self,
        ctx: ConnectionContext,
        turn_id: str,
        tool_call: ToolCall,
        risk_tier: "ToolRiskTier",
        decision: "DispatchDecision | None" = None,
        *,
        precise: bool = False,
        card_id: str | None = None,
    ) -> str:
        """Render the review card, await the user's decision, return
        "approved" / "denied".

        ``card_id`` is the id the card is raised under; the review bridge names
        it, so that it can end this card itself at its own deadline.

        With ``precise`` a card nobody decided says what became of it instead
        of "denied": "timed_out" (unanswered before its deadline), "refused"
        (a card under the same id was already open) or "ended" (a conversation
        boundary ended it). The review bridge asks for this, so the registry's
        record never names the person for a denial they did not give.

        The SINGLE card surface. Called both by the standalone web gate
        (_evaluate_tool_with_gate) and, in production, by the registry-driven
        review_callback bridge (_make_web_review_callback) — which passes the
        registry's full DispatchDecision so the card can show the complete reason
        set (governance + any Sentinel egress-scan FLAG the standalone web gate
        never sees). Renders UNCONDITIONALLY: the caller has already decided a
        review is required, so there is deliberately NO free-read short-circuit
        here — that would silently bypass an ingress-scan FLAG raised on an
        otherwise read-only tool."""
        tool_call_id = (card_id or getattr(tool_call, 'call_id', None)
                        or uuid.uuid4().hex[:12])

        # In-web review card (the review card) — mirrors the desktop r66
        # card, translated to user language. `what` = the action in plain terms;
        # `command` = the concrete command for transparency; `classification` =
        # the COMPUTED tier as a user sentence (never the raw "privileged state
        # changing" label); `footer` states the polkit boundary up front on every
        # card. The card is a trust surface: it shows what was actually
        # classified, and the administrator prompt is the real authorization.
        # Every field of the act is shown through the display sanitizer the
        # branded dialog applies (consent_dialog_sanitize.sanitize_for_display):
        # a character that reorders, hides or does not print is shown as its
        # 〈U+XXXX〉 badge. The page, the panel (the same page) and the console
        # all render these fields as sent here; the call itself is untouched.
        from intergen.consent_dialog_sanitize import sanitize_for_display
        from intergen.tool_registry import (
            card_footer, classification_sentence, read_before_sentence, written_text)
        card_what, card_command = self._card_action_description(tool_call)
        card = {
            "what": sanitize_for_display(card_what or ""),
            "command": sanitize_for_display(card_command or ""),
            "classification": classification_sentence(risk_tier, tool_call.name),
            "footer": card_footer(risk_tier),
            "actions": ["approve", "deny"],
        }
        # The registry-driven bridge passes the full DispatchDecision so any
        # Sentinel egress-scan reason (which the standalone web gate never sees)
        # is surfaced on the card, not silently folded away.
        if decision is not None and getattr(decision, "reason", None):
            card["reason"] = sanitize_for_display(str(decision.reason))
        # A file write's card holds the text that will stand in the file, whole,
        # and what was read from outside in this conversation before it.
        if tool_call.name == "write_file":
            written = written_text(tool_call)
            if written is not None:
                card["text_heading"] = sanitize_for_display(written[0])
                card["text"] = sanitize_for_display(written[1])
            read_before = (
                getattr(decision, "read_before", "") if decision is not None
                else read_before_sentence(
                    tool_call.name, ctx.conversation.ingress_tracker))
            if read_before:
                card["read_before"] = sanitize_for_display(str(read_before))

        gate_prompt_msg = {
            "type": "gate_prompt",
            "turn_id": turn_id,
            "tool_call_id": tool_call_id,
            "action": json.dumps(tool_call.arguments)[:200],
            "tool_name": tool_call.name,
            "provenance": {
                "classification": (
                    tool_call.source_of_request.value
                    if hasattr(tool_call, 'source_of_request')
                    and tool_call.source_of_request
                    else "user_direct"
                ),
            },
            "governance_check": None,
            # The computed tier, never a fixed label — the consent card is a
            # trust surface and must state what the system actually classified.
            "risk_tier": risk_tier.value,
            "card": card,
            "blocked_by": "provenance_gate",
        }

        # One card per id. The id is the model's own when it supplies one, and
        # a second card registered under an id already open would replace the
        # first card's waiter: the person's decision would reach only one of
        # them, and the other would wait out its timeout and report a denial
        # nobody gave. The second is refused, and sends no frame, because the
        # id on screen belongs to the first.
        if tool_call_id in ctx.open_gates:
            logger.error(
                "Review card refused: a card for tool call %s is already open "
                "on this connection (client=%s)", tool_call_id, ctx.client_id)
            return "refused" if precise else "denied"

        # Register this card's own waiter under this card's own id BEFORE the
        # prompt goes out: a decision that arrives between the frame and the
        # registration would otherwise find no open card.
        future = asyncio.get_running_loop().create_future()
        ctx.open_gates[tool_call_id] = future
        ctx.gate_stops[tool_call_id] = bound_turn_stop()

        _timeout_reason = ""
        try:
            # The prompt is sent inside the try, so a prompt that cannot be
            # sent still takes this card's waiter with it.
            await ctx.ws.send_json(gate_prompt_msg)
            glass.emit("consent", "review_card_shown", detail={
                "card_id": tool_call_id,
                "tool": gate_prompt_msg.get("tool_name"),
                "call_name_missing": getattr(tool_call, "name", None) is None,
                "frame": gate_prompt_msg,
            })
            user_decision = await asyncio.wait_for(
                future, timeout=_REVIEW_CARD_TIMEOUT_S)
        except asyncio.TimeoutError:
            user_decision = "deny"
            # Carried on the card's one resolution frame below. This branch
            # used to send a frame of its own and then fall through to the
            # ordinary one, so a card that timed out was resolved twice, the
            # second time without its reason.
            _timeout_reason = "Gate prompt timed out after 5 minutes."
        finally:
            # This card's own waiter and nothing else: once this card has
            # ended, its id may already belong to the next card.
            if ctx.open_gates.get(tool_call_id) is future:
                del ctx.open_gates[tool_call_id]
                ctx.gate_stops.pop(tool_call_id, None)
            # Popped here, on every exit, so a card whose task the boundary
            # cancels does not leave its reason behind on the connection.
            _end_reason = ctx.gate_end_reasons.pop(tool_call_id, "")

        if _end_reason:
            # A conversation boundary ended this card and has already sent its
            # resolution frame with this reason (_end_conversation_work), so a
            # "denied" the person did not type does not read as one they did.
            glass.emit("consent", "review_card_answer", detail={
                "card_id": tool_call_id,
                "tool": gate_prompt_msg.get("tool_name"),
                "call_name_missing": getattr(tool_call, "name", None) is None,
                "answer": None, "outcome": "ended",
            })
            return "ended" if precise else "denied"
        resolved_msg = {
            "type": "gate_resolved",
            "tool_call_id": tool_call_id,
            "decision": user_decision,
        }
        if _timeout_reason:
            resolved_msg["reason"] = _timeout_reason
        outcome = ("timed_out" if _timeout_reason else
                   "approved" if user_decision in ("allow", "allow_conversation")
                   else "denied")
        glass.emit("consent", "review_card_answer", detail={
            "card_id": tool_call_id,
            "tool": gate_prompt_msg.get("tool_name"),
            "call_name_missing": getattr(tool_call, "name", None) is None,
            "answer": None if _timeout_reason else user_decision,
            "outcome": outcome,
        })
        await ctx.ws.send_json(resolved_msg)

        if precise and _timeout_reason:
            return "timed_out"
        return ("approved"
                if user_decision in ("allow", "allow_conversation")
                else "denied")

    def _make_web_review_callback(
        self,
        ctx: ConnectionContext,
        turn_id: str,
        loop: "asyncio.AbstractEventLoop",
    ) -> "Callable[[ToolCall, Any], str]":
        """Build the sync review_callback the registry's execute() invokes when
        it holds a call for review — the gate bridge.

        The registry gate is synchronous and (on the streaming path) runs in a
        WORKER thread; the web card is async and lives on the event loop. This
        bridges the two: it schedules _render_review_card on `loop` and blocks
        the worker thread for the verdict via run_coroutine_threadsafe.

        FAIL-CLOSED on EVERY branch — any exception, or the outer timeout, returns
        REVIEW_FAILED, which runs nothing, so a bridge failure can NEVER let a
        held action through. Returns "allow_once" on approval, never
        "allow_conversation": a web card is a per-action consent, and the
        registry already downgrades allow_conversation to allow_once for
        privileged calls. "deny" is returned for the person's own Deny; a card
        nobody decided returns the registry's word for what became of it, so the
        record does not name the person for a denial they did not give."""
        from intergen.tool_registry import (
            REFUSED_WITHOUT_REVIEW, REVIEW_ENDED, REVIEW_FAILED, REVIEW_REFUSED,
            REVIEW_TIMED_OUT, _classify_risk_tier,
        )
        answers = {
            "approved": "allow_once",
            "denied": "deny",
            "timed_out": REVIEW_TIMED_OUT,
            "refused": REVIEW_REFUSED,
            "ended": REVIEW_ENDED,
        }

        def _callback(call: "ToolCall", decision: "Any") -> str:
            try:
                # The card of a held run says it when the command holds a
                # pattern word that is not expanded, in the route's words;
                # once, whether or not the route's own surface already joined
                # it. Inside the try, so a failure here fails closed too.
                decision = pattern_note_on_decision(call, decision)
                # Parity pre-check (single-gate review): the fast/offer path funnels its held
                # dispatches through THIS bridge instead of the streaming path's
                # :1752 forbidden check + _governance_hard_deny pre-check, so run
                # the same two hard-deny classes here. A forbidden Z3 action or a
                # hash_integrity/owner_only hard-deny NEVER reaches a consent card
                # — it fails closed, recorded as refused without review: no card
                # was raised, so no person refused it. Idempotent for the
                # streaming path (already pre-checked before execute()).
                from intergen.zones import forbidden_reason
                if forbidden_reason(call.name, call.arguments):
                    return REFUSED_WITHOUT_REVIEW
                if self._governance_hard_deny(call):
                    return REFUSED_WITHOUT_REVIEW
                tool_obj = (self._tools.get_tool(call.name)
                            if self._tools else None)
                risk_tier = _classify_risk_tier(
                    tool_obj, call.arguments, call.name,
                )
                card_id = (getattr(call, "call_id", None)
                           or uuid.uuid4().hex[:12])
                fut = asyncio.run_coroutine_threadsafe(
                    self._render_review_card(
                        ctx, turn_id, call, risk_tier, decision, precise=True,
                        card_id=card_id,
                    ),
                    loop,
                )
                try:
                    outcome = fut.result(timeout=_GATE_BRIDGE_TIMEOUT_S)
                except TimeoutError:
                    # The bridge gives up: the review has failed and nothing
                    # runs, so the card must not stay answerable on the page.
                    self._end_card_the_bridge_gave_up_on(ctx, card_id, loop)
                    fut.cancel()
                    raise
            except Exception as exc:  # noqa: BLE001 — ANY failure fails closed
                logger.error(
                    "web review bridge failed for %s: %s — nothing was approved",
                    getattr(call, "name", "?"), type(exc).__name__,
                )
                return REVIEW_FAILED
            return answers.get(outcome, REVIEW_FAILED)

        return _callback

    def _end_card_the_bridge_gave_up_on(
        self,
        ctx: ConnectionContext,
        card_id: str,
        loop: "asyncio.AbstractEventLoop",
    ) -> None:
        """From the bridge's worker thread: end the card it gave up on, on the
        event loop, as a conversation boundary ends a card — off the open
        cards, its reason recorded, its waiter resolved, and its one resolution
        frame sent with the reason, so a decision that arrives later finds no
        card. Best-effort: the review has failed either way."""
        async def _end() -> None:
            future = ctx.open_gates.pop(card_id, None)
            ctx.gate_stops.pop(card_id, None)
            if future is None or future.done():
                return
            ctx.gate_end_reasons[card_id] = _BRIDGE_DEADLINE_REASON
            future.set_result("deny")
            await ctx.ws.send_json({
                "type": "gate_resolved",
                "tool_call_id": card_id,
                "decision": "deny",
                "reason": _BRIDGE_DEADLINE_REASON,
            })
        try:
            asyncio.run_coroutine_threadsafe(_end(), loop).result(timeout=5.0)
        except Exception as exc:  # noqa: BLE001 — the verdict is already failed
            logger.error("could not end the review card %s at the bridge's "
                         "deadline: %s", card_id, type(exc).__name__)

    # -- Server→Client broadcast helpers ------------------------------------

    def _build_system_status(self) -> dict[str, Any]:
        """Build system_status message per protocol §7."""
        status: dict[str, Any] = {
            "type": "system_status",
            "uptime_seconds": round(time.monotonic() - self._startup_time),
            "connections": {
                "total": len(self._connections),
                "web": sum(1 for c in self._connections.values()
                           if c.source_interface == "web"),
                "console": sum(1 for c in self._connections.values()
                               if c.source_interface == "console"),
            },
        }
        # Engine readiness — the daemon + transport can be fully up while no
        # local inference server is running (model not yet downloaded, or it
        # failed to start), in which case a sent message fails with an opaque
        # error. Surface a coherent ready flag so the panel can show an
        # actionable "run intergen setup" banner instead. Derived solely from
        # llama_manager.is_running() (avoids the health.py attr issues).
        llama = getattr(self._health_agg, "_llama", None) if self._health_agg else None
        # Distinguish "no model set up yet" from "model downloaded but the
        # inference server is still starting/loading". The banner wording differs:
        # the first needs `intergen setup`; the second just needs a moment. Marker
        # = a GGUF present in the model dir (written by setup's download step).
        try:
            from intergen.model_manager import MODEL_DIR
            model_present = any(MODEL_DIR.glob("*.gguf"))
        except Exception:
            model_present = False
        status["engine"] = {
            "ready": bool(llama and llama.is_running()),
            "model_present": model_present,
        }
        # Context window + model name for the chat-UI HUD (the CTX stat, which
        # previously hardcoded '--'). 0/"" when no inference server is up.
        status["context_size"] = llama.context_size if llama else 0
        status["model_name"] = llama.model_name if llama else ""
        if self._governance:
            status["governance"] = self._governance.health_snapshot()
        if self._metrics:
            status["metrics"] = self._metrics.get_status()
        return status

    def _build_health_report(self) -> dict[str, Any]:
        """Build health_report message per protocol §8.

        Delegates to HealthAggregator when available (B-007).
        Falls back to minimal server-only report otherwise.
        """
        if self._health_agg:
            report = self._health_agg.collect()
            report["type"] = "health_report"
            report["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            return report

        # Fallback: minimal report when aggregator unavailable
        layers = []
        model_checks = [
            {"name": "Web server", "status": "green",
             "summary": f"Running on {self._host}:{self._port}"},
            {"name": "Connections", "status": "green",
             "summary": f"{len(self._connections)} active"},
        ]
        layers.append({"name": "Web Server", "checks": model_checks})

        if self._governance:
            hs = self._governance.health_snapshot()
            gov_checks = [
                {"name": "Governance hash",
                 "status": "green" if hs.get("hash_verified") else "red",
                 "summary": "Verified" if hs.get("hash_verified")
                            else "UNVERIFIED — possible tampering"},
                {"name": "Autonomy tier",
                 "status": "green",
                 "summary": hs.get("autonomy_tier_name", "Unknown")},
            ]
            layers.append({"name": "Governance", "checks": gov_checks})

        green = sum(1 for layer in layers for c in layer.get("checks", [])
                     if c["status"] == "green")
        yellow = sum(1 for layer in layers for c in layer.get("checks", [])
                      if c["status"] == "yellow")
        red = sum(1 for layer in layers for c in layer.get("checks", [])
                   if c["status"] == "red")

        return {
            "type": "health_report",
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "layers": layers,
            "summary": {"green": green, "yellow": yellow, "red": red},
        }

    def _build_governance_report(self) -> dict[str, Any]:
        """Build governance_report message per protocol §9."""
        report: dict[str, Any] = {
            "type": "governance_report",
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
        if self._governance:
            hs = self._governance.health_snapshot()
            report.update({
                "autonomy_tier": hs.get("autonomy_tier"),
                "autonomy_tier_name": hs.get("autonomy_tier_name"),
                "hash_verified": hs.get("hash_verified"),
                "hash_path": hs.get("hash_path"),
                "active_cooldowns": hs.get("active_cooldowns", 0),
                "commandments": [
                    {"num": c["num"], "title": c["title"],
                     "enforcement": c["enforcement"], "text": c["text"]}
                    for c in self._governance.get_commandments()
                ],
            })
        return report

    # -- Periodic system stats broadcaster ----------------------------------

    async def _broadcast_system_stats(self) -> None:
        """Periodically push system_status to all connected clients."""
        while self._running:
            try:
                await asyncio.sleep(SYSTEM_STATS_INTERVAL)
                if not self._running:
                    break

                status = self._build_system_status()
                dead: list[str] = []

                for client_id, ctx in list(self._connections.items()):
                    try:
                        if not ctx.ws.closed:
                            await ctx.ws.send_json(status)
                        else:
                            dead.append(client_id)
                    except Exception:
                        dead.append(client_id)

                for client_id in dead:
                    self._connections.pop(client_id, None)

            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Error in system stats broadcaster")

    def _watch_panel_sessions(self) -> None:
        """Read the token every _PANEL_SESSION_WATCH_S while a browser session
        is kept or any socket is open, so a session whose token has changed,
        or that has lapsed, ends within that time and the sockets it opened
        close with it, and every socket the token opened closes once the
        token has changed, even when nothing asks the server anything.

        A timer on the server's loop, set again at each run while the server
        serves: start() sets it and stop() cancels it. The work is
        synchronous, so no coroutine is made for it."""
        self._session_watch = None
        if not self._running:
            return
        try:
            if self._panel_sessions or self._connections:
                self._end_panel_sessions(self._load_auth_token())
        except Exception:
            logger.exception("Error in the browser-session watch")
        self._session_watch = asyncio.get_running_loop().call_later(
            _PANEL_SESSION_WATCH_S, self._watch_panel_sessions)

    # -- Restart mechanism (N-005 lifecycle integration) --------------------

    async def request_restart(self) -> None:
        """Trigger an os.execv restart after a 0.5s delay.

        Used by the GTK4 wrapper's quit path and by the '/restart' slash
        command. The 0.5s delay gives the WebSocket time to send a
        final message to connected clients.
        """
        logger.info("Restart requested — waiting 500ms then execv")
        await asyncio.sleep(0.5)
        os.execv(sys.executable, [sys.executable] + sys.argv)
