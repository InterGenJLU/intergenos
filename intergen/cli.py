# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen CLI — interact with the AI assistant from the terminal.

Usage:
  intergen ask "What packages are installed?"
  intergen status
  intergen tier
  intergen tools
  intergen tool-log [--clear|--json|--count|--integrity] [--limit N]

This connects via D-Bus to the running InterGen daemon. If nothing owns the
assistant's bus name, `ask` and `ask-frontier` report the state of the user
service and the command that starts it, and exit 2 — they do NOT start an
assistant of their own. Answering in this process is the `--direct` opt-in,
which is never implied: it has to be asked for, because it builds the whole
assistant inside a short-lived command.

`intergen tool-log` reads the per-user D-008 RFC §9 dispatch audit log
at $XDG_STATE_HOME/intergen/tool-dispatch.jsonl. The log is the user's
own record of what InterGen's dispatcher decided + what the user
approved or denied via the review modal. `--clear` is the user-data
wipe path per the Q5 provisional default (30-day logrotate retention
canonical; --clear is the explicit user-initiated wipe).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

from intergen.local_budget import DEFAULT_RESPONSE_WINDOW_S, REPLY_MARGIN_S
from intergen.private_state import (
    cache_dir_path,
    private_dir,
    private_write_text,
)

def print_usage() -> None:
    print("Usage: intergen <command> [args]")
    print()
    print("Commands:")
    print("  ask [--direct] <message>")
    print("                   Ask InterGen a question. Without the service")
    print("                   running the command reports how to start it and")
    print("                   exits non-zero; --direct answers in this process")
    print("                   instead (not managed by the service manager)")
    print("  ask-frontier [--direct] <message>")
    print("                   Ask your configured frontier model (phone-a-friend).")
    print("                   Shows the outbound content for your approval before")
    print("                   anything leaves the machine.")
    print("  last [--raw]     Show the last answer; --raw shows the original")
    print("                   output it was summarised from (verifiable source)")
    print("  reset            Clear the conversation — start fresh")
    print("  status           Show daemon status")
    print("  tier             Show hardware tier info")
    print("  tools            List the CLI's built-in tools and their fixed tiers")
    # These option lists are what the handlers below actually read. They said
    # otherwise until 2026-08-26: all four of tool-log's options were printed
    # under `glass`, which accepts none of them, and glass's own --tail and
    # --turn were not printed at all. Found by generating the capability surface
    # from the code and comparing it with what the tool says about itself. If a
    # handler gains an option, add it here in the same change.
    print("  tool-log         Show the D-008 dispatch audit log")
    print("                     --clear       wipe the log (user-data delete)")
    print("                     --json        emit raw JSONL")
    print("                     --count       print record count and exit")
    print("                     --integrity   say whether the record has been "
          "damaged since it was written")
    print("                     --limit N     show last N records (default 50)")
    print("  glass            Reconstruct turns from the M1 glass trace")
    print("                     --turn ID     the full causal chain for one turn")
    print("                     --full        with --turn ID, show complete system messages")
    print("                     --tail N      the last N rows (default 40)")
    print("                     --json        JSON records, with any status notice first")
    print("  test             Run self-test (hardware + tools)")
    print("  setup            Download and verify LLM model")
    print("                     --tier=N      force a hardware tier "
          "(default: auto-detect)")
    print("                     --yes, -y     answer yes to every prompt")
    print("                     --show-offer  report what this machine can run "
          "and exit;")
    print("                                   changes nothing and installs "
          "nothing")
    print("  daemon           Start the InterGen daemon")
    print("  console          Start the InterGen terminal console")
    print("  panel            Start the InterGen GTK4 panel window")
    print("  --version        Show the InterGen version and, where a")
    print("                   Qwen-family model is on this machine, the")
    print("                   attribution its license requires")
    print()
    print("InterGen — AI assistant for InterGenOS")


INTERGEN_BUS_NAME = "com.intergenos.InterGen"
INTERGEN_OBJ_PATH = "/com/intergenos/InterGen"

# The client allows the local retry-planning window plus a reply margin.
# A model transport timeout is an idle-read bound, not a whole-turn deadline.
ASK_TIMEOUT_MS = int((DEFAULT_RESPONSE_WINDOW_S + REPLY_MARGIN_S) * 1000)  # working time; bounded tool work extends this wait


def daemon_has_owner() -> bool:
    """Definitively report whether the InterGen daemon owns its bus name.

    This is answered by the dbus-daemon itself (org.freedesktop.DBus), so it
    returns INSTANTLY even while the InterGen daemon's single-threaded GLib main
    loop is busy doing inference. Probing an InterGen method (the old Status
    disambiguation) does NOT have this property — it blocks behind the in-flight
    Ask and times out, which falsely looks like the daemon is gone (G3-6)."""
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        result = bus.call_sync(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "NameHasOwner",
            GLib.Variant("(s)", (INTERGEN_BUS_NAME,)),
            GLib.VariantType("(b)"),
            Gio.DBusCallFlags.NONE,
            2000,
        )
        return bool(result.unpack()[0])
    except Exception:
        return False


def _stop_bus_ask(ask_bus, method="Stop"):
    """Send Stop, or ForceStop, on a separate connection while Ask is waiting for its
    reply."""
    from gi.repository import Gio, GLib

    address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
    stop_bus = Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
        Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    try:
        result = stop_bus.call_sync(
            INTERGEN_BUS_NAME, INTERGEN_OBJ_PATH, INTERGEN_BUS_NAME, method,
            GLib.Variant("(s)", (ask_bus.get_unique_name(),)),
            GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 5000, None)
        return json.loads(result.unpack()[0])
    finally:
        stop_bus.close_sync(None)


def _ask_with_stop(bus, call, stopping=None):
    """Keep the main thread available for Control-C during the bus call. The first is
    Stop. A later one is Force stop once the assistant offers it for the command that
    still runs (`stopping`, bus_progress.show_the_wind_down); before that it is Stop
    again, which changes nothing."""
    stopping = {} if stopping is None else stopping
    done = threading.Event()
    values, failures = [], []

    def serve():
        try:
            values.append(call())
        except Exception as exc:
            failures.append(exc)
        finally:
            done.set()

    worker = threading.Thread(target=serve, name="console-ask", daemon=True)
    worker.start()
    # A press is noted, never raised: one that comes while the last is still handed on
    # would end this client, and the request's reply would have no reader.
    presses, out_of_reach = [], False
    noted = (threading.current_thread() is threading.main_thread()
             and signal.getsignal(signal.SIGINT) is signal.default_int_handler)
    if noted:
        signal.signal(signal.SIGINT, lambda *_: presses.append(True))
    try:
        while not done.wait(0.1):
            if not presses:
                continue
            presses.clear()
            if out_of_reach:
                print(file=sys.stderr)
                raise SystemExit(130)
            try:
                _stop_bus_ask(bus, "ForceStop" if stopping.get("force_stop") else "Stop")
            except Exception as exc:
                out_of_reach = True
                print(f"Stop could not reach InterGen: {exc}. Waiting for the reply; Ctrl+C "
                      "again leaves without it.", file=sys.stderr)
    finally:
        if noted:
            signal.signal(signal.SIGINT, signal.default_int_handler)
    worker.join()
    if failures:
        raise failures[0]
    return values[0]


def try_dbus(method: str, *args: str, timeout_ms: int = 5000,
             failure: list | None = None) -> str | None:
    """Try to call a method on the InterGen D-Bus service.

    timeout_ms defaults to 5s for the cheap informational methods; callers that
    drive the LLM (Ask/Escalate) pass ASK_TIMEOUT_MS so a slow-but-healthy
    daemon is not mistaken for a dead one.

    Returns None whenever no value came back. A caller that must say WHY passes
    a list as ``failure`` and finds the exception that stopped the call in it:
    a call the assistant answered with its own error is not a call that never
    came back, and the two question commands report them differently."""
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        if method == "Ask":
            from intergen.bus_progress import call as progress_call
            stopping = {}
            return _ask_with_stop(
                bus, lambda: progress_call(bus, method, args, timeout_ms, stopping),
                stopping)
        if method == "Escalate":
            from intergen.bus_progress import call
            return call(bus, method, args, timeout_ms)
        result = bus.call_sync(
            INTERGEN_BUS_NAME,
            INTERGEN_OBJ_PATH,
            INTERGEN_BUS_NAME,
            method,
            GLib.Variant("(s)", args) if args else None,
            GLib.VariantType("(s)"),
            Gio.DBusCallFlags.NONE,
            timeout_ms,
        )
        return result.unpack()[0]
    except Exception as exc:  # noqa: BLE001 — every failure is "no value"
        if failure is not None:
            failure.append(exc)
        return None


# The error name the assistant's own bus methods return on purpose: a question
# over the size limit, or an internal error it has already logged.
_ASSISTANT_ERROR_NAME = "com.intergenos.InterGen.Error"


def _the_assistants_own_error(failure: list) -> str | None:
    """The assistant's own sentence when a call was answered with the error it
    returns on purpose, or None when the call failed any other way.

    Such an answer is not a call that did not complete: the assistant is
    running and has said why it will not answer. Until 2026-09-22 both question
    commands reported it as a call that did not complete in time, and the
    question command added that the assistant might still be loading and to try
    again in a moment; for a question over the size limit that advice can
    never succeed. Any other failure — a timeout, an owner that is not the
    assistant, a dropped connection — is left to the service-state reading.
    """
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except Exception:  # noqa: BLE001 — no bus library, so no bus error to read
        return None
    for exc in failure:
        if not isinstance(exc, GLib.Error):
            continue
        if not Gio.DBusError.is_remote_error(exc):
            continue
        if Gio.DBusError.get_remote_error(exc) != _ASSISTANT_ERROR_NAME:
            continue
        # The bus library prefixes the name to the text; the binding does not
        # hand back the stripped copy, so the prefix is removed here.
        text = exc.message or ""
        prefix = f"GDBus.Error:{_ASSISTANT_ERROR_NAME}: "
        return text[len(prefix):] if text.startswith(prefix) else text
    return None


