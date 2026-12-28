#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An install names the files that no package's record owns before it
replaces them, and a person at the command line can say no.

pkm laid a package's files over whatever stood at their paths without a
word: what a stopped install had left, or a file a person had put there.

Now, before the first file is placed:

  1. the files already on the disk that no installed package's record owns
     are counted, and said in ONE line that every caller prints (a build's or
     an installer's log is counted by it);
  2. where a person is at the command line and has not said yes already, the
     count and the directories stand above a question, and a no installs
     nothing and changes nothing;
  3. directories, files another package owns, files this install does not
     place and compiled caches under __pycache__ are not counted.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "igos-build") not in sys.path:
    sys.path.insert(1, str(REPO_ROOT / "igos-build"))

from pkm import installer as installer_module  # noqa: E402
from pkm.database import PackageDB  # noqa: E402
from pkm.installer import PackageInstaller  # noqa: E402
from pkm.output import NORMAL, Reporter  # noqa: E402

NAME = "widget"
OTHER = "gadget"
RECORD = "var/lib/igos/pkm.transaction"
STAGING = "var/cache/pkm/staging"
PHRASE = "already on the disk that no package's record owns"


def _make_archive(path, name, members):
    data = {".PKGINFO": (f"pkgname = {name}\npkgver = 1.0\npkgrel = 1\n"
                         f"pkgdesc = test package\n").encode()}
    data.update(members)
    with tarfile.open(path, "w:gz") as tf:
        for rel, content in data.items():
            info = tarfile.TarInfo(rel)
            info.size = len(content)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(content))
    return path


class _Case(unittest.TestCase):

    MEMBERS = {
        f"usr/share/{NAME}/a": b"a\n",
        f"usr/share/{NAME}/b": b"b\n",
        f"usr/lib/{NAME}/mod.py": b"x = 1\n",
        f"usr/lib/{NAME}/__pycache__/mod.cpython-313.pyc": b"compiled\n",
    }

    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="unowned-files-")
        self.tmp = Path(self._td.name)
        self.root = self.tmp / "root"
        (self.root / "usr/share").mkdir(parents=True)
        self.db = PackageDB(self.tmp / "pkm.db", root=str(self.root))
        self.installer = PackageInstaller(self.db, root=str(self.root))
        self.archive = _make_archive(
            self.tmp / f"{NAME}-1.0-1.igos.tar.gz", NAME, self.MEMBERS)
        self.addCleanup(installer_module.set_unowned_files_question, None)

    def tearDown(self):
        self.db.close()
        self._td.cleanup()

    def _put(self, rel, content="the machine's own\n"):
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)

    def _install(self, archive=None, name=NAME):
        """(ok, message, what was printed on the error stream)."""
        err = io.StringIO()
        reporter = Reporter(level=NORMAL, stream=io.StringIO(), err_stream=err)
        ok, msg = self.installer.install(
            name, archive_path=str(archive or self.archive), reporter=reporter)
        return ok, msg, err.getvalue()


class TheFilesAreSaidInOneLine(_Case):

    def test_the_count_and_the_first_path_are_on_one_line(self):
        self._put(f"usr/share/{NAME}/a")
        self._put(f"usr/share/{NAME}/b")
        ok, msg, said = self._install()
        self.assertTrue(ok, msg)
        lines = [line for line in said.splitlines() if PHRASE in line]
        self.assertEqual(
            lines, [f"pkm: installing {NAME} replaces 2 files {PHRASE} (the "
                    f"first: /usr/share/{NAME}/a)."])
        self.assertEqual((self.root / f"usr/share/{NAME}/a").read_text(), "a\n")

    def test_one_file_is_said_as_one(self):
        self._put(f"usr/share/{NAME}/b")
        ok, msg, said = self._install()
        self.assertTrue(ok, msg)
        self.assertIn(f"replaces 1 file {PHRASE} (the first: "
                      f"/usr/share/{NAME}/b).", said)

    def test_a_caller_with_no_reporter_prints_the_same_line(self):
        self._put(f"usr/share/{NAME}/a")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            ok, msg = self.installer.install(NAME, archive_path=str(self.archive))
        self.assertTrue(ok, msg)
        self.assertEqual(
            [line for line in err.getvalue().splitlines() if PHRASE in line],
            [f"pkm: installing {NAME} replaces 1 file {PHRASE} (the first: "
             f"/usr/share/{NAME}/a)."])

    def test_nothing_is_said_where_no_such_file_stands(self):
        ok, msg, said = self._install()
        self.assertTrue(ok, msg)
        self.assertNotIn(PHRASE, said)


