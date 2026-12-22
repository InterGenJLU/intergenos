# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The text installer checks a typed value on its own screen and asks again.

Only the host name was treated that way. Every other value was taken as typed
and carried to the end of the questions, and both passwords were typed once,
unseen: a slip there made an account the person could not open.

The screens are answered by title from a list, and a question with no answer
left fails the test, so a screen that is asked once too often or once too
seldom is seen.
"""

import unittest
from unittest.mock import patch

from installer.frontend import tui

CANCEL = object()

WALKING = {
    "Locale": ["other"], "Custom locale": ["nl_NL.UTF-8"],
    "Timezone": ["other"], "Custom timezone": ["Pacific/Auckland"],
    "Hostname": ["intergenos"], "Package groups": ["core base"],
    "Enable the InterGen AI assistant?": [CANCEL],     # a "no"
    "Enable the SSH server?": [CANCEL],
}
CHOICES = {
    "Target disk": ["/dev/sda"], "Confirm destructive operation": ["yes"],
    "Full-disk encryption (LUKS)": [CANCEL],
    "Root password": ["root-Password-1"],
    "Confirm root password": ["root-Password-1"],
    "User account": ["anna"],
    "User password": ["anna-Password-1"],
    "Confirm user password": ["anna-Password-1"],
    "Secure Boot MOK password": ["enroll-Password-1"],
    "Confirm Secure Boot MOK password": ["enroll-Password-1"],
    "Signing key passphrase": ["signing-Passphrase-1"],
    "Confirm signing key passphrase": ["signing-Passphrase-1"],
    "Dual-boot detection": ["yes"],
}


class Screens:
    """Stands in for dialog: answers by title, records what was asked and told."""

    def __init__(self, answers):
        self.answers = {title: list(given) for title, given in answers.items()}
        self.asked, self.told = [], []

    def __call__(self, *args):
        title = args[args.index("--title") + 1]
        if "--msgbox" in args:
            self.told.append(args[args.index("--msgbox") + 1])
            return 0, ""
        self.asked.append(title)
        if not self.answers.get(title):
            raise AssertionError(f"asked {title!r}, and no answer is left")
        answer = self.answers[title].pop(0)
        return (1, None) if answer is CANCEL else (0, answer)


def answer(questions, base, secure_boot=True, **changed):
    """Run `questions` with `base` changed; returns (what it returned, screens)."""
    screens = Screens({**base, **changed.pop("titles", {})})
    with patch.object(tui, "_dialog", screens), \
            patch.object(tui.disks, "detect_disks", return_value=[]), \
            patch.object(tui.disks, "is_efi", return_value=True), \
            patch.object(tui.mok, "export_enrolled_certificates",
                         return_value=[]), \
            patch.object(tui.bootloader, "has_other_os_boot_entries",
                         return_value=False), \
            patch.object(tui.netprobe, "active_wifi_names", return_value=[]), \
            patch("installer.backend.secureboot.is_secure_boot_enabled",
                  return_value=secure_boot):
        return questions(), screens


#: the questions, their good answers, a screen, a bad answer typed there first,
#: words the person is told, and where the good value comes out
CASES = (
    (tui.walking, WALKING, "Custom locale", "en_US;id", "nl_NL.UTF-8", "locale"),
    (tui.walking, WALKING, "Custom locale", "en_ZZ.UTF-8", "en_ZZ", "locale"),
    (tui.walking, WALKING, "Custom timezone", "Mars/Phobos", "Mars/Phobos",
     "timezone"),
    (tui.walking, WALKING, "Hostname", "foo.bar", "hostname", "hostname"),
    (tui.prompt_install_io, CHOICES, "User account", "root", "reserved",
     "username"),
    (tui.prompt_install_io, CHOICES, "User account", "users", "reserved",
     "username"),
    (tui.prompt_install_io, CHOICES, "User account", "Anna", "lowercase",
     "username"),
    (tui.prompt_install_io, CHOICES, "Root password", "hunter2",
     "at least 8 characters", "root_password"),
    (tui.prompt_install_io, CHOICES, "Root password", "",
     "at least 8 characters", "root_password"),
    (tui.prompt_install_io, CHOICES, "User password", "hunter2",
     "at least 8 characters", "user_password"),
    (tui.prompt_install_io, CHOICES, "Secure Boot MOK password", "short1",
     "8-256 characters", "mok_password"),
)


class TestTheTextScreensAskAgain(unittest.TestCase):
    def test_a_bad_value_is_named_and_the_same_question_comes_back(self):
        for questions, base, title, bad, words, field in CASES:
            with self.subTest(title=title, bad=bad):
                good = base[title][-1]
                out, screens = answer(questions, base,
                                      titles={title: [bad, good]})
                self.assertEqual(good, out[field])
                self.assertEqual(1, len(screens.told), screens.told)
                self.assertIn(words, screens.told[0])
                self.assertEqual(2, screens.asked.count(title))

    def test_cancel_at_the_second_question_ends_the_questions(self):
        for questions, base, title, bad, _, _ in CASES:
            with self.subTest(title=title, bad=bad):
                out, _ = answer(questions, base,
                                titles={title: [bad, CANCEL]})
                self.assertIsNone(out)

    def test_good_answers_are_asked_for_once(self):
        for questions, base in ((tui.walking, WALKING),
                                (tui.prompt_install_io, CHOICES)):
            out, screens = answer(questions, base)
            self.assertIsNotNone(out)
            self.assertEqual([], screens.told)
            self.assertEqual(sorted(base), sorted(screens.asked))


class TestPasswordsAreTypedTwice(unittest.TestCase):
    TITLES = (("Root password", "Confirm root password", "root_password"),
              ("User password", "Confirm user password", "user_password"),
              ("Secure Boot MOK password", "Confirm Secure Boot MOK password",
               "mok_password"))

    def test_two_entries_that_differ_are_both_asked_again(self):
        for first, second, field in self.TITLES:
            with self.subTest(title=first):
                good = CHOICES[first][0]
                out, screens = answer(
                    tui.prompt_install_io, CHOICES,
                    titles={first: [good, good], second: ["a-Slip-of-1", good]})
                self.assertEqual(good, out[field])
                self.assertIn("did not match", " ".join(screens.told))
                self.assertEqual(2, screens.asked.count(first))
                self.assertEqual(2, screens.asked.count(second))

    def test_cancel_at_the_confirmation_ends_the_questions(self):
        for _, second, _ in self.TITLES:
            with self.subTest(title=second):
                out, _ = answer(tui.prompt_install_io, CHOICES,
                                titles={second: [CANCEL]})
                self.assertIsNone(out)

    def test_an_enrolment_left_out_is_not_confirmed(self):
        out, screens = answer(tui.prompt_install_io, CHOICES, secure_boot=False,
                              titles={"Secure Boot MOK password": [""]})
        self.assertEqual("", out["mok_password"])
        self.assertNotIn("Confirm Secure Boot MOK password", screens.asked)


if __name__ == "__main__":
    unittest.main()
