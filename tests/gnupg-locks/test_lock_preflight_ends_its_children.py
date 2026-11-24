# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The GnuPG lock pre-flight suite ends every process it starts.

tests/gnupg-locks/test_lock_preflight.sh starts stand-ins for a home's daemons
(a shell given two commands, so that it keeps its own command line, whose
sleep is its child) and unrelated holders of a lock. Measured 2026-11-17:
after the suite exited, two `sleep 900` it had started were still running,
each the child of a stand-in its exit handler had signalled alone. The suite
is run here in a session of its own, and no member of that session may
outlive it.
"""

from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
SUITE = REPO_ROOT / "tests" / "gnupg-locks" / "test_lock_preflight.sh"


def _members(session: int) -> list[str]:
    """The live (not zombie) processes of SESSION, each with its command line."""
    found = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            stat = Path(f"/proc/{entry}/stat").read_text()
            words = Path(f"/proc/{entry}/cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        # After the command's closing parenthesis: state, ppid, pgrp, session.
        state, _ppid, _pgrp, sid = stat[stat.rindex(")") + 2:].split()[:4]
        if int(sid) == session and state != "Z":
            found.append(f"{entry} {b' '.join(words).decode(errors='replace').strip()}")
    return found


class TestTheSuiteEndsItsChildren(unittest.TestCase):
    def test_no_process_the_suite_started_outlives_it(self):
        proc = subprocess.Popen(["bash", str(SUITE)], cwd=str(REPO_ROOT), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                start_new_session=True, text=True)
        try:
            output, _ = proc.communicate(timeout=600)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            raise
        end = time.monotonic() + 5.0
        survivors = _members(proc.pid)
        while survivors and time.monotonic() < end:
            time.sleep(0.1)
            survivors = _members(proc.pid)
        if survivors:
            # This case leaves nothing running either way.
            os.killpg(proc.pid, signal.SIGTERM)
        self.assertEqual(proc.returncode, 0, output)
        self.assertEqual(survivors, [], f"{SUITE.name} exited and left these running: {survivors}")


if __name__ == "__main__":
    unittest.main()
