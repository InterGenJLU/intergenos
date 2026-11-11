# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The act list and the keyword tables read the same verbs, both ways.

The execution-claim screen builds its forms from intergen/tool_acts.py, and the
keyword tables lead a request with verbs of their own. They were two sources:
on a turn that ran nothing "I captured a screenshot.", "I created the file
/tmp/note.txt." and "I fetched the package gimp." read clean, because the
tables read capture, create and fetch and the act list held none of them (51
table verbs with no act for their tool, 2026-11-10). The tables' verbs are read
here from the code, as the enumeration of that finding read them: each keyword
intent's leading and read forms, and the first word of each base request the
leading-forms fixture measures (one row for each leading verb). Every one of
them must be an act of its tool in TOOL_ACTS or TABLE_ACTS; every act's verb
must be one a table of its tool reads, or be named in READ_BY_NO_TABLE; and
each table verb names an act its tool declares.
"""
from __future__ import annotations

import unittest

from intergen import tool_acts
from intergen.intents import register_all_intents
from intergen.semantic import SemanticMatcher
from intergen.tests import test_a_leading_verbs_ing_form_is_read_as_the_verb as leading


def _table_verbs() -> dict[str, set[str]]:
    """Each tool's verbs, as its keyword tables lead a request with them."""
    tables = SemanticMatcher(embedder=None)
    register_all_intents(tables)
    verbs: dict[str, set[str]] = {}
    for row in leading.MEASURED:
        verbs.setdefault(row[0], set()).add(row[3].split()[0].lower())
    for intent in tables._keyword_intents:
        for verb in list(intent.leading_forms.values()) + list(intent.read_forms.values()):
            verbs.setdefault(intent.tool_name, set()).add(verb.lower())
    return verbs


def _act_verbs() -> dict[str, set[str]]:
    """Each tool's act verbs: its declared acts and the table verbs beside them."""
    verbs: dict[str, set[str]] = {}
    for table in (tool_acts.TOOL_ACTS, getattr(tool_acts, "TABLE_ACTS", {})):
        for tool, (_noun, acts) in table.items():
            verbs.setdefault(tool, set()).update(act[1] for act in acts)
    return verbs


class TheActListReadsEveryTableVerb(unittest.TestCase):

    def test_every_verb_a_table_leads_with_is_an_act_of_its_tool(self):
        acts = _act_verbs()
        missing = sorted((tool, verb) for tool, verbs in _table_verbs().items()
                         for verb in verbs if verb not in acts.get(tool, set()))
        self.assertEqual(missing, [], "a table verb with no act for its tool")

    def test_every_act_no_table_reads_is_named_as_allowed(self):
        table = _table_verbs()
        unread = sorted((tool, verb) for tool, verbs in _act_verbs().items()
                        for verb in verbs if verb not in table.get(tool, set()))
        self.assertEqual(unread, sorted(getattr(tool_acts, "READ_BY_NO_TABLE", ())))


class EachTableVerbNamesADeclaredAct(unittest.TestCase):

    def test_each_names_an_act_its_tool_declares(self):
        for tool, (noun, acts) in getattr(tool_acts, "TABLE_ACTS", {}).items():
            declared = {act[0] for act in tool_acts.TOOL_ACTS.get(tool, ("", ()))[1]} or {tool}
            for act, verb, past, participle, bare in acts:
                with self.subTest(tool=tool, verb=verb):
                    self.assertIn(act, declared)
                    self.assertTrue(noun and past and participle)
                    self.assertIsInstance(bare, bool)

    def test_no_table_verb_repeats_a_declared_act_s_verb(self):
        for tool, (_noun, acts) in getattr(tool_acts, "TABLE_ACTS", {}).items():
            own = {act[1] for act in tool_acts.TOOL_ACTS.get(tool, ("", ()))[1]}
            with self.subTest(tool=tool):
                self.assertEqual(sorted(own & {act[1] for act in acts}), [])
                self.assertEqual(len({act[1] for act in acts}), len(acts))

    def test_the_finding_s_verbs_are_acts_now(self):
        acts = _act_verbs()
        for tool, verb in (("take_screenshot", "capture"), ("write_file", "create"),
                           ("manage_packages", "fetch")):
            with self.subTest(tool=tool, verb=verb):
                self.assertIn(verb, acts.get(tool, set()))


if __name__ == "__main__":
    unittest.main()
