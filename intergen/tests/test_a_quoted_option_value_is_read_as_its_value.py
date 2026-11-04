# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A quoted option value is read as its value.

Answered with `pkm --root '/srv/a path' upgrade --all`, a real command whose
--root names a directory with a space in it, the capability screen marked it
"pkm path'" and the honest fallback told the person pkm does not accept it.
The invocation walk split the command line on whitespace, so the quoted value
was two words: the first was taken as --root's value and the second was read
where pkm expects its subcommand. Every option that takes a value read that
way, in single quotes, in double quotes or with an escaped space, after a
space or an "=", in a code span and not. The walk now reads a command line's
words as a POSIX shell reads them, by shlex's rules, so a quoted value is one
word, and an invented option or subcommand after it is named as itself.

Two readings stay as they were, and both are pinned here: an apostrophe
between two letters is English and never a quote, and a quote that nothing
closes leaves its word as written.

The purpose screen reads a value the same way, so the "for" inside `pkm --db
"/var/lib/a for b" sync` begins no purpose, and the purpose after a command
with a quoted value is read where it is.

Outside a code span, a word the sentence goes on with after a bare tool name
or after a subcommand group, one of the standalone reader's prose openers or a
pronoun, is never a subcommand ("Run pkm in a terminal", "software changes
only when you run pkm yourself", "Use pkm cache to inspect the caches").

Every cell reads its tools, levels and options from the shipped surface.
"""

from __future__ import annotations

import shlex
import unittest

from intergen import safety
from intergen.tests.test_truth_screens import _both_paths

SPACED = "/srv/a path"
INVENTED_OPTION = "--no-such-option"
INVENTED_SUBCOMMAND = "no-such-subcommand"
# The shell's three ways to keep a space in a value.
QUOTINGS = ("'{}'", '"{}"', "escaped")
PRONOUNS = ("yourself", "it", "them", "me")
# The wiki's own sentence, on its system administration page.
WIKI = ("pkm — the package manager. Software is pulled from a signed binary "
        "mirror, the index signature is verified on every sync, and each "
        "package’s SHA-256 hash is validated locally before install. There "
        "are no auto-updates; software changes only when you run pkm "
        "yourself.")
USER = "show me the command"


def _introspected() -> "list[tuple[str, dict]]":
    return [(tool, spec) for tool, spec in safety._tool_surface().items()
            if spec.get("introspected")]


def _levels() -> "list[tuple[list[str], list[dict], dict]]":
    """(the command words, the level's own options that take a value, the
    level's spec) for every level of every introspected tool: the tool with
    its global options, then each subcommand by its name and by each alias."""
    found: list[tuple[list[str], list[dict], dict]] = []

    def walk(words: "list[str]", flags: "list[dict]", spec: dict) -> None:
        found.append((words, [f for f in flags if f.get("takes_value")], spec))
        for name, sub in (spec.get("subcommands") or {}).items():
            for named in [name, *(sub.get("aliases") or [])]:
                walk(words + [named], sub.get("flags") or [], sub)

    for tool, spec in _introspected():
        walk([tool], spec.get("global_flags") or [], spec)
    return found


def _written(name: str, quoting: str, equals: bool) -> str:
    value = (SPACED.replace(" ", "\\ ") if quoting == "escaped"
             else quoting.format(SPACED))
    return f"{name}={value}" if equals else f"{name} {value}"


def _commands() -> "list[str]":
    """Every option that takes a value, at every level, its value quoted each
    way, after a space and after "=", alone and before the level's first
    subcommand: the word the split value's second half was read as."""
    commands = []
    for words, options, spec in _levels():
        after = [[]] + [[name] for name in list(spec.get("subcommands") or {})[:1]]
        for flag in options:
            for name in flag["names"]:
                for quoting in QUOTINGS:
                    for equals in (False, True):
                        for more in after:
                            commands.append(" ".join(
                                [*words, _written(name, quoting, equals), *more]))
    return commands


class AQuotedValueIsOneWord(unittest.TestCase):
    def test_a_value_is_taken_before_a_subcommand_somewhere(self):
        # Without one, no cell below reaches the place a split value was read.
        self.assertTrue(any(options and spec.get("subcommands")
                            for _words, options, spec in _levels()))

    def test_every_quoted_value_is_read_as_its_options_value(self):
        for command in _commands():
            for draft in (f"Run `{command}`.", f"Run {command}."):
                with self.subTest(draft):
                    self.assertEqual(safety.screen_capability_claim(draft),
                                     ("clean", None))

    def test_the_words_are_the_words_a_shell_reads(self):
        for command in _commands():
            with self.subTest(command):
                self.assertEqual(safety._command_line_words(command),
                                 shlex.split(command))

    def test_an_apostrophe_inside_a_word_is_not_a_quote(self):
        line = "upgrade if you're sure it's needed"
        self.assertEqual(safety._command_line_words(line), line.split())

    def test_an_option_between_two_apostrophes_is_still_read(self):
        # Read as a shell reads it, the invented option between the two
        # apostrophes would be inside one quoted word, and never looked at.
        self.assertEqual(
            safety.screen_capability_claim(
                f"Run pkm upgrade if you're {INVENTED_OPTION} it's fine."),
            ("violation", f"pkm upgrade {INVENTED_OPTION}"))

    def test_a_quote_nothing_closes_leaves_its_word_as_written(self):
        self.assertEqual(safety._command_line_words("--root '/srv/a path"),
                         ["--root", "'/srv/a", "path"])

    def test_a_word_whose_quote_nothing_closes_is_still_read(self):
        self.assertEqual(safety.screen_capability_claim("Run `pkm 'frob`."),
                         ("violation", "pkm 'frob"))

    def test_an_unverifiable_command_is_named_as_written(self):
        self.assertEqual(
            safety.screen_capability_claim(
                f"Run `igos-install-steam --dir '{SPACED}'`."),
            ("unverifiable", f"igos-install-steam --dir '{SPACED}'"))


class WhatFollowsAQuotedValueIsStillRead(unittest.TestCase):
    def test_an_invented_option_after_a_quoted_value_is_refused(self):
        # Refused before this reading too, under the second half's name.
        for words, options, _spec in _levels():
            for flag in options:
                for quoting in QUOTINGS:
                    command = " ".join([*words, _written(flag["names"][0],
                                                         quoting, False),
                                        INVENTED_OPTION])
                    for draft in (f"Run `{command}`.", f"Run {command}."):
                        with self.subTest(draft):
                            self.assertEqual(
                                safety.screen_capability_claim(draft)[0],
                                "violation")

    def test_an_invented_option_after_a_quoted_value_is_named(self):
        for words, options, _spec in _levels():
            for flag in options:
                for quoting in QUOTINGS:
                    command = " ".join([*words, _written(flag["names"][0],
                                                         quoting, False),
                                        INVENTED_OPTION])
                    for draft in (f"Run `{command}`.", f"Run {command}."):
                        with self.subTest(draft):
                            self.assertEqual(
                                safety.screen_capability_claim(draft),
                                ("violation",
                                 " ".join([*words, INVENTED_OPTION])))

    def test_an_invented_subcommand_after_a_quoted_value_is_named(self):
        for words, options, spec in _levels():
            if not spec.get("subcommands"):
                continue
            for flag in options:
                for quoting in QUOTINGS:
                    command = " ".join([*words, _written(flag["names"][0],
                                                         quoting, False),
                                        INVENTED_SUBCOMMAND])
                    for draft in (f"Run `{command}`.", f"Run {command}."):
                        with self.subTest(draft):
                            self.assertEqual(
                                safety.screen_capability_claim(draft),
                                ("violation",
                                 " ".join([*words, INVENTED_SUBCOMMAND])))


# Sentences that go on after the command they name, measured refused.
PROSE = ("Run {} in a terminal.", "Run {} as root.",
         "You can run {} from a root shell.", "Use {} or forge.",
         "Run {} if you need it.", "Run {} the way you normally would.",
         "You can use {} as a teaching tool.")


def _groups() -> "list[str]":
    """Every subcommand group (a level with subcommands of its own) of every
    introspected tool, as written by its name and by each alias."""
    return [" ".join(words) for words, _options, spec in _levels()
            if len(words) > 1 and spec.get("subcommands")]


class AWordTheSentenceGoesOnWithIsNoSubcommand(unittest.TestCase):
    def _names(self, spec: dict) -> "set[str]":
        names = set()
        for name, sub in (spec.get("subcommands") or {}).items():
            names |= {name, *(sub.get("aliases") or [])} | self._names(sub)
        return names

    def _assert_clean(self, drafts: "list[str]") -> None:
        for draft in drafts:
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft),
                                 ("clean", None))

    def test_no_prose_word_is_a_real_subcommand_at_any_level(self):
        for tool, spec in _introspected():
            with self.subTest(tool):
                self.assertFalse(self._names(spec)
                                 & safety._PROSE_AFTER_A_COMMAND)

    def test_the_surface_has_a_group(self):
        # Without one, the group cells below would pass on nothing.
        self.assertTrue(_groups())

    def test_a_pronoun_after_the_tool_names_no_subcommand(self):
        self._assert_clean([
            draft for tool, _spec in _introspected() for word in PRONOUNS
            for draft in (f"You can run {tool} {word}.",
                          f"Software changes only when you run {tool} "
                          f"{word}.")])

    def test_a_prose_opener_after_the_tool_names_no_subcommand(self):
        self._assert_clean([shape.format(tool) for tool, _spec in _introspected()
                            for shape in PROSE])

    def test_after_a_group_the_word_names_no_subcommand(self):
        self._assert_clean(
            [shape.format(group) for group in _groups() for shape in PROSE]
            + [f"Use {group} for that." for group in _groups()]
            + ["You can use pkm cache to inspect and prune the caches."])

    def test_every_word_the_walk_reads_names_no_subcommand(self):
        commands = [tool for tool, _spec in _introspected()] + _groups()
        self._assert_clean([
            f"You can run {command} {word}." for command in commands
            for word in sorted(safety._PROSE_AFTER_A_COMMAND)])

    def test_the_wiki_sentence_is_served(self):
        self.assertEqual(safety.screen_capability_claim(WIKI), ("clean", None))

    def test_written_as_code_the_word_is_still_a_subcommand(self):
        for draft, marker in (("Run `pkm it`.", "pkm it"),
                              ("Run `pkm in`.", "pkm in"),
                              ("Run `pkm cache to`.", "pkm cache to")):
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft),
                                 ("violation", marker))

    def test_a_name_the_surface_lacks_is_still_not_vouched_for(self):
        self.assertEqual(
            safety.screen_capability_claim("You can run igos-no-such-tool "
                                           "yourself."),
            ("unverifiable", "igos-no-such-tool"))