def _the_error_that_answered(failure: list) -> tuple[str, str] | None:
    """``(name, text)`` of the error a call was answered with, when that error
    is not the assistant's own; None when no error answered the call.

    An error from the other end is an answer: whatever holds the name replied,
    with an error instead of a value. Until 2026-09-22 such an answer reached
    the no-reply report looking like a call that got no answer at all, and
    with the service active both question commands said the call did not
    complete in time, the question command adding that the assistant might
    still be loading, for calls answered in a fraction of a second.
    """
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except Exception:  # noqa: BLE001 — no bus library, so no bus error to read
        return None
    for exc in failure:
        if not isinstance(exc, GLib.Error):
            continue
        if not Gio.DBusError.is_remote_error(exc):
            continue
        name = Gio.DBusError.get_remote_error(exc) or ""
        if name == _ASSISTANT_ERROR_NAME:
            continue
        text = exc.message or ""
        prefix = f"GDBus.Error:{name}: "
        return name, (text[len(prefix):] if text.startswith(prefix) else text)
    return None


def _the_call_timed_out(failure: list) -> bool:
    """Whether the call ended at its own time limit with no answer: the one
    failure after which "did not complete in time" is what happened."""
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except Exception:  # noqa: BLE001 — no bus library, so no bus error to read
        return False
    return any(isinstance(exc, GLib.Error)
               and exc.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT)
               for exc in failure)


def _the_failure_text(failure: list) -> str:
    """The text of the first recorded failure, for a call that neither was
    answered nor reached its time limit — a connection that closed, say."""
    for exc in failure:
        text = getattr(exc, "message", None) or str(exc)
        if text:
            return text
    return ""


def _last_answer_path() -> Path:
    """Cache file holding the last CLI answer + its raw original.

    XDG_CACHE_HOME (transient, regenerable) — a convenience cache for
    `intergen last`, not durable state, so it lives under cache/, not state/.

    The directory comes from private_state so that this path, the trees the
    one-time permission pass walks and the trees the fresh-home permission gate
    judges cannot drift apart: they are the same resolution, called once."""
    return cache_dir_path() / "last-answer.json"


def _hint(text: str) -> None:
    """Dim one-line affordance to STDERR (keeps piped STDOUT clean), TTY only."""
    if sys.stderr.isatty():
        print(f"\033[2m  {text}\033[0m", file=sys.stderr, flush=True)


def _raw_original(data: dict) -> str:
    """The unsummarised output behind the answer, from whichever field carries it.

    ``full_output`` is the route's own declaration of the original. Not every
    route sets it: the model-driven tool route carried it only for a web search,
    so a turn that really ran a command left it empty while the command's output
    sat in ``tool_results``. ``intergen last --raw`` then printed the summary and
    said the turn had been a direct answer — a false statement about a turn that
    dispatched. The dispatch results are read here as the second witness, so the
    raw a person is promised is the raw they get on every route that produced
    one, present and future."""
    full = data.get("full_output") or ""
    if full.strip():
        return full
    parts = []
    for tr in (data.get("tool_results") or []):
        if not isinstance(tr, dict):
            continue
        if not tr.get("success") or not tr.get("executed"):
            continue
        content = tr.get("content") or ""
        if content.strip():
            parts.append(content)
    return "\n".join(parts)


class _NothingToCache(Exception):
    """Raised inside the cache write when the turn produced no answer to keep."""


def _for_the_terminal(text: str) -> str:
    """Text safe to hand a terminal: control bytes removed, content kept.

    The console surface already holds this line — it renders a model reply with
    any stray escape stripped, because a reply carrying one could clear the
    screen, reposition the cursor and paint a line that reads as the assistant's
    own or as a governance line. The command line delivers the same material to
    the same terminal and had no such rule: the answer, the cached answer, the
    raw output behind it and a recorded excerpt were all printed as given.

    Only the DISPLAY is filtered. Nothing here touches what is written to the
    cache or to the audit record, which stay byte-exact so the original remains
    verifiable; a reader that wants the bytes reads the file.

    Newline and tab are layout and are kept. Everything else below the printable
    range, and the escape character itself, is removed rather than replaced, so
    the visible text is what the sender wrote and no sequence survives to be
    interpreted.
    """
    if not text:
        return text
    return "".join(
        ch for ch in text
        if ch in "\n\t" or (ord(ch) >= 32 and ord(ch) != 127)
    )


def _reply_object(response: str, what: str) -> dict:
    """The reply, read as the object the delivery path needs, or exit 2.

    Both question commands used a bare json.loads and handed the result straight
    on, so a reply that is not a JSON object — the case the code itself
    contemplates, an owner of the assistant's bus name that is not the assistant
    — left the command as an uncaught decoding error or attribute error: a
    person read a traceback and a script read the interpreter's own failure code
    instead of the number this contract uses. A reply that cannot be read is a
    question with no answer, which is the condition every other no-answer path
    here reports and exits 2 on, so it leaves the same way.
    """
    try:
        data = json.loads(response)
    except Exception as exc:
        print(f"InterGen's reply to {what} could not be read as a reply "
              f"({type(exc).__name__}: {exc}). The question was not answered.",
              file=sys.stderr)
        sys.exit(2)
    if not isinstance(data, dict):
        print(f"InterGen's reply to {what} was readable but is not a reply: it "
              f"holds {type(data).__name__}. The question was not answered.",
              file=sys.stderr)
        sys.exit(2)
    return data


def _deliver_answer(data: dict) -> bool:
    """Print the answer, cache it for `intergen last`, and — when a distinct raw
    original exists behind the summary — point the user at it; then print the
    reply's phone-a-friend offer, when it carries one, under the answer.

    Returns True when the turn delivered an answer and False when it did not:
    an empty reply, or a turn the reply itself declares produced nothing. The
    caller exits non-zero on False. Measured on this project's own machines on
    2026-09-19: asking with the service stopped printed twenty-six seconds of
    log lines and no answer, and asking seconds after a start printed the
    starting-up line — both exited 0, which tells every script and every person
    that the question was answered.

    BOTH QUESTION-ASKING COMMANDS COME THROUGH HERE, and their replies declare
    "this produced nothing" with different words, so both words are read. The
    assistant's own answers carry ``handled``, false while it is starting up,
    while it is paused for a game, and on an error. The frontier replies carry
    ``sent``, false when there is no escalation manager, when no provider is
    configured, when the person declined the send, when the send raised past
    the escalation manager, and when the manager caught a failure of its own —
    the provider unreachable, or anything else raised during the send — which
    it returns typed as not sent. Six ways, measured in the daemon and its
    escalation manager on 2026-09-22; until then the last two were reported as
    sent, although they are the failures a real machine meets most. Reading
    only one of the two fields is how the rule came to be written in general
    terms on 2026-09-22 while one of the two commands still exited 0 on every
    reply that answered nothing.

    NEITHER FIELD IS DEFAULTED INTO SILENCE: a reply that does not carry a field
    is not read as declaring failure, and a reply that carries one is believed.

    The always-verifiable-original affordance: the normalised prose is one step
    from the ground truth it was derived from. The hint is shown ONLY after the
    raw has durably landed on disk, so the promise is never a lie (fail-closed)."""
    response = data.get("response", "") or ""
    handled = data.get("handled", True)
    sent = data.get("sent", True)
    answered = bool(response.strip())
    if answered:
        print(_for_the_terminal(response))
    full = _raw_original(data)
    # Persist for `intergen last [--raw]`. Best-effort + atomic: a cache-write
    # failure must never break the answer, and we advertise the raw only if it
    # actually landed.
    # A turn that answered nothing is NOT cached: keeping it would make
    # `intergen last` repeat an older answer as though it were the reply to
    # this question.
    cached_raw = False
    try:
        path = _last_answer_path() if answered else None
        if path is None:
            raise _NothingToCache
        # Owner-only, and the mode is set at creation: this file holds the
        # answer AND the raw model output behind it, which is the same class of
        # material as a session transcript. The temporary file is the one that
        # is created, so it is the one that has to be private; the rename keeps
        # the inode and therefore the mode.
        private_dir(path.parent)
        tmp = path.with_suffix(".json.tmp")
        private_write_text(
            tmp, json.dumps({"response": response, "full_output": full}))
        tmp.replace(path)
        cached_raw = bool(full)
    except Exception:
        cached_raw = False
    # Hint only when a raw original exists that adds something beyond the prose
    # the user just read, and it is retrievable.
    if cached_raw and full.strip() and full.strip() != response.strip():
        _hint("original output available — run: intergen last --raw")
    # THE OFFER, WHERE THE PERSON READS THE ANSWER. The reply carries the
    # phone-a-friend offer the router decided for the turn, and this command
    # printed the answer and never the offer: a declined question answered
    # with the steer reached the person with no word that a larger model could
    # be asked (measured on both floors, 2026-10-21). It is printed as the
    # page shows it, under the answer as its own paragraph and in its own
    # words, and the page's button is given in this surface's form: the
    # command that sends the question, after the consent dialog.
    offer = data.get("escalation_offer")
    if isinstance(offer, str) and offer.strip():
        if answered:
            print()
        print(_for_the_terminal(offer))
        _hint("ask your frontier model — run: intergen ask-frontier "
              "<your question>")
    # Both streams reach the same terminal and the same redirected log, and
    # the standard output stream is block-buffered when it is redirected while
    # the error stream is not. Without this flush the explanation the person
    # needs — the reply's own sentence — lands AFTER the line saying the
    # question went unanswered, which reads as though the two were unrelated.
    # Measured on this machine on 2026-09-22 in a redirected capture of the
    # frontier command.
    sys.stdout.flush()
    if not answered:
        print("InterGen returned no answer to that question.", file=sys.stderr)
        return False
    if handled is False or sent is False:
        # The line above says what happened in the reply's own words; this one
        # is for the exit code and for anyone reading a transcript.
        print("InterGen did not answer that question.", file=sys.stderr)
        return False
    return True


def _user_service_state() -> str:
    """What the machine's own service manager says about the assistant service.

    One word, or "unknown" when the question could not be put. A probe failure
    is never allowed to mask the report it is part of, so every failure is
    caught and answered with "unknown" rather than raised.
    """
    try:
        probe = subprocess.run(
            ["systemctl", "--user", "is-active", "intergen"],
            capture_output=True, text=True, timeout=5, check=False)
        return (probe.stdout or probe.stderr or "").strip() or "unknown"
    except Exception:  # noqa: BLE001 — a probe failure must not mask the report
        return "unknown"


#: How much of the holding process's command line the no-reply report shows.
_COMMAND_SHOWN_MAX = 200


