# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The command's deadline and words describe the request still running."""

import contextlib
import io
import json
from unittest import mock

import gi
import pytest

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

from intergen import cli


def test_expiry_explains_request_and_result():
    def expired(*args, failure=None, **kwargs):
        failure.append(GLib.Error.new_literal(
            Gio.io_error_quark(), "Timeout was reached", Gio.IOErrorEnum.TIMED_OUT))
        return None

    for command in (cli.cmd_ask, cli.cmd_ask_frontier):
        for service in ("active", "inactive", "unknown"):
            output = io.StringIO()
            with mock.patch.object(cli, "daemon_has_owner", return_value=True), \
                    mock.patch.object(cli, "try_dbus", side_effect=expired), \
                    mock.patch.object(cli, "_user_service_state", return_value=service), \
                    mock.patch.object(cli, "_who_holds_the_name", return_value=(42, "intergen")), \
                    mock.patch.object(cli, "_managed_service_main_pid", return_value=42), \
                    contextlib.redirect_stdout(output), \
                    contextlib.redirect_stderr(output), \
                    pytest.raises(SystemExit) as ended:
                command("Wait for the current task")
            assert ended.value.code == 2
            assert "may still be running" in output.getvalue()
            assert "intergen glass --json" in output.getvalue()
            assert "try again" not in output.getvalue()


class Terminal(io.StringIO):
    def isatty(self):
        return True


class BoundedReplyBus:
    """The bus boundary: a reply at 350 s, with bounded-work updates."""

    def __init__(self, clock):
        self.clock = clock
        self.subscriber = None
        self.unsubscribed = False
        self.calls = []

    def call_sync(self, destination, path, interface, method, parameters,
                  reply_type, flags, timeout_ms, *args):
        if method == "GetNameOwner":
            return GLib.Variant("(s)", (":1.42",))
        assert method == "Ask"
        assert timeout_ms == 320000
        self.clock[0] = 320
        raise GLib.Error.new_literal(
            Gio.io_error_quark(), "Timeout was reached", Gio.IOErrorEnum.TIMED_OUT)

    def signal_subscribe(self, sender, interface, member, path, arg0,
                         flags, callback, *args):
        assert sender == ":1.42"
        self.subscriber = callback
        return 7

    def signal_unsubscribe(self, handle):
        assert handle == 7
        self.unsubscribed = True

    def call(self, destination, path, interface, method, parameters,
             reply_type, flags, timeout_ms, cancellable, callback, *args):
        self.calls.append(method)
        assert destination == ":1.42"
        assert method == "AskWithProgress"
        message, request_id = parameters.unpack()
        ticks = iter((0, 100, 200, 330, 350))

        def advance():
            try:
                elapsed = next(ticks)
            except StopIteration:
                callback(self, object(), None)
                return False
            self.clock[0] = elapsed
            progress = {"tool": "bounded_task", "part": "run",
                        "elapsed_s": elapsed, "part_elapsed_s": elapsed,
                        "bound_s": 400, "bounded_s": elapsed}
            self.subscriber(self, ":1.42", path, interface, "WorkUnderWay",
                            GLib.Variant("(ss)", (request_id, json.dumps(progress))),
                            None)
            return True

        GLib.idle_add(advance)

    def call_finish(self, result):
        return GLib.Variant("(s)", (json.dumps({"response": "bounded result"}),))


def test_wait_holds_past_320_seconds_with_a_moving_line():
    clock = [0.0]
    bus = BoundedReplyBus(clock)
    output = Terminal()
    failure = []
    with mock.patch.object(Gio, "bus_get_sync", return_value=bus), \
            mock.patch("time.monotonic", side_effect=lambda: clock[0]), \
            contextlib.redirect_stderr(output):
        reply = cli.try_dbus("Ask", "Run the bounded task", timeout_ms=320000,
                             failure=failure)
    assert reply is not None, failure
    assert json.loads(reply)["response"] == "bounded result"
    assert clock[0] == 350
    assert bus.unsubscribed
    assert "bounded task" in output.getvalue()
    assert "350" in output.getvalue()
    assert output.getvalue().count("\r") >= 3
