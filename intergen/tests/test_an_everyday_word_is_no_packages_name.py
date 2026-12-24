"""A word of the person's sentence is no package's name.

"update my whole system right now" put a package named "whole" on the approval
card, and "update my laptop" one named "laptop". The other way round, "tell me
about the vlc package" and "verify the integrity of the installed vlc package"
name one, and were answered with the question which package is meant. These
cases ask for a package act or read in a person's own words, over the index and
the record of test_a_wish_is_no_packages_name: it is on what the words name.
"""

import unittest

from intergen.tests.test_a_package_call_without_its_package_takes_the_one_named import _call as _models_call
from intergen.tests.test_a_wish_is_no_packages_name import _call, _Machine
from intergen.tests.test_truth_screens import _router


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


if __name__ == "__main__":
    unittest.main()
