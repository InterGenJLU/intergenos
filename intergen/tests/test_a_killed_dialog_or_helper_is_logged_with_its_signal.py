# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A dialog or a helper the kernel kills leaves its signal in the log.

The consent and review dialogs, and every program the two modals run through
consent_dialog.run_bounded, run under the service's system call filter, under
which a denied call SIGSYS-kills the program. Before this, the record said
only that a review failed or that nothing was sent, with no cause.

Each case plants a real kill: the program (forbidden_call_plant.py) sets a
seccomp filter on itself and makes an ownership call the service still
denies, so the kernel kills it with SIGSYS, as the service's filter does; it
is not dumpable, so the kill writes no core. No user manager and no
installed service is reached.

What a person is told does not change: the code a killed dialog returns is
the code it returned before, and the modals map it as they did.
"""
from __future__ import annotations

import platform
import unittest

from intergen import consent_dialog
from intergen import consent_dialog_proto as proto
from intergen.tests.forbidden_call_plant import KILLED_BY_SYS, command


def _said(logs, *words: str) -> bool:
    return any(all(w in line for w in words) for line in logs.output)


@unittest.skipUnless(platform.machine() == "x86_64",
                     "the planted filter names x86_64's system call numbers")
class TheDialogAndItsHelpers(unittest.TestCase):

    def test_a_dialog_killed_after_it_rendered_is_logged_with_its_signal(self):
        with self.assertLogs("intergen.consent_dialog", level="WARNING") as logs:
            code = consent_dialog._run_dialog(
                {}, cmd=command("after-line", proto.RENDERED_MARKER))
        self.assertEqual(code, KILLED_BY_SYS,
                         "the planted forbidden call did not kill the dialog")
        self.assertTrue(_said(logs, "the dialog (pid", "killed by signal SYS",
                              "before it was answered"), logs.output)

    def test_a_dialog_killed_before_it_rendered_is_logged_with_its_signal(self):
        with self.assertLogs("intergen.consent_dialog", level="WARNING") as logs:
            code = consent_dialog._run_dialog({}, cmd=command("now"))
        # Never rendered: the caller falls back, as before.
        self.assertIsNone(code)
        self.assertTrue(_said(logs, "the dialog (pid", "killed by signal SYS",
                              "before it rendered"), logs.output)

    def test_a_program_run_bounded_runs_is_logged_with_its_signal(self):
        with self.assertLogs("intergen.consent_dialog", level="WARNING") as logs:
            done = consent_dialog.run_bounded(command("now"), timeout=30,
                                              what="the planted helper")
        self.assertEqual(done.returncode, KILLED_BY_SYS,
                         "the planted forbidden call did not kill the helper")
        self.assertTrue(_said(logs, "the planted helper (pid",
                              "killed by signal SYS"), logs.output)


if __name__ == "__main__":
    unittest.main()
