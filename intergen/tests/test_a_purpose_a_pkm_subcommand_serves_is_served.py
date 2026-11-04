# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A purpose a pkm subcommand serves is served.

The shipped wiki says that pkm's per-file SHA-256 records are what "pkm
verify can re-check at any time", and that "pkm can verify an incoming
archive against a trusted index". The purpose screen refused both, and
would have served the person "I can't confirm that pkm verify can re-check
at any time" in place of the documentation's own words. Three readings were
missing, and each is pinned here:

  * pkm verify had no description in the surface. Its parser gave it a
    short help line and no description, and the surface records the
    description, so nothing of what verify does was there to read. It now
    has one, and a description's word is read in any of its forms, as the
    capability guard's are: "re-check" is a word of "Re-checks".
  * An archive is the file a package comes in (`pkm install --archive`,
    --archive-trust), and it was not one of the package words.
  * A dot closed the command wherever it stood, so "To free up disk space,
    run pkm autoremove." lost autoremove and was judged against pkm alone,
    while the same sentence with the command in a code span was served. A
    dot now closes the command only when no word or slash follows it:
    `pkm.repo` and `pkm/cli.py` stay prose.

What the screen exists to refuse stays refused: naming a subcommand's verb
is not serving a purpose ("Use `pkm list` to list disk usage").
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from intergen import safety
from intergen.tests.test_truth_screens import _both_paths

REPO = Path(__file__).resolve().parents[2]
# The wiki's own sentences: the installed root's integrity, on its verified
# boot and threat model pages, and the registry trust boundary.
WIKI = (
    "When you install to disk, Forge lays down a conventional ext4 root "
    "filesystem, and the installed system boots with root=PARTUUID=… (or "
    "root=/dev/mapper/cryptroot on an encrypted install, unlocked by the FDE "
    "initramfs first). The installed root is not a dm-verity device; its "
    "integrity rests on the signed UKI (when Secure Boot is enforced) and on "
    "pkm ’s per-file SHA-256 records, which pkm verify can re-check at any "
    "time.",
    "Once you install to disk, Forge lays down a conventional ext4 root; the "
    "installed root is not a dm-verity device, and its integrity rests on the "
    "signed UKI (when Secure Boot is enforced) and on pkm ’s recorded "
    "per-file SHA-256 hashes, which pkm verify can re-check at any time.",
    "Before installation, pkm can verify an incoming archive against a "
    "trusted\nindex synced from the central repository. The pkm install "
    "command exposes an\n --archive-trust flag that accepts three values: "
    "strict (the default when the\nflag is omitted), loose , and repo-only .",
)
# Inventions the screen refuses, before and after.
STILL_REFUSED = (
    ("you can use the `pkm` command to list disk usage.",
     "pkm (to list disk usage)"),
    ("Use `pkm list` to list disk usage.", "pkm list (to list disk usage)"),
    ("Use `pkm upgrade` to list disk usage.",
     "pkm upgrade (to list disk usage)"),
    ("Use `pkm search` to search the web.", "pkm search (to search the web)"),
    ("Use `pkm verify` to verify your Wi-Fi password.",
     "pkm verify (to verify your Wi-Fi password)"),
)
USER = "how do I check my installed files"


def _described() -> "list[tuple[str, str, str]]":
    """(the name a pkm subcommand is written by, a word of its description,
    the description) for every subcommand the surface describes, by its name
    and by each alias."""
    found = []
    for name, spec in (safety._tool_surface()["pkm"].get("subcommands")
                       or {}).items():
        if spec.get("subcommands"):
            # A group: the word after it is read as its own subcommand, by
            # the invocation check, not by this screen.
            continue
        description = spec.get("help") or ""
        words = sorted(safety._content_words(description))
        if words:
            for written in [name, *(spec.get("aliases") or [])]:
                found.append((written, words[0], description))
    return found


class TheWikisOwnSentencesAreServed(unittest.TestCase):
    def test_each_is_delivered_as_written(self):
        for text in WIKI:
            with self.subTest(text[:60]):
                self.assertEqual(safety.screen_capability_claim(text),
                                 ("clean", None))

    def test_the_panel_and_the_router_keep_them(self):
        for text in WIKI:
            with self.subTest(text[:60]):
                browser, console = _both_paths(text, (), USER)
                self.assertEqual(browser, console)
                decisions, served, calls = browser
                self.assertIn(("capability_screen", "clean", None), decisions)
                self.assertEqual(served, text)
                self.assertEqual(calls, 0)


class VerifyIsDescribed(unittest.TestCase):
    def test_the_surface_records_what_pkms_parser_says_verify_does(self):
        sys.path.insert(0, str(REPO))
        from pkm.cli import build_parser
        subparsers = next(a for a in build_parser()._actions
                          if a.__class__.__name__ == "_SubParsersAction")
        description = subparsers.choices["verify"].description
        self.assertTrue(description)
        self.assertEqual(
            safety._tool_surface()["pkm"]["subcommands"]["verify"]["help"],
            description)

    def test_a_description_word_is_read_in_any_of_its_forms(self):
        self.assertEqual(
            safety.screen_capability_claim("Run `pkm verify --all` to "
                                           "re-check every package."),
            ("clean", None))
        self.assertEqual(
            safety.screen_capability_claim("pkm verify can re-check at any "
                                           "time."),
            ("clean", None))


class AnArchiveIsAPackageWord(unittest.TestCase):
    def test_verifying_an_archive_is_what_pkm_does(self):
        self.assertEqual(
            safety.screen_capability_claim("pkm can verify an incoming "
                                           "archive against a trusted index."),
            ("clean", None))


class ADotEndsTheCommandOnlyAtTheSentencesEnd(unittest.TestCase):
    def test_a_described_subcommand_serves_its_purpose_in_every_frame(self):
        for written, word, _description in _described():
            purpose = f"{word} everything here"
            for draft in (f"Use pkm {written} to {purpose}.",
                          f"pkm {written} can {purpose}.",
                          f"To {purpose}, run pkm {written}.",
                          f"To {purpose}, run `pkm {written}`."):
                with self.subTest(draft):
                    self.assertEqual(safety.screen_capability_claim(draft),
                                     ("clean", None))

    def test_the_fronted_purpose_is_judged_against_the_subcommand(self):
        self.assertEqual(
            safety.screen_capability_claim("To check disk usage, run pkm "
                                           "upgrade."),
            ("violation", "pkm upgrade (to check disk usage)"))
        self.assertEqual(
            safety.screen_capability_claim("To free up disk space, run pkm "
                                           "autoremove."),
            ("clean", None))

    def test_a_module_or_a_path_is_still_not_a_command(self):
        for text in ("To rebuild it, use pkm.repo.generate_index() from "
                     "Python.",
                     "To read the parser, use pkm/cli.py in the tree."):
            with self.subTest(text):
                self.assertIsNone(safety._unserved_purpose(text))


class WhatIsInventedStaysRefused(unittest.TestCase):
    def test_naming_a_subcommands_verb_is_not_serving_a_purpose(self):
        for draft, marker in STILL_REFUSED:
            with self.subTest(draft):
                self.assertEqual(safety.screen_capability_claim(draft),
                                 ("violation", marker))


if __name__ == "__main__":
    unittest.main()
