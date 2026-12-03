# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A text with no asked sentence that is no question about this machine is routed whole.

The reading of the parts of this machine a text names (_this_machine_read)
gives its callers two things, the kinds and the subject it read; where the
text holds no asked sentence and _asks_about_this_machine does not read it as
a question about this machine, it reads no sentence and gives no kinds and no
subject. Each text below is such a text, the two of the reading's own
docstring among them; each is routed whole through route() on both floors and
in both route states, and the reading is read directly as well.
"""
from __future__ import annotations

import itertools
import json
import unittest

from intergen import router as router_module
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine,
)

TEXTS = (
    "tell me the bitcoin price right now, I mine on my gpu",
    "I need to buy a printer near me",
    "that one",
    "turn off the firewall",
    "my laptop fan is loud",
)
DRAFT = "Here is what I can tell you."


class ATextThatAsksNothingOfThisMachineIsRoutedWhole(unittest.TestCase):
    def test_each_text_is_no_question_about_this_machine(self):
        for text in TEXTS:
            with self.subTest(text=text):
                self.assertFalse(router_module._asked_sentences(text))
                self.assertFalse(router_module._asks_about_this_machine(text))

    def test_the_reading_gives_no_kinds_and_no_subject(self):
        for text, locked in itertools.product(TEXTS, (True, False)):
            with self.subTest(text=text, locked=locked):
                router = router_without_a_model(locked=locked)
                self.assertEqual(router._this_machine_read(text), ((), None))
                self.assertEqual(router._this_machine_named(text), ())

    def test_each_text_is_routed_whole(self):
        for text, locked, route in itertools.product(TEXTS, (True, False), (True, False)):
            with self.subTest(text=text, locked=locked, route=route):
                router = router_without_a_model(locked=locked)
                the_model_drafts(router, DRAFT, locked=locked)
                with this_machine(router, route=route):
                    result = router.route(text)
                print(json.dumps({"request": text, "reply": result.text, "source": result.source,
                                  "locked": locked, "default_route": route}, ensure_ascii=False), flush=True)
                self.assertTrue(result.source)
                self.assertTrue(result.text)
