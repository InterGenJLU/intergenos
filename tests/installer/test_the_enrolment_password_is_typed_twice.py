# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The graphical installer takes the Secure Boot enrolment password only when
it was typed the same way twice.

The firmware asks for this password once more at the first start, after the
install is over. It was typed once here, unseen, so a slip was found at that
prompt, where nothing can correct it. The page's own answer to "Next" is asked
with rows that hold what was typed; installer/tests/test_gui_user_page_builds.py
builds the real page.
"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from installer.frontend.gui.screens import user
from installer.frontend.gui.state import InstallerState

TYPED = {"_hostname_row": "intergenos", "_username_row": "anna",
         "_user_pw_row": "anna-Password-1", "_user_confirm_row": "anna-Password-1",
         "_root_pw_row": "root-Password-1", "_root_confirm_row": "root-Password-1",
         "_mok_pw_row": "enroll-Password-1", "_mok_confirm_row": "enroll-Password-1",
         "_key_pw_row": "signing-Passphrase-1",
         "_key_confirm_row": "signing-Passphrase-1"}


def press_next(**typed):
    """(what "Next" answered, what the person was told, the state)."""
    rows = {name: SimpleNamespace(get_text=lambda text=text: text)
            for name, text in {**TYPED, **typed}.items()}
    page = SimpleNamespace(_window=None, _prior_keys=[],
                           _retire_prior_row=None, **rows)
    state, told = InstallerState(), []
    with patch.object(user, "_toast", lambda window, text: told.append(text)), \
            patch.object(user, "_is_efi_install", return_value=True):
        return user.UserPage.on_next(page, state), told, state


class TestTheEnrolmentPasswordIsTypedTwice(unittest.TestCase):
    def test_the_same_password_twice_goes_on(self):
        went_on, told, state = press_next()
        self.assertTrue(went_on, told)
        self.assertEqual("enroll-Password-1", state.mok_password)

    def test_two_entries_that_differ_stay_on_the_page(self):
        for typed in ({"_mok_confirm_row": "enroll-Password-2"},
                      {"_mok_confirm_row": ""}, {"_mok_pw_row": ""}):
            with self.subTest(typed=typed):
                went_on, told, state = press_next(**typed)
                self.assertFalse(went_on)
                self.assertEqual(["MOK enrollment passwords don't match."], told)
                self.assertFalse(state.mok_enrollment_chosen)

    def test_no_enrolment_is_still_a_choice(self):
        went_on, told, state = press_next(_mok_pw_row="", _mok_confirm_row="")
        self.assertTrue(went_on, told)
        self.assertFalse(state.mok_enrollment_chosen)


if __name__ == "__main__":
    unittest.main()