def _who_holds_the_name() -> tuple[int | None, str | None]:
    """``(process id, command line)`` of whatever holds the assistant's name on
    the message bus, as the bus itself reports it.

    The process id is None when the bus could not say, and the command line is
    None when it could not be read. Like the ownership check (see
    daemon_has_owner) this is answered by the bus, not by the holder, so it
    returns at once however busy the holder is. A failure is answered with
    None rather than raised: a lookup must not mask the report it is part of.
    """
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        result = bus.call_sync(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "GetConnectionUnixProcessID",
            GLib.Variant("(s)", (INTERGEN_BUS_NAME,)),
            GLib.VariantType("(u)"),
            Gio.DBusCallFlags.NONE,
            2000,
        )
        pid = int(result.unpack()[0])
    except Exception:  # noqa: BLE001 — a lookup failure must not mask the report
        return None, None
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return pid, None
    command = " ".join(part.decode("utf-8", "replace")
                       for part in raw.split(b"\0") if part)
    if len(command) > _COMMAND_SHOWN_MAX:
        command = command[:_COMMAND_SHOWN_MAX] + " ..."
    return pid, command or None


def _managed_service_main_pid() -> int | None:
    """The managed service's main process id, as the service manager reports
    it: 0 when the service has no main process, None when the service manager
    could not be asked or answered with something that is not a number."""
    try:
        probe = subprocess.run(
            ["systemctl", "--user", "show", "-p", "MainPID", "--value",
             "intergen"],
            capture_output=True, text=True, timeout=5, check=False)
        if probe.returncode != 0:
            return None
        return int((probe.stdout or "").strip())
    except Exception:  # noqa: BLE001 — a probe failure must not mask the report
        return None


def _report_service_state_instead_of_starting_one() -> None:
    """Say what the service is doing and how to start it, and start nothing.

    A session started from this command runs inside this process: it is not the
    service the machine manages, `systemctl --user is-active intergen` still
    reads inactive while it answers, and it is gone when the command returns.
    Measured on this project's own machine on 2026-09-19. The command reports
    the state and the start command instead, and exits non-zero."""
    sys.stdout.flush()   # see _deliver_answer: keep the two streams in order
    state = _user_service_state()
    print("InterGen is not running, so there is nothing to answer your "
          "question.", file=sys.stderr)
    print(f"  service state: intergen.service (user) is {state}",
          file=sys.stderr)
    print("  turn it on with: systemctl --user unmask intergen && "
          "systemctl --user enable --now intergen", file=sys.stderr)
    print('  or ask without the service: intergen ask --direct "..." '
          "(one question, in this process, not managed by the service manager)",
          file=sys.stderr)


def _report_a_call_that_did_not_complete(what: str, when_running: str,
                                         failure: list | None = None) -> None:
    """Say what is known when the assistant's bus name has an owner and a call
    to it returned no value, for both question commands.

    Four things are read, and every line printed rests on one of them: how the
    call ended (the failure it recorded), the state the service manager gives
    the managed service, the process the bus says holds the name, and the
    managed service's main process.

    How the call ended. The assistant's own error is reported in its own words
    (see _the_assistants_own_error). Any other error was an answer as well, and
    is reported with its name and text (see _the_error_that_answered). Only a
    call that reached its time limit is called one that did not complete in
    time.

    The service state. Only two answers establish a reading: "active" says the
    service is running, "inactive" or "failed" says it is not. Anything else —
    a state in transition, or no state at all because the service manager could
    not be asked or answered with an error — establishes neither, and is
    reported as exactly that rather than as either reading.

    Who holds the name. The holding process is named. Where it is not the
    managed service's main process, or the service is not running at all, the
    report says the service cannot take the name while that process holds it:
    the daemon claims the name as the first step of its start, and exits
    without serving when something else already holds it. The name is released
    when the holding process ends; whether that happens by itself depends on
    what the process is, and the report names it rather than guessing. The
    advice to wait is given only for a call that reached its time limit with
    the service active and no other process shown holding the name.

    Until 2026-09-22 this routine told a person whose service was stopped or
    failed that waiting would not clear the condition, and to start the
    service. Neither was read from anything: a start is refused while the name
    is held, and waiting does clear it when the holder is this command's own
    in-process session (the --direct option), which gives the name up when its
    command ends. And with the service active, every failure but the
    assistant's own error was reported as a call that did not complete in
    time, including calls answered at once.
    """
    sys.stdout.flush()   # see _deliver_answer: keep the two streams in order
    failure = failure or []
    refused = _the_assistants_own_error(failure)
    if refused is not None:
        print(f"InterGen answered {what} with an error instead of a reply: "
              f"{refused}", file=sys.stderr)
        print("Check the daemon logs for details:", file=sys.stderr)
        print("  journalctl --user -u intergen -n 50", file=sys.stderr)
        return
    answered = _the_error_that_answered(failure)
    timed_out = answered is None and _the_call_timed_out(failure)
    state = _user_service_state()
    stopped = state in ("inactive", "failed")
    holder_pid, holder_command = _who_holds_the_name()
    main_pid = _managed_service_main_pid()
    # Whether the holder is the managed service, only where that was read.
    if (holder_pid is not None and main_pid is not None and main_pid != 0
            and holder_pid == main_pid and not stopped):
        holder_is = "the service"
    elif stopped or (holder_pid is not None and main_pid is not None):
        holder_is = "another process"
    else:
        holder_is = "not identified"

    subject = what[:1].upper() + what[1:]
    if answered is not None:
        name, text = answered
        print(f"{subject} was answered with an error instead of a reply: "
              f"{name}: {text}", file=sys.stderr)
    elif timed_out and state == "active" and holder_is != "another process":
        print(when_running, file=sys.stderr)
    elif timed_out:
        print(f"{subject} did not complete in time.", file=sys.stderr)
    else:
        detail = _the_failure_text(failure)
        print(f"{subject} did not complete" + (f": {detail}" if detail else "."),
              file=sys.stderr)

    if timed_out:
        print("The request may still be running. To see any recorded result "
              "when it finishes, run:", file=sys.stderr)
        print("  intergen glass --json", file=sys.stderr)

    print(f"  service state: intergen.service (user) is {state}",
          file=sys.stderr)
    if stopped:
        print("  the managed service is not running", file=sys.stderr)
    elif state != "active":
        print("  that state does not say whether the managed service is "
              "running; read it with: systemctl --user status intergen",
              file=sys.stderr)

    if holder_pid is None:
        print("  the process holding InterGen's name on the message bus could "
              "not be identified", file=sys.stderr)
    elif holder_command:
        print(f"  InterGen's name on the message bus is held by process "
              f"{holder_pid}: {holder_command}", file=sys.stderr)
    else:
        print(f"  InterGen's name on the message bus is held by process "
              f"{holder_pid} (its command line could not be read)",
              file=sys.stderr)

    if holder_is == "another process" and holder_pid is not None:
        print(f"  process {holder_pid} is not the managed service, and the "
              f"service cannot take the name while process {holder_pid} holds "
              f"it; the name is released when process {holder_pid} ends",
              file=sys.stderr)
    elif holder_is == "another process":
        print("  the service cannot take the name while another process holds "
              "it; the name is released when that process ends",
              file=sys.stderr)
    elif holder_is == "the service":
        print(f"  process {holder_pid} is the managed service's own main "
              "process", file=sys.stderr)
    print("Check the daemon logs for details:", file=sys.stderr)
    print("  journalctl --user -u intergen -n 50", file=sys.stderr)


def cmd_ask(message: str, direct: bool = False) -> None:
    """Ask InterGen a question.

    Liveness is decided by NameHasOwner (instant, daemon-busy-proof), NOT by a
    method probe: while the daemon is doing inference its single-threaded main
    loop cannot answer a second call, so the old "Ask failed → Status probe →
    direct fallback" path mis-read a healthy-but-busy daemon as gone and started
    a competing direct session (G3-6). When the daemon owns the name we ALWAYS
    talk to it (with a generous timeout) and never spawn a second instance.
    """
    if daemon_has_owner():
        failure: list = []
        response = try_dbus("Ask", message, timeout_ms=ASK_TIMEOUT_MS,
                            failure=failure)
        if response is not None:
            data = _reply_object(response, "the request")
            if not _deliver_answer(data):
                sys.exit(2)
            return
        # Something owns the bus name and the call returned no value: it was
        # answered with an error, reached its time limit, or failed on the
        # way. Do NOT start a competing daemon — and say only what was read.
        _report_a_call_that_did_not_complete(
            "the request",
            "InterGen is running but the request did not complete in time.",
            failure)
        sys.exit(2)

    # No daemon owns the bus name → genuinely down. This command does NOT start
    # one: an in-process session answers once and disappears while the machine's
    # own record of what is running says nothing started, and a person who asked
    # a question is left believing the service came up. Report the state and the
    # command that starts the service. --direct keeps the in-process session for
    # development and for the tests that need it, and says what it is.
    if not direct:
        _report_service_state_instead_of_starting_one()
        sys.exit(2)
    print("Answering in this process (--direct): this session is not the "
          "managed service and ends with this command.")
    from intergen.dbus_daemon import InterGenDaemon
    daemon = InterGenDaemon()
    answered = False
    try:
        daemon.start_service()
        response = daemon.ask(message)
        data = _reply_object(response, "the request")
        answered = _deliver_answer(data)
    finally:
        # THE SESSION THIS ROUTE ANNOUNCED ENDS WITH THE COMMAND, so every
        # subsystem the start took is given back before the command returns --
        # in reverse order, by the daemon's own shutdown, which is the only
        # path that reaches the engine manager's stop and through it the
        # serving card's runtime power back to the value recorded before it
        # was pinned on. The daemon's own entry point pairs the two in a
        # finally; this route took them and did not give them back, on the
        # answered reply and on the non-zero exit alike. A teardown that
        # itself fails is reported rather than swallowed, and the exit code
        # still belongs to the answer.
        try:
            daemon.stop_service()
        except Exception as exc:  # noqa: BLE001 -- the answer owns the exit code
            print(f"The in-process session did not stop cleanly "
                  f"({type(exc).__name__}: {exc}); subsystems it started may "
                  "still be holding resources until this process exits.",
                  file=sys.stderr)
    if not answered:
        sys.exit(2)


