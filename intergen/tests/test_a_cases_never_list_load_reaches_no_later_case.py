# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""No case's load of the signed never-list reaches a later case.

write_file loads the signed never-list once per process and keeps the answer
in three fields (_policy_cache, _policy_loaded, _policy_untrusted). Files here
stand in for subprocess.run for the whole of a case, and a case whose call
makes the first load under such a stand-in caches the list UNTRUSTED, the
floor alone, for every case after it in the process. The directory's conftest
gives every case the state a fresh process holds and puts the cached state
back after it. The two cases below run in this order (unittest sorts a class's
cases by name): the first leaves the list cached UNTRUSTED the way such a case
does, and the second reads the list the install verifies.
"""

from __future__ import annotations

import subprocess
import unittest
from unittest import mock

import intergen.tools.write_file as wf
from intergen.tools.run_command import RunCommandTool


class TheNeverListLoadIsTheCasesOwn(unittest.TestCase):

    def test_1_a_case_whose_stand_in_leaves_the_list_untrusted(self):
        wf._policy_cache, wf._policy_loaded, wf._policy_untrusted = None, False, False
        with mock.patch.object(subprocess, "run",
                               side_effect=PermissionError(13, "Permission denied")):
            RunCommandTool().classify_safety({"command": "rm /var/tmp/a-file"})
        # Left as such a case leaves it: nothing here puts the fields back.
        self.assertTrue(wf._policy_untrusted, "the stand-in made the first load")

    def test_2_a_later_case_reads_the_list_the_install_verifies(self):
        self.assertFalse(wf._never_list_untrusted(),
                         "a case before this one left the never-list cached UNTRUSTED")


if __name__ == "__main__":
    unittest.main()
