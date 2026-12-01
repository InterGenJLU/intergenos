# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request's verb names its operation however it is capitalised.

The request-fit reader turned a lone verb into the operation group it names,
comparing the verb as it was typed: "how do i check for updates" read the
reading operation, and "HOW DO I CHECK FOR UPDATES" read an operation called
"CHECK" that no group holds, so the same request in capitals was judged by
another rule. The verb is compared casefolded, and every lowercase form reads
as before.
"""
from __future__ import annotations

import unittest

from intergen import router as router_module

# (the request as typed in capitals or mixed case, the same request in lowercase)
FORMS = (
    ("HOW DO I CHECK FOR UPDATES", "how do i check for updates"),
    ("TELL ME HOW DO I CHECK FOR UPDATES", "tell me how do i check for updates"),
    ("How Do I Check For Updates?", "how do i check for updates?"),
    ("HOW DO I INSTALL FIREFOX", "how do i install firefox"),
    ("How do I Remove steam", "how do i remove steam"),
    ("SHOW ME HOW TO UPDATE MY PACKAGES", "show me how to update my packages"),
)


class AVerbInCapitalsNamesItsOperation(unittest.TestCase):

    def test_the_capital_form_reads_as_the_lowercase_form(self):
        for typed, lower in FORMS:
            with self.subTest(typed=typed):
                wanted = router_module._request_fit_parts(lower)
                self.assertIsNotNone(wanted, lower)
                self.assertEqual(router_module._request_fit_parts(typed), wanted)

    def test_every_lowercase_form_reads_its_own_operation(self):
        reading = router_module._REQUEST_FIT_OPERATION_WORDS["read"]
        parts = router_module._request_fit_parts("how do i check for updates")
        self.assertEqual(parts[0], [("updates",)])
        self.assertEqual(parts[1], [(*reading, "find", "inspect", "see")])
        self.assertEqual(router_module._request_fit_parts("how do i install firefox")[1],
                         [router_module._REQUEST_FIT_OPERATION_WORDS["install"]])


if __name__ == "__main__":
    unittest.main()