def cmd_last(args: list[str]) -> None:
    """Show the last CLI answer, or its raw original with --raw.

    The verifiable-original companion to `ask`: the normalised prose the user
    saw is one step from the ground truth it was derived from."""
    path = _last_answer_path()
    # Absent and unreadable are different facts. One bare handler answered both
    # with "nothing is cached yet", which is a claim about the machine's state
    # the command had not established: a record truncated by an unclean
    # shutdown, one whose mode no longer permits a read, and a directory
    # standing where the file should be all reached it, so a person holding a
    # damaged record was told to ask another question and the record was never
    # named. What is established is reported, and the path is named either way.
    if not path.exists():
        print('No recent InterGen answer is cached yet — ask something first: '
              'intergen ask "..."', file=sys.stderr)
        sys.exit(1)
    try:
        data = json.loads(path.read_text())
    except Exception as exc:
        print(f"The cached InterGen answer at {path} could not be read "
              f"({type(exc).__name__}: {exc}). Nothing was shown. Inspect or "
              "remove that file, or ask again to replace it.", file=sys.stderr)
        sys.exit(1)
    if not isinstance(data, dict):
        print(f"The cached InterGen answer at {path} could not be read: it "
              f"holds {type(data).__name__}, not an answer record. Nothing was "
              "shown.", file=sys.stderr)
        sys.exit(1)
    if "--raw" in args:
        # The cache carries the output the tool produced, taken from the route's
        # own declaration or, where a route declared none, from the dispatch
        # results themselves (see _raw_original).
        full = (data.get("full_output") or "").rstrip("\n")
        if full.strip():
            print(_for_the_terminal(full))
            return
        # Nothing behind the answer was recorded for this turn. Say exactly
        # that: the line used to say the turn had been a direct answer rather
        # than summarised output, which is a claim about a turn this command
        # cannot see and was false whenever a route recorded no raw.
        _hint("no separate raw output was recorded for the last answer — "
              "showing the answer itself.")
        print(_for_the_terminal(data.get("response", "")))
    else:
        print(_for_the_terminal(data.get("response", "")))


def cmd_reset() -> None:
    """Clear the daemon's conversation memory — start a fresh conversation.

    Surfaces the ResetConversation D-Bus verb to the terminal: drops the
    router's rolling history and any standing grounding offer so the next turn
    starts clean. Named `reset` to mirror the method 1:1 — no hidden behaviour."""
    if not daemon_has_owner():
        # Direct sessions are per-invocation and hold no cross-turn state, so
        # there is nothing persistent to clear.
        print("InterGen daemon is not running — there is no ongoing "
              "conversation to reset.")
        return
    response = try_dbus("ResetConversation")
    if response is None:
        print("Reset request did not complete (the daemon may be busy) — try "
              "again in a moment.", file=sys.stderr)
        sys.exit(2)
    try:
        ok = bool(json.loads(response).get("reset", False))
    except Exception:
        ok = False
    if ok:
        print("Conversation reset — InterGen has cleared this session's memory.")
    else:
        print("InterGen could not reset the conversation.", file=sys.stderr)
        sys.exit(2)


def cmd_ask_frontier(message: str, direct: bool = False) -> None:
    """Phone-a-friend: ask the configured frontier model (CLI parity for the GUI
    'Ask my frontier model' button — decision #4's user-invoked affordance).

    This is the genuine initial human-authorized hop: the daemon's Escalate method
    shows a show-before-send consent modal (the user sees the exact outbound content
    + provider and must approve) before anything leaves the machine, then escalates
    with user_consented=True. Same D-Bus-first / direct-fallback structure as `ask`.
    """
    print("Requesting your frontier model — approve the send in the consent dialog…")
    if daemon_has_owner():
        failure: list = []
        response = try_dbus("Escalate", message, timeout_ms=ASK_TIMEOUT_MS,
                            failure=failure)
        if response is not None:
            data = _reply_object(response, "the Escalate call")
            # The same delivery path as the assistant's own question command,
            # so the two answer the exit code the same way. The reply's own
            # sentence is printed first either way: on the frontier side that
            # sentence is what tells the person there is no provider
            # configured, or that they cancelled the send.
            if not _deliver_answer(data):
                sys.exit(2)
            return
        # The same reading as the question command's: whether the service is
        # running is looked up, never assumed from the name having an owner.
        # The routine flushes standard output before anything else, so the
        # request line above stays ahead of the complaint in a joined capture;
        # that is the flush this branch was given earlier on 2026-09-22.
        _report_a_call_that_did_not_complete(
            "the Escalate call",
            "InterGen is running but the Escalate call did not complete in "
            "time.", failure)
        sys.exit(2)

    # Same rule as `ask`: this command starts no daemon of its own.
    if not direct:
        _report_service_state_instead_of_starting_one()
        sys.exit(2)
    print("Asking in this process (--direct): this session is not the managed "
          "service and ends with this command.")
    from intergen.dbus_daemon import InterGenDaemon
    daemon = InterGenDaemon()
    answered = False
    try:
        daemon.start_service()
        response = daemon.escalate(message)
        data = _reply_object(response, "the Escalate call")
        answered = _deliver_answer(data)
    finally:
        # THE SESSION THIS ROUTE ANNOUNCED ENDS WITH THE COMMAND, so every
        # subsystem the start took is given back before the command returns --
        # in reverse order, by the daemon's own shutdown, which is the only
        # path that reaches the engine manager's stop and through it the
        # serving card's runtime power back to the value recorded before it
        # was pinned on. The daemon's own entry point pairs the two in a
        # finally; this route took them and did not give them back, on the
        # answered reply and on the non-zero exit alike. A teardown that
        # itself fails is reported rather than swallowed, and the exit code
        # still belongs to the answer.
        try:
            daemon.stop_service()
        except Exception as exc:  # noqa: BLE001 -- the answer owns the exit code
            print(f"The in-process session did not stop cleanly "
                  f"({type(exc).__name__}: {exc}); subsystems it started may "
                  "still be holding resources until this process exits.",
                  file=sys.stderr)
    if not answered:
        sys.exit(2)


def cmd_status() -> None:
    """Show daemon status.

    Whether a daemon was already on the bus is established BEFORE the Status
    call, because the Status call can create the very state it reports: the
    service is D-Bus activatable, so on a machine with nothing running the
    call itself starts the assistant — a model server, the hardware probe, the
    lot. That is a legitimate mechanism and it is left alone. What is not
    legitimate is doing it in silence: the user asked what the state was, and
    got back the state their question created, with nothing saying so. The
    NameHasOwner probe is answered by the bus daemon itself and returns
    instantly, so this costs one cheap call and buys the disclosure below.
    """
    ran_before_call = daemon_has_owner()
    response = try_dbus("Status")
    if response:
        status = json.loads(response)
        if not ran_before_call:
            status["activated_by_this_call"] = True
    elif daemon_has_owner():
        # Daemon owns the name but Status didn't answer in time (busy doing
        # inference). Don't start a competing direct daemon — report what we
        # can know for certain.
        print("InterGen Status")
        print("=" * 40)
        if not ran_before_call:
            # Same disclosure as the answered path below, for the case where
            # the activation succeeded but the freshly started daemon was too
            # busy starting up to answer within the timeout.
            print("  Started:    the assistant was NOT running when this "
                  "status call began — the call started it (D-Bus activation)")
        print("  Running:    True (daemon is busy — status call timed out)")
        print("  Tip:        retry in a moment, or: "
              "journalctl --user -u intergen -n 50")
        return
    else:
        # No daemon on the bus. This used to start a whole daemon just to ask
        # it how it was doing — which meant a read-only status command detected
        # hardware, sha256-hashed the entire model file, and started a model
        # server, on a machine whose whole complaint was that no daemon was
        # running. The hash alone reads every byte of a file that is tens of
        # gigabytes on a large-model machine.
        #
        # Status now REPORTS the down state instead of trying to leave it.
        # Nothing about load-time verification changes: the model is still
        # hashed against its pin before it is ever loaded, in the daemon's own
        # startup and in the env-override path. What is removed is a hash on a
        # path that loads nothing.
        status = offline_status()

    print_status(status)


def offline_status() -> dict:
    """A status payload for a machine with no daemon running.

    Cheap and read-only by construction: it reports what can be established by
    looking, and says plainly what it did not check. It must not hash the model
    (the file is read in full and nothing is loaded), start a model server, or
    claim the bus name.
    """
    from intergen import package_record

    _identity, _release_known = package_record.identity()
    status: dict = {
        "running": False,
        # Version AND release, read from the package manager's record, so a
        # stopped machine and a running one answer this question the same way.
        "version": _identity,
        # Whether the release in that string was actually read. A status that
        # carries the running version with nothing saying the release is
        # unknown reads exactly like one that knows the release.
        "release_known": _release_known,
        "daemon_down": True,
        "requests_handled": 0,
        "last_error": None,
    }
    # Hardware tier — reads /proc and the GPU probes, no model involved.
    detected = None
    try:
        from intergen.hardware import HardwareDetector
        tier = HardwareDetector().detect()
        detected = tier
        status["tier"] = {
            "level": tier.tier.value,
            "ram_gb": tier.ram_gb,
            "gpu_vendor": tier.gpu_vendor,
            "gpu_model": tier.gpu_model,
            "recommended_model": tier.recommended_model,
            "recommended_quant": tier.recommended_quant,
            "estimated_model_size_gb": tier.estimated_model_size_gb,
        }
    except Exception as exc:  # noqa: BLE001 — a probe failure must not take status down
        status["tier_error"] = type(exc).__name__

    # The model FILE: whether it is there and how big, from the directory entry.
    # Not its hash — that is the load-time gate's job, and this path loads
    # nothing. Reporting presence-without-integrity is only honest because the
    # renderer says so in as many words.
    # WHICH model file is reported has to be the one this machine would
    # actually serve. It used to be resolved by asking ModelManager for a
    # method it does not have (`get_default_model`), so the lookup always fell
    # through to the floor tier — the smallest model in the catalog. On a
    # machine that serves something else, every line printed about the model
    # was true about a file the daemon would never load: a box serving a large
    # model was told the small one was "NOT on this machine", which is a true
    # sentence and a useless one.
    #
    # The daemon's own selection, in the daemon's own order, is used instead:
    #   1. INTERGEN_MODEL_PATH, when set — the daemon honours that override
    #      first, so a status call that ignored it would describe a different
    #      file than the one that would be loaded. (The daemon pin-verifies it
    #      before loading; this path loads nothing and hashes nothing, so it
    #      reports the file's presence and says the integrity was not checked,
    #      exactly as for every other selection route.)
    #   2. model_manager.resolve_for_detected(tier) — the ONE shared
    #      resolution path used by both `intergen setup` and the daemon, so
    #      what status names is what a start would load.
    #   3. The floor tier, only when the two above resolve nothing, and
    #      labelled as the fallback it is.
    try:
        from intergen.model_manager import ModelManager
        from pathlib import Path as _Path
        mm = ModelManager()
        info = None
        selected_by = ""
        env_override = os.environ.get("INTERGEN_MODEL_PATH")
        path = None
        name = None
        override_refused = False
        if env_override and not mm.is_pinned(_Path(env_override).name):
            # A start refuses an override whose file the signed models list
            # does not pin, before reading it, and serves the model the other
            # routes resolve; the report follows the start, and says so.
            override_refused = True
            status["model_override_refused"] = {
                "path": env_override,
                "reason": "the signed models list has no pin for this file",
            }
        if env_override and not override_refused:
            path = _Path(env_override)
            name = path.stem
            selected_by = "the INTERGEN_MODEL_PATH override"
        else:
            if detected is not None:
                info = mm.resolve_for_detected(detected)
                if info is not None:
                    selected_by = "this machine's detected hardware"
            if info is None:
                from intergen.dispatch_policy import FLOOR_TIER
                info = mm.get_model_for_tier(FLOOR_TIER)
                selected_by = ("the floor tier — the model this machine would "
                               "serve could not be resolved")
            if info is not None:
                name = info.name
                path = _Path(info.local_path) if info.local_path else None
                if path is None or not path.exists():
                    path = mm._model_dir / info.filename  # noqa: SLF001
        if path is not None:
            present = path.exists()
            status["model_file"] = {
                "name": name,
                "path": str(path),
                "present": present,
                "size_bytes": path.stat().st_size if present else 0,
                # Stated as a field, not just in prose, so anything READING this
                # payload cannot mistake presence for verification.
                "integrity_checked": False,
                # WHY this file and not another one — the difference between a
                # true statement and a useful one on a machine holding several.
                "selected_by": selected_by,
            }
    except Exception as exc:  # noqa: BLE001 — same reason as above
        status["model_file_error"] = type(exc).__name__
    return status


