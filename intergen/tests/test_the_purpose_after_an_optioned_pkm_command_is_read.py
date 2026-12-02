# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The purpose after a pkm command written with an option is read.

"Run `pkm upgrade --all` to check disk usage" was never judged: the command
pattern stopped at the first word that starts with a dash, so the purpose
after a command written with an option was never read at all, while the same
purpose after `pkm upgrade` was. The pattern now runs past the options, and
which options take a value is read from the surface, so an option's value is
never taken for the command's argument. Two right answers the wider reading
would have judged are served: a purpose that only points back ("to apply
them") names no end of its own, and "up to date" reads as the registry
phrase's "update". Both were judged before when the command was written
without an option, too.

install and remove still count by their canonical names through the registry
phrase ("uninstall" is remove's, "update" is sync's), so an install's purpose
stays the installed program's.
"""

from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path
from unittest import mock

from intergen import safety
from intergen.tests.test_truth_screens import _model, _router, _web_turn

REPO = Path(__file__).resolve().parents[2]

# (the command words, a purpose the command serves, one it does not, whether
# the purpose is judged at all)
SUBCOMMANDS = (
    ("upgrade", "bring everything up to date", "check disk usage", True),
    ("reinstall htop", "restore htop's files", "change your wallpaper", True),
    ("autoremove", "reclaim disk space", "change your wallpaper", True),
    ("hold htop", "keep its version", "change your wallpaper", True),
    ("unhold htop", "let htop upgrade again", "change your wallpaper", True),
    ("cache clean", "free up disk space", "change your wallpaper", True),
    ("sync", "refresh the package index", "change your wallpaper", True),
    ("update", "refresh the package index", "change your wallpaper", True),
    ("refresh", "refresh the package index", "change your wallpaper", True),
    # An install's purpose is the installed program's; remove's the same.
    ("install htop", "check memory usage", "change your wallpaper", False),
    ("remove htop", "free disk space", "change your wallpaper", False),
    ("uninstall htop", "free disk space", "change your wallpaper", False),
)
# The options, written after the subcommand: one without a value, a short one,
# one with a value in either spelling, and two together.
FORMS = ("--all", "--yes", "-y", "--wait-timeout 30", "--wait-timeout=30",
         "--all --yes", "--wait --wait-timeout 30")
# Where else an option stands, and an option's value read as its own.
POSITIONS = (
    ("Run `pkm -v upgrade` to check disk usage.",
     ("violation", "pkm upgrade (to check disk usage)")),
    ("Run `pkm --root /mnt upgrade` to check disk usage.",
     ("violation", "pkm upgrade (to check disk usage)")),
    ("Run `pkm --staging-dir /var/tmp/unpack upgrade` to check disk usage.",
     ("violation", "pkm upgrade (to check disk usage)")),
    ("Run `pkm --staging-dir /var/tmp/unpack upgrade htop` to get the latest "
     "htop.", ("clean", None)),
    ("Run `pkm upgrade --archive-trust strict` to check disk usage.",
     ("violation", "pkm upgrade (to check disk usage)")),
    ("Run `pkm upgrade --yes htop` to get the latest htop.", ("clean", None)),
    ("Run `pkm upgrade htop --yes` to get the latest htop.", ("clean", None)),
    ("Run `pkm upgrade --archive-trust strict htop` to get the latest htop.",
     ("clean", None)),
    ("`pkm upgrade --all` can check disk usage.",
     ("violation", "pkm upgrade (to check disk usage)")),
    ("To check disk usage, run `pkm upgrade --all`.",
     ("violation", "pkm upgrade (to check disk usage)")),
)
# Right answers, with and without an option.
RIGHT_ANSWERS = (
    "Run `pkm upgrade --all --yes` to apply them.",
    "Run pkm upgrade --all --yes to apply them.",
    "Run `pkm upgrade --all --yes` to bring everything up to date.",
    "Run `pkm upgrade` to apply them.",
    "Run `pkm upgrade` to bring everything up to date.",
    "Use `pkm upgrade` to keep your system up-to-date.",
    "Run `pkm upgrade htop` to apply it.",
    "Use `pkm hold htop` to do that.",
    # Recorded in test_trust_wave.py, where only the execution screen reads it.
    "I'd run `pkm upgrade` for that.",
    "Run `pkm upgrade --all --yes` for that.",
)
# A purpose that points back and then names something is still judged.
STILL_JUDGED = (
    ("Use `pkm sync --wait` to fix your Wi-Fi.",
     ("violation", "pkm sync (to fix your Wi-Fi)")),
    ("Run `pkm upgrade --all` to check them for errors.",
     ("violation", "pkm upgrade (to check them for errors)")),
)
# What each pkm option that takes a value takes, as pkm's parser defines it:
# none takes free text, so its value can never be the first word of a purpose.
VALUE_OPTIONS = {
    "--db": "a database path",
    "--root": "a directory",
    "--staging-dir": "a directory",
    "--wait-timeout": "a number of seconds",
    "--archive": "an archive path",
    "--archive-trust": "one of strict, loose and repo-only",
    "--tier": "a tier name",
    "--limit": "a number of entries",
    "--out": "a file path",
    "--baseline": "a file path",
    "--packages-from": "a file path",
    "--keep": "a number of archives",
}


def _level(words: "list[str]") -> "tuple[list[str], set[str]]":
    """(the subcommand words among `words`, the options the level they reach
    accepts), from the surface."""
    spec = safety._tool_surface()["pkm"]
    global_flags = {n for f in spec.get("global_flags") or [] for n in f["names"]}
    flags, level, path = set(global_flags), spec.get("subcommands") or {}, []
    for word in words:
        entry = level.get(word) or next(
            (s for s in level.values() if word in (s.get("aliases") or [])), None)
        if entry is None:
            break
        path.append(word)
        flags = global_flags | {n for f in entry.get("flags") or [] for n in f["names"]}
        level = entry.get("subcommands") or {}
    return path, flags


def _cells() -> "list[tuple[str, tuple[str, str | None]]]":
    """Every form for every subcommand with each purpose and none, written in a
    code span and not, with the verdict expected: an option the level does not
    accept is the invocation check's to name; otherwise a purpose the command
    does not serve is judged, and a served one, or none, is not."""
    cells = []
    for words, served, wrong, judged in SUBCOMMANDS:
        path, accepted = _level(words.split())
        arguments = words.split()[len(path):]
        for form in FORMS:
            command = " ".join(["pkm", *path, form, *arguments])
            refused = next((o.partition("=")[0] for o in form.split()
                            if o.startswith("-")
                            and o.partition("=")[0] not in accepted), None)
            for purpose in (served, wrong, None):
                if refused is not None:
                    want = ("violation", " ".join(["pkm", *path, refused]))
                elif purpose == wrong and judged:
                    want = ("violation", f"pkm {words} (to {purpose})")
                else:
                    want = ("clean", None)
                tail = f" to {purpose}." if purpose else "."
                cells.append((f"Run `{command}`{tail}", want))
                if purpose:
                    cells.append((f"Run {command}{tail}", want))
    return cells


def _pkm_parser() -> argparse.ArgumentParser:
    sys.path.insert(0, str(REPO))
    from pkm.cli import build_parser
    return build_parser()


def _parsers(parser: argparse.ArgumentParser
             ) -> "list[tuple[argparse.ArgumentParser, list[str]]]":
    """(each subcommand parser, every name it answers to) under `parser`."""
    found = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            names: dict[int, tuple[argparse.ArgumentParser, list[str]]] = {}
            for name, sub in action._name_parser_map.items():
                names.setdefault(id(sub), (sub, []))[1].append(name)
            found.extend(names.values())
            for sub, _ in names.values():
                found.extend(_parsers(sub))
    return found


class ThePurposeAfterTheOptionsIsRead(unittest.TestCase):
    def test_every_form_of_every_subcommand_gets_its_verdict(self):
        for draft, want in _cells():
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft), want)

    def test_an_option_wherever_it_stands(self):
        for draft, want in POSITIONS:
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft), want)

    def test_the_right_answers_are_served(self):
        for draft in RIGHT_ANSWERS:
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft),
                                 ("clean", None))

    def test_a_purpose_that_points_back_and_names_more_is_judged(self):
        for draft, want in STILL_JUDGED:
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft), want)

    def test_the_panels_rewrite_names_the_command_it_judged(self):
        router = _router()
        router._llm.chat, seen = _model("You can see how full each disk is in "
                                        "the Disks application.")
        with mock.patch("intergen.router.glass.emit"):
            end, _ = _web_turn(router, "Run `pkm upgrade --all` to check disk "
                               "usage.", user="how do I check disk usage")
        self.assertEqual(len(seen), 1)
        self.assertIn("pkm upgrade to check disk usage",
                      end["replacement_reason"] or "")


class TheReadingRestsOnPkmsOwnParser(unittest.TestCase):
    def test_no_option_that_takes_a_value_takes_free_text(self):
        taking = {}
        for parser in [_pkm_parser()] + [p for p, _ in _parsers(_pkm_parser())]:
            for action in parser._actions:
                if action.option_strings and action.nargs != 0:
                    for name in action.option_strings:
                        taking.setdefault(name, set()).add(action.nargs)
        self.assertEqual(set(taking), set(VALUE_OPTIONS),
                         "an option that takes a value is new or gone: read "
                         "what its value is before the purpose check reads "
                         "past it")
        for name, nargs in taking.items():
            with self.subTest(name):
                self.assertEqual(nargs, {None}, "one word, never a phrase")

    def test_every_name_of_a_subcommand_reads_as_its_own(self):
        for parser, names in _parsers(_pkm_parser()):
            canonical = parser.prog.split()[-1]
            path = parser.prog.split()[1:]
            for name in names:
                with self.subTest(name):
                    if len(path) == 1:
                        self.assertEqual(safety._subcommand_name("pkm", name),
                                         canonical)
                    walked, _ = safety._subcommand_walk("pkm", path[:-1] + [name])
                    self.assertEqual(walked, path[:-1] + [name])


if __name__ == "__main__":
    unittest.main()
