# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An MCP server the kernel kills leaves its signal in the log.

An MCP server runs as its own transient service under the daemon's
hardening, its system call filter included, under which a denied call
SIGSYS-kills it. Before this its death showed only as a closed connection:
the service was collected at its end, and systemd-run's exit status is 1
alike for a server that exited 1 and one the filter stopped.

The service is now started without --collect, and how it ended is read from
the manager's record (tool_process.service_end) and written to the log. Each
case plants a real kill: the server (forbidden_call_plant.py) sets a seccomp
filter on itself and makes an ownership call the service still denies, so
the kernel kills it with SIGSYS; it is not dumpable, so the kill writes no
core. No user manager answers under the suite's floor, so the manager's read
is answered here from the planted process's own end; the read against a real
manager is left to the machine the fix is proven on. What a person is told
does not change.
"""
from __future__ import annotations

import platform
import subprocess
import sys
import unittest
from unittest import mock

from intergen import mcp_client, tool_process
from intergen.interfaces.mcp import MCPServerConfig
from intergen.tests.forbidden_call_plant import KILLED_BY_SYS, command
from intergen.tests.tool_process_fixture import unit_search_path_is

_UNIT = "intergen-tool-planted.service"


def _said(logs, *words: str) -> bool:
    return any(all(w in line for w in words) for line in logs.output)


class TheServersService(unittest.TestCase):

    def test_the_servers_service_keeps_how_it_ended(self):
        with unit_search_path_is():
            launch = mcp_client._server_launch(sys.executable, [], {}, _UNIT)
        self.assertNotIn("--collect", launch,
                         "a collected service leaves no record of how it ended")


@unittest.skipUnless(platform.machine() == "x86_64",
                     "the planted filter names x86_64's system call numbers")
class AKilledServer(unittest.TestCase):

    def _connection(self, *args: str) -> mcp_client._MCPServerConnection:
        conn = mcp_client._MCPServerConnection(
            "planted", MCPServerConfig(name="planted", command=sys.executable))
        conn._process = subprocess.Popen(command(*args), stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE)
        conn._unit = _UNIT
        self.addCleanup(self._reap, conn._process)
        return conn

    @staticmethod
    def _reap(proc: subprocess.Popen) -> None:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=30)
        for stream in (proc.stdin, proc.stdout):
            try:
                stream.close()
            except (OSError, ValueError):
                pass

    @staticmethod
    def _the_managers_record(proc: subprocess.Popen, reads: list[str]):
        """service_end as the manager answers it for this end: a main process
        killed by a signal that dumps core is Result core-dump, dumped."""
        def service_end(unit, **_):
            reads.append(unit)
            code = proc.poll()
            if code is None or code >= 0:
                return None
            return tool_process.ServiceEnd("core-dump", "dumped", -code)
        return service_end

    def test_a_server_killed_during_a_call_is_logged_with_its_signal(self):
        conn = self._connection("after-line")
        reads: list[str] = []
        with mock.patch.object(tool_process, "service_end",
                               self._the_managers_record(conn._process, reads)), \
                self.assertLogs("intergen.mcp_client", level="WARNING") as logs:
            with self.assertRaises((RuntimeError, BrokenPipeError)):
                conn.call("anything", {})
        self.assertEqual(conn._process.returncode, KILLED_BY_SYS,
                         "the planted forbidden call did not kill the server")
        self.assertEqual(reads, [_UNIT])
        self.assertTrue(_said(logs, "MCP server planted was killed by signal SYS",
                              _UNIT), logs.output)

    def test_a_server_killed_while_idle_is_logged_at_its_disconnect(self):
        conn = self._connection("now")
        proc = conn._process
        proc.wait(timeout=30)
        reads: list[str] = []
        with mock.patch.object(tool_process, "service_end",
                               self._the_managers_record(proc, reads)), \
                mock.patch.object(tool_process, "stop_unit") as stop, \
                self.assertLogs("intergen.mcp_client", level="WARNING") as logs:
            conn.disconnect()
        self.assertEqual(proc.returncode, KILLED_BY_SYS,
                         "the planted forbidden call did not kill the server")
        stop.assert_called_once_with(_UNIT)
        self.assertEqual(reads, [_UNIT], "how it ended is read once")
        self.assertTrue(_said(logs, "MCP server planted was killed by signal SYS",
                              _UNIT), logs.output)


if __name__ == "__main__":
    unittest.main()
