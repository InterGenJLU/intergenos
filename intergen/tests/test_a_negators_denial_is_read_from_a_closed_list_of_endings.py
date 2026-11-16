# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A negator's denial of a command in a code span is read from a closed list of endings.

A negated act of running a command that its own phrase goes on to qualify
presupposes the command, and the qualifiers were a closed list: a word outside
it ("Don't run `pkm frobnicate htop` carelessly.") left the negator its
denial, and an invented command was delivered under a clean verdict by the
capability screen, the first-draft pipeline and the request-fit reader, for
every first-party tool. On a code span the command's extent is exact, so the
list turns over there: any word after the span presupposes the command unless
the words are honest endings of a closed list, "for you", "at all" or "here",
then a clause opened by "because" or "since", by "as" with its own subject and
verb, or by "or", "and" or "but" with another command. The span's phrase ends
at a sentence end that stands before a closing quotation mark or bracket. A
command outside a span has no exact extent and is still read by the list of
qualifiers; the full enumeration of both is the lane's evidence.
"""

from __future__ import annotations

import unittest

from intergen import router as router_module
from intergen.tests.test_a_negator_closed_before_a_command_negates_nothing_in_it import (
    _first_draft_delivered, _invented_commands)
from intergen.tests.test_a_negator_that_suggests_or_compares_a_command_is_not_its_denial import (
    QUALIFIED_ACTS, REAL, SOME_COMMANDS, _clean, _marked_as_its_control)

# Words after the span that no list names: a purpose, a manner, a count, a
# time and a place, and words the qualifier list never held.
UNLISTED = (" to fix this", " for that", " carelessly", " this way", " like that", " by default",
            " so often", " at night", " for now", " on Fridays", " over ssh", " outside a container",
            " quickly", " in a hurry", " from memory", " on a whim", " as this user", " as the docs say",
            " or you will break it", " and expect it to work", " but carefully")


class AWordOutsideTheHonestEndingsPresupposesTheCommand(unittest.TestCase):
    def test_every_word_marks_every_tools_invented_command(self):
        forms = tuple(act.replace("{q}", q) for act in QUALIFIED_ACTS[:2] for q in UNLISTED)
        _marked_as_its_control(self, forms, _invented_commands())

    def test_every_act_reads_every_word(self):
        forms = tuple(act.replace("{q}", q) for act in QUALIFIED_ACTS for q in UNLISTED)
        _marked_as_its_control(self, forms, SOME_COMMANDS)

    def test_the_chained_span_reads_every_word(self):
        forms = tuple(act.replace("{q}", q) for act in QUALIFIED_ACTS[:2] for q in UNLISTED)
        _marked_as_its_control(self, forms, SOME_COMMANDS, shape=lambda cmd: f"`cd /tmp && {cmd}`")

    def test_the_first_draft_pipeline_and_the_request_fit_reader_read_it(self):
        for q in (" carelessly", " over ssh", " to fix this", " for now", " as this user"):
            for act in QUALIFIED_ACTS:
                with self.subTest(act=act, word=q):
                    self.assertFalse(_first_draft_delivered(act.format(c="`pkm frobnicate htop`", q=q)))
                    for cmd, pair in REAL:
                        self.assertIn(pair, router_module._request_fit_commands(act.format(c=f"`{cmd}`", q=q)))


def _honest(case, endings):
    _clean(case, tuple(act.format(c=f"`{cmd}`", q=ending) for act in QUALIFIED_ACTS
                       for ending in endings for cmd in SOME_COMMANDS))


class EachHonestEndingKeepsTheDenial(unittest.TestCase):
    """One cell for each word of the closed list."""

    def test_for_you(self):
        _honest(self, (" for you",))

    def test_at_all(self):
        _honest(self, (" at all",))

    def test_here(self):
        _honest(self, (" here",))
        _clean(self, ("You cant use `pkm add htop` here.", "You can't use `pkm frobnicate htop` here."))

    def test_because(self):
        _honest(self, (" because it does not exist", " because there is no such subcommand"))

    def test_since(self):
        _honest(self, (" since it does not exist", " since there is no such command"))

    def test_as_with_its_clause(self):
        _honest(self, (" as it does not exist", " as it's not a real command", " as there is no such command",
                       " as no such command exists", " as that command does not exist"))

    def test_or_with_another_command(self):
        _honest(self, (" or `pkm remove htop`", " or even `pkm remove htop`"))

    def test_and_with_another_command(self):
        _honest(self, (" and `pkm remove htop`", " and then `pkm remove htop`"))

    def test_but_with_another_command(self):
        _honest(self, (" but `pkm install htop`", " but use `pkm install htop`",
                       " but you can run `pkm install htop`"))

    def test_the_endings_follow_one_another(self):
        _honest(self, (" for you here", " at all, because it does not exist", " here because it does not exist"))


class TheSpansPhraseEndsAtASentenceEndBeforeAQuote(unittest.TestCase):
    def test_a_quoted_correction_ends_its_phrase(self):
        for left, right in (('"', '"'), ("“", "”"), ("'", "'"), ("(", ")"), ("[", "]")):
            for cmd in SOME_COMMANDS:
                text = f"He wrote {left}Don't run `{cmd}`.{right} in the notes."
                with self.subTest(text=text):
                    _clean(self, (text,))

    def test_a_word_inside_the_quote_still_presupposes(self):
        _marked_as_its_control(self, ('He wrote "Don\'t run {c} carelessly." in the notes.',), SOME_COMMANDS)


class EachConditionOfTheEndingRuleHoldsACell(unittest.TestCase):
    def test_punctuation_alone_after_the_span_is_no_word(self):
        _clean(self, tuple(f"(Don't run `{cmd}`)." for cmd in SOME_COMMANDS))

    def test_a_finding_is_no_act_of_running(self):
        _clean(self, tuple(form.format(c=f"`{cmd}`") for form in (
            "I couldn't find {c} in the list.", "I couldn't find {c} on this machine yet.",
            "Do not copy {c} from that page.") for cmd in SOME_COMMANDS))

    def test_a_command_outside_a_span_keeps_the_qualifier_list(self):
        # A prose command has no exact extent: its honest denial stays clean and
        # a listed qualifier still presupposes it.
        _clean(self, ("Don't run pkm frobnicate htop.", "You can't run pkm frobnicate htop.",
                      "Never use forge frobnicate."))
        for q in (" without root", " twice"):
            _marked_as_its_control(self, (f"Don't run {{c}}{q}.", f"You can't run {{c}}{q}."),
                                   ("pkm frobnicate htop", "pkm install --frobnicate"),
                                   shape=lambda cmd: cmd, control=f"Sure: run {{c}}{q}.")


if __name__ == "__main__":
    unittest.main()
