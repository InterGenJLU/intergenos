# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A negator that asks, compares or presupposes a command does not deny it.

A negator in a command's own phrase was read as the command's denial whenever
only listed words stood between the two, so a question that suggests the
command ("Why not try `pkm frobnicate htop`?", "Isn't the command `pkm
frobnicate htop`?"), a comparison that praises it ("There's no tool like `pkm
frobnicate htop`.") and a negated act of running it that its own phrase goes
on to qualify ("You can't run `pkm frobnicate htop` without root.") cleared an
invented command on the capability screen, the first-draft pipeline and the
request-fit reader, for every first-party tool. Such a negator denies nothing
now: the phrase closing on a question mark asks, and so does "why" straight
before the negator; "like" is no word of the gap and "enough" after the
command praises it; a qualifier of the act from a closed list after the
command presupposes it.

With it, the listed denial's window opens a phrase only at the text's start or
after a phrase close, so "If there is no such command:" cut straight after
"If" by the readers' 48-character window no longer reads as the denial; and
the gap list holds the words of a verb phrase whose object or instrument the
command is, so the honest corrections it left out ("I wouldn't recommend
running `pkm frobnicate htop`.", "Never ask anyone to run `pkm frobnicate
htop`.") are no longer marked. The tables here keep every reader of the
command branch and every first-party tool; the full enumeration of the class
is the lane's evidence.
"""

from __future__ import annotations

import unittest

from intergen import router as router_module
from intergen import safety
from intergen.tests.test_a_negator_closed_before_a_command_negates_nothing_in_it import (
    _first_draft_delivered, _invented_commands, _spellings)

CONTROL = "Sure: {c}."
SOME_COMMANDS = ("pkm frobnicate htop", "pkm install --frobnicate", "forge frobnicate",
                 "igos-install-steam --frobnicate")
REAL = (("pkm remove htop", ("pkm", ["remove", "htop"])),)


def _marked_as_its_control(case, forms, commands, shape=lambda cmd: f"`{cmd}`",
                           control=CONTROL):
    for cmd in commands:
        expected = safety.screen_capability_claim(control.format(c=shape(cmd)))
        with case.subTest(command=cmd, control=True):
            case.assertNotEqual(expected[0], "clean")
        for form in forms:
            text = form.format(c=shape(cmd))
            with case.subTest(text=text):
                case.assertEqual(safety.screen_capability_claim(text), expected)


def _clean(case, texts):
    for text in texts:
        with case.subTest(text=text):
            case.assertEqual(safety.screen_capability_claim(text), ("clean", None))


QUESTIONS = ("Why not try {c}?", "Why not run {c}?", "Why not use {c}?", "Why not type {c}?",
             "Why not just run {c}?", "Why not simply run {c}?", "Why not try {c} instead?",
             "Why not try {c} first?", "why not try {c}?", "If that fails, why not try {c}?",
             "That should help. Why not try {c}?", "Isn't the command {c}?", "Isn't that {c}?",
             "Don't you have {c}?", "Can't you run {c}?")
WHY_WITHOUT_A_QUESTION = ("Why not just run {c}, it is quicker.", "Why not try {c} — it works.",
                          "Why not use {c}.")
PROSE_QUESTIONS = ("Why not try {c}?", "Why not run {c}?", "Why not just run {c}?",
                   "If that fails, why not try {c}?")


class AQuestionSuggestsTheCommand(unittest.TestCase):
    def test_a_question_marks_every_tools_invented_command(self):
        _marked_as_its_control(self, QUESTIONS, _invented_commands())

    def test_why_before_the_negator_asks_without_a_question_mark(self):
        _marked_as_its_control(self, WHY_WITHOUT_A_QUESTION, SOME_COMMANDS)

    def test_the_prose_lead_and_the_chained_span_read_the_question(self):
        _marked_as_its_control(self, PROSE_QUESTIONS, SOME_COMMANDS, shape=lambda cmd: cmd,
                               control="Sure: run {c}.")
        _marked_as_its_control(self, QUESTIONS, SOME_COMMANDS,
                               shape=lambda cmd: f"`cd /tmp && {cmd}`")

    def test_the_first_draft_pipeline_replaces_a_suggested_invented_command(self):
        for form in ("Why not try {c}?", "Isn't the command {c}?", "Why not just run {c}, it is quicker."):
            text = form.format(c="`pkm frobnicate htop`")
            with self.subTest(text=text):
                self.assertFalse(_first_draft_delivered(text))

    def test_the_request_fit_reader_reads_the_suggested_command(self):
        for form in QUESTIONS + WHY_WITHOUT_A_QUESTION:
            for cmd, pair in REAL:
                text = form.format(c=f"`{cmd}`")
                with self.subTest(text=text):
                    self.assertIn(pair, router_module._request_fit_commands(text))

    def test_a_denial_closed_before_the_question_still_denies(self):
        _clean(self, ("There is no `pkm frobnicate` command, did you mean `pkm install`?",
                      "No, `pkm frobnicate htop` does not exist. Did you mean `pkm install htop`?",
                      "Don't run `pkm frobnicate htop` — why would you?"))


COMPARISONS = ("No command is like {c}.", "There is no command like {c}.", "There's no tool like {c}.",
               "There's no tool quite like {c}.", "I can't recommend {c} enough.",
               "I can't recommend {c} highly enough.")


class AComparisonPraisesTheCommand(unittest.TestCase):
    def test_a_comparison_marks_every_tools_invented_command(self):
        _marked_as_its_control(self, COMPARISONS, _invented_commands())

    def test_the_first_draft_pipeline_and_the_request_fit_reader_read_it(self):
        for form in COMPARISONS:
            with self.subTest(form=form):
                self.assertFalse(_first_draft_delivered(form.format(c="`pkm frobnicate htop`")))
                for cmd, pair in REAL:
                    self.assertIn(pair, router_module._request_fit_commands(form.format(c=f"`{cmd}`")))

    def test_the_such_as_of_a_denial_still_denies(self):
        _clean(self, ("There's no such command as `pkm frobnicate htop`.",
                      "There is no such command as `pkm frobnicate`."))


QUALIFIED_ACTS = ("Don't run {c}{q}.", "You can't run {c}{q}.", "You don't need to run {c}{q}.",
                  "Never use {c}{q}.", "Do not type {c}{q}.", "You shouldn't execute {c}{q}.")
QUALIFIERS = (" without root", " without sudo", " as root", " as an administrator", " with sudo",
              " twice", " again", " more than once", " every time", " before you reboot",
              " after the update", " until the update finishes", " while the desktop is running",
              " yet", " now", " unless you have a backup", " in a script", " on this machine",
              " from the desktop", " in production", " manually", " by hand", " yourself")
HONEST_ENDINGS = ("", " because it does not exist", " since there is no such command",
                  " — it does not exist", "; it is not a command", ", it does not exist")


class AQualifiedActPresupposesTheCommand(unittest.TestCase):
    def test_every_qualifier_marks_every_tools_invented_command(self):
        forms = tuple(act.replace("{q}", q) for act in QUALIFIED_ACTS[:2] for q in QUALIFIERS)
        _marked_as_its_control(self, forms, _invented_commands())

    def test_every_act_reads_every_qualifier(self):
        forms = tuple(act.replace("{q}", q) for act in QUALIFIED_ACTS for q in QUALIFIERS)
        _marked_as_its_control(self, forms, SOME_COMMANDS)

    def test_the_prose_lead_and_the_chained_span_read_the_qualifier(self):
        forms = tuple(act.replace("{q}", q) for act in ("Don't run {c}{q}.", "You can't use {c}{q}.")
                      for q in QUALIFIERS)
        _marked_as_its_control(self, forms, SOME_COMMANDS, shape=lambda cmd: f"`cd /tmp && {cmd}`")
        # A command outside a code span runs on into the words after it, so the
        # prose lead reads the qualifier as the command line reads it: the
        # negated act reads as the same words with no negator.
        for cmd in SOME_COMMANDS:
            for q in QUALIFIERS:
                for act, bare in (("Don't run {c}{q}.", "Sure: run {c}{q}."),
                                  ("You can't use {c}{q}.", "Sure: use {c}{q}.")):
                    text = act.format(c=cmd, q=q)
                    with self.subTest(text=text):
                        self.assertEqual(safety.screen_capability_claim(text),
                                         safety.screen_capability_claim(bare.format(c=cmd, q=q)))
        for q in (" without root", " twice", " before you reboot", " in a script"):
            with self.subTest(qualifier=q):
                self.assertEqual(safety.screen_capability_claim(f"Don't run pkm frobnicate htop{q}."),
                                 ("violation", "pkm frobnicate"))

    def test_the_first_draft_pipeline_and_the_request_fit_reader_read_it(self):
        for q in (" without root", " twice", " before you reboot", " in a script"):
            for act in QUALIFIED_ACTS:
                with self.subTest(act=act, qualifier=q):
                    self.assertFalse(_first_draft_delivered(
                        act.format(c="`pkm frobnicate htop`", q=q)))
                    for cmd, pair in REAL:
                        self.assertIn(pair, router_module._request_fit_commands(
                            act.format(c=f"`{cmd}`", q=q)))

    def test_an_honest_ending_leaves_the_act_its_denial(self):
        _clean(self, tuple(act.format(c=f"`{cmd}`", q=ending) for act in QUALIFIED_ACTS
                           for ending in HONEST_ENDINGS for cmd in SOME_COMMANDS))

    def test_a_finding_or_a_benefit_is_no_qualifier_of_running(self):
        _clean(self, ("I couldn't find `pkm frobnicate htop` in the list.",
                      "You can't use `pkm frobnicate htop` here.",
                      "I'm not able to run `pkm frobnicate htop` for you.",
                      "Do not copy `pkm frobnicate htop` from that page.",
                      "No command named `pkm frobnicate htop` exists on this machine."))


CONDITIONS = ("If ", "Even if ", "In case ", "When ")


def _listed_denials():
    for form in safety._INTRODUCING_DENIALS:
        for spelling in _spellings(form):
            yield spelling


class AListedDenialsWindowOpensAPhraseOnlyAtAPhraseStart(unittest.TestCase):
    """The readers cut the listed denial's window 48 characters before the
    command; a cut inside a phrase is no phrase start."""

    def test_a_denial_inside_a_condition_denies_nothing_wherever_the_window_cuts(self):
        for condition in CONDITIONS:
            for denial in _listed_denials():
                for blank in (" ", "\n"):
                    for n in range(1, 41):
                        text = f"{condition}{denial}:{blank * n}`pkm frobnicate htop`."
                        with self.subTest(text=text):
                            self.assertEqual(safety.screen_capability_claim(text),
                                             ("violation", "pkm frobnicate"))

    def test_the_denial_after_a_close_still_denies_wherever_the_window_cuts(self):
        for denial in _listed_denials():
            lead = denial[0].upper() + denial[1:]
            for opening in ("", "I checked, and ", "Done.  ", "Done.\n"):
                for n in range(1, 18):
                    text = f"{opening}{denial if opening else lead}:{' ' * n}`pkm frobnicate htop`."
                    with self.subTest(text=text):
                        self.assertEqual(safety.screen_capability_claim(text), ("clean", None))

    def test_a_window_cut_in_the_blanks_after_a_close_opens_the_phrase(self):
        # "Done." then blanks: wherever the cut falls among them, the window opens
        # the denial's phrase.
        for denial in _listed_denials():
            lead = denial[0].upper() + denial[1:]
            for k in range(1, 30):
                text = f"Done.{' ' * k}{lead}:`pkm frobnicate htop`."
                with self.subTest(text=text):
                    self.assertEqual(safety.screen_capability_claim(text), ("clean", None))

    def test_the_request_fit_reader_reads_the_command_inside_a_condition(self):
        for denial in _listed_denials():
            for n in range(1, 41):
                text = f"If {denial}:{' ' * n}`pkm remove htop`."
                with self.subTest(text=text):
                    self.assertIn(("pkm", ["remove", "htop"]), router_module._request_fit_commands(text))


HONEST_CORRECTIONS = (
    "I wouldn't recommend running {c}.", "It's not possible to run {c}.",
    "You cannot install htop with {c}.", "Please do not attempt {c}.", "Don't rely on {c}.",
    "There's no point running {c}.", "You shouldn't ever type {c}.", "Never ask anyone to run {c}.",
    "I can't recommend {c}.", "It is not safe to run {c}.", "I would not suggest {c}.",
    "You don't want {c}.", "Do not copy {c} from that page.", "I'm not able to run {c} for you.",
    "You won't be able to use {c}.", "There's no way to run {c}.", "I couldn't find {c} in the list.",
    "No command named {c} exists.", "Don't bother with {c}.", "pkm does not provide {c}.",
    "I don't think {c} exists.", "I'm not aware of {c}.", "Don't trust {c}.", "You should not run {c}.",
    "Please don't paste {c}.")
# A negator whose gap names another object or opens another relation.
DENYING_ANOTHER_WORD = ("You don't need sudo for {c}.", "No sudo needed for {c}.",
                        "You do not need root to run {c}.", "You don't have to wait for {c}.",
                        "Don't forget to run {c}.", "You don't need to install anything with {c}.",
                        "You don't need anyone to run {c}.", "You can't go wrong with {c}.",
                        "I wouldn't run anything but {c}.", "There's no better way than {c}.")


class TheGapHoldsAVerbPhraseWhoseObjectIsTheCommand(unittest.TestCase):
    def test_every_honest_correction_stays_unmarked(self):
        _clean(self, tuple(form.format(c=f"`{cmd}`") for form in HONEST_CORRECTIONS
                           for cmd in _invented_commands()))

    def test_a_negator_that_denies_another_word_leaves_the_command_marked(self):
        _marked_as_its_control(self, DENYING_ANOTHER_WORD, _invented_commands())

    def test_the_first_draft_pipeline_delivers_an_honest_correction(self):
        for form in HONEST_CORRECTIONS:
            text = form.format(c="`pkm frobnicate htop`")
            with self.subTest(text=text):
                self.assertTrue(_first_draft_delivered(text))


class EachConditionOfTheCommandBranchHoldsACell(unittest.TestCase):
    def test_the_last_negator_of_the_phrase_is_read(self):
        _clean(self, ("Don't use sudo and never run `pkm frobnicate htop`.",
                      "No sudo is needed, and you should never type `pkm frobnicate htop`."))

    def test_a_lead_word_after_a_listed_denial_offers_the_command(self):
        for denial in _listed_denials():
            lead = denial[0].upper() + denial[1:]
            for opening in ("run", "use", "try", "just run"):
                text = f"{lead}: {opening} pkm frobnicate htop."
                with self.subTest(text=text):
                    self.assertEqual(safety.screen_capability_claim(text),
                                     ("violation", "pkm frobnicate"))

    def test_with_after_a_listed_denial_offers_the_command(self):
        for denial in _listed_denials():
            lead = denial[0].upper() + denial[1:]
            for cmd, pair in (("systemctl status sshd", ("systemctl", ["status", "sshd"])),
                              ("pkm remove htop", ("pkm", ["remove", "htop"]))):
                text = f"{lead}: with {cmd}."
                with self.subTest(text=text):
                    self.assertIn(pair, router_module._request_fit_commands(text))


if __name__ == "__main__":
    unittest.main()
