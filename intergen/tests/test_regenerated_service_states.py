# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An answer to a service-status question keeps every supported state."""

import unittest
from intergen.tests.test_truth_screens import _router, _turn


STATES = (
    "active", "reloading", "inactive", "failed", "activating", "deactivating",
    "maintenance", "refreshing", "dead", "exited", "running", "stopped",
    "enabled", "disabled", "on", "off", "up", "down", "operational", "online",
    "offline", "working", "responding", "unresponsive", "unavailable",
    "crashing", "exposed", "reachable", "unreachable", "accessible",
    "inaccessible", "listening", "reached", "accessed",
)


class RegeneratedServiceStates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.router = _router()

    def test_every_service_state_answers_a_status_question(self):
        for question in ("What is the current status of the SSH daemon?",
                         "Is SSH running?", "check sshd immediately"):
            for state in STATES:
                with self.subTest(question=question, state=state):
                    self.assertTrue(self.router._regeneration_answers_request(
                        "The SSH daemon is " + state + ".", _turn(user=question)))

    def test_failed_can_be_reported_in_the_past_tense(self):
        self.assertTrue(self.router._regeneration_answers_request(
            "The SSH daemon has failed.",
            _turn(user="What is the current status of the SSH daemon?")))

    def test_another_service_does_not_answer_the_question(self):
        for state in STATES:
            with self.subTest(state=state):
                self.assertFalse(self.router._regeneration_answers_request(
                    "The nginx.service is " + state + ".", _turn(user="Is SSH running?")))
