# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An act on a service finds it by the name a person uses.

The defect class: "restart the print service" and "can you restart my network?" name no unit, so the act was declined
or asked back, on a machine whose printing and network services were running. The names stand in one table, the
services' route's, which the questions read as well.

THE TEST THAT FINDS THIS CLASS: the everyday names through route() on both floors, against a service manager that
knows the units; and the same words where no service is to be restarted.
"""

from __future__ import annotations

import unittest

from intergen.tests import test_an_act_on_a_service_is_read_as_a_person_says_it as acts

UNITS = ("cups", "NetworkManager", "fcron")


def the_manager_reads(name, **_kw):
    known = {unit.lower(): unit for unit in UNITS}.get((name or "").removesuffix(".service").lower())
    return ("known", known, "") if known else ("unknown", "", f"no unit named {name!r} is known")


class AServiceIsFoundByItsEverydayName(unittest.TestCase):
    _each_floor = acts.AnActOnAServiceIsReadAsAPersonSaysIt._each_floor

    def _acts(self, action, service, *texts):
        for text in texts:
            self._each_floor(text, lambda result, calls: self.assertEqual(
                calls, [("manage_services", {"action": action, "service": service})], result.text),
                manager=the_manager_reads)

    def test_the_everyday_name_reaches_the_card(self):
        self._acts("restart", "cups", "restart the print service", "restart the print spooler for me", "restart printing",
                   "could you restart the printing service please")
        self._acts("start", "cups", "Start the print spooler service.")
        self._acts("restart", "NetworkManager", "can you restart my network?", "restart the network",
                   "restart my internet connection", "restart my wifi", "restart networking")
        self._acts("restart", "fcron", "restart the cron service")

    def test_the_network_is_a_service_only_where_it_is_restarted(self):
        for text in ("stop the network", "disable my wifi"):
            self._each_floor(text, lambda _result, calls: self.assertEqual(calls, []), manager=the_manager_reads)


if __name__ == "__main__":
    unittest.main()
