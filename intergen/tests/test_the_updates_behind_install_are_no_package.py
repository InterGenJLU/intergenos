# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The updates behind an install are the update of the machine.

The defect class: "install all updates and reboot" was told that the index holds no package named "all", and "install
the latest updates" that it holds none named "latest": the first word behind install was the package. The restart
beside it went to the model.

THE TEST THAT FINDS THIS CLASS: the wordings for updates behind install through route() on both floors, against the
update of the machine; beside them an update of one program, and an install of a package.
"""

from __future__ import annotations

import unittest

from intergen.tests import test_an_act_on_a_service_is_read_as_a_person_says_it as acts

NOT_RESTARTED = "I can't restart this machine for you, so it was not restarted."


class TheUpdatesBehindInstallAreNoPackage(unittest.TestCase):
    _each_floor = acts.AnActOnAServiceIsReadAsAPersonSaysIt._each_floor

    def _acts(self, arguments, *texts):
        for text in texts:
            self._each_floor(text, lambda result, calls: self.assertEqual(
                calls, [("manage_packages", arguments)], result.text))

    def test_the_updates_are_the_machines(self):
        self._acts({"action": "update"}, "install all updates", "install the updates", "install every update",
                   "install the latest updates", "please install any available updates", "install updates for my system")

    def test_the_restart_beside_them_is_told_as_the_persons(self):
        def check(result, calls):
            # Two requests in one message: the update waits for a yes.
            self.assertEqual(calls, [])
            self.assertIn("pkm upgrade --all --yes yet", result.text)
            self.assertIn("Say yes and I will run exactly that.", result.text)
            self.assertIn(NOT_RESTARTED, result.text)
            self.assertNotIn("no package named", result.text)
        for text in ("install all updates and reboot", "update my system and reboot"):
            self._each_floor(text, check)

    def test_one_programs_update_and_an_install_keep_their_name(self):
        self._acts({"action": "install", "package": "wine"}, "install the update for wine", "install wine")


if __name__ == "__main__":
    unittest.main()
