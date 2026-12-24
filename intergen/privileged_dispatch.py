# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Privileged-context entry point for the pkexec runner.

Invoked by `intergen.tool_registry.execute()` via the pkexec runner
shim at `intergen/data/intergen-privileged-runner` (landed at 49a585ca,
authored by the build-system coordinator's T0-4-E integration pkexec
gate work). This module is the AUTHORIZATION + ARGUMENT-VALIDATION
boundary that re-enforces the same contract the unprivileged caller
enforced pre-pkexec; PolicyKit is the upstream AUTHENTICATION boundary;
the provenance gate at `intergen/provenance.py` is the upstream INTENT
boundary.

Argv contract (from `intergen-privileged-runner`):

    python3 -m intergen.privileged_dispatch --tool <tool> --request-id <request_id>

That is the whole command line, and it is the point. The tool name is the one
pkexec chose the PolicyKit action from, so it is the kind of action the person
just authenticated for; the request must name the same tool or it is refused.
The arguments and the human-approval token are read from the request file, which is
owner-only and is removed as it is read (intergen.privileged_request). They used
to be argv words instead, and a command line is world-readable through
/proc/<pid>/cmdline for the life of the process — on this image /proc carries no
hidepid, so any local account could read the approval token and the tool
arguments out of the process listing while a dispatch was in flight. Changed
2026-08-24, together with the transport module and the runner shim; the three
are one contract and move together.

The request file is not trusted merely because its path was handed to us. Before
its contents are believed it is checked: a regular file, opened without
following symlinks, owned by PKEXEC_UID, mode exactly 0600, single-linked. A
file that fails any of those is a refused dispatch, not a best-effort read.

Environment (set by the runner from pkexec):

    PKEXEC_UID   — calling user's uid
    PKEXEC_USER  — calling user's username (resolved via getent passwd)

Exit code:

    0 — tool dispatch succeeded; ToolResult.content on stdout
    1 — tool dispatch failed (validation error / refusal / exception);
        human-readable reason on stdout
    2 — argv shape wrong (caller bug; should never happen via the
        runner shim)

On every non-zero exit the reason is followed by ONE result line, the last line
of the output (intergen.tool_registry.privileged_result_line): the request it
answers and the result's executed, blocked, outcome and refusal, written by this
module in the same print as the reason. The calling registry reads the result's
shape from that line alone; without it a refusal made here arrived as a run that
had errored.

The runner's job is to set up a clean root-context environment + hand
off to this module. This module's job is to re-validate (defense in
depth — the privileged context cannot trust the un-privileged caller's
prior validation in the abstract; we re-run the same validation
against the same source-of-truth so the privileged boundary is
self-contained) + execute + print + exit cleanly.

D-008 RFC v1.0 §6 invariant preserved: privileged operations require
BOTH the provenance gate (intent) AND pkexec (authentication). The
gate ran in the user context (`tool_registry.execute()` → `verify_tool_call`)
before pkexec invoked this module; the user authenticated to PolicyKit;
this module is the post-auth dispatcher that re-validates the tool +
args against the same allowlist + schema the gate consulted.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import sys
import threading
import time

from intergen import dispatch_token
from intergen import http_deadline
from intergen import privileged_request
from intergen.tool_registry import (ToolRegistry, _PRIVILEGED_TOOLS,
                                    _classify_risk_tier,
                                    _on_the_users_own_manager,
                                    privileged_result_line)
from intergen.interfaces.provenance import ToolRiskTier
from intergen.interfaces.types import RUN_OUTCOME_NOT_KNOWN, SafetyTier, ToolResult


#: Persistent, root-owned consumed-nonce store for single-use enforcement of
#: AI-6 dispatch tokens. dispatch_token.verify_token is deliberately stateless
#: (signature + binding + freshness only); replay protection lives HERE because
#: only the root context has a stable, privileged place to keep the store.
_CONSUMED_NONCE_DIR = "/var/lib/intergen"
_CONSUMED_NONCE_PATH = "/var/lib/intergen/consumed-nonces"

