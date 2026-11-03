# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The command's deadline and words describe the request still running."""

import contextlib
import io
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
            assert "intergen glass --tail 40" in output.getvalue()
            assert "try again" not in output.getvalue()
