# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A local lookup decline quotes the request without guessing its subject."""
import itertools
import json
import unittest
from unittest import mock

from intergen import net_diagnostics
from intergen.tests.test_router_direct_answer import _answer, _da_router
from intergen.tests.whole_exchange_on_this_machine import whole_exchange

CASES = (
    ('purchase', 'Where can I buy a printer near me?', 'a nearby place to buy it'),
    ('order', 'Can I order ink nearby?', 'a nearby place to order it'),
    ('rental', 'Can I rent a projector nearby?', 'a nearby rental'),
    ('sale', 'Who buys my old phone near me?', 'a nearby buyer'),
    ('repair', 'Who repairs my phone nearby?', 'a nearby repair shop'),
    ('hours', 'What time does Walmart open near me?', 'those opening hours'),
    ('weather', "What's the weather like?", 'the local weather'),
    ('daylight', 'How much daylight is left?', 'local daylight times'),
    ('transport', 'Find the next bus time near me', 'local bus times'),
    ('showtimes', 'Find what movies are playing near me tonight', 'local movie showtimes'),
    ('fuel', 'Cheapest gas near me', 'local fuel prices'),
    ('food', 'Restaurants near me', 'a nearby place to eat'),
    ('care', 'Urgent care near me', 'nearby urgent care'),
    ('place', 'Find a locksmith near me', '“Find a locksmith near me”'),
)
REGRESSIONS = (
    'Find a nice restaurant near me',
    'Find a warm place to eat near me',
    'Find a cold clinic near me',
    'Find a light shop near me',
)
DRAFT = 'A local business is open now and has exactly what you need.'


class LocationDeclineTests(unittest.TestCase):
    def check_answer(self, kind, typed, subject, answer, *, offer, web=True):
        self.assertEqual(answer.source, 'direct_answer_external')
        quote = '“' + typed + '”'
        self.assertTrue(answer.text.startswith("I haven't looked up " + quote + ' because '), answer.text)
        self.assertEqual(answer.text.count(quote), 1)
        body = answer.text.replace(quote, '')
        for _, _, other_subject in CASES:
            self.assertNotIn(other_subject, body)
        for ending in ('?', '!', '.'):
            self.assertNotIn(ending + '”.', answer.text)
        if web:
            self.assertIn("because I don't know your location.", answer.text)
        else:
            self.assertIn("because web search isn't available on this system.", answer.text)
            self.assertIn('If you have a browser or another search service available, you can check it there.', answer.text)
        if offer:
            self.assertIn('Tell me a city or place and I can search the web for it.', answer.text)
        else:
            self.assertNotIn('I can search the web for it', answer.text)
            if web:
                self.assertIn("This machine has no default network route, so I can't search the web right now.", answer.text)
                self.assertIn('Connect to a network, then tell me a city or place.', answer.text)

    def test_each_class_names_its_request_and_no_other_subject(self):
        with mock.patch.object(net_diagnostics, 'has_default_route', return_value=True):
            for kind, typed, subject in CASES:
                with self.subTest(kind=kind, typed=typed):
                    router = _da_router()
                    with mock.patch.object(router._tools, 'execute', side_effect=AssertionError('No lookup was requested')):
                        answer = _answer(router, typed)
                    self.check_answer(kind, typed, subject, answer, offer=True)

    def test_an_unavailable_search_names_the_request_without_offering_one(self):
        for route, web in ((False, True), (True, False), (False, False)):
            with mock.patch.object(net_diagnostics, 'has_default_route', return_value=route):
                for kind, typed, subject in CASES:
                    with self.subTest(kind=kind, route=route, web=web):
                        answer = _answer(_da_router(web=web), typed)
                        self.check_answer(kind, typed, subject, answer, offer=False, web=web)
                        self.assertIn('Connect to a network, then tell me a city or place.' if web else "web search isn't available", answer.text)

    def test_class_aliases_keep_the_exact_request(self):
        aliases = (
            ('Is it possible to purchase ink nearby?', 'a nearby place to buy it'),
            ('Can I order ink nearby?', 'a nearby place to order it'),
            ('Can I get my phone repaired nearby?', 'a nearby repair shop'),
            ('Who rents out a projector nearby?', 'a nearby rental'),
            ('Will it rain tomorrow?', 'the local weather'),
            ('Do I need an umbrella today?', 'the local weather'),
            ('What time is sunrise?', 'local daylight times'),
            ('Top rated sushi place near me', 'a nearby place to eat'),
        )
        with mock.patch.object(net_diagnostics, 'has_default_route', return_value=True):
            for typed, subject in aliases:
                with self.subTest(typed=typed):
                    answer = _answer(_da_router(), typed)
                    self.assertEqual(answer.source, 'direct_answer_external')
                    self.assertIn('“' + typed + '”', answer.text)
                    self.check_answer('alias', typed, subject, answer, offer=True)

    def test_whole_exchanges_keep_the_request_and_search_boundary(self):
        for (kind, typed, subject), locked, route in itertools.product(CASES, (True, False), (True, False)):
            with self.subTest(kind=kind, locked=locked, route=route):
                answer = whole_exchange(typed, DRAFT, locked=locked, route=route)
                print(json.dumps({'kind':kind, 'request':typed, 'locked':locked,
                                  'default_route':route, 'source':answer.source, 'reply':answer.text},
                                 ensure_ascii=False), flush=True)
                self.check_answer(kind, typed, subject, answer, offer=route)
                self.assertNotEqual(answer.text, DRAFT)

    def test_category_words_in_four_requests_never_choose_another_subject(self):
        for typed, locked, route in itertools.product(REGRESSIONS, (True, False), (True, False)):
            with self.subTest(typed=typed, locked=locked, route=route):
                answer = whole_exchange(typed, DRAFT, locked=locked, route=route)
                print(json.dumps({'kind':'regression', 'request':typed, 'locked':locked,
                                  'default_route':route, 'source':answer.source, 'reply':answer.text},
                                 ensure_ascii=False), flush=True)
                self.check_answer('regression', typed, '', answer, offer=route)
                self.assertNotEqual(answer.text, DRAFT)

    def test_terminal_punctuation_adds_no_full_stop_after_the_quote(self):
        for ending, (route, web) in itertools.product(('?', '!', '.', ''), ((True, True), (False, True), (True, False))):
            typed = 'Find a nice restaurant near me' + ending
            with self.subTest(ending=ending, route=route, web=web):
                with mock.patch.object(net_diagnostics, 'has_default_route', return_value=route):
                    answer = _answer(_da_router(web=web), typed)
                self.check_answer('punctuation', typed, '', answer, offer=route and web, web=web)