#: Root-side record of what happened to each approval. Beside the nonce store,
#: in the same root-owned 0700 directory, pruned on the same rule.
#:
#: WHY IT EXISTS (2026-08-24). An independent review observed that an outcome
#: nobody knows — a unit killed at its ceiling, a daemon dying mid-execute —
#: left the approval spent and no answer at all to "did it run?". Replay
#: protection does not help there: a fresh token proves a person authorized the
#: action, not that the previous attempt failed to perform it. So the attempt
#: writes down where it got to, and an interrupted dispatch becomes a state a
#: reader can consult instead of a silence.
_DISPATCH_STATE_PATH = "/var/lib/intergen/dispatch-states"

#: The states one dispatch passes through. Each is written BEFORE the step it
#: names is attempted, which is the only ordering under which the record
#: survives the step going wrong.
STATE_CLAIMED = "claimed"            # the token verified; nothing spent yet
STATE_CONSUMED = "consumed"          # the approval is now spent
STATE_EXECUTING = "executing"        # the tool is running, outcome unknown
STATE_TERMINAL_OK = "terminal-ok"
STATE_TERMINAL_FAILED = "terminal-failed"
STATE_TERMINAL_REFUSED = "terminal-refused"   # refused; nothing was spent
STATE_TERMINAL_RAISED = "terminal-raised"
#: The person's Stop reached the running tool, which stopped at a point of its
#: own; the detail is its account of what it did and did not do.
STATE_TERMINAL_STOPPED = "terminal-stopped"

#: The outcome a refusal made here carries back, in the registry's words: the
#: boundary refused before the tool was started, something the dispatch needs
#: (the registry, the tool, the approval store) is not there, or the arguments
#: fail the tool's schema. A BLOCKED classification is the classifier's own
#: block, carried as the registry carries one: blocked, with no words of its own.
_NOT_STARTED = "not_started"
_UNAVAILABLE = "unavailable"

#: The refusal's words when the person's Stop came before the approval was
#: spent: carried back in the result line, and read there by the waiting side.
STOPPED_BEFORE_IT_BEGAN = ("stopped at the person's request before it began; "
                           "nothing was run")
#: The refusal's words when the Stop came while the tool ran and one of its
#: outward requests was refused for it.
STOPPED_WHILE_IT_RAN = ("The action was stopped while it ran, and nothing more "
                        "was sent from it.")
#: The same two moments when nobody may have pressed Stop: the runner could not
#: check whether they had, which stops the action as a Stop does and says so.
STOP_NOT_CHECKED = ("whether Stop was pressed could not be checked, so it was not "
                    "begun; nothing was run")
STOP_NOT_CHECKED_WHILE_IT_RAN = ("Whether Stop was pressed could not be checked while "
                                 "the action ran, so it was told to end.")
#: Said after the words of a command's end when a Force stop was there and was not
#: certainly the person's (privileged_request.force_state).
FORCE_STOP_NOT_READ = "Force stop could not be read, so it ended nothing."
_INVALID_ARGUMENTS = "invalid_arguments"
_BLOCKED = "blocked"

#: How often the runner looks for the person's Stop while the tool runs.
STOP_LOOK_SECONDS = 0.2


class _ThePersonsForceStop:
    """The second press as the closer of a running command asks for it
    (tool_process.wind_down): the mark beside the request, looked for on this side
    and never believed when it is not certainly theirs. When the press is offered is
    the person's side's to say (turn_work.WindDown)."""

    def __init__(self, request_id: str, uid: int):
        self._request = (request_id, uid)
        self.not_read = False

    def begin(self, kept: str = "") -> None:
        pass

    def look(self, still_runs) -> None:
        pass

    def forced(self) -> bool:
        state = privileged_request.force_state(*self._request)
        self.not_read = state == privileged_request.MARK_UNREADABLE
        return state == privileged_request.MARK_LEFT


@contextlib.contextmanager
def _ended_at_the_stop(started: http_deadline.StartedAction):
    """While the tool runs, end the process it started as soon as the person's Stop
    is seen: the close returns once that process has ended, and the block with it."""
    over = threading.Event()

    def watch() -> None:
        while not over.wait(STOP_LOOK_SECONDS):
            if started.stopped():
                started.close()
                return

    watcher = threading.Thread(target=watch, name="the-persons-stop", daemon=True)
    watcher.start()
    try:
        yield
    finally:
        over.set()
        watcher.join()


