# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Bounds, compatibility and the caller-only progress boundary."""

import contextlib
import io
import json
import threading
from unittest import mock

from gi.repository import Gio, GLib
import pytest

from intergen import bus_progress, cli, turn_work
from intergen.tests.test_command_waits_for_bounded_work import BoundedReplyBus


def test_short_and_nested_parts_are_counted_once():
    clock = [0.0]
    with mock.patch("time.monotonic", side_effect=lambda: clock[0]):
        work = turn_work.TurnWork()
        token = turn_work.bind(work)
        try:
            clock[0] = 10
            with turn_work.under_way("outer", 100):
                clock[0] = 20
                with turn_work.under_way("inner", None):
                    clock[0] = 40
                clock[0] = 50
            assert work.snapshot()[1] == 20
            with turn_work.under_way("limited", 5):
                clock[0] = 100
                assert work.snapshot()[1] == 25
            assert work.snapshot()[1] == 25
            assert work.current() is None
        finally:
            turn_work.unbind(token)


def test_missing_progress_cannot_extend_past_the_tools_limit():
    with mock.patch("time.monotonic", return_value=0):
        state = bus_progress.WaitState(320)
        state.update({"tool": "task", "part": "run", "elapsed_s": 0,
                      "part_elapsed_s": 0, "bound_s": 400, "bounded_s": 0})
    assert not state.expired(350)
    assert state.expired(400 + bus_progress.WORK_GRACE_S + 1)


def test_unbounded_work_is_charged_and_bad_progress_is_refused():
    with mock.patch("time.monotonic", return_value=0):
        state = bus_progress.WaitState(320)
        state.update({"tool": "task", "part": "run", "elapsed_s": 0,
                      "part_elapsed_s": 0, "bound_s": None, "bounded_s": 0})
        with pytest.raises(ValueError):
            state.update({"bounded_s": float("inf")})
        with pytest.raises(ValueError):
            state.update({"bounded_s": 500})
    assert state.expired(321)


class AnsweredBus(BoundedReplyBus):
    def __init__(self, first_error):
        super().__init__([0])
        self.first_error = first_error

    def call(self, destination, path, interface, method, parameters,
             reply_type, flags, timeout_ms, cancellable, callback, *args):
        self.calls.append(method)
        result = self.first_error if len(self.calls) == 1 else "legacy reply"

        def answer():
            callback(self, result, None)
            return False

        GLib.idle_add(answer)

    def call_finish(self, result):
        if isinstance(result, Exception):
            raise result
        return GLib.Variant("(s)", (result,))


def test_only_an_unknown_method_retries_on_the_legacy_method():
    for error, expected in (
            ("org.freedesktop.DBus.Error.UnknownMethod", ["AskWithProgress", "Ask"]),
            ("com.intergenos.InterGen.Error", ["AskWithProgress"]),
            ("org.freedesktop.DBus.Error.NoReply", ["AskWithProgress"])):
        bus = AnsweredBus(Gio.DBusError.new_for_dbus_error(error, "test answer"))
        failure = []
        with mock.patch.object(Gio, "bus_get_sync", return_value=bus), \
                contextlib.redirect_stderr(io.StringIO()):
            result = cli.try_dbus("Ask", "question", failure=failure)
        assert bus.calls == expected
        assert bus.unsubscribed
        assert (result == "legacy reply") == (len(expected) == 2)
        assert bool(failure) == (len(expected) == 1)


def test_server_progress_is_sent_only_to_its_caller_and_unbound():
    seen = []
    marked = threading.Event()

    class Connection:
        def emit_signal(self, destination, path, interface, member, parameters):
            request_id, text = parameters.unpack()
            detail = json.loads(text)
            seen.append((destination, request_id, detail))
            if detail.get("tool") == "bounded_task":
                marked.set()

    def operation():
        with turn_work.under_way("bounded_task", 5):
            assert marked.wait(2), "no progress while the operation was running"
        return "done"

    with mock.patch.object(bus_progress, "PROGRESS_INTERVAL_S", 0.01):
        assert bus_progress.serve(operation, Connection(), ":1.42", "request") == "done"
    assert all(destination == ":1.42" and request_id == "request"
               for destination, request_id, detail in seen)
    assert seen[-1][2]["bounded_s"] > 0
    assert "tool" not in seen[-1][2]
    with turn_work.under_way("after", 5) as mark:
        assert mark is None


def test_a_part_is_reported_before_work_begins_even_between_heartbeats():
    seen = []

    class Connection:
        def emit_signal(self, destination, path, interface, member, parameters):
            seen.append(json.loads(parameters.unpack()[1]))

    def operation():
        with turn_work.under_way("late_part", 5):
            assert seen[-1].get("tool") == "late_part"
        assert "tool" not in seen[-1]

    with mock.patch.object(bus_progress, "PROGRESS_INTERVAL_S", 100):
        bus_progress.serve(operation, Connection(), ":1.42", "request")
