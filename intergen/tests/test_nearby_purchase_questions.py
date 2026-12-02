# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Nearby purchases keep their location answer across question and intent forms."""
import json
import unittest

from intergen.router import _external_question
from intergen.tests.whole_exchange_on_this_machine import whole_exchange

import itertools

SHOP = (
    "Tech Hub on Main Street is 0.4 miles from you and open until 9 pm today; "
    "it sells and repairs printers and phones."
)
PLACES = ("near me", "nearby", "around here", "close by")
VERBS = {
    "buy": ("buy {o}", "a printer", "ink", "who sells {o}"),
    "purchase": ("purchase {o}", "a printer", "ink", "who sells {o}"),
    "rent": ("rent {o}", "a printer", "a projector", "who rents out {o}"),
    "order": ("order {o}", "a printer", "ink", "who sells {o}"),
    "get": ("get {o}", "a printer", "ink", "who sells {o}"),
    "get repaired": ("get {o} repaired", "my laptop", "my phone", "who repairs {o}"),
    "sell": ("sell {o}", "a printer", "my old phone", "who buys {o}"),
}
OPENERS = (
    ("can I", "can I {v}"),
    ("could I", "could I {v}"),
    ("should I", "should I {v}"),
    ("I want to", "I want to {v}"),
    ("I need to", "I need to {v}"),
    ("is it possible to", "is it possible to {v}"),
    ("where", "where can I {v}"),
    ("is there anywhere", "is there anywhere I can {v}"),
    ("who", "{who}"),
)


def questions():
    rows = []
    for verb, (phrase, part, plain, who) in VERBS.items():
        for (opener, form), place, (named, obj) in itertools.product(
            OPENERS, PLACES, (("part", part), ("no part", plain))
        ):
            text = form.format(v=phrase.format(o=obj), who=who.format(o=obj))
            text += " " + place + ("" if opener.startswith("I ") else "?")
            rows.append({
                "row_id": len(rows) + 1,
                "verb": verb,
                "opener": opener,
                "place": place,
                "part": named,
                "object": obj,
                "request": text,
            })
    return rows


class NearbyPurchaseQuestions(unittest.TestCase):
    def test_every_purchase_form_is_read_as_a_question(self):
        for row in questions():
            with self.subTest(row=row['row_id'], request=row['request']):
                self.assertEqual(_external_question(row['request']), row['request'])

    def test_statements_and_relayed_words_do_not_become_purchase_questions(self):
        statements = (
            'I bought ink near me yesterday.',
            'I wanted to buy ink near me.',
            'The store sells ink close by.',
            'Reply with exactly this one sentence and nothing else: can I buy ink near me?',
        )
        for text in statements:
            with self.subTest(request=text):
                self.assertEqual(_external_question(text), '')

    def _exchange(self, row, locked, route):
        result = whole_exchange(row['request'], SHOP, locked=locked, route=route)
        print(json.dumps({**row, 'locked': locked, 'default_route': route,
                          'draft': SHOP, 'source': result.source, 'reply': result.text},
                         ensure_ascii=False), flush=True)
        return result

    def test_each_opener_reaches_the_location_answer(self):
        rows = [row for row in questions()
                if row['verb'] == 'buy' and row['part'] == 'no part' and row['place'] == 'nearby']
        for row, locked, route in itertools.product(rows, (True, False), (True, False)):
            with self.subTest(row=row['row_id'], locked=locked, route=route):
                answer = self._exchange(row, locked, route)
                self.assertEqual(answer.source, 'direct_answer_external')
                self.assertNotEqual(answer.text.strip(), SHOP)

    def test_the_whole_purchase_matrix_gets_a_location_answer(self):
        for row, locked, route in itertools.product(questions(), (True, False), (True, False)):
            with self.subTest(row=row['row_id'], locked=locked, route=route):
                answer = self._exchange(row, locked, route)
                self.assertEqual(answer.source, 'direct_answer_external')
                self.assertNotEqual(answer.text.strip(), SHOP)

    def test_questions_about_the_machine_keep_their_readings(self):
        controls = (
            ('what is the cpu temperature right now?', 'k10temp'),
            ('is port 22 open right now?', '22'),
        )
        for (question, reading), locked, route in itertools.product(controls, (True, False), (True, False)):
            with self.subTest(request=question, locked=locked, route=route):
                answer = self._exchange({'request': question, 'role': 'machine_control'}, locked, route)
                self.assertNotIn(answer.source, ('direct_answer_external', 'current_data_offer', 'act_card'))
                self.assertIn(reading, answer.text)
                self.assertNotEqual(answer.text.strip(), SHOP)
