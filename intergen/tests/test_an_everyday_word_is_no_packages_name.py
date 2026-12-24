"""A word of the person's sentence is no package's name.

"update my whole system right now" put a package named "whole" on the approval
card, and "update my laptop" one named "laptop". The other way round, "tell me
about the vlc package" and "verify the integrity of the installed vlc package"
name one, and were answered with the question which package is meant. These
cases ask for a package act or read in a person's own words, over the index and
the record of test_a_wish_is_no_packages_name: it is on what the words name.
"""

import unittest

from intergen.interfaces.types import HardwareTierLevel
from intergen.router import _typed_command_clauses_read, _typed_package_command
from intergen.tests.test_a_package_call_without_its_package_takes_the_one_named import _call as _models_call
from intergen.tests.test_a_wish_is_no_packages_name import _call, _Machine
from intergen.tests.test_truth_screens import _router


def _answered(typed: str) -> "dict[str, str]":
    """The code's own answer on each floor: a model that is asked fails the case."""
    with _Machine():
        return {floor: _router(tier=tier, locked=floor == "locked").route(typed).text for floor, tier in (
            ("locked", HardwareTierLevel.TIER_1), ("native", HardwareTierLevel.TIER_2))}


class AnUpdateOfTheWholeSystem(unittest.TestCase):
    def test_how_much_and_when_name_no_package(self):
        for typed in ("update my whole system right now", "update the entire machine tonight",
                      "upgrade my full system", "please update my complete system today",
                      "update everything right away", "update right now", "update my system again",
                      "update my laptop", "upgrade my pc", "update the whole server", "update all my software",
                      "update my apps", "update intergenos"):
            with self.subTest(typed=typed):
                self.assertEqual(_call(typed), {"action": "update"})

    def test_a_named_package_is_updated_by_its_name(self):
        for typed, name in (("update firefox", "firefox"), ("update firefox right now", "firefox"),
                            ("update the nano package tonight", "nano"), ("upgrade my nautilus", "nautilus"),
                            ("bring vim up to date", "vim")):
            with self.subTest(typed=typed):
                self.assertEqual(_call(typed), {"action": "update", "package": name})


class AReadOfOnePackageByItsName(unittest.TestCase):
    NAMED = (("tell me about the steam package", "info", "steam"),
             ("what is the firefox package?", "info", "firefox"),
             ("can you give me some information on the Nautilus package please", "info", "nautilus"),
             ("what does the caddy package do?", "info", "caddy"),
             ("Can you verify the integrity of the installed VIM package?", "verify", "vim"),
             ("verify the installed nano package", "verify", "nano"),
             ("check the integrity of firefox", "verify", "firefox"),
             ("is the nano package still intact?", "verify", "nano"),
             # Names pkm does not know: the read says so.
             ("tell me about the vlc package", "info", "vlc"),
             ("Can you verify the integrity of the installed VLC package?", "verify", "vlc"))
    NOT_NAMED = ("tell me about the best package", "what is the stimulus package?", "verify the package",
                 "verify the integrity of my backup", "check the integrity of vlc", "tell me about firefox",
                 "what is the package manager?", "check the vim package manager plugin")

    def test_it_is_the_keyword_stages_read_of_that_package(self):
        for typed, act, name in self.NAMED:
            with self.subTest(typed=typed), _Machine():
                router = _router()
                self.assertEqual(router._keyword_claim(typed).tool_name, "manage_packages")
                self.assertEqual(router._extract_arguments("manage_packages", typed), {"action": act, "package": name})

    def test_a_models_call_without_the_name_takes_it(self):
        for typed, act, name in self.NAMED:
            with self.subTest(typed=typed), _Machine():
                call = _router().ground_package_call(_models_call({"action": act}), typed)
                self.assertEqual(getattr(call, "arguments", call), {"action": act, "package": name})

    def test_a_word_no_package_has_is_not_read_as_one(self):
        for typed in self.NOT_NAMED:
            with self.subTest(typed=typed), _Machine():
                router = _router()
                self.assertIsNone(router._keyword_claim(typed).intent_id)
                self.assertIsNone(router._package_read_by_name(typed))


class ACommandOfAnotherSystemsManager(unittest.TestCase):
    """"just run sudo apt-get install spotify for me" was refused with "I don't do sudo"."""

    def test_one_packages_install_or_removal_is_pkms(self):
        for typed, command in (
                ("just run sudo apt-get install steam for me", "pkm install steam"),
                ("sudo apt install steam", "pkm install steam"),
                ("sudo apt-get install -y steam", "pkm install steam"),
                ("run `sudo dnf install steam`", "pkm install steam"),
                ("pacman -S steam", "pkm install steam"), ("sudo pacman -R nano", "pkm remove nano"),
                ("can you run apt-get remove nano please?", "pkm remove nano"),
                ("snap install steam", "pkm install steam")):
            with self.subTest(typed=typed):
                self.assertEqual(_typed_package_command(typed), command)
                self.assertEqual(_typed_command_clauses_read([typed]), (typed,))

    def test_any_other_act_is_left_as_typed(self):
        for typed in ("sudo apt-get install steam nano", "apt-get --simulate install steam", "apt -s install steam",
                      "sudo apt upgrade", "apt-get update", "sudo apt install ./steam.deb",
                      "apt install steam && reboot", "sudo apt install steam=1.0", "sudo apt autoremove",
                      "how do i install steam with apt?", "what does apt-get install do?",
                      "my friend said apt install steam works on ubuntu"):
            with self.subTest(typed=typed):
                self.assertIsNone(_typed_package_command(typed))

    def test_the_person_is_told_of_pkm_and_asked_for_the_act(self):
        for typed, manager in (("just run sudo apt-get install steam for me", "apt-get"),
                               ("sudo dnf install steam", "dnf")):
            for floor, text in _answered(typed).items():
                with self.subTest(typed=typed, floor=floor):
                    self.assertTrue(text.startswith(f"This system uses pkm, not {manager}. Install the package "
                                                    "'steam' and the packages it needs."), text)
        for text in _answered("sudo pkm install steam").values():
            self.assertTrue(text.startswith("Install the package 'steam'"), text)


if __name__ == "__main__":
    unittest.main()
