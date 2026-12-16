# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""D-Bus timing rows describe the signals and replies a caller received."""

from __future__ import annotations

import contextlib
import json
import queue
from types import SimpleNamespace
from unittest import mock

from gi.repository import Gio, GLib

from intergen import glass
from intergen.dbus_daemon import InterGenDaemon
from intergen.tests import glass_rows
from intergen.tests.test_dbus_ask_trace_id import _route_result


class _Connection:
    def __init__(self, seen):
        self.seen = seen
        self.on_call = None

    def register_object_with_closures2(self, path, interface, on_call,
                                       get_property, set_property):
        self.on_call = on_call
        return 1

    def emit_signal(self, destination, path, interface, member, parameters):
        request_id, detail = parameters.unpack()
        self.seen.append(("signal", request_id, json.loads(detail)))


class _Invocation:
    def __init__(self, seen):
        self.seen = seen
        self.answer = None

    def return_value(self, variant):
        self.answer = variant.unpack()[0]
        self.seen.append(("reply", json.loads(self.answer)))

    def return_dbus_error(self, name, text):
        raise AssertionError(f"unexpected D-Bus error: {name}: {text}")


def test_all_dbus_ask_and_escalate_methods_time_receiver_boundaries(
        tmp_path, monkeypatch):
    """The exported handler's four methods must leave one paired timing record.

    The connection records each Progress signal and the invocation records its
    return. GLib idle callbacks are drained on this test's loop, as they are on
    the daemon loop, while the worker runs separately.
    """
    missing = []
    for method in ("Ask", "AskWithProgress", "Escalate", "EscalateWithProgress"):
        state = tmp_path / method
        state.mkdir()
        monkeypatch.setenv("XDG_STATE_HOME", str(state))
        glass._glass = None
        seen = []
        pending = queue.Queue()
        connection = _Connection(seen)
        invocation = _Invocation(seen)
        daemon = InterGenDaemon()
        daemon._router = mock.Mock()
        daemon._router.serving_turn = contextlib.nullcontext
        daemon._router.route.return_value = _route_result("")
        daemon._review_callback_override = lambda *args: "deny"
        daemon._resume_wiki_embedding_after_turn = lambda: None
        daemon.escalate = lambda message: json.dumps({
            "response": "not sent", "source": "escalation", "sent": False})

        original_emit = glass.emit

        def record_emit(phase, event, **kwargs):
            if phase == "delivery" and event in ("first_progress", "reply_sent"):
                seen.append(("glass", event))
            return original_emit(phase, event, **kwargs)

        with mock.patch.object(Gio, "bus_get_sync", return_value=connection), \
                mock.patch.object(Gio.DBusNodeInfo, "new_for_xml",
                                  staticmethod(lambda xml: SimpleNamespace(
                                      interfaces=[object()]))), \
                mock.patch.object(Gio, "bus_own_name_on_connection", return_value=1), \
                mock.patch.object(GLib, "idle_add",
                                  side_effect=lambda callback, *args:
                                  pending.put((callback, args)) or 1), \
                mock.patch.object(glass, "emit", side_effect=record_emit):
            daemon._export_dbus()
            assert connection.on_call is not None
            args = (("hello", "request-1") if "WithProgress" in method
                    else ("hello",))
            connection.on_call(connection, ":1.42", "/com/intergenos/InterGen",
                               "com.intergenos.InterGen", method,
                               GLib.Variant("(ss)" if len(args) == 2 else "(s)", args),
                               invocation)
            if method.startswith("Ask"):
                callback, callback_args = pending.get(timeout=5)
                callback(*callback_args)

        assert invocation.answer is not None, method
        visible = [entry for entry in seen if entry[0] in ("signal", "reply")]
        normalized = []
        for entry in visible:
            if entry[0] == "reply":
                reply = dict(entry[1])
                reply.pop("trace_id", None)
                normalized.append(("reply", reply))
            else:
                normalized.append(entry)
        print("visible_dbus", method, repr(normalized), flush=True)

        rows = glass_rows.read(str(state))
        timing = [row for row in rows if row.get("phase") == "delivery"
                  and row.get("event") in ("first_progress", "reply_sent")]
        if not timing:
            missing.append(method)
            continue
        assert [row["event"] for row in timing] == [
            "first_progress", "reply_sent"], (method, rows)
        assert len({row["turn_id"] for row in timing}) == 1
        assert all(row["iface"] == "dbus" for row in timing)
        assert timing[0]["detail"]["boundary"] == (
            "WorkUnderWay" if "WithProgress" in method else "return_value")
        assert timing[1]["detail"]["boundary"] == "return_value"
        assert 0 <= timing[0]["detail"]["elapsed_ms"] <= (
            timing[1]["detail"]["elapsed_ms"])
        if method.startswith("Ask"):
            assert json.loads(invocation.answer)["trace_id"] == timing[0]["turn_id"]
        observed = [(entry[0], entry[1] if entry[0] == "glass" else "")
                    for entry in seen]
        if "WithProgress" in method:
            assert observed.index(("glass", "first_progress")) > observed.index(
                ("signal", ""))
        else:
            assert observed.index(("glass", "first_progress")) > observed.index(
                ("reply", ""))
        assert observed.index(("glass", "reply_sent")) > observed.index(
            ("reply", ""))
    assert not missing, f"D-Bus timing rows absent for {missing}"
