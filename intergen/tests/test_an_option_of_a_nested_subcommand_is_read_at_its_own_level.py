# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""An option of a nested subcommand is read at its own level.

Answered with `pkm cache clean --keep 2`, a real command with a real option,
the capability screen marked it "pkm clean --keep", and the honest fallback
told the person that `pkm clean --keep` is not a command pkm accepts. The
invocation check looked the nested level up by its name in the tool's own
table, where it is not, so it kept only the global options, and every option
of the nested level read as an invented one. The check now takes each level
from the level it is in, by its name or an alias, and its marker names every
subcommand word it walked.

Every cell reads its levels and options from the shipped surface.
"""

from __future__ import annotations

import unittest

from intergen import safety

INVENTED_OPTION = "--no-such-option"
INVENTED_SUBCOMMAND = "no-such-subcommand"


def _levels(min_depth: int, max_depth: int = 99) -> "list[tuple[list[str], dict]]":
    """(the command words, the level's spec) for every subcommand level of every
    introspected tool in the surface from `min_depth` to `max_depth`
    subcommands deep."""
    found: list[tuple[list[str], dict]] = []

    def walk(words: "list[str]", spec: dict) -> None:
        for name, sub in (spec.get("subcommands") or {}).items():
            if min_depth <= len(words) <= max_depth:
                found.append((words + [name], sub))
            walk(words + [name], sub)

    for tool, spec in safety._tool_surface().items():
        if spec.get("introspected"):
            walk([tool], spec)
    return found


def _with_each_option(words: "list[str]", spec: dict) -> "list[str]":
    """The command `words` with each option of its level, a value after each
    option that takes one."""
    commands = []
    for flag in spec.get("flags") or []:
        value = ((flag.get("choices") or ["1"])[0]
                 if flag.get("takes_value") else None)
        for name in flag.get("names", []):
            commands.append(" ".join(words + [name] + ([value] if value else [])))
    return commands


def _by_each_alias(words: "list[str]", spec: dict) -> "list[list[str]]":
    return [words] + [words[:-1] + [alias] for alias in spec.get("aliases") or []]


class ANestedLevelsOptionsAreItsOwn(unittest.TestCase):
    def test_the_surface_has_a_nested_level(self):
        # Without one, every cell below would pass on nothing.
        self.assertTrue(_levels(min_depth=2))

    def test_every_option_of_a_nested_level_is_accepted(self):
        for words, spec in _levels(min_depth=2):
            for named in _by_each_alias(words, spec):
                for command in _with_each_option(named, spec):
                    with self.subTest(command):
                        self.assertEqual(
                            safety.screen_capability_claim(f"Run `{command}`."),
                            ("clean", None))

    def test_every_option_of_a_first_level_subcommand_is_accepted(self):
        for words, spec in _levels(min_depth=1, max_depth=1):
            for named in _by_each_alias(words, spec):
                for command in _with_each_option(named, spec):
                    with self.subTest(command):
                        self.assertEqual(
                            safety.screen_capability_claim(f"Run `{command}`."),
                            ("clean", None))

    def test_an_invented_option_of_a_nested_level_is_named_with_its_parents(self):
        for words, _spec in _levels(min_depth=2):
            command = " ".join(words + [INVENTED_OPTION])
            with self.subTest(command):
                self.assertEqual(
                    safety.screen_capability_claim(f"Run `{command}`."),
                    ("violation", command))

    def test_an_invented_subcommand_under_a_parent_is_named_with_it(self):
        for words, spec in _levels(min_depth=1):
            if not spec.get("subcommands"):
                continue
            command = " ".join(words + [INVENTED_SUBCOMMAND])
            with self.subTest(command):
                self.assertEqual(
                    safety.screen_capability_claim(f"Run `{command}`."),
                    ("violation", command))


if __name__ == "__main__":
    unittest.main()