class _NonceReplay(Exception):
    """The approval-nonce has already been consumed — a replayed token. A
    valid signature + binding + freshness can still be a replay of a prior
    single approval; the stateless primitive leaves this defense to the
    root-side store implemented here."""


def _emit(message: str) -> None:
    """Print to stdout (the runner captures this via subprocess.run)."""
    print(message)


def _emit_failure(message: str, *, request_id: str, executed: bool,
                  blocked: bool, outcome: str, refusal: str) -> None:
    """Print the reason and, after it, the result line, in ONE print.

    The line is last because the registry reads the final line only, and it
    shares the print with the reason so nothing this module writes can come
    between them or after it.
    """
    _emit(message + "\n" + privileged_result_line(
        request_id, executed=executed, blocked=blocked, outcome=outcome,
        refusal=refusal))


def _fail(message: str, exit_code: int = 1, *, request_id: str,
          outcome: str = _NOT_STARTED, blocked: bool = False,
          executed: bool = False, refusal: str | None = None) -> None:
    """Print error to stdout (so subprocess.run captures it in the
    calling registry's ToolResult.content) and exit with non-zero.

    The result line after it says the call was not run (unless `executed`
    says it was), with `outcome` and, as the refusal's words, the message
    itself unless `refusal` names others.
    """
    _emit_failure(message, request_id=request_id, executed=executed,
                  blocked=blocked, outcome=outcome,
                  refusal=message if refusal is None else refusal)
    sys.exit(exit_code)


