# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The assistant says the system is built from source, never entirely from source.

THE DEFECT, read on the tree in intergen/router.py: _try_self_awareness answered "what os is this" and its other
phrasings with "a Linux distribution built entirely from source", and the delivered-clauses corpus the delivery chain
is tested on (intergen/tests/delivered_clauses.json) carried the sentence. The default install's Go toolchain is
upstream's binary distribution (packages/core/go), and other recipes ship a binary input (firmware, microcode, the
shim) or take one at build only, so the word "entirely" is false.

THE RULE these cases hold: the answer says "built from source", through route() on both floors; no text under
intergen/ (every string of its modules outside the tests, and every data file it ships) and no text of the corpus says
the system is built entirely, fully, wholly, purely, completely, only or 100 percent from source. The pattern's
control: it finds the sentence as the tree said it, and passes the wording that replaces it.
"""
from __future__ import annotations

import ast
import json
import re
import unittest
from pathlib import Path

from intergen.tests.test_privacy_answer_from_the_machine import _routed

PACKAGE = Path(__file__).resolve().parents[1]
CORPUS = PACKAGE / "tests" / "delivered_clauses.json"
WORDING = "built from source"
THE_CLAIM = re.compile(
    r"\b(?:entirely|fully|wholly|purely|completely|only|100\s*(?:%|percent))\s+(?:built\s+|compiled\s+)?"
    r"from[\s-]source\b|\bfrom[\s-]source\s+(?:entirely|only|alone)\b",
    re.IGNORECASE)
# The phrasings that reach the identity answer (by a run on the tree; "what operating system is this?" reaches the
# how-to answer, which says "a from-source Linux distribution" and is read by the census below).
ASKS = ("What operating system are you part of?", "what os is this", "what os are you")
DATA_SUFFIXES = (".json", ".jsonl", ".md", ".txt", ".tsv", ".grammar", ".js", ".css", ".svg", ".service")


def _module_strings(path: Path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.lineno, node.value


def _shipped_texts():
    """(file, line, text) of every string of every module under intergen/ outside its tests, and every line of every
    data file under it."""
    for path in sorted(PACKAGE.rglob("*")):
        rel = path.relative_to(PACKAGE)
        if not path.is_file() or rel.parts[0] == "tests" or "__pycache__" in rel.parts:
            continue
        if path.suffix == ".py":
            for line, text in _module_strings(path):
                yield str(rel), line, text
        elif path.suffix in DATA_SUFFIXES:
            for line, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                yield str(rel), line, text


class TheSystemAnswerSaysBuiltFromSource(unittest.TestCase):

    def test_the_pattern_finds_the_sentence_the_tree_said_and_passes_its_replacement(self):
        said = "This system runs InterGenOS — a Linux distribution built entirely from source."
        self.assertIsNotNone(THE_CLAIM.search(said))
        self.assertIsNone(THE_CLAIM.search(said.replace("built entirely from source", WORDING)))
        self.assertIsNone(THE_CLAIM.search("This is **InterGenOS**, a from-source Linux distribution."))

    def test_the_answer_says_built_from_source_on_both_floors(self):
        for locked in (True, False):
            for ask in ASKS:
                with self.subTest(locked=locked, ask=ask):
                    res = _routed(locked=locked).route(ask)
                    self.assertEqual(res.source, "identity")
                    self.assertIn("InterGenOS", res.text)
                    self.assertIn(WORDING, res.text)
                    self.assertIsNone(THE_CLAIM.search(res.text), res.text)

    def test_no_text_of_the_corpus_makes_the_claim(self):
        texts = json.loads(CORPUS.read_text(encoding="utf-8"))["texts"]
        self.assertTrue(texts)
        self.assertEqual([e["text"] for e in texts if THE_CLAIM.search(e["text"])], [])

    def test_no_text_intergen_ships_makes_the_claim(self):
        read = list(_shipped_texts())
        self.assertTrue(any(f == "router.py" for f, _, _ in read), "the census read no module")
        self.assertTrue(any(f.startswith("data") for f, _, _ in read), "the census read no data file")
        self.assertEqual([(f, line) for f, line, text in read if THE_CLAIM.search(text)], [])
