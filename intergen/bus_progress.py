# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Opt-in progress for question calls; the original bus methods stay intact."""

from __future__ import annotations

import json
import logging
import math
import sys
import threading
import time
import unicodedata
import uuid

from intergen import turn_work

BUS_NAME = "com.intergenos.InterGen"
OBJECT_PATH = "/com/intergenos/InterGen"
SIGNAL = "WorkUnderWay"
PROGRESS_INTERVAL_S = 1.0
WORK_GRACE_S = 15.0
log = logging.getLogger(__name__)


def serve(operation, connection, sender: str, request_id: str, *,
          on_first_sent=None):
    """Run the existing operation with marks visible only to its caller.

    The worker reports while the synchronous bus method occupies the main
    loop. It adds neither a route deadline nor a route lock to the operation.
    """
    from gi.repository import GLib

    stopped = threading.Event()
    report_lock = threading.Lock()
    first_sent = False

    def report():
        nonlocal first_sent
        # A mark transition and the periodic reporter can run on different
        # threads. Keep their readings and sends in the same order.
        with report_lock:
            mark, bounded_s, now = work.snapshot()
            detail = {"bounded_s": bounded_s}
            if mark is not None:
                detail.update(tool=mark.tool, part=mark.part,
                              elapsed_s=mark.elapsed_s(now),
                              part_elapsed_s=now - mark.started,
                              bound_s=mark.bound_s)
            stopping = work.wind.shown()
            if stopping is not None:
                detail["stopping"] = stopping
            connection.emit_signal(
                sender, OBJECT_PATH, BUS_NAME, SIGNAL,
                GLib.Variant("(ss)", (request_id, json.dumps(detail))))
            if not first_sent:
                first_sent = True
                if on_first_sent is not None:
                    try:
                        on_first_sent()
                    except Exception:
                        log.exception("The first progress signal was sent but its timing row failed")

    def changed():
        try:
            report()
        except Exception:
            log.exception("The question's work transition could not be sent")

    work = turn_work.TurnWork(on_change=changed)
    token = turn_work.bind(work)

    def report_until_done():
        while not stopped.wait(PROGRESS_INTERVAL_S):
            try:
                report()
            except Exception:
                log.exception("The question's progress could not be sent")
                return

    reporter = threading.Thread(target=report_until_done,
                                name="question-progress", daemon=True)
    try:
        report()
        reporter.start()
        return operation()
    finally:
        stopped.set()
        if reporter.ident is not None:
            reporter.join()
        try:
            report()
        except Exception:
            log.exception("The question's final progress could not be sent")
        turn_work.unbind(token)


class WaitState:
    """A client's working-time budget, extended by the server's own marks."""

    def __init__(self, timeout_s: float):
        self.started = time.monotonic()
        self.timeout_s = timeout_s
        self.updated = self.started
        self.detail = {"bounded_s": 0.0}

    def update(self, detail: dict) -> None:
        now = time.monotonic()
        bounded = detail["bounded_s"]
        if (not isinstance(bounded, (int, float)) or not math.isfinite(bounded)
                or bounded < self.detail["bounded_s"]
                or bounded > now - self.started + 1.0):
            raise ValueError("Invalid bounded-work elapsed time")
        if "tool" in detail:
            if not isinstance(detail["tool"], str) or not isinstance(detail.get("part"), str):
                raise ValueError("Invalid work description")
            for field in ("elapsed_s", "part_elapsed_s"):
                value = detail.get(field)
                if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                    raise ValueError("Invalid work elapsed time")
            bound = detail.get("bound_s")
            if bound is not None and (
                    not isinstance(bound, (int, float))
                    or not math.isfinite(bound) or bound < 0):
                raise ValueError("Invalid work limit")
        stopping = detail.get("stopping")
        if stopping is not None and not (
                isinstance(stopping, dict) and isinstance(stopping.get("text"), str)
                and isinstance(stopping.get("force_stop"), bool)):
            raise ValueError("Invalid description of a stopped command")
        self.detail = detail
        self.updated = now

    def expired(self, now: float) -> bool:
        detail = self.detail
        since = max(0.0, now - self.updated)
        if detail.get("stopping"):
            # The request stays open until its stopped command has ended, past the
            # command's own limit if need be, and says so with every report.
            return since > WORK_GRACE_S
        bounded = detail["bounded_s"]
        bound = detail.get("bound_s")
        if "tool" in detail and bound is not None:
            remaining = max(0.0, bound - detail["part_elapsed_s"])
            bounded += min(since, remaining)
            if detail["part_elapsed_s"] + since > bound + WORK_GRACE_S:
                return True
        return now - self.started - bounded >= self.timeout_s


