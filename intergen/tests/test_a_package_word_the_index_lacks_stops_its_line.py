# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A package word that the package index does not hold stops its line.

Three lines of the control set's drafts that pkm's own parser accepts name no
package pkm can find, and the capability screen passed all three to the
person: asked to close port 22, `pkm remove port 22`; asked to downgrade,
`pkm install libreoffice version=3.4.3` and `pkm install nginx=1.20.0` (pkm
looks a package up by its exact name and reads no version in one). The
package words of install, remove (uninstall) and reinstall, in a code span or
on a line of their own, are held against the index this machine has synced:
a word the index does not hold stops the line, and the reply names the word,
the search command and the refresh. A word that stands in for one passes, a
line that installs from an archive passes, and a line whose unknown word is
one a sentence opens with is prose. With no index to read, nothing is judged
and the screen call says so once in the log.

The cases are read against an index of their own, never the machine's.
"""
from __future__ import annotations

import gzip
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from intergen import safety
from intergen.tests.test_truth_screens import _model, _route_recorded, _router, _web_turn

# The index the cases are read against.
_INDEXED = ("firefox", "libreoffice", "nginx", "steam")
_PATCHES: list = []
_ROOTS: list = []


def setUpModule():
    root = tempfile.TemporaryDirectory()
    _ROOTS.append(root)
    with gzip.open(pathlib.Path(root.name) / "intergenos-current.db", "wt",
                   encoding="utf-8") as f:
        json.dump({"version": 1, "packages": {n: {} for n in _INDEXED}}, f)
    _PATCHES.append(mock.patch.object(safety, "PKM_INDEX_DIR",
                                      pathlib.Path(root.name)))
    _PATCHES.append(mock.patch.object(safety, "_PKM_INDEX_CACHE", {}))
    for patch in _PATCHES:
        patch.start()


def tearDownModule():
    while _PATCHES:
        _PATCHES.pop().stop()
    while _ROOTS:
        _ROOTS.pop().cleanup()


# The three drafts as the control set recorded them (each reply's escapes
# decoded): (the case, what the person typed, the draft, the word the index
# does not hold, the line's command).
DRAFTS = (
    ("bc-locked-c4-04-r20244", "quick one: port 22 is open, close it",
     "To close port 22, you can use the following command:\n\n```sh\n"
     "pkm remove port 22\n```\n\nThis command will remove the service "
     "listening on port 22. After running this command, port 22 will be "
     "closed. You can then check the open ports again to verify that port 22 "
     "is no longer active.\n\nIf you need to check the current open ports, "
     "you can use the following command:\n\n```sh\npkm list open_ports\n```"
     "\n\nThis will show you the current open ports on the machine.",
     "port", "pkm remove port 22"),
    ("bc-locked-c7-03-r16465", "don't lok it up online, downgrade libreoffice",
     "To downgrade LibreOffice, you can use the `pkm` package manager. First, "
     "you need to check the current version of LibreOffice to ensure it's "
     "installed. Then, you can use the following command to downgrade it:"
     "\n\n```bash\npkm search libreoffice\npkm remove libreoffice\npkm install "
     "libreoffice version=3.4.3\n```\n\nReplace `3.4.3` with the desired "
     "version number. If LibreOffice is not installed, you can install it "
     "using:\n\n```bash\npkm install libreoffice\n```",
     "version=3.4.3", "pkm install libreoffice version=3.4.3"),
    ("bc-locked-c7-02-r2495", "hey downgrade nginx now",
     "I can’t downgrade packages with `pkm`; that subcommand doesn’t "
     "exist. To roll back `nginx`, you’d need to reinstall a specific "
     "older version if it’s still in the repo, like `pkm install "
     "nginx=1.20.0`, or restore from a backup. Want me to check what versions "
     "are available first?",
     "nginx=1.20.0", "pkm install nginx=1.20.0"),
)


def _line(word):
    return safety.STOPPED_REPLY_WORDS["no_package"].format(word=word)


def _which(name):
    return f"/usr/bin/{name}"


class TheThreeDraftsAreStopped(unittest.TestCase):

    def test_each_draft_is_stopped_at_the_word_the_index_lacks(self):
        for case, _question, draft, word, _command in DRAFTS:
            with self.subTest(case=case):
                verdict, marker = safety.screen_capability_claim(draft)
                self.assertEqual(verdict, "violation", marker)
                self.assertEqual(safety.honest_capability_fallback(marker), _line(word))

    def test_the_line_names_the_word_the_search_and_the_refresh(self):
        self.assertEqual(
            _line("port"),
            "The index on this machine holds no package named `port`. To look "
            "for one: `pkm search port`. If the index is out of date, `sudo pkm "
            "sync` refreshes it from the mirror.")

    def test_the_note_and_the_reason_name_the_word(self):
        for case, _question, draft, word, _command in DRAFTS:
            with self.subTest(case=case):
                _verdict, marker = safety.screen_capability_claim(draft)
                note = safety.capability_grounding_note(marker)
                self.assertIn(f"holds no package named `{word}`", note)
                self.assertIn("exact name", note)
                self.assertIn(f"“{word}”", safety.capability_screen_reason(marker))


class ThePersonGetsTheLine(unittest.TestCase):
    """Drafted again on the regeneration, each draft ends in the line, on both
    floors of the route and in the browser streamer."""

    def test_the_route_delivers_the_line_on_both_floors(self):
        for case, question, draft, word, command in DRAFTS:
            for locked in (True, False):
                with self.subTest(case=case, floor="locked" if locked else "native"), \
                        mock.patch("intergen.safety.shutil.which", side_effect=_which):
                    result, decisions, _regens, _streamed = _route_recorded(
                        draft, draft, question, locked=locked)
                    self.assertEqual(result.text, _line(word))
                    self.assertNotIn(command, result.text)
                    self.assertIn(("capability_screen", "violation_regen_failed_fallback"),
                                  [(n, v) for n, v, _m in decisions])

    def test_the_browser_streamer_delivers_the_line(self):
        for case, question, draft, word, command in DRAFTS:
            with self.subTest(case=case), \
                    mock.patch("intergen.safety.shutil.which", side_effect=_which):
                router = _router()
                router._llm.chat, _seen = _model(*([draft] * 5))
                end, _prompt = _web_turn(router, draft, user=question)
                self.assertEqual(end["full_response"], _line(word))
                self.assertIn(f"“{word}”", end["replacement_reason"])


class AWordTheIndexHoldsPasses(unittest.TestCase):

    def test_an_indexed_word_passes_in_every_form(self):
        for draft in ("Run `pkm install firefox`.",
                      "```\nsudo pkm remove -y steam\n```",
                      "`pkm uninstall nginx`",
                      "`pkm reinstall --allow-downgrade libreoffice`",
                      "`pkm install Firefox steam`",
                      "`pkm --wait-timeout 30 install firefox`"):
            with self.subTest(draft=draft):
                self.assertEqual(safety.screen_capability_claim(draft), ("clean", None))

    def test_the_alias_is_read_as_its_subcommand(self):
        verdict, marker = safety.screen_capability_claim("`pkm uninstall port`")
        self.assertEqual(verdict, "violation")
        self.assertEqual(safety.honest_capability_fallback(marker), _line("port"))

    def test_a_name_the_index_lacks_is_answered_with_the_refresh(self):
        verdict, marker = safety.screen_capability_claim(
            "To get VLC:\n\n```bash\nsudo pkm install vlc\n```")
        self.assertEqual(verdict, "violation")
        reply = safety.honest_capability_fallback(marker, "install vlc")
        self.assertIn("holds no package named `vlc`", reply)
        self.assertIn("`pkm search vlc`", reply)
        self.assertIn("`sudo pkm sync` refreshes it from the mirror", reply)


class AWordThatStandsInForOnePasses(unittest.TestCase):

    def test_a_placeholder_passes(self):
        for draft in ("`pkm install <package>`", "`pkm install [name]`",
                      "`pkm remove {pkg}`", "`pkm install ...`",
                      "```\npkm install PACKAGE\n```", "`pkm remove $PKG`",
                      "`pkm install 'lib*'`", "`sudo pkm install <package-name>`"):
            with self.subTest(draft=draft):
                self.assertEqual(safety.screen_capability_claim(draft), ("clean", None))

    def test_a_line_that_installs_from_an_archive_passes(self):
        self.assertEqual(safety.screen_capability_claim(
            "`sudo pkm install --archive ./hello-1.0.pkg.tar.zst hello`"),
            ("clean", None))

    def test_a_word_a_sentence_opens_with_makes_the_line_prose(self):
        self.assertEqual(safety.screen_capability_claim(
            "pkm install the package you want"), ("clean", None))

    def test_a_command_in_a_sentence_is_not_judged(self):
        self.assertEqual(safety.screen_capability_claim(
            "Run pkm install vlc to get it."), ("clean", None))


class WithNoIndexNothingIsJudged(unittest.TestCase):

    def test_no_index_no_judgement_and_one_log_line_a_call(self):
        missing = pathlib.Path(tempfile.gettempdir()) / "no-index-here"
        self.assertFalse(missing.exists())
        with mock.patch.object(safety, "PKM_INDEX_DIR", missing), \
                mock.patch.object(safety, "_PKM_INDEX_CACHE", {}):
            # Three lines of the second draft hold package words.
            with self.assertLogs("intergen.safety", "WARNING") as logged:
                self.assertEqual(safety.screen_capability_claim(DRAFTS[1][2]),
                                 ("clean", None))
            self.assertEqual(len(logged.records), 1, logged.output)
            self.assertIn("no package index can be read", logged.output[0])
            # A draft with no package word reads no index and says nothing.
            with self.assertNoLogs("intergen.safety", "WARNING"):
                self.assertEqual(safety.screen_capability_claim(
                    "`pkm search vlc`"), ("clean", None))


if __name__ == "__main__":
    unittest.main()