class WhatIsNotCounted(_Case):

    def test_a_directory_that_exists_is_entered_not_replaced(self):
        (self.root / f"usr/share/{NAME}").mkdir()
        (self.root / f"usr/lib/{NAME}").mkdir(parents=True)
        ok, msg, said = self._install()
        self.assertTrue(ok, msg)
        self.assertNotIn(PHRASE, said)

    def test_a_compiled_cache_is_not_a_file_anybody_put_there(self):
        self._put(f"usr/lib/{NAME}/__pycache__/mod.cpython-313.pyc", "stale\n")
        ok, msg, said = self._install()
        self.assertTrue(ok, msg)
        self.assertNotIn(PHRASE, said)

    def test_a_file_another_package_owns_is_co_owned_not_unowned(self):
        shared = {"usr/share/common/notice": b"shared\n"}
        first = _make_archive(self.tmp / f"{OTHER}-1.0-1.igos.tar.gz", OTHER,
                              shared)
        ok, msg, _said = self._install(first, OTHER)
        self.assertTrue(ok, msg)
        (self.tmp / "second").mkdir()
        second = _make_archive(
            self.tmp / "second" / f"{NAME}-1.0-1.igos.tar.gz", NAME,
            dict(self.MEMBERS, **shared))
        ok, msg, said = self._install(second)
        self.assertTrue(ok, msg)
        self.assertNotIn(PHRASE, said)

    def test_a_path_the_install_does_not_place_is_not_counted(self):
        self._put(f"usr/share/{NAME}/a")
        self._put(f"usr/share/{NAME}/b")
        found = installer_module.files_no_record_owns(
            self.db, self.root,
            [f"usr/share/{NAME}/", f"usr/share/{NAME}/a", f"usr/share/{NAME}/b"],
            not_placed={f"usr/share/{NAME}/b"})
        self.assertEqual(found, [f"usr/share/{NAME}/a"])


class APersonCanSayNo(_Case):

    def test_a_no_installs_nothing_and_changes_nothing(self):
        self._put(f"usr/share/{NAME}/a")
        asked = []
        installer_module.set_unowned_files_question(
            lambda name, paths: asked.append((name, list(paths))) or False)
        ok, msg, _said = self._install()
        self.assertFalse(ok)
        self.assertEqual(asked, [(NAME, [f"usr/share/{NAME}/a"])])
        self.assertIn(f"{NAME} was not installed", msg)
        self.assertEqual(
            msg, f"You kept your file, so {NAME} was not installed. Nothing "
                 f"was changed. To go on, move the file away and run the same "
                 f"command again.")
        self.assertEqual((self.root / f"usr/share/{NAME}/a").read_text(),
                         "the machine's own\n")
        self.assertFalse((self.root / f"usr/share/{NAME}/b").exists())
        self.assertFalse((self.root / RECORD).exists())
        self.assertEqual(os.listdir(self.root / STAGING), [])
        self.assertIsNone(self.db.get_installed(NAME))

    def test_a_yes_installs(self):
        self._put(f"usr/share/{NAME}/a")
        installer_module.set_unowned_files_question(lambda name, paths: True)
        ok, msg, said = self._install()
        self.assertTrue(ok, msg)
        self.assertIn(PHRASE, said)

    def test_nothing_is_asked_where_no_such_file_stands(self):
        asked = []
        installer_module.set_unowned_files_question(
            lambda name, paths: asked.append(name) or False)
        ok, msg, _said = self._install()
        self.assertTrue(ok, msg)
        self.assertEqual(asked, [])

    def _asked(self, paths):
        """What stands above the question, and the question."""
        from pkm import cli
        out = io.StringIO()
        prompts = []

        def answer(prompt):
            prompts.append((out.getvalue(), prompt))
            return "n"

        with contextlib.redirect_stdout(out), patch("builtins.input", answer):
            self.assertFalse(
                cli._ask_before_replacing_unowned_files(NAME, paths))
        self.assertEqual(len(prompts), 1)
        return prompts[0]

    def test_one_file_is_named_above_the_question(self):
        above, prompt = self._asked([f"usr/share/{NAME}/a"])
        self.assertEqual(
            above, f"  {NAME} brings a file that is on the disk already and "
                   f"belongs to no package:\n      /usr/share/{NAME}/a\n")
        self.assertEqual(
            prompt, f"  Replace it with {NAME}'s own? pkm keeps no copy of "
                    f"yours. [y/N] ")

    def test_up_to_eight_files_are_named_above_the_question(self):
        paths = [f"usr/share/{NAME}/{n}" for n in "abcdefgh"]
        above, prompt = self._asked(paths)
        self.assertEqual(
            above, f"  {NAME} brings 8 files that are on the disk already and "
                   f"belong to no package:\n"
                   + "".join(f"      /{path}\n" for path in paths))
        self.assertEqual(
            prompt, f"  Replace them with {NAME}'s own? pkm keeps no copy of "
                    f"yours. [y/N] ")

    def test_more_files_are_counted_by_their_folders(self):
        for beside, count in ((8, "9"), (1200, "1,201")):
            with self.subTest(files=count):
                paths = [f"usr/share/{NAME}/{n}" for n in range(beside)] + [
                    f"usr/lib/{NAME}/mod.py"]
                above, prompt = self._asked(paths)
                self.assertEqual(
                    above, f"  {NAME} brings {count} files that are on the "
                           f"disk already and belong to no package:\n"
                           f"      /usr/share/{NAME}/  {beside:,}\n"
                           f"      /usr/lib/{NAME}/  1\n")
                self.assertIn("pkm keeps no copy of yours", prompt)

    def test_an_install_names_a_file_once_before_the_answer(self):
        """The line for a log follows the yes; above the question it would
        say the same file a second time."""
        self._put(f"usr/share/{NAME}/a")
        err = io.StringIO()
        shown = []
        installer_module.set_unowned_files_question(
            lambda name, paths: shown.append(err.getvalue()) or True)
        ok, msg = self.installer.install(
            NAME, archive_path=str(self.archive), reporter=Reporter(
                level=NORMAL, stream=io.StringIO(), err_stream=err))
        self.assertTrue(ok, msg)
        self.assertEqual([PHRASE in before for before in shown], [False])
        self.assertEqual(err.getvalue().count(PHRASE), 1)

    def test_only_a_yes_is_a_yes(self):
        from pkm import cli
        for typed, expected in (("y", True), ("YES", True), ("", False),
                                ("no", False), ("maybe", False)):
            with self.subTest(typed=typed):
                with contextlib.redirect_stdout(io.StringIO()), \
                        patch("builtins.input", lambda prompt: typed):
                    self.assertEqual(
                        cli._ask_before_replacing_unowned_files(NAME, ["usr/x"]),
                        expected)

    def test_the_question_is_asked_only_of_a_person_who_has_not_said_yes(self):
        from pkm import cli

        class _Stdin:
            def __init__(self, tty):
                self._tty = tty

            def isatty(self):
                return self._tty

        for args, tty, asks in (
                (argparse.Namespace(), True, True),
                (argparse.Namespace(assume_yes=True), True, False),
                (argparse.Namespace(upgrade_yes=True), True, False),
                (argparse.Namespace(), False, False)):
            with self.subTest(args=vars(args), tty=tty):
                with patch.object(sys, "stdin", _Stdin(tty)):
                    question = cli._unowned_files_question(args)
                self.assertEqual(question is not None, asks)


