# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The tree's own assistant daemon on a private bus, for a case that asks it
over the bus.

A case that runs the CLI's status or tier command needs something on its bus
to answer, and on the bus the runner was handed that was the INSTALLED daemon
(private_session_bus.py says how). TheTreesDaemon starts THIS tree's daemon in
a child (``python -m intergen.tests.the_trees_daemon_on_its_bus``, from the
tree's root) on a bus of the case's own, and returns once the bus itself says
the assistant's name is owned by that child; any other owner is refused by
name. The child constructs the daemon and exports its bus interface without
starting its service: no model server, no hardware probe, no model file read.
Status and GetTier are answered by the daemon's own methods, which report it
as not started. The child refuses a bus that can activate any name, so it can
never take the assistant's name on the account's bus, and it leaves when its
standard input closes.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from intergen.tests import private_session_bus

SERVICE_NAME = "com.intergenos.InterGen"
_TREE = Path(__file__).resolve().parents[2]
_READY_TIMEOUT_S = 30.0
_STOP_TIMEOUT_S = 10.0


class TheTreesDaemon:
    """The child, started on ``bus`` and holding the assistant's name there."""

    def __init__(self, bus: private_session_bus.PrivateSessionBus) -> None:
        self._proc = subprocess.Popen(
            [sys.executable, "-m", "intergen.tests.the_trees_daemon_on_its_bus"],
            cwd=_TREE, env={**os.environ, "DBUS_SESSION_BUS_ADDRESS": bus.address},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True)
        self.pid = self._proc.pid
        end = time.monotonic() + _READY_TIMEOUT_S
        owner = private_session_bus.name_owner_pid(bus.address, SERVICE_NAME)
        while owner is None:
            if self._proc.poll() is not None or time.monotonic() > end:
                _out, err = self.close()
                raise RuntimeError(
                    f"the tree's daemon did not take {SERVICE_NAME} on the case's "
                    f"bus within {_READY_TIMEOUT_S:g} s (exit "
                    f"{self._proc.returncode}): {err.strip()[-2000:]}")
            time.sleep(0.05)
            owner = private_session_bus.name_owner_pid(bus.address, SERVICE_NAME)
        if owner != self.pid:
            self.close()
            raise RuntimeError(
                f"{SERVICE_NAME} on the case's bus is owned by pid {owner}, not by "
                f"the tree's daemon (pid {self.pid})")

    def close(self) -> tuple[str, str]:
        """Close the child's standard input, wait for it to leave, and return
        what it wrote."""
        try:
            out, err = self._proc.communicate(timeout=_STOP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            out, err = self._proc.communicate()
        return out, err


def main() -> int:
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    why = private_session_bus.refusal(address)
    if why is not None:
        print(f"REFUSED: {why}", file=sys.stderr, flush=True)
        return 2
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import GLib
    from intergen.dbus_daemon import InterGenDaemon

    daemon = InterGenDaemon()
    daemon._export_dbus()
    if daemon._reg_id is None or daemon._owner_id is None:
        print("REFUSED: the daemon did not export its interface", file=sys.stderr,
              flush=True)
        return 3
    loop = GLib.MainLoop()

    def leave(*_args) -> bool:
        loop.quit()
        return False

    def wait_for_the_case() -> None:
        sys.stdin.read()
        GLib.idle_add(leave)

    threading.Thread(target=wait_for_the_case, daemon=True).start()
    try:
        loop.run()
    finally:
        daemon._teardown_dbus()
    return 0


if __name__ == "__main__":
    sys.exit(main())
