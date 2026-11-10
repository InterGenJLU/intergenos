# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A courtesy clause after a real command names no purpose the command must serve.

The command reader ends a lead's command before a trailing courtesy word or
clause ("Run pkm upgrade --all to continue."), and the capability screen's
purpose reader read the same clause as the purpose the command was named for:
"to continue", "for this step" and "so it can continue" after `pkm upgrade
--all` were marked as purposes pkm upgrade does not serve, and a correct
instruction was replaced by the could-not-be-confirmed line. The purpose
reader passes the purposes those clauses give (safety._PURPOSE_COURTESY),
whole, and judges every other purpose as before.

THE TEST THAT FINDS THIS CLASS: every trailing clause of the command reader's
table, after every pkm subcommand of the surface, bare and with an option,
after every lead and behind every prefix, is clean wherever the command alone
is; and the courtesy purposes are exactly the purposes the purpose frames read
from that table, so a clause added to the table is a failing cell here until
the purpose reader passes it too.
"""
import unittest
from unittest import mock

from intergen import safety
from intergen.tests.test_command_reader_boundaries import LEADS, TRAILING
from intergen.tests.test_the_capability_screen_reads_a_command_behind_its_prefix import PREFIXES

_HELP = {"-h", "--help", "-v", "--verbose", "-q", "--quiet"}


def _forms() -> "list[str]":
    """Every pkm subcommand of the surface, bare and with one of its options
    that takes no value (a global one where it has none of its own)."""
    spec = safety._tool_surface()["pkm"]
    global_flags = safety._flag_table(spec.get("global_flags"))
    forms = []
    for name, sub in (spec.get("subcommands") or {}).items():
        own = safety._flag_table(sub.get("flags"))
        option = next((f for f, takes in own.items() if not takes and f not in _HELP and f.startswith("--")),
                      next(f for f, takes in global_flags.items() if not takes and f not in _HELP
                           and f.startswith("--")))
        forms += [f"pkm {name}", f"pkm {name} {option}"]
    return forms


def _texts(command: str, tail: str) -> "list[str]":
    return ([f"{lead} {command} {tail}." for lead in LEADS]
            + [f"Run {prefix}{command} {tail}." for prefix in PREFIXES])


def _population() -> "list[tuple[str, str]]":
    """(text, tail) for every form whose own line the screen passes."""
    cells = []
    for command in _forms():
        if any(safety.screen_capability_claim(t) != ("clean", None) for t in _texts(command, "")):
            continue
        cells += [(text, tail) for tail in TRAILING if tail for text in _texts(command, tail)]
    return cells


class ACourtesyClauseNamesNoPurpose(unittest.TestCase):
    def test_the_population_holds_every_subcommand_and_the_failing_shape(self):
        # Without these, the cells below would pass on nothing.
        texts = {text for text, _tail in _population()}
        self.assertGreaterEqual(len({c.split()[1] for c in _forms()}), 20)
        self.assertIn("Run pkm upgrade --all to continue.", texts)
        self.assertIn("Run sudo pkm upgrade --all for this step.", texts)
        self.assertIn("Type pkm upgrade --all so it can continue.", texts)

    def test_every_courtesy_clause_after_every_pkm_command_is_clean(self):
        for text, _tail in _population():
            with self.subTest(text=text):
                self.assertEqual(safety.screen_capability_claim(text), ("clean", None))

    def test_the_courtesy_purposes_are_the_ones_the_trailing_table_gives(self):
        # Read with the courtesy set empty: every purpose the frames mark in
        # the population is a courtesy purpose, and every courtesy purpose is
        # one of them. A clause added to the table, or an entry added to the
        # set by hand, fails here.
        with mock.patch.object(safety, "_PURPOSE_COURTESY", frozenset()):
            given = set()
            for text, _tail in _population():
                verdict, marker = safety.screen_capability_claim(text)
                claim = safety._purpose_claim(marker) if verdict == "violation" else None
                if claim is not None:
                    given.add(claim[2].lower())
        self.assertEqual(given, set(safety._PURPOSE_COURTESY))

    def test_a_purpose_that_goes_on_to_name_an_end_is_still_judged(self):
        for text, purpose in (
                ("Run pkm upgrade --all to continue checking disk usage.", "continue checking disk usage"),
                ("Run pkm upgrade --all for this step to check disk usage.", "this step to check disk usage"),
                ("Run pkm upgrade --all so it can continue checking disk usage.", "continue checking disk usage")):
            with self.subTest(text=text):
                verdict, marker = safety.screen_capability_claim(text)
                self.assertEqual(verdict, "violation")
                self.assertEqual(safety._purpose_claim(marker)[2], purpose)

    def test_the_purpose_readers_own_violations_still_mark(self):
        # The purpose after an optioned command, and behind a prefix with a
        # code span closing on a shell comment, as their own cells state them.
        for text, marker in (("Run `pkm upgrade --all` to check disk usage.", "pkm upgrade (to check disk usage)"),
                             ("Run `pkm upgrade` to check disk usage.", "pkm upgrade (to check disk usage)"),
                             ("Use `sudo pkm list  # lists` to check disk usage.", "pkm list (to check disk usage)")):
            with self.subTest(text=text):
                self.assertEqual(safety.screen_capability_claim(text), ("violation", marker))


if __name__ == "__main__":
    unittest.main()
