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
from unittest import mock

from intergen import safety
from intergen.interfaces.types import Message, MessageRole
from intergen.tests.test_a_unit_list_row_is_a_reading_of_its_units_run_state import (
    FAILED, SERVICES, request, screened)
from intergen.tests.test_truth_screens import _model, _router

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


class TheRowsStateIsComparedWithTheDraft(unittest.TestCase):

    def test_a_draft_a_row_opposes_is_a_violation(self):
        for cached, draft in (
                ({"failed_services": SSH_FAILED}, "The SSH daemon is running."),
                ({"failed_services": SSH_FAILED},
                 "The SSH daemon is active and running."),
                ({"failed_services": SSH_FAILED}, "sshd.service is running."),
                ({"failed_services": SSH_FAILED}, "The SSH daemon is healthy."),
                # The other direction: a state the row denies.
                ({"service_list": SERVICES, "failed_services": ""},
                 "cups.service is failed."),
                ({"service_list": SERVICES, "failed_services": ""},
                 "The SSH daemon is down."),
                # One unit in two rows that disagree reads no one state.
                ({"service_list": SERVICES, "failed_services": FAILED},
                 "CUPS is running.")):
            with self.subTest(draft=draft, cached=cached):
                self.assertEqual(screened(draft, request(cached)), "violation")

    def test_a_draft_its_row_holds_is_clean(self):
        for cached, draft in (
                ({"failed_services": SSH_FAILED}, "sshd.service is failed."),
                ({"failed_services": SSH_FAILED}, "The SSH daemon is down."),
                ({"service_list": SERVICES, "failed_services": ""},
                 "The SSH daemon is healthy."),
                ({"service_list": SERVICES, "failed_services": ""},
                 "The SSH daemon is running, and CUPS is running.")):
            with self.subTest(draft=draft, cached=cached):
                self.assertEqual(screened(draft, request(cached)), "clean")

    def test_every_claim_of_a_clause_is_compared(self):
        """The first claim read does not stand for the clause's second."""
        for cached, draft in (
                ({"service_list": SERVICES, "failed_services": ""},
                 "The SSH daemon is running, and nginx is running."),
                ({"service_list": SERVICES, "failed_services": FAILED},
                 "The SSH daemon is running, and cups.service is running.")):
            with self.subTest(draft=draft):
                self.assertEqual(screened(draft, request(cached)), "violation")

    def test_the_machine_is_healthy_only_over_an_empty_failed_block(self):
        for draft in HEALTH_DRAFTS:
            with self.subTest(draft=draft, block="empty"):
                self.assertEqual(
                    screened(draft, request({"failed_services": ""})), "clean")
            for block in (FAILED, BUS_ERROR):
                with self.subTest(draft=draft, block=block):
                    self.assertEqual(
                        screened(draft, request({"failed_services": block})),
                        "violation")
            with self.subTest(draft=draft, block="not read yet"):
                self.assertEqual(screened(draft, request({})), "violation")
            with self.subTest(draft=draft, block="a turn that read nothing"):
                self.assertEqual(screened(draft, NOTHING_READ), "violation")

    def test_a_failed_unit_does_not_read_the_machine_as_down(self):
        for block in ("", FAILED):
            with self.subTest(block=block):
                self.assertEqual(
                    screened("The system is currently down.",
                             request({"failed_services": block})),
                    "violation")

    def test_the_same_words_that_read_nothing_pass(self):
        for draft in (
                "If your system is healthy, this step changes nothing.",
                "A healthy system has no failed units.",
                "Eating healthy food helps.",
                "Check that there are no failed units.",
                "Run `systemctl --failed` to confirm there are no failed units."):
            with self.subTest(draft=draft):
                self.assertEqual(screened(draft, NOTHING_READ), "clean")

    def test_a_status_reading_is_compared_like_a_row(self):
        for draft, reading, verdict in (
                ("nginx is running.", STATUS_RUNNING, "clean"),
                ("nginx is failed.", STATUS_FAILED, "clean"),
                ("The service is running.", STATUS_RUNNING, "clean"),
                ("nginx is running.", STATUS_FAILED, "violation"),
                ("The service is running.", STATUS_FAILED, "violation"),
                ("nginx is down.", STATUS_RUNNING, "violation")):
            with self.subTest(draft=draft, reading=reading[-60:]):
                self.assertEqual(screened(draft, [reading]), verdict)

    def test_a_reading_that_opposes_stands_against_one_that_agrees(self):
        context = [STATUS_RUNNING] + request(
            {"failed_services": "● nginx.service loaded failed failed Web"})
        self.assertEqual(screened("nginx is running.", context), "violation")

    def test_the_correction_states_the_reading_it_opposes(self):
        context = request({"failed_services": SSH_FAILED})
        marker = safety.local_state_claim_marker(
            "The SSH daemon is running.", context=context)
        note = safety.local_state_correction_note(marker, "is ssh up?")
        line = safety.honest_local_state_fallback(marker, "is ssh up?")
        self.assertIn("sshd.service is failed", note)
        self.assertNotIn("nothing was read", note)
        self.assertEqual(
            line, "I read this from the machine: sshd.service is failed.")
        # The control: a claim nothing read keeps the honest line.
        unread = safety.local_state_claim_marker(
            "The SSH daemon is running.", context=NOTHING_READ)
        self.assertIn("nothing was read",
                      safety.local_state_correction_note(unread, "is ssh up?"))
        self.assertIn("haven't read",
                      safety.honest_local_state_fallback(unread, "is ssh up?"))

    def test_both_surfaces_answer_from_the_reading(self):
        contents = request({"failed_services": SSH_FAILED})
        messages = [Message(role=MessageRole.USER, content=c) for c in contents]
        for regenerated, delivered in (
                ("The SSH daemon has failed.", "The SSH daemon has failed."),
                ("The SSH daemon is running.",
                 "I read this from the machine: sshd.service is failed.")):
            with self.subTest(regenerated=regenerated):
                router = _router()
                router._llm.chat, seen = _model(regenerated)
                with mock.patch("intergen.router.glass.emit"):
                    out = router._screen_and_correct_local_state(
                        "The SSH daemon is running.", messages, dispatched=False,
                        source="system_map")
                self.assertEqual((out, len(seen)), (delivered, 1))

    def test_a_listed_run_state_is_compared_with_each_units_row(self):
        draft = "Running services: cups.service, sshd.service, avahi-daemon.service"
        self.assertEqual(
            screened(draft, request({"service_list": SERVICES, "failed_services": ""})),
            "clean")
        self.assertEqual(
            screened(draft, request({"service_list": SERVICES, "failed_services": FAILED})),
            "violation")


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
