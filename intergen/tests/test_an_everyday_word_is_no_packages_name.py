"""A word of the person's sentence is no package's name.

"update my whole system right now" put a package named "whole" on the approval
card, and "update my laptop" one named "laptop". These cases ask for a package
act in a person's own words, on both floors, over the index and the record of
test_a_wish_is_no_packages_name: the act is on what the words name, and a
package asked for by its name is met as before.
"""

import unittest

from intergen.tests.test_a_wish_is_no_packages_name import _call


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


if __name__ == "__main__":
    unittest.main()
