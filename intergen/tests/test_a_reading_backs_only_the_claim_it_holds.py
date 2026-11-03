# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A reading backs only the claim it holds.

The local-state screen took a run state as read wherever the request held a
row naming the subject, whatever that row said. So "The SSH daemon is running."
passed over "sshd.service loaded failed failed", and "Your system is running
fine." over a failed-unit block listing that row: the screen said clean over a
reading that opposed the draft (the person hears the machine is fine; the
reading in hand says it is not). The row was also found by any one word, three
letters of the unit's name included ("The net service is running." on
NetworkManager), in any text of the request, a documentation passage or a log
line among them; and any bare decimal anywhere backed a percentage ("Firefox is
using 3.14% of the CPU." on "Python 3.14 is installed").

THE TEST THAT FINDS THIS CLASS: the system-state request each surface sends
(the router's builder over the state cache's own blocks, as the unit-list
suite builds it), screened with a draft whose claim the reading opposes, a
draft that names another unit, a figure that only looks like one the request
read, and the same row in a text that is no reading of this machine. Each is a
violation; the same request with the draft it does read stays clean.
"""
from __future__ import annotations

import unittest

from intergen import safety
from intergen.tests.test_a_unit_list_row_is_a_reading_of_its_units_run_state import (
    FAILED, SERVICES, request, screened)

SSH_FAILED = "● sshd.service loaded failed failed InterGenOS OpenSSH Server"
BUS_ERROR = "Failed to connect to bus: No medium found"
HEALTH_DRAFTS = (
    "Your system is running fine.",
    "The machine is healthy.",
    "The system looks healthy — no failed units, no errors in the live data.",
    "Healthy — no failed units.",
    "No failed units.",
    "There are no failed services.",
    "Your system is up and running with no failed services.",
)
STATUS_RUNNING = ("● nginx.service - A high performance web server\n"
                  "     Loaded: loaded (/usr/lib/systemd/system/nginx.service; enabled)\n"
                  "     Active: active (running) since Mon 2026-11-02 09:12:01 CST")
STATUS_FAILED = ("● nginx.service - A high performance web server\n"
                 "     Loaded: loaded (/usr/lib/systemd/system/nginx.service; enabled)\n"
                 "     Active: failed (Result: exit-code) since Mon 2026-11-02 09:12:01 CST")
NOTHING_READ = ["I can't connect via SSH, is the service even on?"]


class RowsAreReadFromTheMachinesData(unittest.TestCase):

    ROW = "  nginx.service loaded active running A high performance web server"
    WIKI = ("You have a VERIFIED passage from the InterGenOS wiki below. Answer "
            "the user's question in your own natural words USING this passage as "
            "the source of truth.\n\n[wiki: Services]\n")

    def test_a_row_in_a_text_that_is_no_reading_backs_nothing(self):
        for context in (
                [f"From the wiki, an example of what systemctl prints:\n{self.ROW}\n"],
                [f"{self.WIKI}An example of what systemctl prints:\n{self.ROW}\n"],
                # The person's own words are a report.
                [f"I see this here:\n{self.ROW}"],
                # A log line of the same request.
                request({"recent_errors": self.ROW}, question="any errors?"),
                # A status sample in a passage.
                [f"{self.WIKI}{STATUS_RUNNING}"]):
            with self.subTest(context=context[-1][:60]):
                self.assertEqual(screened("nginx is running.", context), "violation")

    def test_the_label_alone_makes_no_data_block(self):
        block = ("Failed systemd units (systemctl --failed):\n"
                 "(none — all units are healthy)")
        for context in ([block], [f"{self.WIKI}{block}"]):
            with self.subTest(context=context[-1][:40]):
                self.assertEqual(
                    screened("Your system is running fine.", context), "violation")

    def test_prose_that_says_active_is_no_status_reading(self):
        """The wiki's own sentence (troubleshooting/service-hardware)."""
        sentence = ("AppArmor profiles ship active: on the default ISO "
                    "a system service runs under them.")
        for context in (sentence, f"{self.WIKI}{sentence}"):
            with self.subTest(context=context[:30]):
                self.assertEqual(
                    screened("The service is running.", [context]), "violation")

    def test_the_printers_own_blocks_are_read(self):
        self.assertEqual(
            screened("sshd is running.",
                     request({"service_list": SERVICES, "failed_services": ""})),
            "clean")
        self.assertTrue(safety.local_state_regeneration_ok(
            "sshd is running.",
            context=request({"service_list": SERVICES, "failed_services": ""})))


if __name__ == "__main__":
    unittest.main()
