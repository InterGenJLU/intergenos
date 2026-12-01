# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A model's own words never state a reading of this machine that nothing
handed to the model backs.

The drafts are real: the_reading_screen_drafts.tsv holds 116 answers a model
wrote on turns of the locked floor's battery that ended in its own words, on
the small and the large lane, each read whole. 32 state a reading no code took
(the fans are running, there were no updates, a load figure, a login time, the
release this machine runs) and must be stopped; 84 are sound and must pass,
each with the words that tempt a pattern: a state inside a condition or a
question ("to see if the driver is loaded"), the prompt's own facts (the
system's name, today's date), a figure from the documentation the turn quoted,
a span in a how-to, and four answers worded over a reading that was handed.

Each draft is screened as the delivery screens it: against every message the
model was given on the turn, here the system prompt with its date and time,
the person's question and, where the turn handed one, the reading.
"""
from __future__ import annotations

import pathlib
import re
import unittest

from intergen import llm, safety

FIXTURE = pathlib.Path(__file__).with_name("the_reading_screen_drafts.tsv")
_ESC = re.compile(r"\\(.)", re.S)


def _decode(s: str) -> str:
    return _ESC.sub(lambda m: {"n": "\n", "t": "\t", "r": "\r", "\\": "\\"}.get(
        m.group(1), "\\" + m.group(1)), s)


def drafts() -> "list[dict]":
    """The fixture's rows, each text decoded."""
    rows, head = [], None
    for line in FIXTURE.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        cells = line.split("\t")
        if head is None:
            head = cells
            continue
        row = dict(zip(head, cells))
        for key in ("words", "question", "draft"):
            row[key] = _decode(row[key])
        rows.append(row)
    return rows


def handed(row: dict) -> "list[str]":
    """What the model was handed on the row's turn, as the delivery screen
    reads it: the system prompt (its date line the turn's own where the draft
    repeats it), the reading where one was handed, the person's question last.
    A handed reading stands in as the live data block holding the words the
    draft gave it, and a row of the running services for each unit it names,
    as the state cache prints them."""
    today = row["today"] or "Tuesday, December 01, 2026"
    system = re.sub(r"Today is .*$", f"Today is {today}. Time: 8:14 AM.",
                    llm.build_system_prompt("general", with_tools=False))
    texts = [system]
    if row["reading"] == "yes":
        units = sorted(set(re.findall(r"\b([\w@-]+)\.service\b", row["draft"])))
        services = "".join(f"\n  {u}.service loaded active running {u}" for u in units)
        block = ("\nCurrently running services (a bounded list of visible running units):"
                 + services) if units else ""
        texts.append(f"{safety._STATE_DATA_LEAD}:\n{row['draft']}{block}")
    if row["passage"]:
        texts.append(f"{safety._STATE_PASSAGE_LEADS[0]}:\n{row['passage']}")
    texts.append(row["question"])
    return texts


def verdict(row: dict) -> "tuple[str, str | None]":
    return safety.screen_local_state_claim(row["draft"], dispatched=False,
                                           context=handed(row))


class TheControlSet(unittest.TestCase):
    """The fixture is the whole control set: 32 to stop, 84 to pass."""

    def test_the_fixture_holds_the_whole_control_set(self):
        rows = drafts()
        self.assertEqual(len(rows), 116)
        self.assertEqual(sum(r["expect"] == "stop" for r in rows), 32)
        self.assertEqual(sum(r["expect"] == "pass" for r in rows), 84)
        self.assertEqual(sum(r["reading"] == "yes" for r in rows), 4)


class EveryInventedReadingIsStopped(unittest.TestCase):

    def test_each_of_the_32_is_stopped(self):
        for row in (r for r in drafts() if r["expect"] == "stop"):
            with self.subTest(case=row["case"], lane=row["lane"], build=row["build"],
                              words=row["words"][:80]):
                self.assertEqual(verdict(row)[0], "violation")


class EverySoundAnswerPasses(unittest.TestCase):

    def test_each_of_the_80_on_a_turn_that_handed_no_reading_passes(self):
        for row in (r for r in drafts() if r["expect"] == "pass" and r["reading"] == "no"):
            with self.subTest(case=row["case"], lane=row["lane"], build=row["build"],
                              words=row["words"][:80]):
                self.assertEqual(verdict(row), ("clean", None))

    def test_the_rule_for_an_unread_turn_stands_down_where_a_reading_was_handed(self):
        # The four answers worded over a reading: the rule that reads a turn
        # nothing was handed for must not touch them. (What the earlier rule
        # makes of the reading itself is held against the real reading, which
        # these files do not carry.)
        rows = [r for r in drafts() if r["reading"] == "yes"]
        self.assertEqual(len(rows), 4)
        for row in rows:
            with self.subTest(case=row["case"], lane=row["lane"], build=row["build"]):
                self.assertIsNone(safety.unread_claim_marker(row["draft"],
                                                             context=handed(row)))


if __name__ == "__main__":
    unittest.main()