def _memory_measured_line(mem: dict) -> str:
    """The session-recall index's measured facts in one line: turns indexed,
    turns pending (handed to the index but not yet written), the wall time of
    the last index write, and whether the embedder has answered this index."""
    indexed = int(mem.get("indexed_turns") or 0)
    seen = int(mem.get("turns_seen") or 0)
    pending = max(0, seen - indexed)
    parts = [f"{indexed} turns indexed"]
    if pending:
        parts.append(f"{pending} pending")
    last = mem.get("last_index_at")
    if isinstance(last, (int, float)):
        import time as _time
        parts.append("last index write "
                     + _time.strftime("%H:%M:%S", _time.localtime(last)))
    else:
        parts.append("no index write yet")
    parts.append("embedder answered this index: "
                 + ("yes" if mem.get("embedder_answered") else "no"))
    return "; ".join(parts)


def _release_is_known(status: dict) -> bool:
    """Whether the release in this payload's version string was really read.

    The payload says so in a field of its own, and where it does that field is
    believed, in both directions. Where it does NOT — a payload built by a
    daemon older than the field — the answer is taken FROM THE PAYLOAD rather
    than assumed: the package record's form carries the release after a hyphen
    (0.1.0-296) and the version the running code carries does not (0.1.0), so
    the string itself says which one it is.

    Until 2026-09-22 an absent field was read as "known", and a payload from an
    older daemon therefore printed a bare version with nothing marking it —
    byte for byte what is printed when the release IS known. The default is not
    simply flipped the other way here: that would mark a perfectly good
    identity as unknown for the same reason, in the other direction.
    """
    said = status.get("release_known")
    if said is not None:
        return bool(said)
    version = str(status.get("version") or "")
    stem, _, tail = version.rpartition("-")
    return bool(stem) and tail.isdigit()


def print_status(status: dict) -> None:
    """Render a status payload. Pure over the dict — no bus, no daemon.

    Split out of cmd_status so the rendering can be exercised directly against
    a payload. What this surface SAYS is a correctness property in its own
    right — the difference between "session recall active" and "wired, not yet
    verified" is the difference between a user trusting recall and knowing not
    to — and a renderer reachable only through a live D-Bus call could not be
    tested for it.
    """
    print("InterGen Status")
    print("=" * 40)
    # A status call on a machine with nothing running STARTS the assistant, by
    # way of the service's D-Bus activation. The state below is then partly the
    # answer to the question and partly the consequence of asking it, and the
    # user is told which — one line, on the same never-silent principle as the
    # posture banner below. The activation itself is unchanged.
    if status.get("activated_by_this_call"):
        print("  Started:    the assistant was NOT running when this status "
              "call began — the call started it (D-Bus activation)")
    # The never-silent discipline for the eval-consent deny-and-record
    # responder: an unattended-baseline consent posture is bannered, with the
    # denial count so far, so nobody reads a run's refusals as user decisions.
    ec = status.get("eval_consent") or {}
    if ec.get("armed"):
        print("  *** EVAL-CONSENT RESPONDER ARMED (deny-and-record) ***")
        print("  Every consent gate is answered with an immediate DENY,")
        print(f"  and recorded ({ec.get('denials', 0)} so far this session).")
        print("  Unattended-baseline only — never a production posture.")
        print("-" * 40)
    # WHAT "Running" MEANS. The daemon process being alive is not what anyone
    # runs this command to find out. A person asks whether the assistant WORKS,
    # and a daemon can be perfectly alive while nothing on the machine can
    # generate a reply — seen twice on real hardware: once with an engine
    # binary moved aside (the daemon logged the absent binary as an ERROR,
    # warned that the server failed to start, chose another engine, and still
    # never bound a chat server) and once after an ordinary restart, with
    # nothing moved at all. Both times this line read `Running: True` and the
    # next one read `Last Error: None`, while the component marker two inches
    # below read `[-] llama_server` and every request failed.
    #
    # The payload already carried the truth: the daemon computes
    # `model_server_down` precisely so a unit reporting itself active while
    # nothing can answer is queryable. The renderer threw it away. It no longer
    # does — when the chat server is down this line says DEGRADED, and the
    # reason reaches Last Error below instead of being replaced by None.
    #
    # The daemon-down case keeps its own statement: "no daemon at all" and "a
    # daemon with no chat server" are different facts and must not collapse
    # into one word.
    #
    # A PAUSE IS NOT HEALTH AND IT IS NOT A FAILURE. The daemon carries the
    # game-launch pause as two first-class fields precisely so that "no model
    # loaded" and "model stopped on purpose" never look the same to anything
    # reading status, and this command is the surface a person actually reads.
    # It read neither field: while a game held the pause the report said
    # Running: True, Last Error: None, and showed [-] llama_server two lines
    # below -- byte for byte the report of a machine whose model failed to
    # load. The degraded branch cannot cover it either, because the daemon
    # deliberately reports model_server_down as None while paused (calling a
    # deliberate stop a failure would be a lie in the other direction), so the
    # pause suppressed the one signal this renderer did read.
    server_down = status.get("model_server_down")
    paused = bool(status.get("paused"))
    paused_for = status.get("paused_for") or []
    if status.get("daemon_down") or not status.get("running", False):
        print(f"  Running:    {status.get('running', False)}")
    elif paused:
        print("  Running:    PAUSED — the daemon is up and the model servers "
              "are stopped on purpose")
    elif server_down:
        print("  Running:    DEGRADED — the daemon is up but the chat model "
              "server is not")
    else:
        print(f"  Running:    {status.get('running', False)}")
    if paused:
        # paused_for is the daemon's answer to "why", carried so a reader can
        # be told which window to close to get the assistant back.
        holding = ", ".join(str(g) for g in paused_for)
        if holding:
            print(f"  Paused for: {holding} — close it and InterGen loads "
                  "again by itself")
        else:
            print("  Paused for: a game that did not name itself — the pause "
                  "lifts when it ends")
    # The release is part of this line or it is explicitly missing from it.
    # A status that printed the bare running version while the package record
    # could not be read told the reader the version and let them believe it
    # was the whole answer.
    if _release_is_known(status):
        print(f"  Version:    {status.get('version', 'unknown')}")
    else:
        print(f"  Version:    {status.get('version', 'unknown')} "
              "(release unknown — the package record was not read)")

    tier = status.get("tier")
    if tier:
        print(f"  Tier:       {tier.get('level', '?')}")
        print(f"  RAM:        {tier.get('ram_gb', '?')} GB")
        print(f"  GPU:        {tier.get('gpu_vendor', 'none')}")

    # "Model:" is the LOADED engine, not the hardware recommendation. PI-Z25:
    # status rendered tier.recommended_model (e.g. a Tier-3 35B) as Model:,
    # contradicting the model actually running (the box pins the 9B via the dev
    # override). Show the loaded model; keep the recommendation as its own line.
    model_loaded = status.get("model")
    if model_loaded:
        print(f"  Model:      {model_loaded}")
    if tier and tier.get("recommended_model"):
        rec = f"{tier.get('recommended_model')} {tier.get('recommended_quant', '')}".strip()
        print(f"  Recommended: {rec}")

    # Offload (PI-Z26): whether the loaded model is actually served on the GPU —
    # the backend + how many layers are offloaded. The daemon records this every
    # start; rendering it here makes "is my GPU being used" a first-party grounded
    # answer, not a claim the user can only check via nvidia-smi. Shown if present.
    offload = status.get("offload")
    if isinstance(offload, dict) and offload and server_down:
        # The offload record describes a chat server. When there is no chat
        # server the record's nulls are not a CPU fallback, and rendering them
        # through the ordinary path said so anyway: the second real sighting
        # printed "unknown, ? layers on CPU" while nothing was serving at all.
        # Every word was defensible from the record and the sentence was false.
        # Say what is true instead, and keep the numbers out of it — they
        # describe a server that is not there.
        print("  Offload:    not serving — the chat model server is not "
              "running")
    elif isinstance(offload, dict) and offload:
        backend = offload.get("backend", "?")
        n = offload.get("offloaded_layers")
        total = offload.get("total_layers")
        layers = (f"{n}/{total}" if n is not None and total is not None
                  else str(n) if n is not None else "?")
        if offload.get("fully_offloaded"):
            where = "on GPU"
        elif (n or 0) > 0:
            where = "partial GPU"
        else:
            where = "on CPU"
        print(f"  Offload:    {backend}, {layers} layers {where}")

    # M2b (design D5): the session-memory INDEX's serving reality (distinct from
    # the persistent Fact store shown under Components). enabled = the :8081
    # embedder is wired, so an out-of-window antecedent can be recalled and
    # re-injected; degraded = that embedder went unreachable/malformed at runtime,
    # so recall fell back to the raw history window. Per D5 ("nothing silent at the
    # user surface"), a degraded index is rendered LOUD -- not a quiet flag -- the
    # same class of serving-reality alarm as an Offload CPU fallback.
    mem = status.get("memory_index")
    if isinstance(mem, dict) and mem:
        if mem.get("degraded"):
            print("  *** MEMORY DEGRADED -- session recall is OFFLINE ***")
            print("      the :8081 embedder is unreachable; answers use the raw")
            print("      history window only, so an older antecedent may be lost.")
        elif mem.get("verified"):
            print("  Memory:     session recall active (:8081 index)")
            print(f"      {_memory_measured_line(mem)}")
        elif mem.get("enabled"):
            # Wired but never yet observed to work. Saying "active" here would
            # be reporting configuration as if it were behaviour: an embedder
            # that has never come up has not failed either, so nothing has set
            # the degraded flag, and the old wording called that active.
            # What follows is MEASURED — the index's own counts — never a
            # cause: this line once blamed an embedder that had answered
            # scores of requests for an index that had never been asked.
            print("  Memory:     session recall wired, NOT YET VERIFIED")
            print(f"      {_memory_measured_line(mem)}")
            print("      no conversation turn has been indexed yet, so whether")
            print("      recall works on this machine is not known.")
        else:
            print("  Memory:     disabled (no embedder wired)")

    # Phone-a-friend's setting as the daemon's escalation manager reads it. A
    # value that is none of the four modes reads as never, and the line names
    # it, so a person who wrote "off" or "disabled" sees what was read.
    paf = status.get("phone_a_friend")
    if isinstance(paf, dict) and paf.get("mode"):
        written = paf.get("unreadable_mode")
        if written is not None:
            print(f"  Escalation: never: escalation.mode is {written}, which is")
            print("              not one of never, fallback, ask or auto, so "
                  "phone-a-friend is off")
        else:
            print(f"  Escalation: {paf['mode']} (escalation.mode, phone-a-friend)")

    # The daemon-down report. Everything above it that could be established by
    # looking has been; this says what was NOT established, so "the file is
    # there" is never read as "the file is the one it should be".
    if status.get("daemon_down"):
        print()
        print("  The InterGen daemon is not running, so this is what can be")
        print("  established without starting one:")
        refused = status.get("model_override_refused") or {}
        if refused:
            print(f"  Override:   INTERGEN_MODEL_PATH names {refused.get('path', '?')},")
            print("      which the signed models list does not pin, so a start "
                  "refuses it")
            print("      and serves the model below instead.")
        mf = status.get("model_file") or {}
        if mf:
            if mf.get("present"):
                # Decimal GB, matching the tier table's displayed sizes — a
                # binary GiB labelled "GB" here showed the same file 0.4 GB
                # smaller than the tier table.
                size_gb = mf.get("size_bytes", 0) / 1e9
                print(f"  Model file: {mf.get('name', '?')} "
                      f"({size_gb:.1f} GB on disk)")
            else:
                print(f"  Model file: {mf.get('name', '?')} is NOT on this "
                      f"machine")
                print(f"      expected at {mf.get('path', '?')}")
            # WHICH model this is a statement about. On a machine holding more
            # than one, naming the file without naming why it was picked is
            # how a true line ends up describing the wrong model.
            if mf.get("selected_by"):
                print(f"      selected by {mf['selected_by']}")
            print("  Integrity:  NOT checked here. The model is verified "
                  "against its")
            print("      pin when it is loaded; a status call loads nothing, so "
                  "it")
            print("      does not read the file to hash it.")
        elif status.get("model_file_error"):
            print(f"  Model file: could not be read "
                  f"({status['model_file_error']})")
        print("  Turn it on: systemctl --user unmask intergen && "
              "systemctl --user enable --now intergen")
        print("  Logs:       journalctl --user -u intergen -n 50")

    print(f"  Requests:   {status.get('requests_handled', 0)}")
    # The chat server's failure is an error the user needs, and leaving this
    # line reading None beside a dead server is what made a broken machine look
    # like a healthy one. Both facts are real and neither may overwrite the
    # other: a router failure recorded in last_error and a chat server that
    # will not start are different problems, and a person debugging needs both.
    # When the daemon recorded no reason, saying so is honest; saying None is
    # not.
    recorded_error = status.get("last_error")
    if server_down:
        if recorded_error:
            print(f"  Last Error: {recorded_error}")
            print(f"              {server_down}")
        else:
            print(f"  Last Error: {server_down}")
    else:
        print(f"  Last Error: {recorded_error}")

    # The same pointer the daemon-down path gives, for the same reason: the
    # journal holds the ERROR and the WARNING this one line summarises, and a
    # degraded report that does not say where to look is half a report.
    if server_down and not status.get("daemon_down"):
        print("  Logs:       journalctl --user -u intergen -n 50")

    components = status.get("components", {})
    if components:
        print()
        print("Components:")
        for name, ready in components.items():
            marker = "+" if ready else "-"
            print(f"  [{marker}] {name}")


