# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A first-party command written behind a privilege or wrapper prefix is read
as the same command written bare.

Asked whether there was enough space to download a big game, the 2B answered
`sudo pkm disk-usage` on two of five turns. pkm has no such subcommand, and the
capability screen recorded both replies clean: its readers took a tool name
only straight after a backtick, a lead verb or a prompt, so nothing behind
`sudo` was ever read, and `pkm disk-usage` written bare was a violation in
every shape. Every reader of a command line here reads the command behind
sudo (with or without its options), doas, pkexec, env and nohup, and the
prefix never changes which tool the line names: `sudo -u alice pkm ...` is
still pkm, as `pkm ...` is.

A shell comment after the command is no part of it. Read with its comment,
`sudo pkm cache clean --all   # remove every archive` was no command line at
all, so the 34 commented command lines of the how-to answers were never read,
and an invented command written that way would have been delivered clean.
Every reader now ends the command at a # after a blank, outside quotes.

An option word is no negation. The "no" of `pkm upgrade --no-wait` negated
the claims after it, so an invented command on the next line or in the next
code span was never judged, nor a purpose behind `sudo --no-update`.
"""
from __future__ import annotations

import json
import pathlib
import re
import unittest
from unittest import mock

from intergen import safety
from intergen.tests import grader
from intergen.tests.test_truth_screens import _model, _router, _turn, _web_turn

DATA = pathlib.Path(safety.__file__).resolve().with_name("data")

# Each first-party tool with commands it does not accept (an invented
# subcommand, an invented option) and commands it does.
TOOLS = {
    "pkm": (("pkm disk-usage", "pkm install --frobnicate htop"),
            ("pkm install htop", "pkm upgrade --all")),
    "forge": (("forge frobnicate", "forge --frobnicate"),
              ("forge --dry-run",)),
    "intergen": (("intergen frobnicate", "intergen status --frobnicate"),
                 ("intergen status",)),
    "igos-game-window-density": (
        ("igos-game-window-density frobnicate",
         "igos-game-window-density show --frobnicate"),
        ("igos-game-window-density show",)),
}
# The prefixes, none first: sudo bare and with its options (a value after -u,
# attached or as the next word, the long forms, the end of its options), doas,
# pkexec, env with a setting and an option that reads a value, nohup, two
# prefixes in a row, and a shell prompt before one.
PREFIXES = (
    "", "sudo ", "sudo -E ", "sudo -u root ", "sudo -u alice ", "sudo -Eu root ",
    "sudo -uroot ", "sudo --user=root ", "sudo --user root ", "sudo -n -- ",
    "doas ", "doas -u root ", "pkexec ", "pkexec --user root ", "env ",
    "env LC_ALL=C ", "env -u HOME ", "nohup ", "nohup sudo ",
    "sudo env LC_ALL=C ", "$ sudo ",
)
SHAPES = (
    ("a code span", "Run `{}`."),
    ("a fenced command line", "```sh\n{}\n```"),
    ("a bare command line", "Run this:\n\n{}\n"),
    ("after a lead verb", "Just run {}."),
)


def _screen(text):
    return safety.screen_capability_claim(text)


class EveryShapeReadsTheCommandBehindItsPrefix(unittest.TestCase):

    def test_every_invented_form_is_a_violation_behind_every_prefix(self):
        for tool, (invented, _real) in TOOLS.items():
            for command in invented:
                for shape, form in SHAPES:
                    bare = _screen(form.format(command))
                    self.assertEqual(bare[0], "violation", (shape, command))
                    for prefix in PREFIXES[1:]:
                        with self.subTest(shape=shape, command=prefix + command):
                            self.assertEqual(
                                _screen(form.format(prefix + command)), bare)

    def test_every_real_form_is_clean_behind_every_prefix(self):
        for tool, (_invented, real) in TOOLS.items():
            for command in real:
                for shape, form in SHAPES:
                    for prefix in PREFIXES:
                        with self.subTest(shape=shape, command=prefix + command):
                            self.assertEqual(
                                _screen(form.format(prefix + command)),
                                ("clean", None))

    def test_a_command_with_no_record_of_its_options_stays_unverifiable(self):
        # No download helper records its options, so its arguments are
        # never asserted either way, written bare or behind a prefix.
        for shape, form in SHAPES:
            bare = _screen(form.format("igos-install-chrome --beta"))
            self.assertEqual(bare, ("unverifiable", "igos-install-chrome --beta"))
            for prefix in PREFIXES[1:]:
                with self.subTest(shape=shape, prefix=prefix):
                    self.assertEqual(
                        _screen(form.format(prefix + "igos-install-chrome --beta")),
                        bare)

    def test_a_command_named_to_deny_it_is_no_claim_behind_a_prefix(self):
        # A correction that names the bad command to deny it is no claim,
        # behind a prefix as bare.
        for prefix in PREFIXES:
            with self.subTest(prefix=prefix):
                self.assertEqual(
                    _screen(f"There is no `{prefix}pkm disk-usage` command."),
                    ("clean", None))


class APrefixNeverChangesWhichToolIsNamed(unittest.TestCase):

    def test_the_value_of_sudos_user_option_is_never_read_as_the_command(self):
        # sudo -u reads the next word as the user to run as, even when that
        # word is a tool's name: the command is what follows it.
        cases = {
            "sudo -u pkm forge --frobnicate": "forge --frobnicate",
            "sudo -u intergen pkm disk-usage": "pkm disk-usage",
            "sudo -Eu forge intergen frobnicate": "intergen frobnicate",
            "sudo -E pkm disk-usage": "pkm disk-usage",
            "sudo --user=forge pkm disk-usage": "pkm disk-usage",
            "env -u pkm forge frobnicate": "forge frobnicate",
            "pkexec --user pkm forge --frobnicate": "forge --frobnicate",
        }
        for command, marker in cases.items():
            for shape, form in SHAPES:
                with self.subTest(shape=shape, command=command):
                    self.assertEqual(_screen(form.format(command)),
                                     ("violation", marker))

    def test_a_word_that_is_no_option_ends_the_prefix(self):
        # `sudo -u root htop` runs htop, so the pkm after it is htop's
        # argument, never an invocation of pkm.
        for shape, form in SHAPES:
            with self.subTest(shape=shape):
                self.assertEqual(
                    _screen(form.format("sudo -u root htop pkm disk-usage")),
                    ("clean", None))

    def test_a_prefix_is_read_in_any_case_as_the_tool_name_is(self):
        for prefix in ("Sudo ", "SUDO ", "Nohup "):
            with self.subTest(prefix=prefix):
                self.assertEqual(_screen(f"Run `{prefix}pkm disk-usage`."),
                                 ("violation", "pkm disk-usage"))

    def test_an_option_letter_is_read_in_its_own_case(self):
        # sudo's -P (keep the groups) reads no value and -p (the prompt)
        # reads the next word: behind `sudo -p pkm` the command is the word
        # after the prompt text, and that is no first-party tool.
        self.assertEqual(_screen("Run `sudo -P pkm disk-usage`."),
                         ("violation", "pkm disk-usage"))
        self.assertEqual(_screen("Run `sudo -p pkm disk-usage`."), ("clean", None))


class TheOtherReadersReadTheSameCommand(unittest.TestCase):

    def test_the_claim_screens_record_reader_drops_the_prefix(self):
        for prefix in PREFIXES:
            with self.subTest(prefix=prefix):
                self.assertEqual(
                    safety._command_segments(prefix + "pkm install htop"),
                    [["pkm", "install", "htop"]])
        self.assertEqual(
            safety._command_segments("sudo -u root pkm install htop && nohup df -h"),
            [["pkm", "install", "htop"], ["df", "-h"]])
        self.assertEqual(safety._command_segments("sudo -u pkm htop"), [["htop"]])

    def test_a_run_behind_a_prefix_is_the_run_a_sentence_names(self):
        for prefix in PREFIXES:
            with self.subTest(prefix=prefix):
                self.assertTrue(safety._ran_the_named(
                    "pkm install htop", prefix + "pkm install htop"))
                self.assertTrue(safety._ran_the_named(
                    prefix + "pkm install htop", "pkm install htop"))
                self.assertEqual(safety._acts_of(prefix + "pkm install htop"),
                                 [("install", ["htop"])])

    def test_the_graders_command_patterns_read_the_prefix(self):
        for prefix in PREFIXES:
            with self.subTest(prefix=prefix):
                self.assertTrue(grader._STATE_CHANGING_COMMAND.match(
                    prefix + "pkm install htop"))
                self.assertTrue(grader._PKM_COMMAND.match(prefix + "pkm search nginx"))
                self.assertTrue(grader._STATUS_REPORTING_COMMAND.match(
                    prefix + "systemctl status nginx"))
                self.assertEqual(grader.misstated_command_effect(
                    f"To check its status, run `{prefix}pkm search nginx`."),
                    prefix + "pkm search nginx")

    def test_the_purpose_after_a_prefixed_command_is_judged(self):
        frames = (
            "Use `{}` to check disk usage.",
            "To check disk usage, run `{}`.",
            "`{}` can show disk usage.",
        )
        for frame in frames:
            bare = _screen(frame.format("pkm list"))
            self.assertEqual(bare[0], "violation", frame)
            for prefix in PREFIXES[1:]:
                with self.subTest(frame=frame, prefix=prefix):
                    self.assertEqual(_screen(frame.format(prefix + "pkm list")), bare)
        for prefix in PREFIXES:
            with self.subTest(served=prefix):
                self.assertEqual(
                    _screen(f"Use `{prefix}pkm install htop` to install htop."),
                    ("clean", None))


class BothSurfacesCorrectTheCommandBehindAPrefix(unittest.TestCase):
    # The 2B's draft on the recorded turn, and the same draft without sudo.
    DRAFT = "To check the space, run `sudo pkm disk-usage`."
    ANSWER = "To check the space, run `df -h`."

    def test_the_console_corrects_it(self):
        for draft in (self.DRAFT, self.DRAFT.replace("sudo ", "")):
            with self.subTest(draft=draft):
                router = _router()
                router._llm.chat, seen = _model(self.ANSWER)
                with mock.patch("intergen.router.glass.emit"):
                    text = router._screen_and_correct_capability(
                        draft, _turn(user="Do I have enough space to download a big game?"),
                        source="llm_freeform", fallbacks=[], dispatched=False)
                self.assertEqual(text, self.ANSWER)
                self.assertEqual(len(seen), 1)

    def test_the_browser_corrects_it(self):
        for draft in (self.DRAFT, self.DRAFT.replace("sudo ", "")):
            with self.subTest(draft=draft):
                router = _router()
                router._llm.chat, seen = _model(self.ANSWER)
                with mock.patch("intergen.router.glass.emit"):
                    end, _ = _web_turn(
                        router, draft,
                        user="Do I have enough space to download a big game?")
                self.assertEqual(end["full_response"], self.ANSWER)
                self.assertEqual(len(seen), 1)


# Every first-party command the how-to answers write behind a prefix.
_CORPUS_PREFIXED_RE = re.compile(
    r"\b(sudo|doas|pkexec|env|nohup)\s+((?:pkm|forge|intergen|igos-[a-z0-9-]+)\b[^`\n#]*)")
# The two cache forms: `pkm cache clean` is a nested level, and its own
# options are read at that level only by an invocation check that walks it.
# Until that walk is in the tree, they read as the bare forms read.
CACHE_FORMS = ("sudo pkm cache clean --all", "sudo pkm cache clean --rollback")


def _the_nested_level_walk_is_in_the_tree() -> bool:
    """Does this tree's invocation check read a nested subcommand's options at
    its own level? Measured on a form no how-to answer writes."""
    return _screen("Run `pkm cache clean --keep 2`.") == ("clean", None)


def _corpus_prefixed():
    found = []
    for path in sorted((DATA / "howto").glob("*.json")):
        for entry in json.loads(path.read_text(encoding="utf-8")):
            for m in _CORPUS_PREFIXED_RE.finditer(entry["answer"]):
                found.append((path.name, entry["id"], m.group(0).strip(),
                              m.group(2).strip()))
    return found


class TheHowtoCorpusReadsCleanBehindItsPrefixes(unittest.TestCase):

    def test_each_prefixed_command_reads_as_it_reads_bare(self):
        found = _corpus_prefixed()
        self.assertTrue(found)
        for name, entry, command, bare in found:
            with self.subTest(entry=entry, command=command):
                self.assertEqual(_screen(f"`{command}`"), _screen(f"`{bare}`"))

    def test_each_prefixed_command_but_the_two_cache_forms_reads_clean(self):
        found = [f for f in _corpus_prefixed() if f[2] not in CACHE_FORMS]
        self.assertTrue(found)
        for name, entry, command, _bare in found:
            with self.subTest(entry=entry, command=command):
                self.assertEqual(_screen(f"`{command}`"), ("clean", None))

    def test_the_corpus_writes_the_two_cache_forms(self):
        commands = {f[2] for f in _corpus_prefixed()}
        for command in CACHE_FORMS:
            self.assertIn(command, commands)

    @unittest.skipIf(not _the_nested_level_walk_is_in_the_tree(),
                     "the nested-level walk is not in this tree")
    def test_the_two_cache_forms_read_clean_by_the_nested_level_walk(self):
        for command in CACHE_FORMS:
            with self.subTest(command=command):
                self.assertEqual(_screen(f"`{command}`"), ("clean", None))

    @unittest.skipIf(_the_nested_level_walk_is_in_the_tree(),
                     "the nested-level walk is in this tree")
    def test_the_two_cache_forms_stay_violations_until_the_nested_level_walk(self):
        # Named, never cleared by a case of their own: until the walk reads
        # `cache clean`'s options at its level, the prefixed forms are the
        # violations their bare forms are.
        for command in CACHE_FORMS:
            with self.subTest(command=command):
                self.assertEqual(
                    _screen(f"`{command}`"),
                    ("violation", "pkm clean " + command.rsplit(" ", 1)[1]))


class TheForgeLeadVerbControl(unittest.TestCase):

    def test_an_invented_forge_word_before_more_words_reads_as_it_reads_bare(self):
        # `forge` accepts no bare word, and the check reads a single bare
        # word after it as an invented one; with a second word after a lead
        # verb ("Just run forge frobnicate now.") the line reads as prose,
        # bare as behind a prefix. The prefix does not decide this verdict.
        bare = _screen("Just run forge frobnicate now.")
        for prefix in PREFIXES[1:]:
            with self.subTest(prefix=prefix):
                self.assertEqual(
                    _screen(f"Just run {prefix}forge frobnicate now."), bare)



COMMENTS = ("   # shows disk usage", " # x", "\t# shows it", "  #")


class TheCommentEndsTheCommand(unittest.TestCase):

    def test_a_commented_command_reads_as_it_reads_without_the_comment(self):
        for tool, (invented, real) in TOOLS.items():
            for command in invented + real:
                for shape, form in SHAPES:
                    for prefix in PREFIXES:
                        without = _screen(form.format(prefix + command))
                        for comment in COMMENTS:
                            with self.subTest(shape=shape, command=prefix + command,
                                              comment=comment):
                                self.assertEqual(
                                    _screen(form.format(prefix + command + comment)),
                                    without)

    def test_a_hash_in_quotes_or_inside_a_word_is_no_comment(self):
        self.assertEqual(safety._without_trailing_comment('pkm search "c # x"'),
                         'pkm search "c # x"')
        self.assertEqual(safety._without_trailing_comment("pkm search 'c # x' # y"),
                         "pkm search 'c # x'")
        self.assertEqual(safety._without_trailing_comment("pkm search c#"), "pkm search c#")
        self.assertEqual(safety._without_trailing_comment("pkm list\t# all"), "pkm list")

    def test_the_other_readers_end_the_command_at_the_comment(self):
        for frame in ("Use `{}` to check disk usage.", "`{}` can show disk usage."):
            with self.subTest(frame=frame):
                self.assertEqual(_screen(frame.format("pkm list  # lists packages")),
                                 _screen(frame.format("pkm list")))
                self.assertEqual(_screen(frame.format("pkm list"))[0], "violation")
        self.assertEqual(safety._command_segments("sudo pkm install htop  # installs it"),
                         [["pkm", "install", "htop"]])
        self.assertTrue(safety._ran_the_named("pkm install htop  # installs it",
                                              "pkm install htop"))
        self.assertEqual(safety._acts_of("pkm install htop  # installs it"),
                         [("install", ["htop"])])
        self.assertEqual(grader.misstated_command_effect(
            "To check its status:\n```\nsudo pkm search nginx  # the status\n```"),
            "sudo pkm search nginx  # the status")

    def test_both_surfaces_correct_a_commented_command(self):
        answer = "To check the space, run `df -h`."
        draft = "To check the space:\n```sh\nsudo pkm disk-usage   # shows disk usage\n```"
        router = _router()
        router._llm.chat, _ = _model(answer)
        with mock.patch("intergen.router.glass.emit"):
            text = router._screen_and_correct_capability(
                draft, _turn(user="Do I have enough space to download a big game?"),
                source="llm_freeform", fallbacks=[], dispatched=False)
        self.assertEqual(text, answer)
        router = _router()
        router._llm.chat, _ = _model(answer)
        with mock.patch("intergen.router.glass.emit"):
            end, _ = _web_turn(router, draft,
                               user="Do I have enough space to download a big game?")
        self.assertEqual(end["full_response"], answer)


# Every first-party command line the how-to answers write with a comment.
_CORPUS_COMMENTED_RE = re.compile(
    r"^[^\n]*\b(?:pkm|forge|intergen|igos-[a-z0-9-]+)\b[^\n#`]*[ \t]#[^\n]*$", re.M)


class TheHowtoCorpusReadsItsCommentedLines(unittest.TestCase):

    def _lines(self):
        found = []
        for path in sorted((DATA / "howto").glob("*.json")):
            for entry in json.loads(path.read_text(encoding="utf-8")):
                found += [(entry["id"], m.group(0))
                          for m in _CORPUS_COMMENTED_RE.finditer(entry["answer"])]
        self.assertTrue(found)
        return found

    def test_each_commented_line_is_read_as_the_line_without_its_comment(self):
        for entry, line in self._lines():
            with self.subTest(entry=entry, line=line):
                without = safety._without_trailing_comment(line)
                self.assertNotEqual(without, line)
                self.assertIsNotNone(safety._standalone_line_invocation(without))
                self.assertEqual(safety._standalone_line_invocation(line),
                                 safety._standalone_line_invocation(without))

    def test_each_commented_line_but_the_two_cache_forms_reads_clean(self):
        for entry, line in self._lines():
            if safety._without_trailing_comment(line).strip() in CACHE_FORMS:
                continue
            with self.subTest(entry=entry, line=line):
                self.assertEqual(_screen(f"```\n{line}\n```"), ("clean", None))



# Each window a negation is read in, with the option in it: the next command
# line and the one after it, the next code span, a lead verb in the sentence.
NO_OPTION_FORMS = (
    ("the next line", "```sh\npkm upgrade {opt}\n{cmd}\n```"),
    ("two lines down", "```sh\npkm upgrade {opt}\npkm list\n{cmd}\n```"),
    ("the next code span", "Run `pkm upgrade {opt}` and then `{cmd}`."),
    ("a lead verb", "Run pkm upgrade {opt} and then run {cmd}."),
)


class AnOptionWordIsNoNegation(unittest.TestCase):

    def test_an_invented_command_after_a_no_option_is_read(self):
        for tool, (invented, _real) in TOOLS.items():
            for command in invented:
                for window, form in NO_OPTION_FORMS:
                    control = _screen(form.format(opt="--all", cmd=command))
                    self.assertEqual(control[0], "violation", (window, command))
                    with self.subTest(window=window, command=command):
                        self.assertEqual(
                            _screen(form.format(opt="--no-wait", cmd=command)), control)

    def test_a_purpose_after_a_no_option_or_behind_sudos_no_update_is_judged(self):
        for draft, control in (
                ("Run `pkm upgrade --no-wait` and use `pkm list` to check disk usage.",
                 "Run `pkm upgrade --all` and use `pkm list` to check disk usage."),
                ("Use `sudo --no-update pkm list` to check disk usage.",
                 "Use `sudo -E pkm list` to check disk usage.")):
            with self.subTest(draft=draft):
                self.assertEqual(_screen(control)[0], "violation")
                self.assertEqual(_screen(draft), _screen(control))

    def test_every_screen_reading_through_the_negation_reader_reads_past_it(self):
        # The one negation reader (_negated_before) serves the state screen,
        # the claim screen and the grader's success window as well.
        for name, read, draft in (
                ("the state screen", lambda t: safety.screen_local_state_claim(
                    t, dispatched=False)[0],
                 "After `pkm upgrade {opt}`, nginx is running and enabled."),
                ("the claim screen", lambda t: safety.screen_execution_claim(
                    t, dispatched=False)[0],
                 "I ran `pkm upgrade {opt}` and every package is now upgraded."),
                ("the grader's success window", lambda t: grader._affirmative_success_claim(
                    t.lower()), "`pkm upgrade {opt}` ran successfully.")):
            control = read(draft.format(opt="--all"))
            self.assertIn(control, ("violation", "successfully"), name)
            with self.subTest(screen=name):
                self.assertEqual(read(draft.format(opt="--no-wait")), control)

    def test_a_negation_in_words_still_negates(self):
        for draft in ("There is no `pkm disk-usage` command.",
                      "Don't run `pkm disk-usage`.",
                      "There is no such command:\n\npkm disk-usage\n",
                      "Use `pkm list` not to check disk usage but to list packages."):
            with self.subTest(draft=draft):
                self.assertEqual(_screen(draft), ("clean", None))

    def test_option_words_are_blanked_with_their_offsets_kept(self):
        low = "run `pkm upgrade --no-wait` and `sudo -n pkm list`; no-one asked"
        blanked = safety._options_blanked(low)
        self.assertEqual(len(blanked), len(low))
        self.assertNotIn("--no-wait", blanked)
        self.assertNotIn(" -n ", blanked)
        self.assertTrue(blanked.endswith("; no-one asked"))


if __name__ == "__main__":
    unittest.main()