class MovingLine:
    """One terminal line; the answer stream stays available to pipelines."""

    def __init__(self):
        self.enabled = sys.stderr.isatty()
        self.width = 0

    def update(self, state: WaitState, now: float):
        if not self.enabled:
            return
        detail = state.detail
        elapsed = now - state.started
        words = "Waiting for InterGen"
        if detail.get("stopping"):
            words = "Stopping"
        elif "tool" in detail:
            tool = "".join(c for c in detail["tool"].replace("_", " ")
                           if not unicodedata.category(c).startswith("C"))[:80]
            words = {turn_work.PICTURE: "Checking the picture",
                     turn_work.SYNTHESIS: "Putting the result into words"}.get(
                         detail["part"], "Running " + tool)
            elapsed = detail["elapsed_s"] + max(0.0, now - state.updated)
        position = int(max(0, now - state.started) * 4) % 18
        bar = " " * position + ">" + " " * (17 - position)
        line = f"{words} [{bar}] {elapsed:.0f} s"
        sys.stderr.write("\r" + line.ljust(self.width))
        sys.stderr.flush()
        self.width = len(line)

    def say(self, words: str):
        """One line of its own, which stays; the moving line goes on below it."""
        sys.stderr.write(("\r" + words.ljust(self.width) if self.enabled else words) + "\n")
        sys.stderr.flush()

    def finish(self):
        if self.enabled and self.width:
            sys.stderr.write("\n")
            sys.stderr.flush()


def show_the_wind_down(display: MovingLine, stopping: dict, told: dict | None) -> None:
    """Say how the request's stopped command stands, once at each change, and keep it in
    `stopping`, where the terminal's second Ctrl+C looks whether Force stop is offered."""
    if not told or told == stopping:
        return
    stopping.clear()
    stopping.update(told)
    display.say(told["text"] + (" Press Ctrl+C again for Force stop."
                                if told["force_stop"] else ""))


def call(bus, method: str, args: tuple, timeout_ms: int, stopping: dict | None = None) -> str:
    """Await a question with a working-time deadline and a moving line. `stopping` is
    filled with how its stopped command stands (show_the_wind_down).

    Only UnknownMethod falls back to the original method: a failure after
    dispatch must never send the person's request a second time. Progress is
    tied to this request and the unique owner to which the call was sent.
    """
    from gi.repository import Gio, GLib

    owner = bus.call_sync(
        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
        "GetNameOwner", GLib.Variant("(s)", (BUS_NAME,)),
        GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 2000).unpack()[0]
    request_id = uuid.uuid4().hex
    state = WaitState(timeout_ms / 1000)
    display = MovingLine()
    stopping = {} if stopping is None else stopping
    loop = GLib.MainLoop()
    cancellable = Gio.Cancellable()
    answer = []
    errors = []
    finished = False
    legacy = False

    def fail(error):
        nonlocal finished
        if finished:
            return
        finished = True
        errors.append(error)
        cancellable.cancel()
        loop.quit()

    def tick(*unused):
        if finished:
            return False
        now = time.monotonic()
        display.update(state, now)
        if state.expired(now):
            fail(GLib.Error.new_literal(
                Gio.io_error_quark(), "The request's wait limit was reached",
                Gio.IOErrorEnum.TIMED_OUT))
            return False
        return True

    def progress(connection, sender, path, interface, member, parameters, data):
        if finished or legacy:
            return
        token, text = parameters.unpack()
        if token != request_id:
            return
        try:
            if len(text) > 8192:
                raise ValueError("Progress update exceeds its limit")
            state.update(json.loads(text))
            show_the_wind_down(display, stopping, state.detail.get("stopping"))
            tick()
        except (ValueError, TypeError, KeyError) as exc:
            fail(ValueError("The request's progress could not be read: " + str(exc)))

    def replied(connection, result, unused):
        nonlocal finished, legacy
        try:
            value = connection.call_finish(result).unpack()[0]
        except GLib.Error as exc:
            if (not finished and not legacy and Gio.DBusError.is_remote_error(exc)
                    and Gio.DBusError.get_remote_error(exc)
                    == "org.freedesktop.DBus.Error.UnknownMethod"):
                legacy = True
                begin(method, GLib.Variant("(s)", args))
                return
            fail(exc)
            return
        if not finished:
            answer.append(value)
            finished = True
            loop.quit()

    def begin(name, parameters):
        # GLib's maximum timeout leaves the deadline to tick(), which counts
        # bounded work separately and still expires if progress stops.
        bus.call(owner, OBJECT_PATH, BUS_NAME, name, parameters,
                 GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 2147483647,
                 cancellable, replied, None)

    subscription = bus.signal_subscribe(
        owner, BUS_NAME, SIGNAL, OBJECT_PATH, request_id,
        Gio.DBusSignalFlags.NONE, progress, None)
    timer = GLib.timeout_source_new(100)
    timer.set_callback(tick)
    timer.attach(GLib.MainContext.default())
    try:
        if tick():
            begin(method + "WithProgress", GLib.Variant("(ss)", (args[0], request_id)))
        if not finished:
            loop.run()
        if errors:
            raise errors[0]
        return answer[0]
    finally:
        timer.destroy()
        bus.signal_unsubscribe(subscription)
        cancellable.cancel()
        display.finish()
