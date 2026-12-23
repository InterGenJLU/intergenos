# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The console's pane shows the newest line of the conversation.

THE DEFECT. The pane drew the conversation from its first line and no key moved
it: once the first screen was full, no later answer and no approval card was on
the screen, while the card's answer keys went on working, so a person could
approve a card they had never been shown.

THE RULE PINNED HERE. The pane keeps its last line in view; PageUp and PageDown
move it, each key counted however fast it is pressed; a new message brings it
back to the end. Fired as the console itself in a pseudo-terminal of 100 by 30,
read back by tmux.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from intergen.console import shell

ANSWERS = [{"type": "response", "content": f"answer number {n:02d}", "source": "t"} for n in range(20)]
CARD = {"type": "gate_prompt", "turn_id": "t", "tool_call_id": "c", "tool_name": "run_command",
        "blocked_by": "provenance_gate", "governance_check": None,
        "card": {"what": "Run /usr/bin/touch a-note as its own short-lived process.",
                 "command": "/usr/bin/touch a-note", "actions": ["approve", "deny"]}}
SCRIPT = """
import asyncio, json, sys
from intergen.console import shell
async def main():
    console = shell.ConsoleShell()
    async def feed():
        await asyncio.sleep(0.2)
        for frame in json.load(open(sys.argv[1])):
            await console._process_server_message(frame)
    task = asyncio.create_task(feed())
    await console._app.run_async()
asyncio.run(main())
"""


@unittest.skipUnless(shutil.which("tmux"), "tmux is not installed here, so no terminal is drawn")
class TheNewestLineIsOnTheScreen(unittest.TestCase):
    def _screen(self, *words):
        return subprocess.run(["tmux", "-f", "/dev/null", "-L", "t", *(words or ("capture-pane", "-p"))],
                              env=self.env, capture_output=True, text=True, timeout=30).stdout

    def _until(self, word):
        end = time.monotonic() + 15
        while word not in (screen := self._screen()):
            self.assertLess(time.monotonic(), end, f"{word!r} is not on the screen:\n{screen}")
            time.sleep(0.05)

    def test_a_card_after_a_long_talk_is_on_the_screen_and_the_keys_move_the_pane(self):
        with tempfile.TemporaryDirectory(prefix="c-") as run:
            (Path(run) / "frames").write_text(json.dumps([*ANSWERS, CARD]))
            (Path(run) / "script").write_text(SCRIPT)
            self.env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": run, "XDG_RUNTIME_DIR": run,
                        "TMUX_TMPDIR": run, "TERM": "xterm-256color", "PYTHONDONTWRITEBYTECODE": "1",
                        "PYTHONPATH": str(Path(shell.__file__).parents[2]),
                        "DBUS_SESSION_BUS_ADDRESS": f"unix:path={run}/no-bus"}
            self._screen("new-session", "-d", "-x", "100", "-y", "30",
                         f"{sys.executable} -B {run}/script {run}/frames")
            try:
                self._until("'n' to deny, then Enter")
                self._until("answer number 19")
                self._screen("send-keys", *["PPage"] * 12)
                self._until("answer number 00")
                self._screen("send-keys", *["NPage"] * 30)
                self._until("'n' to deny, then Enter")
            finally:
                self._screen("kill-server")


if __name__ == "__main__":
    unittest.main()