def cmd_tier() -> None:
    """Show hardware tier info.

    Whether anything owned the assistant's bus name is established BEFORE the
    GetTier call, for the reason cmd_status states: the name is D-Bus
    activatable, so on a machine with nothing running the call itself starts the
    assistant — a model server, the hardware probe, the lot. The mechanism is
    legitimate and is left alone; doing it in silence is not, because the person
    asked what the machine was and got back a reading their question created.
    The block also says which instrument read the hardware, since the daemon's
    answer and this process's own probe otherwise print identical characters and
    the source is unrecoverable from the output.
    """
    ran_before_call = daemon_has_owner()
    response = try_dbus("GetTier")
    if response:
        tier = _reply_object(response, "the tier request")
        source = "the assistant on the bus"
    else:
        from intergen.hardware import HardwareDetector
        detector = HardwareDetector()
        t = detector.detect()
        source = "this command's own hardware probe"
        tier = {
            "level": t.tier.value,
            "ram_gb": t.ram_gb,
            "gpu_vendor": t.gpu_vendor,
            "gpu_model": t.gpu_model,
            "recommended_model": t.recommended_model,
            "recommended_quant": t.recommended_quant,
            "estimated_model_size_gb": t.estimated_model_size_gb,
        }

    print("Hardware Tier")
    print("=" * 40)
    if response and not ran_before_call:
        print("  Started:    the assistant was NOT running when this tier call "
              "began — the call started it (D-Bus activation)")
    print(f"  Read by:    {source}")
    print(f"  Level:      Tier {tier.get('level', '?')}")
    print(f"  RAM:        {tier.get('ram_gb', '?')} GB")
    print(f"  GPU:        {tier.get('gpu_vendor', 'none')} ({tier.get('gpu_model', '')})")
    # PI-Z25: this is the hardware tier's RECOMMENDATION, not the running engine
    # — label it as such (cmd_status carries the loaded-model line).
    print(f"  Recommended: {tier.get('recommended_model', '?')} {tier.get('recommended_quant', '')}")
    print(f"  Model Size: ~{tier.get('estimated_model_size_gb', '?')} GB")


def cmd_tools() -> None:
    """List available tools."""
    from intergen.tools.run_command import RunCommandTool
    from intergen.tools.read_file import ReadFileTool
    from intergen.tools.write_file import WriteFileTool
    from intergen.tools.manage_packages import ManagePackagesTool
    from intergen.tools.manage_services import ManageServicesTool
    from intergen.tools.web_search import WebSearchTool
    from intergen.tools.open_application import OpenApplicationTool

    tools = [
        RunCommandTool(), ReadFileTool(), WriteFileTool(),
        ManagePackagesTool(), ManageServicesTool(),
        WebSearchTool(), OpenApplicationTool(),
    ]

    print("InterGen Tools")
    print("=" * 40)
    for tool in tools:
        safety = tool.schema.safety_tier.value
        print(f"  {tool.name:25s} [{safety:7s}]  {tool.description[:50]}")


def _recorded_time(value: object) -> str:
    """Show an audit instant locally, leaving a missing zone explicit."""
    if not isinstance(value, str):
        return "Time unavailable"
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            return stamp.strftime("%b %d, %Y %H:%M:%S (zone unknown)")
        return stamp.astimezone().strftime("%b %d, %Y %H:%M:%S %Z")
    except (ValueError, OverflowError, OSError):
        return "Time unavailable"


