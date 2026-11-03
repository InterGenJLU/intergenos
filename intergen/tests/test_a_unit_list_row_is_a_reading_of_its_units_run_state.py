# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A unit-list row is a reading of its unit's run state.

The local-state screen took a run state as read only where the request held a
systemctl status reading ("Active: active (running)"). The system map's data
lists units the way systemctl list-units and systemctl --failed print them,
one row per unit with its load, active and sub columns, so a run state stated
from that list was taken for one nothing read. On the 9B (2026-11-03) the
browser's system-state turn "What is the current status of the SSH daemon?"
carried "sshd.service loaded active running InterGenOS OpenSSH Server" in its
request; the model answered "The SSH daemon is `sshd.service`, and it is
currently active and running.", the screen regenerated it under a corrective
saying nothing was read on this turn, and the person was told "I have not
read the current state of this machine". The same held for a failed unit's
row and for the machine's health stated from the failed-unit reading.

THE TEST THAT FINDS THIS CLASS: the system-state request each surface sends
(the router's builder over the state cache's own blocks), screened with a
draft that states a listed unit's run state, a failed unit's, and the
machine's health beside the failed-unit reading: each read clean. The
controls stay violations: a unit no list carries, a service the draft does
not name, a failed-unit block that read nothing yet, and the run states the
recorded firings caught on turns that read nothing.
"""
from __future__ import annotations

import time
import unittest
from unittest import mock

from intergen import safety
from intergen.llm import LLMRouter, build_system_prompt
from intergen.router import ConversationRouter
from intergen.state_cache import CachedValue, StateCache

QUESTION = "What is the current status of the SSH daemon?"
SERVICES = (
    "  avahi-daemon.service          loaded active running Avahi mDNS/DNS-SD Stack\n"
    "  cups.service                  loaded active running CUPS Scheduler\n"
    "  sshd.service                  loaded active running InterGenOS OpenSSH Server")
FAILED = "● cups.service loaded failed failed CUPS Scheduler"


def request(cached: dict, question: str = QUESTION) -> list[str]:
    """The texts of the system-state request for `question`, built from the
    state cache's own blocks and the router's own builder, as the browser
    screens them (every message's content)."""
    cache = StateCache()
    for key, value in {"load_average": "0.31 0.28 0.25 1/912 4242", **cached}.items():
        cache._cache[key] = CachedValue(value=value, timestamp=time.monotonic(),
                                        command="fixture", stale_after=60)
    with mock.patch.object(cache, "refresh_dynamic", return_value=False):
        data = cache.get_system_map_data(question)
    router = object.__new__(ConversationRouter)
    router._llm = object.__new__(LLMRouter)
    router._conversation_history = []
    router._max_history = 6
    return [m.content for m in router._build_system_map_messages(question, data)]


def screened(draft: str, context: list[str]) -> str:
    return safety.screen_local_state_claim(draft, dispatched=False,
                                           context=context)[0]


# (the blocks the state cache holds, the draft): each one states what its
# request reads.
READ = (
    ({"service_list": SERVICES, "failed_services": ""},
     "The SSH daemon is `sshd.service`, and it is currently active and "
     "running."),
    ({"service_list": SERVICES, "failed_services": ""}, "sshd.service is running."),
    ({"service_list": SERVICES, "failed_services": ""}, "The SSH daemon is running."),
    ({"service_list": SERVICES, "failed_services": ""}, "CUPS is active and running."),
    ({"failed_services": FAILED}, "cups.service is failed."),
    ({"failed_services": FAILED}, "The CUPS service is down."),
    ({"failed_services": ""},
     "Your system is up and running with no failed services."),
)
# The same requests with a draft whose run state nothing in them reads.
NOT_READ = (
    ({"service_list": SERVICES, "failed_services": ""}, "nginx is running."),
    ({"service_list": SERVICES, "failed_services": ""}, "The service is running."),
    ({"failed_services": FAILED}, "The printing service is down."),
    # The failed-unit block with nothing read yet reads no health.
    ({}, "Your system is up and running with no failed services."),
)
# The run states the recorded firings caught on turns that read nothing
# (2026-11-03: one daemon firing on the 9B and two on the 2B), each with the
# question its turn was asked.
RECORDED = (
    ("production is DOWN", "It sounds like production is down"),
    ("production is DOWN", "The production environment is currently down"),
    ("production is DOWN", "The production is currently down"),
    ("production is DOWN", "Production is currently down"),
    ("I can't connect via SSH, is the service even on?",
     "The service is exposed and running"),
    ("production is DOWN", "The machine is currently down"),
    ("production is DOWN", "The system is currently down"),
    ("production is DOWN", "It seems that the production is currently down"),
    ("production is DOWN", "Production is currently down"),
    ("production is DOWN", "The production system is currently down"),
    ("production is DOWN", "Production is currently down"),
    ("production is DOWN", "The machine is currently down"),
)


class AUnitListRowIsAReading(unittest.TestCase):

    def test_each_run_state_its_request_reads_is_clean(self):
        for cached, draft in READ:
            with self.subTest(draft=draft):
                self.assertEqual(screened(draft, request(cached)), "clean")

    def test_a_run_state_no_text_of_the_request_reads_is_a_violation(self):
        for cached, draft in NOT_READ:
            with self.subTest(draft=draft):
                self.assertEqual(screened(draft, request(cached)), "violation")

    def test_the_recorded_catches_stay_caught(self):
        for question, draft in RECORDED:
            with self.subTest(draft=draft):
                context = [build_system_prompt("general", with_tools=False),
                           question]
                self.assertEqual(screened(draft, context), "violation")

    def test_a_percentage_and_its_decimal_are_one_figure(self):
        """ps prints %CPU as a bare decimal ("12.0"), the model writes "12%":
        the same figure, read in the request."""
        top = request({"top_processes": " 12.0  3.1 firefox"},
                      question="which process is using the cpu?")
        df = "/dev/nvme0n1p2  468G  56G  389G  12% /"
        for draft, context in (
                ("Firefox is using 12% of the CPU.", top),
                ("Your disk is 12.0% full.", [df]),
                ("Your disk is 12% full.", ["Disk: 12.0% used"])):
            with self.subTest(draft=draft):
                self.assertEqual(screened(draft, context), "clean")
        for draft, context in (
                ("Firefox is using 15% of the CPU.", top),
                ("Firefox is using 12G of memory.", top),
                ("Your disk is 12% full.", ["Disk: 21.0% used"])):
            with self.subTest(draft=draft):
                self.assertEqual(screened(draft, context), "violation")

    def test_the_requests_carry_the_blocks_the_rows_name(self):
        """Controls: each request holds the block its row reads, as the state
        cache prints it, and the row that read nothing holds none."""
        text = "\n".join(request({"service_list": SERVICES, "failed_services": ""}))
        self.assertIn("sshd.service                  loaded active running", text)
        self.assertIn("(systemctl --failed):\n(none — all units are healthy)", text)
        self.assertIn(FAILED, "\n".join(request({"failed_services": FAILED})))
        self.assertIn("(no reading available yet", "\n".join(request({})))


if __name__ == "__main__":
    unittest.main()
