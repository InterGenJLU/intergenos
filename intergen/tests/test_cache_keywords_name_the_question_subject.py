# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Cache keywords name a machine reading, never a substring of another ask."""

import time
import unittest

from intergen.state_cache import CachedValue, StateCache, _QUERY_TO_CACHE


CASES = (
    ("how long", "How long does a 2 GB download take?", None),
    ("how long", "How long has this machine been up?", "uptime"),
    ("how long", "How long since the last boot?", "uptime"),
    ("how long", "How long has it been running?", "uptime"),
    ("free", "Which museums are free on Sundays?", None),
    ("free", "free", "memory_usage"),
    ("free", "free -h", "memory_usage"),
    ("free", "How much free memory do I have?", "memory_usage"),
    ("full", "When is the next full moon?", None),
    ("full", "Is my disk full?", "disk_usage"),
    ("full", "How full is my storage?", "disk_usage"),
    ("df", "What is in this PDF?", None),
    ("df", "df", "disk_usage"),
    ("df", "df -h", "disk_usage"),
    ("df", "Show me the df output", "disk_usage"),
    ("load", "How fast is this download?", None),
    ("load", "What is the load capacity of a bicycle?", None),
    ("load", "load", "load_average"),
    ("load", "What is my system load?", "load_average"),
    ("load", "How high is my load?", "load_average"),
    ("space", "What happens in outer space?", None),
    ("space", "space", "disk_usage"),
    ("space", "How much space do I have?", "disk_usage"),
    ("space", "How much space is left?", "disk_usage"),
    ("ram", "Which program reads images?", None),
    ("ram", "ram", "memory_usage"),
    ("ram", "How much RAM do I have?", "memory_usage"),
    ("ram", "Is my RAM okay?", "memory_usage"),
)


def cache():
    result = StateCache()
    for key in _QUERY_TO_CACHE:
        result._cache[key] = CachedValue(key, time.monotonic(), "(test)", 300.0)
    return result


class CacheQuestionSubjectTests(unittest.TestCase):
    def test_each_keyword_and_its_carrier_question(self):
        subject_cache = cache()
        for keyword, question, expected in CASES:
            with self.subTest(keyword=keyword, question=question):
                self.assertEqual(subject_cache.lookup_for_query(question), expected)
                self.assertEqual(subject_cache.matches_state_keyword(question),
                                 expected is not None)

    def test_a_cold_cache_keeps_the_same_subject_verdict(self):
        cold = StateCache()
        for keyword, question, expected in CASES:
            with self.subTest(keyword=keyword, question=question):
                self.assertIsNone(cold.lookup_for_query(question))
                self.assertEqual(cold.matches_state_keyword(question), expected is not None)


if __name__ == "__main__":
    unittest.main()