def cmd_tool_log(args: list[str]) -> None:
    """Show or wipe the D-008 RFC §9 dispatch audit log.

    Flags:
      --clear      truncate the log (user-data-wipe path per Q5 default).
      --json       emit raw JSONL lines instead of human-readable rendering
                   (suitable for piping into jq).
      --count      print the record count and exit.
      --limit N    show only the last N records (default 50).
      --integrity  print the integrity read-back and exit non-zero if the record
                   has been damaged since it was written.

    The integrity read-back is printed above the rows on every run, not only when
    asked for. A reader who is shown rows and no verdict has no way to know that the
    record is short: a row this cannot parse is left out of what is printed, and
    before the read-back existed the count in the header was the count of what
    survived. The verdict never calls a record intact -- see
    intergen.audit_log.IntegrityReading for what it can and cannot establish.
    """
    from intergen.audit_log import (
        clear_log, default_log_path, read_snapshot, record_presence,
    )

    # Each invocation reads the record's bytes ONCE and takes its verdict, its rows and its
    # count from that one snapshot (read_snapshot). A verdict from one read beside rows from a
    # second could print rows the verdict never saw.

    if "--clear" in args:
        path = default_log_path()
        # Absence is decided from the path's own stat: only a path where nothing is found
        # is "already empty". A path that cannot be checked (a dangling link, a parent that
        # cannot be searched) is a failure, said in words, and nothing is claimed.
        presence, found = record_presence(path)
        if presence == "absent":
            print(f"Audit log already empty: {path}")
            return
        if presence == "uncheckable":
            print(f"Cannot clear the audit log: {found}. Nothing was cleared.", file=sys.stderr)
            sys.exit(1)
        existing = read_snapshot().reading.rows
        if not clear_log():
            print(f"Failed to clear {path} (see logs)", file=sys.stderr)
            sys.exit(1)
        # The clear is proven by reading the record back, not assumed from the write.
        try:
            size = os.stat(path).st_size
        except OSError as exc:
            print(f"Cleared {path}, but it could not be read back: {exc}", file=sys.stderr)
            sys.exit(1)
        if size != 0:
            print(f"Cleared {path}, but reading it back finds {size} bytes", file=sys.stderr)
            sys.exit(1)
        print(f"Cleared {existing} record(s) from {path}; read back: 0 bytes")
        return

    if "--count" in args:
        # The count is read through the same integrity reading as every other view: a record
        # that does not read clean gets its verdict and a non-zero exit, never the count of
        # the rows that survived the read. stdout carries the count alone, so it stays
        # machine-readable; the refusal goes to stderr.
        reading = read_snapshot().reading
        if reading.damaged:
            for line in reading.report():
                print(line, file=sys.stderr)
            sys.exit(1)
        print(reading.rows)
        return

    if "--integrity" in args:
        reading = read_snapshot().reading
        for line in reading.report():
            print(line)
        sys.exit(1 if reading.damaged else 0)

    limit = 50
    if "--limit" in args:
        try:
            limit = int(args[args.index("--limit") + 1])
        except (IndexError, ValueError):
            print("--limit requires an integer argument", file=sys.stderr)
            sys.exit(1)
        if limit < 1:
            print("--limit must be >= 1", file=sys.stderr)
            sys.exit(1)

    snapshot = read_snapshot()
    reading, records = snapshot.reading, snapshot.rows

    if "--json" in args:
        # Keep stdout JSON-only; send structural validation to stderr.
        for line in reading.report():
            print(line, file=sys.stderr)
        for r in records[-limit:]:
            print(json.dumps(r, separators=(",", ":")))
        sys.exit(1 if reading.damaged else 0)

    if not records:
        if reading.damaged:
            # A damaged record with no readable rows is not empty.
            print(f"Audit log has no readable record: {default_log_path()}")
            print()
            for line in reading.report():
                print(line)
            sys.exit(1)
        print(f"Audit log empty: {default_log_path()}")
        return

    # Human-readable rendering: one block per record.
    shown = records[-limit:]
    print(f"InterGen dispatch audit log — {len(shown)} of {len(records)} record(s)")
    print(f"  Path: {default_log_path()}")
    # The verdict ABOVE the rows. The count on the line above is the count of rows
    # this reader could read, which is not the same as the count of rows the file
    # holds; the read-back is where that difference is stated.
    for line in reading.report():
        print(f"  {line}")
    print()
    for r in shown:
        kind = r.get("kind", "tool_dispatch")
        ts = _recorded_time(r.get("timestamp"))
        if kind == "governance_decision":
            event_type = r.get("event_type", "?")
            summary = r.get("result_summary", "")
            details = r.get("details")
            print(f"  [{ts}] [GOV:{event_type}] {summary}")
            if details:
                for key, val in sorted(details.items()):
                    print(f"    {key}: {val}")
            print()
            continue

        name = r.get("tool_name", "?")
        outcome = r.get("user_decision", "?")
        declared = r.get("declared_provenance", "?")
        effective = r.get("effective_provenance", "?")
        exit_code = r.get("exit_code", "?")
        source = r.get("source_attribution", "")
        excerpt = r.get("excerpt", "")
        ingress = r.get("ingress_tools_this_turn", []) or []

        prov_marker = ""
        if declared != effective:
            prov_marker = f"  (escalated from {declared} -> {effective} per RFC §5.1)"

        print(f"  [{ts}] {name}  outcome={outcome}  exit={exit_code}")
        print(f"    provenance:   {effective}{prov_marker}")
        if ingress:
            print(f"    ingress tools (this turn): {', '.join(ingress)}")
        if source:
            print(f"    source:       {source}")
        if excerpt:
            snippet = excerpt[:200] + ("..." if len(excerpt) > 200 else "")
            print(f"    excerpt:      {_for_the_terminal(snippet)}")
        args_summary = r.get("arguments", {})
        if args_summary:
            print(f"    arguments:    {args_summary}")
        result = r.get("result_summary", "")
        if result:
            snippet = result[:160] + ("..." if len(result) > 160 else "")
            print(f"    result:       {_for_the_terminal(snippet)}")
        print()
    if reading.damaged:
        sys.exit(1)


def cmd_test() -> None:
    """Run self-test."""
    import unittest
    from intergen.tests import test_tools
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(test_tools)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)


def _glass_summary(r: dict) -> str:
    """A one-line summary of a glass row for the human reader."""
    d = r.get("detail") or {}
    ev = r.get("event")
    if ev == "turn_start":
        return f"user: {str(d.get('user_msg',''))[:70]!r}"
    if ev == "decided":
        return (f"source={d.get('source')} qtype={d.get('query_type')} "
                f"score={d.get('semantic_score')}"
                + (" [streamed]" if d.get("streamed") else ""))
    if ev in ("offer_stage", "offer_consume", "offer_decline", "offer_lapse"):
        return f"cmd={d.get('command')!r} slot={d.get('slot','action')}"
    if ev == "decompose":
        return (f"compound={d.get('is_compound')} "
                f"signals={d.get('matched_signals')} "
                f"needs={d.get('needs_decomposition')}")
    if ev == "history_write":
        return f"buffer len={d.get('len_after')}"
    if ev == "assembled":
        return (f"variant={d.get('system_variant')} "
                f"history_msgs={d.get('history_msg_count')} "
                f"msgs={len(d.get('messages',[]))}")
    if ev in ("first_token", "complete"):
        return (f"ttft/total via dur_ms; tokens={d.get('completion_tok_count')} "
                f"text={str(d.get('text',''))[:50]!r}")
    if ev == "final":
        return f"iface={d.get('iface')} text={str(d.get('text',''))[:60]!r}"
    if ev == "path":
        ladder = d.get("ladder") or []
        decided = next((e.get("stage") for e in ladder
                        if e.get("outcome") == "matched"), "-")
        counts = {k: sum(1 for e in ladder if e.get("outcome") == k)
                  for k in ("not_reached", "unrecorded")}
        return (f"decided by {decided}; {len(ladder)} stages, "
                f"{counts['not_reached']} not reached"
                + (f", {counts['unrecorded']} UNRECORDED"
                   if counts["unrecorded"] else "")
                + f"; retrieval={len(d.get('retrieval') or [])} "
                f"tools={len(d.get('tools') or [])} "
                f"model_calls={len(d.get('model_calls') or [])} "
                f"screens={len(d.get('screens') or [])}")
    if ev == "request":
        return (f"call={d.get('call_id')} caller={d.get('caller')} "
                f"bytes={d.get('body_bytes')}")
    return json.dumps(d)[:80]


def _print_decision_path(d: dict) -> None:
    """The ladder walk of one decision/path row, a line per stage."""
    print("    decision path (stage, outcome, what decided it):")
    for e in d.get("ladder") or []:
        why = (e.get("pattern") or e.get("failed_out") or e.get("reason")
               or "")
        print(f"      {str(e.get('stage')):<24} {str(e.get('outcome')):<12} "
              f"{why}")


def _glass_turn_page(chain: list[dict], *, full: bool = False) -> str:
    """Show recorded content in reading order; missing evidence stays missing."""
    from intergen import glass

    starts = [r for r in chain if (r.get("phase"), r.get("event")) ==
              ("route", "turn_start")]
    if len(starts) != 1 or not isinstance(starts[0].get("detail", {}).get("user_msg"), str):
        raise ValueError("a turn needs exactly one route.turn_start with its recorded request")
    lines = [f"=== turn {starts[0].get('turn_id')} ==="]

    def section(title: str) -> None:
        lines.extend(["", f"=== {title} ==="])

    def value(data) -> None:
        lines.append(json.dumps(data, ensure_ascii=False, indent=2))

    def events(phase: str, names: tuple[str, ...] = ()) -> list[dict]:
        return [r for r in chain if r.get("phase") == phase
                and (not names or r.get("event") in names)]

    def recorded(rows: list[dict]) -> None:
        if not rows:
            lines.append("NOT RECORDED")
        for row in rows:
            lines.append(f"{row.get('phase')}/{row.get('event')} seq={row.get('seq')}")
            value(row.get("detail") or {})

    paths = [r.get("detail") or {} for r in events("decision", ("path",))]
    finals = [r for r in chain if glass.is_terminal_event(r.get("phase"), r.get("event"))]
    final = finals[0].get("detail", {}) if finals else {}
    shown = final.get("text", "NOT RECORDED")
    section("Answer shown")
    value(shown)
    lines.append("What wrote it:")
    value({"event": finals[0].get("event") if finals else "NOT RECORDED",
           "source": final.get("source", "NOT RECORDED"),
           "answer_linkage": final.get("answer_linkage", "NOT RECORDED"),
           "interface": final.get("iface", starts[0].get("iface", "NOT RECORDED"))})

    section("Request and earlier conversation")
    lines.append("Request as typed:")
    value(starts[0]["detail"]["user_msg"])
    history = starts[0]["detail"].get("history")
    if not isinstance(history, list):
        history = None
        for row in events("prompt", ("assembled",)):
            detail = row.get("detail") or {}
            messages = detail.get("messages")
            if not isinstance(messages, list):
                continue
            offset = 0
            for source in detail.get("sources") or []:
                count = source.get("messages")
                if not isinstance(count, int) or count < 0 or offset + count > len(messages):
                    break
                if source.get("source") == "history":
                    history = messages[offset:offset + count]
                    break
                offset += count
            if history is not None:
                break
            if detail.get("history_msg_count") == 0:
                history = []
                break
    if history is None:
        lines.append("Earlier conversation: NOT RECORDED")
    else:
        lines.append("Earlier conversation (recorded history):")
        value(history)

    section("Request split")
    recorded(events("decision", ("decompose", "compound_route")) + events("prompt", ("subquery",)))

    section("Keywords and patterns")
    keywords = events("decision", ("keyword_match", "keyword_dispatch_declined"))
    recorded(keywords)
    if not any((r.get("detail") or {}).get("keyword_evidence") for r in keywords):
        lines.append("Matched keyword words and rule: NOT RECORDED")
    patterns = [entry for path in paths for entry in path.get("ladder") or []
                if any(key in entry for key in ("pattern", "matched_text", "failed_out"))]
    if patterns:
        lines.append("Other recorded pattern decisions:")
        value(patterns)

    section("Ladder")
    if not paths:
        lines.append("NOT RECORDED")
    for path in paths:
        ladder = path.get("ladder") or []
        lines.append(f"{sum(e.get('outcome') == 'not_reached' for e in ladder)} not reached")
        value({"stage_order": path.get("stage_order", "NOT RECORDED"),
               "ladder": ladder or "NOT RECORDED",
               "sub_ladders": path.get("sub_ladders", "NOT RECORDED")})

    section("Route")
    recorded(events("route", ("decided", "eligibility", "carried_subject")))
    section("Tools and results")
    tools = [entry for path in paths for entry in path.get("tools") or []]
    if tools:
        value(tools)
    tool_rows = events("tool")
    if tool_rows:
        recorded(tool_rows)
    if not tools and not tool_rows:
        lines.append("NOT RECORDED")
        value({"delivery_tool_count": final.get("tool_count", final.get("tool_calls", "NOT RECORDED"))})

    section("Messages sent to the model")
    requests = events("model", ("request",))
    if not requests:
        lines.append("NOT RECORDED")
    for row in requests:
        detail = row.get("detail") or {}
        value({k: v for k, v in detail.items() if k != "body"})
        body = detail.get("body")
        if isinstance(body, str):
            try:
                body = json.loads(body)
            except json.JSONDecodeError:
                body = None
        if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
            lines.append("Messages: NOT RECORDED as a readable request body")
            continue
        messages = []
        for message in body["messages"]:
            if isinstance(message, dict) and message.get("role") == "system" and not full:
                messages.append({"role": "system", "content": "SYSTEM MESSAGE OMITTED; use --full"})
            else:
                messages.append(message)
        value({**body, "messages": messages})

    section("Raw model replies")
    completions = events("model", ("complete",))
    recorded(completions)
    section("Screens")
    screens = [entry for path in paths for entry in path.get("screens") or []]
    if screens:
        for screen in screens:
            value({**screen, "before": screen.get("before", "NOT RECORDED"),
                   "after": screen.get("after", "NOT RECORDED")})
    else:
        screen_rows = [r for r in chain if str(r.get("event", "")).endswith("_screen")]
        recorded(screen_rows)
        lines.append("Screen before and after text: NOT RECORDED")

    section("Raw to shown")
    value({"raw_replies": [{"call_id": (r.get("detail") or {}).get("call_id"),
                            "text": (r.get("detail") or {}).get("text", "NOT RECORDED")}
                           for r in completions] or "NOT RECORDED",
           "shown": shown})
    recorded(events("delivery", ("replacement_explained",)))
    return "\n".join(lines)


