# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A stopped write says what became of its file.

A write in the person's own process is ended by the stop, whole or not made
(write_file._write_whole). These cells hold what the person is told, by run:
the file is as it was unless the new content had already replaced it whole,
never half-written, and never that the write "may still complete"; the words
reach the reply through run_process at a real stop of a real process, whose
cleanup ran.
"""

from __future__ import annotations

import subprocess
import threading
import unittest
from unittest import mock

from intergen import tool_registry, turn_wait, turn_work


class _Stop:
    def __init__(self) -> None:
        self._event = threading.Event()
        self.reason = ""

    def is_set(self) -> bool:
        return self._event.is_set()

    def cancel(self, reason: str = "") -> None:
        self.reason = self.reason or reason
        self._event.set()


class _Budget:
    def read(self):
        return (120.0, 0.0)


class AStoppedWriteSaysWhatBecameOfItsFile(unittest.TestCase):

    def test_work_the_stop_also_ends_says_what_became_of_it(self):
        words = "The write was stopped with this request, so 'x' is as it was."
        text = turn_wait.WaitEnded("write_file", may_complete=True,
                                   stopped_with_it=words).text
        self.assertIn(words, text)
        self.assertNotIn("may still complete", text)

    def test_a_real_stop_of_a_real_process_carries_the_owners_words(self):
        work = turn_work.TurnWork()
        stop = _Stop()
        work.configure_waits(stop, _Budget())
        token = turn_work.bind(work)
        self.addCleanup(turn_work.unbind, token)
        cleaned = threading.Event()
        threading.Timer(0.3, stop.cancel, args=("stop",)).start()
        words = "The write was stopped with this request, so 'x' is as it was."
        with self.assertRaises(turn_wait.WaitEnded) as ended:
            turn_wait.run_process(["sleep", "30"], timeout=60, label="write_file",
                                  cleanup=cleaned.set, stopped_with_it=words)
        self.assertIn(words, ended.exception.text)
        # What the person reads (the panel, the bus) carries the same words.
        read = turn_wait.reply_words(ended.exception, "Stopped at your request.")
        self.assertIn(words, read)
        self.assertIn("Stopped at your request.", read)
        self.assertNotIn("may still complete", read)
        self.assertTrue(cleaned.wait(10), "the stop's cleanup (the unit's stop) "
                                          "must run once the client is gone")

    def test_the_persons_write_hands_the_turn_its_own_words(self):
        seen = {}

        def run_process(argv, **kwargs):
            seen.update(kwargs)
            return subprocess.CompletedProcess(argv, 0, "", "")

        registry = tool_registry.ToolRegistry.__new__(tool_registry.ToolRegistry)
        call = mock.MagicMock(call_id="c1")
        with mock.patch.object(tool_registry.tool_process, "launch_argv",
                               return_value=["true"]), \
                mock.patch.object(turn_wait, "run_process", run_process), \
                mock.patch.object(tool_registry.tool_process, "read_launch_report",
                                  return_value=(True, "")):
            registry._dispatch_in_the_persons_process(
                call, "write_file", {"path": "/home/me/notes.txt", "content": "x"})
        words = seen.get("stopped_with_it") or ""
        self.assertIn("'/home/me/notes.txt' is as it was before the write", words)
        self.assertIn("never left half-written", words)


if __name__ == "__main__":
    unittest.main()
