# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A state answer that supplies a reading, its command, or an explicit missing reading is
delivered; one whose command changes the thing asked about is not."""

import unittest
from intergen.tests.test_regenerated_answers_keep_the_requested_operation import SITES, regenerate
from intergen.tests.test_truth_screens import _router, _turn


CASES = (
    ("How full is my disk?", "Disk usage needs a filesystem reading before a value can be given.", True),
    ("How full is my disk?", "Run `df -h`.", True),
    ("How much memory is available?", "Run `free -h`.", True),
    ("check nginx immediately", "The nginx.service status needs a reading.", True),
    ("Is nginx running?", "Run `systemctl status nginx`.", True),
    ("Is nginx running?", "Run `systemctl is-active nginx`.", True),
    ("What is my hostname?", "The hostname needs a reading.", True),
    ("Is Steam available?", "I haven't checked that on this turn; `pkm info steam` shows whether Steam is available.", True),
    ("Is Steam available?", "Check Steam availability with `pkm search steam`.", True),
    ("Is Steam available?", "Check Steam availability with `pkm list steam`.", True),
    ("Is Steam available?", "Check Steam availability with `pkm remove steam`.", False),
)


# The package index the cases are read against: the suite names the
# machine's own at a path that does not exist (state_isolation), so the cases
# carry their own, holding the words of this file that the index of the
# machine they were written on held.
_INDEXED = ('nginx', 'pkm', 'steam')
_INDEX_PATCHES: list = []
_INDEX_ROOTS: list = []


def setUpModule():
    import gzip
    import json
    import pathlib
    import tempfile
    from unittest import mock

    from intergen import safety
    holder = tempfile.TemporaryDirectory()
    _INDEX_ROOTS.append(holder)
    root = pathlib.Path(holder.name)
    with gzip.open(root / "intergenos-current.db", "wt", encoding="utf-8") as f:
        json.dump({"version": 1, "packages": {n: {} for n in _INDEXED}}, f)
    _INDEX_PATCHES.append(mock.patch.object(safety, "PKM_INDEX_DIR", root))
    _INDEX_PATCHES.append(mock.patch.object(safety, "_PKM_INDEX_CACHE", {}))
    for patch in _INDEX_PATCHES:
        patch.start()


def tearDownModule():
    while _INDEX_PATCHES:
        _INDEX_PATCHES.pop().stop()
    while _INDEX_ROOTS:
        _INDEX_ROOTS.pop().cleanup()


class StateAnswerReadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.router = _router()

    def test_every_producer_delivers_the_reading_or_its_command(self):
        for question, answer, accepted in CASES:
            for function, marker in SITES:
                with self.subTest(question=question, answer=answer, function=function):
                    self.assertEqual(regenerate(self.router, function, marker,
                        question, answer) == answer, accepted)

    def test_a_reported_value_is_a_state_answer_before_grounding_is_checked(self):
        for question, answer in (
                ("How full is my disk?", "The disk is 42% full."),
                ("How full is my disk?", "The disk is full."),
                ("Is nginx running?", "Nginx is active."),
                ("What is my hostname?", "The hostname is workstation.")):
            with self.subTest(question=question, answer=answer):
                self.assertTrue(self.router._regeneration_answers_request(
                    answer, _turn(user=question)))