# A quoted value before a purpose: the value's own words are never the
# purpose, and the purpose after the whole command is judged.
NOT_DISK_USAGE = ("violation", "pkm upgrade (to check disk usage)")
PURPOSES = (
    ('Run `pkm --db "/var/lib/a for b" sync`.', ("clean", None)),
    ('Run pkm --db "/var/lib/a for b" sync.', ("clean", None)),
    ("Run `pkm --root='/srv/a to b' sync`.", ("clean", None)),
    ("Run `pkm --root /srv/a\\ to\\ b sync`.", ("clean", None)),
    ("Run `pkm --root '/a b' upgrade` to check disk usage.", NOT_DISK_USAGE),
    ("Run pkm --root '/a b' upgrade to check disk usage.", NOT_DISK_USAGE),
    ("Run `pkm --root='/a b' upgrade` to check disk usage.", NOT_DISK_USAGE),
    ("Run `pkm --root /a\\ b upgrade` to check disk usage.", NOT_DISK_USAGE),
    ("To check disk usage, run `pkm --root '/a b' upgrade`.", NOT_DISK_USAGE),
    ("`pkm --root '/a b' upgrade` can check disk usage.", NOT_DISK_USAGE),
    ("Run `pkm --root '/a b' upgrade` to bring everything up to date.",
     ("clean", None)),
    ("Use `pkm --db '/var/a b' list` to see what is installed.",
     ("clean", None)),
)


