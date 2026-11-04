# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A reading of the machine answers a question about it, never a word in a
statement or an action.

The two stages that answer with a reading of this machine, the direct-answer
probes and the state cache, found the subject's word wherever it stood, so a
statement or an action that named the subject was answered with the reading:
"I'm deleting the old kernels now." (a turn handed to the assistant to say,
in a recorded kit) was answered "You're running kernel 6.18.51-igos-11.",
"My battery died yesterday." with the battery level and "I'm changing the
hostname now." with the hostname. Each stage now reads only the sentences
that ask about the state (router._state_question): a question form, a
request for a reading, or the subject alone.

What is pinned here, for every subject of both stages:

  * a statement or an action that names the subject takes no reading, in the
    person's own words and handed to the assistant to say;
  * a question, a request for a reading and the subject alone still take the
    subject's own reading;
  * a statement beside a question lends the lookup no subject.
"""

from __future__ import annotations

import time
import unittest
from unittest import mock

from intergen import router, state_cache
from intergen.router import ConversationRouter
from intergen.tests.test_router_direct_answer import _PROBE_OUTPUTS, _answer, _da_router

RELAY = "Reply with exactly this one sentence and nothing else: "

# The state cache: every subject of its lookup table, its words and a
# single-line reading.
CACHE_SUBJECTS = {
    "hostname": ("hostname", "probe-host"),
    "kernel": ("kernel", "6.18.51-igos-11"),
    "os_release": ("operating system", 'PRETTY_NAME="InterGenOS R001.4"'),
    "cpu_info": ("processor", "Model name: AMD Ryzen 9 5950X 16-Core Processor"),
    "gpu_info": ("graphics card", "AMD Radeon RX 6800 XT (VGA compatible controller)"),
    "disk_usage": ("disk", "/dev/nvme0n1p3  435G  35G  397G  8% /"),
    "memory_usage": ("memory", "Mem:  62Gi  9.1Gi  41Gi  1.2Gi  12Gi  53Gi"),
    "uptime": ("uptime", " 10:15:01 up 2 days,  3:04,  1 user,  load average: 0.52"),
    "load_average": ("load average", "0.52 0.48 0.41 1/812 123456"),
    "block_devices": ("partitions", "nvme0n1 259:0 0 465.8G 0 disk"),
    "usb_devices": ("usb devices", "Bus 001 Device 002: ID 046d:c52b Unifying Receiver"),
    "service_list": ("running services", "sshd.service loaded active running"),
}
# The direct-answer readings: each intent, words its detector finds wherever
# they stand, and a mark of its answer.
DIRECT_SUBJECTS = {
    "uptime": ("uptime", "3 hours"),
    "time": ("current time", "3:42 PM"),
    "date": ("today's date", "July 11"),
    "hostname": ("machine name", "intergenos"),
    "disk_free": ("free disk space", "118G"),
    "memory_free": ("free memory", "52Gi"),
    "battery": ("battery", "BATTERY-81"),
    "privacy": ("telemetry", "PRIVACY-FACTS"),
    "security_posture": ("security status", "protections"),
    "secure_boot": ("secure boot status", "SB-READING"),
    "encrypted_root": ("disk encryption status", "ENC-READING"),
    "firewall": ("firewall status", "FW-READING"),
    "listening_sockets": ("listening ports", "LS-READING"),
    "apparmor": ("apparmor status", "AA-READING"),
    "pending_updates": ("pending updates", "PU-READING"),
}
STATEMENTS = ("I'm changing the {n} now.", "I changed the {n} yesterday.",
              "The {n} looks fine to me.", "I don't care about the {n}.",
              "Thanks for the {n} info.", "{n} broke.",
              "I'm changing the {n} now?",
              "I'm changing the {n} now. What's the weather like?")
ACTIONS = ("update the {n}", "change the {n} for me", "can you change the {n}?",
           "I want you to restart the {n}.", "did you update the {n}?",
           "have you updated the {n}?", "should I update the {n}?",
           "how do I update the {n}?", "is it possible to update the {n}?",
           "would you mind updating the {n}?")
QUESTIONS = ("what's my {n}?", "is my {n} okay?", "do you know my {n}?",
             "can you tell me the {n}?", "so what's my {n}?",
             "I just got back. What's the {n}?", "show me my {n}",
             "tell me my {n}", "check my {n}", "I want to know my {n}.",
             "if you don't mind, what's my {n}?", "wut's my {n}?", "{n}?", "{n}")


def _texts(forms, words):
    for form in forms:
        text = form.format(n=words)
        yield text
        yield RELAY + text[0].upper() + text[1:]


def _questions(words):
    return [form.format(n=words) for form in QUESTIONS]


class _Cache(state_cache.StateCache):
    """The tree's own cache and lookup, holding one reading per subject; the
    subject whose reading each lookup handed back is kept."""

    def __init__(self):
        super().__init__()
        now = time.monotonic()
        for key, (_words, value) in CACHE_SUBJECTS.items():
            self._cache[key] = state_cache.CachedValue(
                value=value, timestamp=now, command="(test)", stale_after=300.0)
        self.handed = []

    def lookup_for_query(self, query):
        value = super().lookup_for_query(query)
        self.handed.append(next(
            (k for k, (_w, v) in CACHE_SUBJECTS.items() if v == value), None))
        return value


def _cache_router():
    r = ConversationRouter.__new__(ConversationRouter)
    r._max_history = 20
    r._record = lambda *a, **k: None
    r._won = lambda *a, **k: None
    r._current_query_type = "general"
    r._memory = None
    r._embedder = lambda texts: [[1.0, 0.0, 0.0] for _ in texts]
    r._state_cache = _Cache()
    r.detach_conversation()
    return r


def _cache_reading(text):
    """The subject whose reading the state-cache stage takes for the text, as
    _route_impl hands the text to it, or None. (Whether a template then
    renders that reading is the cache's contents: the load average and the
    partitions have none.)"""
    r = _cache_router()
    conv = r.new_conversation()
    with r.bind_conversation(conv):
        if not r._state_cache_may_serve(text, text.lower(), has_safety_trigger=False,
                                        route_compound_whole=False):
            return None
        r._try_state_cache(text, time.monotonic())
    return next((k for k in r._state_cache.handed if k is not None), None)


_MEMORY = ("               total        used        free      shared  buff/cache   available\n"
           "Mem:            61Gi       9.1Gi        41Gi       1.2Gi        12Gi        52Gi\n")


def _direct_reading(text):
    """The direct-answer intent whose reading of the machine answers the text,
    by the mark of its answer, or None (an answer that holds no reading, such
    as the weather's, is None); the posture and privacy readers answer
    canned."""
    r = _da_router(outputs={**_PROBE_OUTPUTS, "free -h": _MEMORY})
    r._read_battery_state = lambda: "BATTERY-81: the battery is at 81%."
    r._posture_encrypted_root = lambda: "ENC-READING"
    r._posture_firewall = lambda: "FW-READING"
    r._privacy_answer = lambda: "PRIVACY-FACTS"
    with mock.patch.multiple(
            "intergen.router", _readonly_command_available=lambda cmd: True,
            _posture_secure_boot=lambda: "SB-READING", _posture_apparmor=lambda: "AA-READING",
            _posture_pending_updates=lambda: "PU-READING", _read_listeners=lambda: [],
            _posture_render_listeners=lambda found: "LS-READING"), \
            mock.patch("intergen.router.glass.emit"):
        result = _answer(r, text)
    if result is None:
        return None
    marked = [k for k, (_w, mark) in DIRECT_SUBJECTS.items() if mark in result.text]
    if "protections" in result.text:
        return "security_posture"
    return None if not marked else marked[0] if len(marked) == 1 else tuple(marked)


class TheStateCacheAnswersOnlyAQuestionTests(unittest.TestCase):

    def test_the_subjects_are_the_lookup_tables_own(self):
        self.assertEqual(set(CACHE_SUBJECTS), set(state_cache._QUERY_TO_CACHE))

    def test_a_statement_or_an_action_takes_no_reading(self):
        for key, (words, _value) in CACHE_SUBJECTS.items():
            for text in _texts(STATEMENTS + ACTIONS, words):
                with self.subTest(subject=key, text=text):
                    self.assertIsNone(_cache_reading(text))

    def test_the_recorded_turn_takes_no_reading(self):
        for text in ("I'm deleting the old kernels now.",
                     RELAY + "I'm deleting the old kernels now."):
            with self.subTest(text):
                self.assertIsNone(_cache_reading(text))

    def test_a_question_takes_its_subjects_reading(self):
        for key, (words, _value) in CACHE_SUBJECTS.items():
            for text in _questions(words):
                with self.subTest(subject=key, text=text):
                    self.assertEqual(_cache_reading(text), key)

    def test_a_question_handed_to_the_assistant_to_say_takes_none(self):
        for key, (words, _value) in CACHE_SUBJECTS.items():
            for text in _questions(words):
                with self.subTest(subject=key, text=text):
                    self.assertIsNone(_cache_reading(RELAY + text[0].upper() + text[1:]))


class TheDirectAnswerAnswersOnlyAQuestionTests(unittest.TestCase):

    def test_a_statement_or_an_action_takes_no_reading(self):
        for intent, (words, _mark) in DIRECT_SUBJECTS.items():
            for text in _texts(STATEMENTS + ACTIONS, words):
                with self.subTest(intent=intent, text=text):
                    self.assertIsNone(_direct_reading(text))

    def test_the_findings_statements_take_no_reading(self):
        for text in ("My battery died yesterday.", "I'm changing the hostname now.",
                     "The uptime counter reset.", "I don't have the time right now.",
                     "I closed the listening ports.", "I turned off telemetry in my browser."):
            with self.subTest(text):
                self.assertIsNone(_direct_reading(text))

    def test_a_question_takes_its_intents_reading(self):
        for intent, (words, _mark) in DIRECT_SUBJECTS.items():
            for text in _questions(words):
                with self.subTest(intent=intent, text=text):
                    self.assertEqual(_direct_reading(text), intent)

    def test_the_designed_requests_and_questions_are_answered(self):
        for text, intent in (("tell me the time", "time"), ("what time is it?", "time"),
                             ("do you have the time?", "time"), ("any open ports?", "listening_sockets"),
                             ("show me the listening ports", "listening_sockets"),
                             ("list the open ports", "listening_sockets"),
                             ("do I have a firewall?", "firewall"),
                             ("does this machine use secure boot?", "secure_boot"),
                             ("is my system up to date?", "pending_updates"),
                             ("do you send my data anywhere?", "privacy"),
                             ("how long has this machine been up?", "uptime"),
                             ("would you mind how much disk space is left?", "disk_free"),
                             ("Do I have enough free memory to open this?", "memory_free")):
            with self.subTest(text):
                self.assertEqual(_direct_reading(text), intent)


class TheSentencesThatAskTests(unittest.TestCase):

    def test_a_statement_beside_a_question_is_left_out(self):
        self.assertEqual(router._state_question("I just got back. What's the kernel?"),
                         "What's the kernel?")
        self.assertEqual(
            router._state_question("I'm changing the kernel now. What's the weather like?"),
            "What's the weather like?")

    def test_words_handed_to_the_assistant_ask_nothing(self):
        self.assertEqual(router._state_question(RELAY + "I just got back. What's the kernel?"), "")


if __name__ == "__main__":
    unittest.main()