class ReplacementFiles(_Case):

    @patch("pkm.hooks.DEPMOD", "/usr/bin/true")
    def test_the_kernel_module_tables_are_owned_during_replacement(self):
        from pkm import cli
        from pkm.hookrecord import DEPMOD_TABLES
        from pkm.remover import PackageRemover
        tables = {f"usr/lib/modules/test/{leaf}": b"index\n" for leaf in DEPMOD_TABLES}
        archive = _make_archive(self.archive, NAME, {**self.MEMBERS, **tables})
        ok, msg, _ = self._install()
        self.assertTrue(ok, msg)
        self.assertEqual({f["path"] for f in self.db.get_files(NAME)
                          if f["is_generated"]}, set(tables))
        installer_module.set_unowned_files_question(
            lambda *args: self.fail(f"unexpected question: {args}"))
        ok, msg, _ = cli._replace_installed(
            self.db, self.installer, PackageRemover(self.db, self.root),
            self.db.get_installed(NAME), archive)
        self.assertTrue(ok, msg)
        for path, data in tables.items():
            self.assertEqual((self.root / path).read_bytes(), data)

    def test_an_edited_config_that_will_get_a_sidecar_needs_no_permission(self):
        from pkm import cli
        from pkm.remover import PackageRemover
        ok, msg, _ = self._install()
        self.assertTrue(ok, msg)
        self._put("etc/widget.conf", "local\n")
        new = _make_archive(self.tmp / f"{NAME}-1.0-1.igos.tar.gz", NAME,
                            {**self.MEMBERS, "etc/widget.conf": b"stock\n"})
        installer_module.set_unowned_files_question(
            lambda *args: self.fail(f"unexpected question: {args}"))
        ok, msg, _ = cli._replace_installed(
            self.db, self.installer, PackageRemover(self.db, self.root),
            self.db.get_installed(NAME), new)
        self.assertTrue(ok, msg)
        self.assertEqual((self.root / "etc/widget.conf").read_text(), "local\n")
        self.assertEqual((self.root / "etc/widget.conf.pkmnew").read_text(), "stock\n")


class AStoppedInstallsOwnFilesAreNotSaidAgain(_Case):

    def test_finishing_a_stopped_install_names_none_of_what_it_had_placed(self):
        from pkm import journal
        self._put(f"usr/share/{NAME}/a", "placed by the stopped run\n")
        journal.begin(self.root, journal.INSTALL, NAME, "1.0",
                      sorted(self.MEMBERS), release=1)
        ok, msg, said = self._install()
        self.assertTrue(ok, msg)
        self.assertNotIn(PHRASE, said)


if __name__ == "__main__":
    unittest.main()
