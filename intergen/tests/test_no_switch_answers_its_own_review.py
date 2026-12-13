# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""No launch-time switch answers the assistant's own approval question.

The daemon read one launch-time variable that, set to "allow", answered the
review of every ordinary held action with allow_once: no card was shown and
the action ran. It is removed. The refuse-only evaluation switch
(--eval-consent-deny, intergen/eval_consent.py) stays: it can only refuse.

These tests build the daemon with the old variable set to each of its former
modes and show the daemon behaves as if it were not there: no review answerer
stands in for the person's card, the evaluation switch stays disarmed, and
status() carries no key for it. A last test reads every file of the intergen
package, as installed or as checked out, and finds no reader of the variable;
its control finds a name the daemon does read. The variable's name is built
at run time, so this file does not hold it.
"""
from __future__ import annotations

import json
import os
import pathlib
import unittest
from unittest import mock

import intergen
from intergen import eval_consent

OLD = "_".join(("INTERGEN", "TEST", "REVIEW", "AUTOPILOT"))


def _package_files() -> list[pathlib.Path]:
    root = pathlib.Path(intergen.__file__).resolve().parent
    return [p for p in sorted(root.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"]


class TheOldSwitchIsNotRead(unittest.TestCase):
    def setUp(self):
        eval_consent.disarm()
        self.addCleanup(eval_consent.disarm)

    def _daemon(self, value: str):
        from intergen.dbus_daemon import InterGenDaemon
        with mock.patch.dict(os.environ, {OLD: value}):
            return InterGenDaemon()

    def test_the_old_switch_wires_no_review_answerer(self):
        for value in ("allow", "deny", "ALLOW", " allow "):
            with self.subTest(value=value):
                d = self._daemon(value)
                self.assertIsNone(d._review_callback_override,
                                  "a review answerer stands in for the person's card")
                self.assertFalse(eval_consent.is_armed())

    def test_status_carries_no_key_for_it(self):
        d = self._daemon("allow")
        self.assertNotIn("review_autopilot", json.loads(d.status()))

    def test_no_file_of_the_package_reads_it(self):
        files = _package_files()
        root = pathlib.Path(intergen.__file__).resolve().parent
        holders = [str(p.relative_to(root)) for p in files if OLD.encode() in p.read_bytes()]
        self.assertEqual(holders, [])
        # control: the same search finds the refuse-only switch's flag where the daemon reads it
        self.assertIn("dbus_daemon.py",
                      [p.name for p in files if b"--eval-consent-deny" in p.read_bytes()])


if __name__ == "__main__":
    unittest.main()
