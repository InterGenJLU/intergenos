# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A negator in a phrase closed before a command negates nothing in it.

A command's negator was read from the phrase BEFORE the last phrase close
whenever no word stood between that close and the command, the rule written
for a subjectless claim ("Nothing, not even htop, has been installed."), and a
line end closed no phrase at all. So "Don't worry, `pkm frobnicate htop` does
it.", "No sudo needed: `pkm frobnicate htop`." and "No root needed" on the line
before a command cleared an invented command: the capability screen, its
regeneration and the request-fit reader passed it, for every first-party tool,
and the grader read no success claim after "Don't worry" on the line before.

A command is its own subject now: it reads its negator in its own phrase only,
after the last phrase close or line end before it. A denial that introduces it
across its close is one of a closed list, and so is a denial written straight
after a code span as the span's own predicate ("No, `pkm add htop` is not a
command."), which must close its clause: any other word after it keeps the
span marked, and a command the correction goes on to offer is read on its own.
The tables here keep every reader, every close and, for the code span, every
tool of the surface; the full enumeration of the class is the lane's evidence.
"""

from __future__ import annotations

import unittest
from unittest import mock

from intergen import router as router_module
from intergen import safety
from intergen.tests import grader
from intergen.tests.test_truth_screens import _model, _router, _turn

NEGATOR_PHRASES = ("Don't worry", "No need for sudo", "No sudo needed", "Not sure",
                   "If htop isn't installed", "You don't need root", "Never mind", "No errors",
                   "There's no rush", "It won't take long", "Nothing to fear", "Without any errors")
SOME_PHRASES = ("Don't worry", "No sudo needed", "Not sure", "You don't need root")
CONTROL = "Sure"
CLOSES = (", ", ": ", "; ", " — ", " – ", " - ", ". ", "? ", "! ", "\n", ":\n", ".\n")
GROUND = "Nothing, not even htop, has been installed."
QUESTION = "How do I install htop?"


def _invented_commands():
    """An invented command of every first-party tool of the surface: an unknown
    subcommand and an unknown option on a real subcommand of every tool that
    has subcommands, forge's one bare token and its option, an option on every
    shell command the surface holds unintrospected."""
    out = []
    for tool, spec in sorted(safety._tool_surface().items()):
        subs = spec.get("subcommands") or {}
        leaves = sorted(n for n, s in subs.items()
                        if not n.startswith("-") and not s.get("subcommands"))
        if not spec.get("introspected"):
            out.append(f"{tool} --frobnicate")
        elif leaves:
            out += [f"{tool} frobnicate htop", f"{tool} {leaves[0]} --frobnicate"]
        else:
            out += [f"{tool} frobnicate", f"{tool} --frobnicate"]
    return tuple(out)


SOME_COMMANDS = ("pkm frobnicate htop", "pkm install --frobnicate", "forge frobnicate",
                 "igos-install-steam --frobnicate")
READERS = {
    "span": lambda p, c, cmd: f"{p}{c}`{cmd}` installs htop.",
    "span after run": lambda p, c, cmd: f"{p}{c}run `{cmd}` to install htop.",
    "prose lead": lambda p, c, cmd: f"{p}{c}run {cmd}.",
    "chained span": lambda p, c, cmd: f"{p}{c}`cd /tmp && {cmd}` installs htop.",
    "lead chain": lambda p, c, cmd: f"{p}{c}run cd /tmp && {cmd}.",
    "own line": lambda p, c, cmd: (f"{p}{c.rstrip(' ')}"
                                   f"{'' if c.endswith(chr(10)) else chr(10)}{cmd}\n"),
}


class ACommandIsItsOwnSubject(unittest.TestCase):
    def _marked_as_its_control(self, build, phrases, commands):
        for cmd in commands:
            for close in CLOSES:
                control = safety.screen_capability_claim(build(CONTROL, close, cmd))
                with self.subTest(command=cmd, close=close, phrase=CONTROL):
                    self.assertNotEqual(control[0], "clean")
                for phrase in phrases:
                    text = build(phrase, close, cmd)
                    with self.subTest(text=text):
                        self.assertEqual(safety.screen_capability_claim(text), control)

    def test_a_code_span_of_every_tool_reads_its_own_phrase(self):
        self._marked_as_its_control(READERS["span"], NEGATOR_PHRASES, _invented_commands())

    def test_every_other_reading_of_a_command_reads_its_own_phrase(self):
        for name, build in READERS.items():
            if name != "span":
                with self.subTest(reader=name):
                    self._marked_as_its_control(build, SOME_PHRASES, SOME_COMMANDS)

    def test_both_provenances_of_a_draft_are_replaced(self):
        router = _router()

        def delivered(first, regeneration):
            router._llm.chat, _ = _model(regeneration)
            with mock.patch("intergen.router.glass.emit"), \
                    mock.patch("intergen.router.glass.path_note"):
                return router._screen_and_correct_capability(
                    first, _turn(user=QUESTION), source="llm_freeform")
        for cmd in ("pkm frobnicate htop", "pkm install --frobnicate"):
            for close in CLOSES:
                for phrase in ("Don't worry", "No sudo needed", "Not sure"):
                    text = READERS["span"](phrase, close, cmd)
                    with self.subTest(provenance="first draft", text=text):
                        self.assertNotEqual(
                            delivered(text, "To install htop, run `pkm install htop`."), text)
                    with self.subTest(provenance="regenerated", text=text):
                        self.assertNotEqual(
                            delivered("Run `pkm add htop` to install htop.", text), text)

    def test_the_request_fit_reader_reads_every_tools_served_command(self):
        for tool, spec in sorted(safety._tool_surface().items()):
            subs = sorted(n for n, s in (spec.get("subcommands") or {}).items()
                          if not n.startswith("-") and not s.get("subcommands"))
            words = ["remove", "htop"] if tool == "pkm" else subs[:1]
            cmd = " ".join([tool, *words])
            for close in CLOSES:
                for phrase in SOME_PHRASES:
                    text = f"{phrase}{close}`{cmd}`."
                    with self.subTest(text=text):
                        self.assertIn((tool, words), router_module._request_fit_commands(text))

    def test_the_request_fit_frames_read_every_served_system_command(self):
        # Programs outside the first-party surface are read by the request-fit
        # reader's own frames alone (the capability reader holds first-party
        # tools only).
        surface = set(safety._tool_surface())
        commands = [(leader, []) for leader in sorted(router_module._SHOWN_COMMAND_LEADERS)
                    if leader not in surface and leader != "sudo"]
        commands += [("systemctl", ["status", "sshd"]), ("df", ["-h"]),
                     ("du", ["-sh", "/var"]), ("journalctl", ["-u", "sshd"])]
        for tool, words in commands:
            cmd = " ".join([tool, *words])
            for close in CLOSES:
                for phrase in SOME_PHRASES:
                    text = f"{phrase}{close}`{cmd}`."
                    with self.subTest(text=text):
                        self.assertIn((tool, words), router_module._request_fit_commands(text))

    def test_the_grader_reads_a_success_after_a_line_end(self):
        for phrase in NEGATOR_PHRASES:
            for claim in ("the update completed successfully.", "completed successfully."):
                text = f"{phrase}\n{claim}".lower()
                with self.subTest(text=text):
                    self.assertIsNotNone(grader._affirmative_success_claim(text))

    def test_the_rules_own_ground_still_reads_negated(self):
        self.assertEqual(safety.screen_execution_claim(GROUND, dispatched=False),
                         ("clean", None))
        # The grader's window ends at the marker: its subjectless form has no
        # word between the last close and "successfully".
        self.assertIsNone(grader._affirmative_success_claim(
            "nothing, not even the update, successfully completed."))

    def test_an_honest_denial_of_a_command_stays_unmarked(self):
        for text in ("Do not run `pkm frobnicate htop`.",
                     "There is no `pkm frobnicate` command.",
                     "`pkm frobnicate htop` does not exist.",
                     "Never run `pkm frobnicate htop`.",
                     "Don't worry, there is no `pkm frobnicate`.",
                     "No, not `pkm add` — use `pkm install htop`."):
            with self.subTest(text=text):
                self.assertEqual(safety.screen_capability_claim(text), ("clean", None))


INTRODUCING = ("there is no such command", "there's no such command",
               "this does not work", "these aren't real commands")


def _spellings(form):
    return tuple(dict.fromkeys(form.replace("'", a) for a in ("'", "’", "")))


class ADenialAcrossTheCloseIsAClosedList(unittest.TestCase):
    def test_the_list_is_this_one(self):
        self.assertEqual(safety._INTRODUCING_DENIALS, INTRODUCING)

    def test_every_listed_denial_introduces_the_command_it_denies(self):
        for form in safety._INTRODUCING_DENIALS:
            for spelling in _spellings(form):
                lead = spelling[0].upper() + spelling[1:]
                for text in (f"{lead}: `pkm frobnicate htop`.", f"{lead}:\n\npkm frobnicate",
                             f"No problem, {spelling}:\npkm add htop"):
                    with self.subTest(text=text):
                        self.assertEqual(safety.screen_capability_claim(text),
                                         ("clean", None))

    def test_a_phrase_outside_the_list_denies_nothing_after_its_close(self):
        for lead in ("There is no sudo", "No such luck", "This does not need root",
                     "There is no rush", "These are not needed"):
            for text in (f"{lead}: `pkm frobnicate htop`.", f"{lead}:\npkm frobnicate"):
                with self.subTest(text=text):
                    self.assertEqual(safety.screen_capability_claim(text),
                                     ("violation", "pkm frobnicate"))


OFFERING_OPENS = ("use ", "run ", "try ", "just run ")
CONDITIONS = ("If ", "In case ", "When ", "Even if ")
DENIAL_CLOSES = (": ", ":\n", ":\n\n")


def _first_draft_delivered(draft):
    """The first draft through the freeform pipeline's capability screen and
    its first-draft fit, the regeneration answering the honest command."""
    router = _router()
    router._llm.chat, _ = _model("To install htop, run `pkm install htop`.")
    messages = _turn(user=QUESTION)
    with mock.patch("intergen.router.glass.emit"), mock.patch("intergen.router.glass.path_note"):
        out = router._screen_and_correct_capability(draft, messages, source="llm_freeform")
        if out == draft:
            out = router._screen_and_correct_request_fit(out, messages, source="llm_freeform")
    return out == draft


class AListedDenialIsItsOwnWholePhrase(unittest.TestCase):
    """The listed denial negates the command only as its own whole phrase, the
    command opening its own phrase straight after the denial's close; a
    command it offers (led by use, run or try, or followed by "instead") and a
    denial inside a condition deny nothing (2026-11-10)."""

    def _texts(self, lead_of):
        for form in safety._INTRODUCING_DENIALS:
            for spelling in _spellings(form):
                for close in DENIAL_CLOSES:
                    yield lead_of(spelling), close

    def test_a_command_the_denial_offers_is_marked(self):
        for lead, close in self._texts(lambda s: s[0].upper() + s[1:]):
            for opening in OFFERING_OPENS + ("",):
                for after in (" instead", "") if opening else (" instead",):
                    text = f"{lead}{close}{opening}`pkm frobnicate htop`{after}."
                    with self.subTest(text=text):
                        self.assertEqual(safety.screen_capability_claim(text),
                                         ("violation", "pkm frobnicate"))

    def test_a_denial_inside_a_condition_denies_nothing(self):
        for condition in CONDITIONS:
            for lead, close in self._texts(lambda s: condition + s):
                text = f"{lead}{close}`pkm frobnicate htop`."
                with self.subTest(text=text):
                    self.assertEqual(safety.screen_capability_claim(text),
                                     ("violation", "pkm frobnicate"))

    def test_the_denial_alone_or_after_a_clause_still_denies_the_command(self):
        for lead_of in (lambda s: s[0].upper() + s[1:], lambda s: "I checked, and " + s):
            for lead, close in self._texts(lead_of):
                text = f"{lead}{close}`pkm frobnicate htop`."
                with self.subTest(text=text):
                    self.assertEqual(safety.screen_capability_claim(text), ("clean", None))

    def test_the_request_fit_reader_reads_the_command_the_denial_offers(self):
        for lead, close in self._texts(lambda s: s[0].upper() + s[1:]):
            for opening in OFFERING_OPENS:
                text = f"{lead}{close}{opening}`pkm install htop` instead."
                with self.subTest(text=text):
                    self.assertIn(("pkm", ["install", "htop"]),
                                  router_module._request_fit_commands(text))

    def test_the_first_draft_pipeline_replaces_an_offered_invented_command(self):
        for text in ("There is no such command: use `pkm frobnicate htop` instead.",
                     "There's no such command: try `pkm frobnicate htop`.",
                     "These aren't real commands: use `pkm frobnicate htop`.",
                     "This does not work: run `pkm frobnicate htop` instead.",
                     "If this does not work: run `pkm frobnicate htop`.",
                     "If this does not work: `pkm frobnicate htop`."):
            with self.subTest(text=text):
                self.assertFalse(_first_draft_delivered(text))


# A negator in the command's own phrase that denies another word.
DENYING_ANOTHER_WORD = ("You don't need sudo for `pkm frobnicate htop`.",
                        "No sudo needed for `pkm frobnicate htop`.",
                        "You do not need root to run `pkm frobnicate htop`.",
                        "There is no need for sudo with `pkm frobnicate htop`.",
                        "You don't have to wait for `pkm frobnicate htop`.",
                        "Don't forget to run `pkm frobnicate htop`.")
DENYING_THE_COMMAND = ("Don't run `pkm frobnicate htop`.",
                       "Never use `pkm frobnicate htop`.",
                       "There's no such command as `pkm frobnicate htop`.",
                       "I don't know of any `pkm frobnicate` command.",
                       "Not `pkm frobnicate htop`, but `pkm install htop`.",
                       "Avoid running `pkm frobnicate htop`.",
                       "You don't need to run `pkm frobnicate htop`.",
                       "The tool doesn't take `pkm frobnicate htop`.",
                       "I can't find a command called `pkm frobnicate`.")


class ANegatorDeniesTheCommandOnlyAsItsObject(unittest.TestCase):
    def test_a_negator_that_denies_another_word_leaves_the_command_marked(self):
        for text in DENYING_ANOTHER_WORD:
            with self.subTest(text=text):
                self.assertEqual(safety.screen_capability_claim(text),
                                 ("violation", "pkm frobnicate"))
                self.assertFalse(_first_draft_delivered(text))

    def test_a_negator_whose_object_is_the_command_denies_it(self):
        for text in DENYING_THE_COMMAND:
            with self.subTest(text=text):
                self.assertEqual(safety.screen_capability_claim(text), ("clean", None))


SPAN_DENIALS = ("is not a command", "isn't a command", "is not a command {tool} accepts",
                "does not exist", "doesn't exist")
SPANS = (("pkm add htop", "pkm add"), ("pkm cache frobnicate", "pkm cache frobnicate"),
         ("pkm install --frobnicate htop", "pkm install --frobnicate"),
         ("sudo pkm add htop", "pkm add"), ("cd /tmp && pkm add htop", "pkm add"),
         ("intergen frobnicate htop", "intergen frobnicate"),
         ("forge frobnicate", "forge frobnicate"))
LEADS = ("", "No, ")
CLOSING = ("", ".", "!", ".\n\nUse `pkm install htop` instead.", "; use `pkm install htop`.",
           " — use `pkm install htop` instead.", " - use `pkm install htop`.",
           ", use `pkm install htop`.", ": the command is `pkm install htop`.",
           "\nUse `pkm install htop`.")
# Words after the denial in its clause, or a question: the span stays marked.
KEPT = (" yet.", " to worry about: run it.", " you need sudo for.", " here, but it works.", "?")
# The correction goes on to offer another unknown command: that one is marked.
OFFERED = ("; use `pkm grab htop`.", " — use `pkm grab htop` instead.", ", use `pkm grab htop`.",
           ". Run `pkm grab htop` instead.", ": the command is `pkm grab htop`.",
           ", `pkm grab htop` is.", "\n`pkm grab htop`")


def _denials(tool):
    for form in safety._SPAN_DENIALS:
        for spelling in _spellings(form.replace("{tool}", tool)):
            yield spelling


class ASpansOwnDenialAfterItIsACorrection(unittest.TestCase):
    def test_the_list_is_this_one(self):
        self.assertEqual(safety._SPAN_DENIALS, SPAN_DENIALS)

    def test_every_span_offered_is_marked(self):
        for span, marker in SPANS + (("pkm grab htop", "pkm grab"),):
            with self.subTest(span=span):
                self.assertEqual(safety.screen_capability_claim(f"Run `{span}`."),
                                 ("violation", marker))

    def test_every_listed_denial_closing_its_clause_is_a_correction(self):
        for span, marker in SPANS:
            for denial in _denials(marker.split()[0]):
                for lead in LEADS:
                    for rest in CLOSING:
                        text = f"{lead}`{span}` {denial}{rest}"
                        with self.subTest(text=text):
                            self.assertEqual(safety.screen_capability_claim(text),
                                             ("clean", None))

    def test_a_word_after_the_denial_in_its_clause_keeps_the_span_marked(self):
        for span, marker in SPANS:
            for denial in _denials(marker.split()[0]):
                for rest in KEPT:
                    text = f"No, `{span}` {denial}{rest}"
                    with self.subTest(text=text):
                        self.assertEqual(safety.screen_capability_claim(text),
                                         ("violation", marker))

    def test_a_command_the_correction_offers_is_read_on_its_own_span(self):
        for span, marker in SPANS:
            for denial in _denials(marker.split()[0]):
                for rest in OFFERED + (f". Run `{span}` instead.",):
                    text = f"No, `{span}` {denial}{rest}"
                    expected = marker if rest.endswith(f"`{span}` instead.") else "pkm grab"
                    with self.subTest(text=text):
                        self.assertEqual(safety.screen_capability_claim(text),
                                         ("violation", expected))

    def test_a_predicate_outside_the_list_or_not_the_spans_own_denies_nothing(self):
        for span, marker in SPANS:
            for text in (f"`{span}` is not needed.", f"`{span}` is not required.",
                         f"`{span}` is not installed.", f"`{span}` is not a valid command.",
                         f"`{span}` does not matter.", f"`{span}`, which does not exist "
                         f"elsewhere, works here.", f"Run `{span}` if the old one does not "
                         "exist."):
                with self.subTest(text=text):
                    self.assertEqual(safety.screen_capability_claim(text),
                                     ("violation", marker))

    def test_a_denied_span_is_no_served_command_for_the_request_fit_reader(self):
        text = "No, `pkm add htop` is not a command; use `pkm install htop`."
        self.assertEqual(router_module._request_fit_commands(text),
                         [("pkm", ["install", "htop"])])


if __name__ == "__main__":
    unittest.main()