def _state_records(now: int) -> list[tuple[str, int, str, str]]:
    """Read the state store, dropping expired and malformed lines.

    A malformed line is skipped rather than trusted, on the same reasoning as
    the nonce store: this file sits at the privilege boundary, and guessing at
    a line we cannot parse is worse than not having it.
    """
    kept: list[tuple[str, int, str, str]] = []
    try:
        with open(_DISPATCH_STATE_PATH, "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.rstrip("\n").split(" ", 3)
                if len(parts) < 3:
                    continue
                rec_nonce, rec_exp_s, rec_state = parts[0], parts[1], parts[2]
                detail = parts[3] if len(parts) == 4 else ""
                try:
                    rec_exp = int(rec_exp_s)
                except ValueError:
                    continue
                if rec_exp < now:
                    continue
                kept.append((rec_nonce, rec_exp, rec_state, detail))
    except FileNotFoundError:
        return []
    return kept


def _write_state_records(fd: int, records) -> None:
    """Rewrite the store from `records`, under the caller's held lock."""
    with os.fdopen(fd, "r+", closefd=False) as fh:
        fh.seek(0)
        fh.truncate()
        for rec_nonce, rec_exp, rec_state, detail in records:
            fh.write(f"{rec_nonce} {rec_exp} {rec_state} {detail}\n")
        fh.flush()
        os.fsync(fd)


def _record_state(nonce: str, exp: int, state: str, *, detail: str = "",
                  now: int | None = None) -> None:
    """Append one transition for `nonce`, then fsync.

    APPEND, not replace: the sequence is the evidence. "Consumed, then
    executing, then nothing" is a different finding from "consumed, then
    nothing", and collapsing the record to a latest-state would lose exactly
    the distinction the store was added for.

    Never raises. A dispatch must not be refused because its bookkeeping failed
    — that would make an observability aid into a new way for a privileged
    action to be blocked — and it must not be ABANDONED after the tool has run
    either. The nonce store is the one that fails closed; this one records what
    it can and stays out of the way. A failure to write is logged into the
    detail of nothing, so the only symptom is a gap, which is the honest
    outcome for a record that could not be made.
    """
    if now is None:
        now = int(time.time())
    detail = detail.replace("\n", " ").replace(" ", "_") if detail else "-"
    try:
        os.makedirs(_CONSUMED_NONCE_DIR, mode=0o700, exist_ok=True)
        fd = os.open(_DISPATCH_STATE_PATH, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        kept = _state_records(now)
        kept.append((nonce, int(exp), state, detail))
        _write_state_records(fd, kept)
    except OSError:
        return
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def recorded_states(nonce: str, *, now: int | None = None) -> list[str]:
    """Every state recorded for `nonce`, oldest first.

    The reader a person or a later dispatch consults to answer "did it run?".
    An empty list means nothing is known — which is what "no record" honestly
    is, and is why it is distinguishable from a recorded terminal state.
    """
    if now is None:
        now = int(time.time())
    return [state for rec_nonce, _exp, state, _detail in _state_records(now)
            if rec_nonce == nonce]


def _prune_states(*, now: int | None = None) -> None:
    """Drop records past their token's expiry.

    Bounded by the in-flight token window, exactly like the nonce store: once a
    token can no longer pass the freshness check, no retry can present it, so
    its history is no longer anyone's evidence.
    """
    if now is None:
        now = int(time.time())
    try:
        os.makedirs(_CONSUMED_NONCE_DIR, mode=0o700, exist_ok=True)
        fd = os.open(_DISPATCH_STATE_PATH, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _write_state_records(fd, _state_records(now))
    except OSError:
        return
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _consume_nonce(nonce: str, exp: int, *, now: int | None = None) -> None:
    """Record a single-use approval-nonce, refusing replays.

    The store is persistent (survives across dispatches), root-owned (0o600 in
    a 0o700 dir), and file-locked (LOCK_EX) so two concurrent privileged
    dispatches cannot race a double-spend of the same approval. The check and
    the record happen under ONE held lock, and recording precedes the caller's
    execute step, so a second dispatch carrying the same nonce cannot pass the
    check before the first records it. Each line is ``<nonce> <exp>``; entries
    past their exp are pruned on every pass so the store stays bounded by the
    in-flight token window (~DEFAULT_TTL_SECONDS) — a token that can no longer
    pass verify_token's freshness check can never be replayed, so its nonce no
    longer needs to be remembered.

    Raises:
        _NonceReplay: the nonce is already present (and not expired).
        OSError: the store could not be created/read/written — the caller
            treats this as fail-closed (a replay store we cannot consult is a
            dispatch we must refuse).
    """
    if now is None:
        now = int(time.time())
    os.makedirs(_CONSUMED_NONCE_DIR, mode=0o700, exist_ok=True)
    fd = os.open(_CONSUMED_NONCE_PATH, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with os.fdopen(fd, "r+", closefd=False) as fh:
            kept: list[tuple[str, int]] = []
            seen = False
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) != 2:
                    continue  # skip malformed line rather than trust it
                rec_nonce, rec_exp_s = parts
                try:
                    rec_exp = int(rec_exp_s)
                except ValueError:
                    continue
                if rec_exp < now:
                    continue  # prune expired — cannot be replayed past freshness
                kept.append((rec_nonce, rec_exp))
                if rec_nonce == nonce:
                    seen = True
            if seen:
                raise _NonceReplay(nonce)
            kept.append((nonce, int(exp)))
            fh.seek(0)
            fh.truncate()
            for rec_nonce, rec_exp in kept:
                fh.write(f"{rec_nonce} {rec_exp}\n")
            fh.flush()
            os.fsync(fd)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def main(argv: list[str] | None = None) -> int:
    """Entry point. Returns exit code (0 success / 1 dispatch-failure /
    2 argv-shape-wrong). main() does not return on the exit-2 path; it
    calls _fail() which calls sys.exit().
    """
    args = argv if argv is not None else sys.argv[1:]

    if len(args) != 4 or args[0] != "--tool" or args[2] != "--request-id":
        # No request identifier was handed over, so the result line names
        # none, and the registry, which reads only its own request's line,
        # reads this one as output.
        _fail(
            "privileged_dispatch: usage: python3 -m intergen.privileged_dispatch "
            "--tool <tool> --request-id <request_id>",
            exit_code=2, request_id="",
        )

    authenticated_tool = args[1]
    request_id = args[3]

    # PKEXEC_UID + PKEXEC_USER are set by the runner shim. Their absence
    # means this module was invoked outside the runner — a bug or a
    # malicious bypass attempt. Refuse rather than silently running.
    if not os.environ.get("PKEXEC_UID"):
        _fail(
            "privileged_dispatch: PKEXEC_UID unset; refusing to run "
            "outside the pkexec runner context.",
            request_id=request_id,
        )

    # PKEXEC_UID presence was checked above; read both identity vars here
    # robustly (a non-int UID or a missing USER is a malformed runner context).
    # This has to happen BEFORE the request is read, because the uid is what the
    # request's ownership is checked against.
    try:
        uid = int(os.environ["PKEXEC_UID"])
        user = os.environ["PKEXEC_USER"]
    except (KeyError, ValueError) as exc:
        _fail(
            f"privileged_dispatch: PKEXEC identity unavailable/invalid "
            f"({type(exc).__name__}: {exc}); refusing.",
            request_id=request_id,
        )

    # The tool pkexec authenticated for. pkexec chose the PolicyKit action from
    # this name (the runner's first argument against each action's exec.argv1),
    # so it is the kind of action the authentication prompt named. A name
    # outside the allowlist is refused here, before the request is read; the
    # runner refused it once already.
    if authenticated_tool not in _PRIVILEGED_TOOLS:
        _fail(
            f"privileged_dispatch: tool {authenticated_tool!r} is not in the "
            f"PRIVILEGED_STATE_CHANGING allowlist; refusing dispatch. "
            f"(allowlist: {sorted(_PRIVILEGED_TOOLS)})",
            request_id=request_id,
        )

    # Turn the identifier into a path OURSELVES (2026-08-24). The unprivileged
    # side names thirty-two hex characters and nothing else; this process
    # derives the directory from the uid pkexec reported and verifies that
    # directory belongs to that user at mode 0700 before joining anything to
    # it. There is no path spelling to fall back to. The runner shim and this
    # module ship in the same package and are upgraded together, so there is no
    # window in which the two disagree, and a caller that hands over a path is
    # a caller this boundary does not recognise.
    try:
        request_path = privileged_request.resolve_request(request_id, uid)
    except privileged_request.RequestError as exc:
        _fail(f"privileged_dispatch: {exc}; refusing dispatch.",
              request_id=request_id)

    # Read the request. We are root, so privileged_request checks what it is
    # about to read rather than trusting it — regular file, no symlink, owned
    # by the calling user, mode 0600, single-linked, within its size bound —
    # and removes the file as it reads. A request we cannot fully trust is a
    # privileged action we do not run.
    try:
        tool_name, arguments, token = privileged_request.read_request(
            request_path, expected_uid=uid,
        )
    except privileged_request.RequestError as exc:
        _fail(f"privileged_dispatch: {exc}; refusing dispatch.",
              request_id=request_id)

    # ONE AUTHENTICATION IS ONE CALL, FOR THE KIND OF ACTION IT NAMED
    # (2026-10-22). The person authenticated against the action for
    # authenticated_tool; a request carrying another tool would run something
    # the prompt did not name. Refused before the token is verified, so nothing
    # is claimed or spent.
    if tool_name != authenticated_tool:
        _fail(
            f"privileged_dispatch: the request names tool {tool_name!r} but "
            f"the administrator authenticated for {authenticated_tool!r}; "
            f"refusing dispatch.",
            request_id=request_id,
        )

    # Re-validate tool_name against the PRIVILEGED_STATE_CHANGING
    # allowlist. The gate already filtered, but the privileged boundary
    # must not trust the caller — it re-checks against the same SOT.
    if tool_name not in _PRIVILEGED_TOOLS:
        _fail(
            f"privileged_dispatch: tool {tool_name!r} is not in the "
            f"PRIVILEGED_STATE_CHANGING allowlist; refusing dispatch. "
            f"(allowlist: {sorted(_PRIVILEGED_TOOLS)})",
            request_id=request_id,
        )

    # AI-6 (option iii) — HUMAN-APPROVAL TOKEN VERIFY, BEFORE execute.
    # The canonical-pair keystone: root stops *trusting* that the upstream
    # provenance gate fired (it is doubly inert and cannot be trusted to pick
    # which calls get human review) and instead *verifies* that a human
    # approved THIS exact (tool, args, uid) in the review modal. The token was
    # minted on that approval and travelled here inside the request file. No
    # valid, fresh, single-use token ⇒ refuse. This is the independent backstop
    # at the privilege crossing that the allowlist/schema re-checks above
    # cannot provide (they re-derive from the same SOT the caller used; the
    # token proves a human, not the AI, authorized this).
    #
    # read_request has already refused an empty or non-string token, so the
    # only remaining question is whether it verifies.

    # verify_token resolves the signing key via PKEXEC_USER's home
    # (dispatch_key_path_for_user) — NOT HOME=/root, which the runner sets.
    # Order inside: HMAC (constant-time) → version → binding (tool+args+uid) →
    # freshness. Any DispatchTokenError ⇒ refused dispatch (fail closed).
    try:
        payload = dispatch_token.verify_token(
            token, tool_name, arguments, uid, username=user,
        )
    except dispatch_token.DispatchTokenError as exc:
        _fail(
            f"privileged_dispatch: dispatch token verification failed "
            f"({type(exc).__name__}): {exc}; refusing dispatch.",
            request_id=request_id,
        )

    # The approval is now known to be genuine, and nothing has been spent. Every
    # exit from here on closes this record.
    _record_state(payload.nonce, payload.exp, STATE_CLAIMED)

    def _refuse(message: str, *, outcome: str = _NOT_STARTED,
                blocked: bool = False, refusal: str | None = None) -> None:
        """Refuse after the claim, leaving the approval unspent and said so."""
        _record_state(payload.nonce, payload.exp, STATE_TERMINAL_REFUSED)
        _fail(message, request_id=request_id, outcome=outcome,
              blocked=blocked, refusal=refusal)

    # Discover tools via the same registry the unprivileged caller used.
    # The registry's discover_tools() walks intergen/tools/*.py and
    # instantiates each BaseTool subclass — same SOT as the caller side.
    registry = ToolRegistry()
    discovered = registry.discover_tools()
    if discovered == 0:
        _refuse(
            "privileged_dispatch: tool registry discovered 0 tools; "
            "intergen.tools package may be broken upstream of this point.",
            outcome=_UNAVAILABLE,
        )

    tool = registry.get_tool(tool_name)
    if tool is None:
        _refuse(
            f"privileged_dispatch: tool {tool_name!r} is in the privileged "
            f"allowlist but the registry did not discover it; "
            f"intergen.tools.{tool_name} may be missing or broken.",
            outcome=_UNAVAILABLE,
        )

    # THE ROUTE, RE-DERIVED HERE. The registry sends a call to this boundary
    # exactly when _classify_risk_tier calls it PRIVILEGED_STATE_CHANGING
    # (decision.needs_pkexec); a read-only call, a change on the person's own
    # service manager, a held command whose act needs no root and a write to a
    # file of the person's own run in the person's own process. A request for
    # any of them that reached this point would otherwise run as root on the
    # caller's word that it belongs here, so the same function is asked again,
    # of the same tool and arguments. For manage_services and manage_packages
    # it reads nothing but the arguments, so its answer here is the registry's
    # answer; run_command's also reads, for a command whose act depends on its
    # target, the owners of the processes it names, the machine's ptrace policy
    # and the person's own site-packages, each read for the account that asked
    # (PKEXEC_UID), so a target that changed since the card is refused here;
    # write_file's reads the path it names and, for a path below the requesting
    # account's home, the owner, group and mode of what is there now, for that
    # account (PKEXEC_UID), so a write the person can make themselves is refused
    # here. It runs before the validation below, which for manage_services asks
    # the service manager about the unit.
    try:
        route = _classify_risk_tier(tool, arguments, tool_name)
    except Exception as exc:  # noqa: BLE001 — a route not derived is refused
        _refuse(
            f"privileged_dispatch: the route of {tool_name!r} for this "
            f"argument set could not be derived ({type(exc).__name__}: "
            f"{exc}); refusing dispatch.",
        )
    if route is not ToolRiskTier.PRIVILEGED_STATE_CHANGING:
        if tool_name == "manage_services" and _on_the_users_own_manager(
                arguments):
            _refuse(
                "privileged_dispatch: manage_services with user_mode true "
                "acts on the person's own service manager (systemctl --user), "
                "a change within their own account that runs in their own "
                "process; run as root, --user would reach root's manager, not "
                "theirs; refusing dispatch.",
            )
        _refuse(
            f"privileged_dispatch: {tool_name!r} for this argument set is "
            f"{route.value}, which runs in the person's own process and is "
            f"never routed to this boundary; refusing dispatch.",
        )

    # Per-tool argument schema validation. Same call the unprivileged
    # registry's execute() makes — defense-in-depth re-check.
    validation_error = tool.validate_arguments(arguments)
    if validation_error:
        _refuse(
            f"privileged_dispatch: argument validation failed for "
            f"{tool_name!r}: {validation_error}",
            outcome=_INVALID_ARGUMENTS,
        )

    # BLOCKED tier remains a tool-level refusal even in privileged
    # context. The gate already filtered, but BLOCKED is the
    # provenance-independent invariant — it must hold here too.
    safety = tool.classify_safety(arguments)
    if safety == SafetyTier.BLOCKED:
        _refuse(
            f"privileged_dispatch: tool {tool_name!r} classified BLOCKED "
            f"for this argument set; refusing dispatch.",
            outcome=_BLOCKED, blocked=True, refusal="",
        )

    # A STOP BEFORE THE SPEND (2026-12-01). The person's Stop crosses as a file
    # beside the request (privileged_request.write_stop): their service
    # manager's signal does not reach this root process once the dialog is
    # answered, and the directory the request crossed in does. It is looked
    # for here, the last point before the approval is spent and the tool
    # begins, so a Stop made at any moment since the request was read, or as it
    # was read, ends the dispatch with nothing run and the approval unspent.
    stop = privileged_request.stop_state(request_id, uid)
    if stop == privileged_request.MARK_UNREADABLE:
        _refuse(f"privileged_dispatch: {STOP_NOT_CHECKED}.", refusal=STOP_NOT_CHECKED)
    if stop:
        _refuse(
            "privileged_dispatch: the person stopped this action before it "
            "began; nothing was run.",
            refusal=STOPPED_BEFORE_IT_BEGAN,
        )

    # SINGLE-USE ENFORCEMENT, HERE AND NOT EARLIER (moved 2026-08-24).
    #
    # verify_token is stateless by design; the persistent consumed-nonce store
    # lives root-side. A valid, in-freshness token whose approval-nonce was
    # already spent is a replay — refuse. A store we cannot consult (OSError)
    # is also a refusal (fail closed): we never execute a privileged action we
    # cannot prove is the first use of its approval.
    #
    # WHY IT MOVED. It used to run immediately after verification, ahead of
    # every check above. A dispatch refused for an undiscovered tool, a bad
    # argument or a BLOCKED classification had therefore already spent the
    # person's single-use approval on an action that never ran, and they had to
    # authenticate again to retry something that had not happened once.
    # Consumption marks that the action is being TAKEN, not that it was asked
    # for.
    #
    # THE REPLAY GUARANTEE IS UNCHANGED, and it is worth being exact about why.
    # The check and the record still happen under ONE held exclusive lock, and
    # the record still precedes execute. Two concurrent dispatches carrying the
    # same nonce can now both reach this point, but only one can pass it: the
    # loser gets _NonceReplay from the same lock that let the winner through.
    # What moved is which refusals happen before the spend, not whether the
    # spend is atomic.
    try:
        _consume_nonce(payload.nonce, payload.exp)
    except _NonceReplay:
        _refuse(
            "privileged_dispatch: dispatch token approval-nonce already "
            "consumed (replay); refusing dispatch.",
        )
    except OSError as exc:
        _refuse(
            f"privileged_dispatch: consumed-nonce store unavailable "
            f"({type(exc).__name__}: {exc}); refusing dispatch (fail closed).",
            outcome=_UNAVAILABLE,
        )
    _record_state(payload.nonce, payload.exp, STATE_CONSUMED)

    # Execute the tool in root context. tool.execute() returns a
    # ToolResult; we surface .content to stdout and map success/failure
    # to exit code so the calling registry can construct a ToolResult
    # of its own from this subprocess's output. A result that did not
    # succeed also carries its own executed, blocked, outcome and refusal
    # back in the result line, so a refusal the tool made under the runner
    # reaches the registry as that refusal.
    #
    # The executing record is written BEFORE the call, which is the only
    # ordering under which it survives the call not returning. If this process
    # is killed inside tool.execute — the unit hitting its ceiling, the machine
    # going down — "executing" is the last word in the store, and that is a
    # readable answer to "did it run?": it had begun, and the outcome is
    # unknown. Nothing here retries on that; a retry is the person's decision
    # and this record is what they decide with.
    _record_state(payload.nonce, payload.exp, STATE_EXECUTING)
    # THE STOP, FORWARDED TO THE RUNNING TOOL (2026-12-01). The tool runs as a
    # started action whose stopped() is the person's Stop beside the request
    # (privileged_request.stop_requested), so a tool that runs a process of its
    # own looks at it between that process's steps and stops it at a point of
    # its own (manage_packages hands it to pkm, which never stops inside a
    # package's write); a tool's outward request made through http_deadline is
    # refused once it is set. A command's service (run_command) is ended from here,
    # as the person's own is by their turn: told to end, waited for, and force-stopped
    # by the second mark alone. It is named by this request, so nothing the person's
    # side leaves here ever names a service, a process or a group.
    force = _ThePersonsForceStop(request_id, uid)
    seen: list[str] = []

    def stopped() -> bool:
        state = privileged_request.stop_state(request_id, uid)
        if state and not seen:
            seen.append(state)
        return bool(state)

    started = http_deadline.StartedAction(stopped=stopped, name=request_id, wind=force)
    try:
        with _ended_at_the_stop(started):
            result = http_deadline.run_as_action(
                started, lambda: tool.execute(arguments))
    except http_deadline.ActionStopped:
        # The tool's own words when the stop came before its command was started.
        not_begun = " ".join(started.words)
        _record_state(payload.nonce, payload.exp, STATE_TERMINAL_STOPPED,
                      detail=not_begun or "an outward request refused after the stop")
        _fail(
            f"privileged_dispatch: {tool_name!r} was stopped: "
            f"{not_begun or 'nothing more was sent from it.'}",
            request_id=request_id, executed=not not_begun, outcome="stopped",
            refusal=not_begun or STOPPED_WHILE_IT_RAN,
        )
    except Exception as exc:  # noqa: BLE001 — wrap into ToolResult
        _record_state(payload.nonce, payload.exp, STATE_TERMINAL_RAISED,
                      detail=type(exc).__name__)
        _fail(
            f"privileged_dispatch: tool {tool_name!r} raised "
            f"{type(exc).__name__}: {exc}",
            request_id=request_id, executed=True, outcome=RUN_OUTCOME_NOT_KNOWN,
            refusal="",
        )

    if any(end != "finished" for end in started.processes):
        words = " ".join(([STOP_NOT_CHECKED_WHILE_IT_RAN]
                          if seen[:1] == [privileged_request.MARK_UNREADABLE] else [])
                         + started.words
                         + ([FORCE_STOP_NOT_READ] if force.not_read else []))
        result = ToolResult(call_id="", name=tool_name, content=words, success=False,
                            executed=True, outcome="stopped", refusal=words)

    if result.outcome == "stopped":
        _record_state(payload.nonce, payload.exp, STATE_TERMINAL_STOPPED,
                      detail=result.refusal)
    else:
        _record_state(
            payload.nonce, payload.exp,
            STATE_TERMINAL_OK if result.success else STATE_TERMINAL_FAILED,
        )
    if result.success:
        _emit(result.content)
        return 0
    _emit_failure(result.content, request_id=request_id,
                  executed=result.executed, blocked=result.blocked,
                  outcome=result.outcome, refusal=result.refusal)
    return 1


if __name__ == "__main__":
    sys.exit(main())