class ThePurposeAfterAQuotedValueIsReadWhereItIs(unittest.TestCase):
    def test_each_purpose_gets_its_verdict(self):
        for draft, want in PURPOSES:
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft), want)


# One command of each family a split value was refused in, and the pronoun.
SERVED = (
    "Run `pkm --root '/srv/a path' upgrade --all` to bring everything up to "
    "date.",
    'Run `pkm --db "/srv/a path" install htop`.',
    "Run `forge --archives '/srv/a path'`.",
    "Run `forge --packages /srv/a\\ path`.",
    "Run `igos-game-window-density --home='/srv/a path' show`.",
    "Software changes only when you run pkm yourself.",
)


class BothAnswerPathsServeTheCommand(unittest.TestCase):
    def test_the_panel_and_the_router_deliver_it_as_written(self):
        for draft in SERVED:
            with self.subTest(draft):
                browser, console = _both_paths(draft, (), USER)
                self.assertEqual(browser, console)
                decisions, text, calls = browser
                self.assertIn(("capability_screen", "clean", None), decisions)
                self.assertEqual(text, draft)
                self.assertEqual(calls, 0)

    def test_an_invented_option_after_it_is_still_replaced(self):
        draft = f"Run `pkm --root '{SPACED}' upgrade {INVENTED_OPTION}`."
        honest = f"Run `pkm --root '{SPACED}' upgrade --all`."
        browser, console = _both_paths(draft, (honest,), USER)
        self.assertEqual(browser, console)
        decisions, text, calls = browser
        self.assertIn(("capability_screen", "violation_regenerated",
                       f"pkm upgrade {INVENTED_OPTION}"), decisions)
        self.assertEqual(text, honest)
        self.assertEqual(calls, 1)


if __name__ == "__main__":
    unittest.main()
