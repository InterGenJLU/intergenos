# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Normalization and decomposition retain a typed operand's exact text."""
from types import SimpleNamespace

from intergen.decomposer import (
    command_before_purpose, detect_compound, split_compound, typed_run_command)
from intergen.request_frames import request_phrase
from intergen.router import RouteResult, _without_courtesy
from intergen.semantic import SemanticMatcher
from intergen.tests.test_a_typed_command_reaches_the_run_grammar import TypedCommandCase


OPERANDS = (
    '"x to check time"', "'x and then run printf marker'",
    '"x then run printf marker', "'x, run printf marker",
    '" please', "' for me", '"x!?', "'x  ", '"dont  ',
    '"x   y"', "'x\ty'", '"x dont y"', "'x hostnam y'",
    '"x\ny"', "'x\ny", '"x\nto check time"', "'x\nto check time",
    '"x contents of /tmp/source-example to /tmp/destination-example suffix"',
)


class QuotedOperandsReachEveryDispatchPath(TypedCommandCase):
    def test_normalization_keeps_the_operand(self):
        for operand in OPERANDS:
            for lead in ('', 'please '):
                with self.subTest(operand=operand, lead=lead):
                    expected = 'run echo ' + operand
                    self.assertEqual(SemanticMatcher._normalize_input(lead + expected),
                                     expected)
                    self.assertEqual(request_phrase(lead + expected), expected)
                    self.assertEqual(_without_courtesy(expected), expected)
                    self.assertEqual(command_before_purpose('echo ' + operand),
                                     'echo ' + operand)

    def test_the_splitter_keeps_inner_connectors_and_outer_commands(self):
        for operand in OPERANDS:
            request = 'run echo ' + operand
            with self.subTest(operand=operand):
                self.assertFalse(detect_compound(request))
                self.assertEqual(split_compound(request), [request])
                self.assertEqual(split_compound('run printf marker and then ' + request),
                                 ['run printf marker', request])

    def test_each_dispatch_path_receives_the_exact_command(self):
        for operand in OPERANDS:
            for path in ('direct', 'compound', 'semantic'):
                with self.subTest(operand=operand, path=path):
                    instance = self._router()
                    request = 'run echo ' + operand
                    expected = [('run_command', {'command': 'echo ' + operand})]
                    if path == 'compound':
                        request = 'run printf marker and then ' + request
                        expected.insert(0, ('run_command', {'command': 'printf marker'}))
                    if path == 'semantic':
                        instance._try_keyword_match = lambda *a, **k: RouteResult(handled=False)
                        instance._semantic._match_embeddings = lambda q: SimpleNamespace(
                            intent_id='run_command', tool_name='run_command', score=0.99)
                    self._turn(instance, request)
                    self.assertEqual(self.dispatched, expected)

    def test_normalization_still_repairs_an_ordinary_question(self):
        self.assertEqual(SemanticMatcher._normalize_input('whats   my hostnam'),
                         "what's my hostname")
        self.assertEqual(SemanticMatcher._normalize_input('please check memroy for me'),
                         'check memory')

    def test_only_an_external_boundary_ends_the_run_clause(self):
        self.assertIsNone(typed_run_command('run echo "x to check time" to check disk space'))
        self.assertEqual(split_compound('run echo "x" and then run printf marker'),
                         ['run echo "x"', 'run printf marker'])

    def test_copy_requests_and_escaped_quotes_keep_their_meaning(self):
        instance = self._router()
        self.assertEqual(instance._extract_copy_command('copy /tmp/example-a to /tmp/example-b'),
                         'cp /tmp/example-a /tmp/example-b')
        request = r'run echo "x \" and then y"'
        self.assertEqual(split_compound(request), [request])
        self.assertEqual(instance._build_arguments('run_command', request),
                         {'command': request[4:]})

    def test_a_newline_is_literal_only_inside_an_operand(self):
        instance = self._router()
        self.assertEqual(instance._build_arguments('run_command', 'run echo x\ny'),
                         {'command': 'echo x'})
        self.assertEqual(split_compound('run echo "x\ny" to check disk space'),
                         ['run echo "x\ny"', 'check disk space'])
        self.assertTrue(detect_compound('run echo "x\ny" to check disk space'))

    def test_a_command_word_in_other_quoted_content_is_not_an_introducer(self):
        for content in ('run echo text', 'x run echo text'):
            request = 'please write "' + content + '" to /tmp/example please'
            self.assertEqual(request_phrase(request),
                             'write "' + content + '" to /tmp/example')
        self.assertEqual(request_phrase("I'd like you to run echo 'x please'"),
                         "run echo 'x please'")