def cmd_glass(args: list[str]) -> None:
    """Reconstruct a turn from the glass trace (M1 Glass Pipeline).

    `intergen glass`                list turns (newest last)
    `intergen glass --turn <id>`    the full ordered causal chain for one turn
    `intergen glass --turn <id> --full` also show each complete system message
    `intergen glass --tail [N]`     the last N rows (default 40)
    `intergen glass --json`         JSON records, with any status notice first
    """
    from intergen import glass
    rows = list(glass.read_rows())
    path = glass.default_glass_path()
    # The state that matters is a trace with rows on disk AND a disabled tracer:
    # the rows are then history, and anything the reader shows is stale. The
    # notice used to sit inside the empty-trace branch alone, so exactly that
    # reader was told nothing and read an old trace as a live one. It is said
    # first now, on every route this command takes.
    if not glass.glass_enabled():
        print("(glass is DISABLED — INTERGEN_GLASS=0: nothing below is being "
              "recorded now, and anything shown is from before it was turned "
              "off)")
    if "--turn" in args:
        i = args.index("--turn")
        turn = args[i + 1] if i + 1 < len(args) else None
        chain = [r for r in rows if r.get("turn_id") == turn]
        try:
            page = _glass_turn_page(chain, full="--full" in args)
        except ValueError as error:
            print(f"REFUSED turn {turn}: {error}")
            raise SystemExit(2) from error
        if "--json" in args:
            for row in chain:
                print(json.dumps(row))
        else:
            print(page)
        return
    if not rows:
        print(f"No glass trace yet at {path}")
        return
    if "--json" in args:
        for r in rows:
            print(json.dumps(r))
        return
    if "--tail" in args:
        i = args.index("--tail")
        n = 40
        if i + 1 < len(args) and args[i + 1].isdigit():
            n = int(args[i + 1])
        for r in rows[-n:]:
            print(f"{r.get('turn_id')} {r['phase']}/{r['event']} "
                  f"{_glass_summary(r)}")
        return
    from collections import OrderedDict
    turns: "OrderedDict[str, list]" = OrderedDict()
    for r in rows:
        turns.setdefault(r.get("turn_id"), []).append(r)
    print(f"{len(turns)} turns in {path} (newest last):")
    for tid, rs in turns.items():
        first = next((x.get("detail", {}).get("user_msg")
                      for x in rs if x.get("event") == "turn_start"), "")
        print(f"  {tid}  iface={rs[0].get('iface')}  rows={len(rs)}  "
              f"{str(first)[:60]}")
    print("\nReconstruct one:  intergen glass --turn <id>")


# The attribution sentence and the model lookup moved to intergen/attribution.py
# when the web conversation view, the terminal console and the first-boot
# greeter were given the same line: three surfaces writing their own wording is
# how one license obligation becomes three different claims. The two names below
# are re-exported so `intergen.cli.qwen_models_present` keeps working for anyone
# who already reads it.
from intergen.attribution import (  # noqa: E402
    QWEN_ATTRIBUTION,
    attribution_line,
    qwen_models_present,
)

__all__ = ["QWEN_ATTRIBUTION", "attribution_line", "qwen_models_present"]


def cmd_version() -> None:
    """`intergen --version` — what is installed, plus the model attribution
    when one is owed.

    The identity is version AND release, the way the package manager names
    every other component ("0.1.0-296"). The release is a packaging fact the
    running code cannot know, so it is read from the package manager's own
    record; see intergen/package_record.py. On a machine with no such record —
    a checkout, a container — the version the running code carries is printed
    and the next line says the release could not be read, because a bare
    version on its own reads like the whole answer.
    """
    from intergen import package_record
    identity, release_known, state = package_record.version_status()
    print(f"InterGen {identity}")
    if not release_known:
        # Two different facts, and the command says which one it met. "No
        # record" is a statement about this machine; a read that did not
        # happen is a statement about the read. Saying the first when the
        # second occurred tells the reader something untrue about their
        # machine — the database may hold a perfectly good row.
        if state == package_record.READ_NO_RECORD:
            print("  This machine has no package record for InterGen, so the "
                  "release could not be read.")
        else:
            print("  The package record for InterGen could not be read, so "
                  "the release is unknown.")
    line = attribution_line()
    if line:
        print(line)


def main() -> None:
    if len(sys.argv) < 2:
        print_usage()
        sys.exit(1)

    command = sys.argv[1].lower()

    # Initialise logging so CLI/setup errors persist to a file (rotating log
    # under /var/log/intergen, or the state home's intergen/intergen.log —
    # ~/.local/state/intergen/intergen.log by default — when unprivileged) instead of vanishing with the terminal. The CLI previously
    # configured no handler at all, so `intergen setup` failures were unlogged.
    # Best-effort — logging setup must never block a command.
    try:
        from intergen.config import Config
        Config().setup_logging()
    except Exception:  # noqa: BLE001 — diagnostics must not break the CLI
        pass

    if command == "ask":
        # --direct is the developer path: answer in this process instead of
        # reporting that the service is not running. It is never implied.
        rest = [a for a in sys.argv[2:] if a != "--direct"]
        if not rest:
            print("Usage: intergen ask [--direct] <message>")
            sys.exit(1)
        cmd_ask(" ".join(rest), direct="--direct" in sys.argv[2:])
    elif command == "ask-frontier":
        rest = [a for a in sys.argv[2:] if a != "--direct"]
        if not rest:
            print("Usage: intergen ask-frontier [--direct] <message>")
            sys.exit(1)
        cmd_ask_frontier(" ".join(rest), direct="--direct" in sys.argv[2:])
    elif command == "last":
        cmd_last(sys.argv[2:])
    elif command == "reset":
        cmd_reset()
    elif command == "status":
        cmd_status()
    elif command == "tier":
        cmd_tier()
    elif command == "tools":
        cmd_tools()
    elif command == "tool-log":
        cmd_tool_log(sys.argv[2:])
    elif command == "glass":
        cmd_glass(sys.argv[2:])
    elif command == "test":
        cmd_test()
    elif command == "setup":
        from intergen.setup import report_offer, run_setup
        # Read-only query of what this box can run (the Welcomer asks for this
        # before offering the model choice). Never installs anything.
        if "--show-offer" in sys.argv:
            sys.exit(report_offer())
        # Forward --tier=N (same form setup.main() accepts) — the `intergen
        # setup` subcommand previously dropped it, so `intergen setup --tier=1`
        # silently fell back to auto-detect.
        tier_override = None
        for arg in sys.argv:
            if arg.startswith("--tier="):
                try:
                    tier_override = int(arg.split("=")[1])
                except ValueError:
                    pass
        # Propagate run_setup's verdict to the EXIT CODE. Without this the
        # `intergen setup` subcommand exited 0 regardless of outcome, so a
        # fail-closed setup (e.g. the model download could not complete because
        # the machine was offline — WiFi not yet connected) was reported to the
        # caller as SUCCESS. The Welcomer keys "InterGen is ready" off this
        # process's rc==0, so it showed a false "ready" over an empty model
        # store — a fail-closed integrity step must never surface as success.
        # setup.py:main() already does this; the subcommand must too.
        if not run_setup(auto_yes="--yes" in sys.argv or "-y" in sys.argv,
                         tier_override=tier_override):
            sys.exit(1)
    elif command == "daemon":
        from intergen.dbus_daemon import main as daemon_main
        # Pass only the arguments AFTER the subcommand: the daemon's argparse
        # must never see the word "daemon" itself (unit ExecStart is
        # `/usr/bin/intergen daemon [--eval-consent-deny]`).
        daemon_main(sys.argv[2:])
    elif command == "console":
        from intergen.console.shell import main as console_main
        console_main()
    elif command == "panel":
        from intergen.panel import main as panel_main
        panel_main()
    elif command == "--version":
        cmd_version()
    elif command in ("help", "--help", "-h"):
        print_usage()
    else:
        print(f"Unknown command: {command}")
        print_usage()
        sys.exit(1)


if __name__ == "__main__":
    main()
