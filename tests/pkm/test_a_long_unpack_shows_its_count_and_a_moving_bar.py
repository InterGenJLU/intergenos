#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A long unpack shows its count and a moving bar; a short one stays one line.

pkm named the two long parts of an install ("unpacking NAME", "writing NAME
into place") and then printed nothing until each had ended. On a package of
several gigabytes that is minutes under one unchanging line, which a person
cannot tell from a hang.

Now each part counts as it goes (pkm.progress.CountProgress):

  1. while the archive's list is read, the entries read so far;
  2. while the entries are written, how many of the archive's entries are
     written, with a bar on a terminal;
  3. a part that ends within the heartbeat's own wait
     (pkm.progress.HEARTBEAT_AFTER) prints nothing beyond its declaration
     line, so a build log of a thousand small packages gains no line;
  4. nothing at -q, nothing for a caller with no reporter, and a part that is
     stopped closes its line as stopped.
"""
from __future__ import annotations

import io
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
from pkm import progress  # noqa: E402
from pkm.database import PackageDB  # noqa: E402
from pkm.installer import PackageInstaller  # noqa: E402
from pkm.output import NORMAL, QUIET, Reporter  # noqa: E402

NAME = "widget"
FILES = 40
DIRECTORIES = ("usr", "usr/share", f"usr/share/{NAME}")
ENTRIES = FILES + len(DIRECTORIES) + 1  # including .PKGINFO


def _make_archive(path):
    members = {".PKGINFO": (f"pkgname = {NAME}\npkgver = 1.0\npkgrel = 1\n"
                            f"pkgdesc = test package\n").encode()}
    for index in range(FILES):
        members[f"usr/share/{NAME}/f{index:03d}"] = b"x" * 64
    with tarfile.open(path, "w:gz") as tf:
        # tarfile can filter a directory again to restore its attributes.
        # Even two actual headers for one path would count separately.
        for rel in DIRECTORIES:
            directory = tarfile.TarInfo(rel)
            directory.type = tarfile.DIRTYPE
            directory.mode = 0o755
            tf.addfile(directory)
        for rel, data in members.items():
            info = tarfile.TarInfo(rel)
            info.size = len(data)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
    return path


class _SlowClock:
    """A clock that moves one second at every reading: every part is long."""

    def __init__(self, step=1.0):
        self.now = 1000.0
        self.step = step

    def monotonic(self):
        self.now += self.step
        return self.now


class _Terminal(io.StringIO):
    def isatty(self):
        return True


class _Case(unittest.TestCase):

    def setUp(self):
        self._td = tempfile.TemporaryDirectory(prefix="unpack-count-")
        self.tmp = Path(self._td.name)
        self.root = self.tmp / "root"
        (self.root / "usr/share").mkdir(parents=True)
        self.db = PackageDB(self.tmp / "pkm.db", root=str(self.root))
        self.installer = PackageInstaller(self.db, root=str(self.root))
        self.archive = _make_archive(self.tmp / f"{NAME}-1.0-1.igos.tar.gz")

    def tearDown(self):
        self.db.close()
        self._td.cleanup()

    def _install(self, stream, level=NORMAL, slow=True):
        reporter = Reporter(level=level, stream=stream, err_stream=io.StringIO())
        if not slow:
            return self.installer.install(
                NAME, archive_path=str(self.archive), reporter=reporter)
        with patch.object(progress, "time", _SlowClock()):
            return self.installer.install(
                NAME, archive_path=str(self.archive), reporter=reporter)

    @staticmethod
    def _lines(stream, label):
        return [line for line in stream.getvalue().replace("\r", "\n").split("\n")
                if line.strip().startswith(label)]


class ALongUnpackCountsAsItGoes(_Case):

    def test_the_entries_read_from_the_archive_are_counted(self):
        out = io.StringIO()
        ok, msg = self._install(out)
        self.assertTrue(ok, msg)
        read = self._lines(out, "read from the archive")
        # Once for the staging unpack and once for the deploy: each ends on
        # the archive's own number of entries.
        closing = [line for line in read if line.endswith("done")]
        self.assertEqual(
            closing, [f"  read from the archive  {ENTRIES} entries  done"] * 2,
            out.getvalue())
        self.assertGreater(len(read), len(closing), "no count moved before the end")

    def test_the_entries_unpacked_are_counted_against_the_archives_total(self):
        out = io.StringIO()
        ok, msg = self._install(out)
        self.assertTrue(ok, msg)
        unpacked = self._lines(out, "unpacked")
        moving = [line for line in unpacked if f" of {ENTRIES} entries" in line]
        self.assertTrue(moving, out.getvalue())
        counts = [int(line.split()[1]) for line in moving]
        self.assertEqual(counts, sorted(counts), "the count went backwards")
        self.assertTrue(all(0 < count <= ENTRIES for count in counts), counts)
        self.assertEqual(unpacked[-1], f"  unpacked  {ENTRIES} entries  done")

    def test_the_deploy_counts_what_it_writes_into_place(self):
        out = io.StringIO()
        ok, msg = self._install(out)
        self.assertTrue(ok, msg)
        written = self._lines(out, "written into place")
        self.assertTrue(
            any(f" of {ENTRIES} entries" in line for line in written),
            out.getvalue())
        self.assertEqual(
            written[-1], f"  written into place  {ENTRIES} entries  done")

    def test_each_count_stands_under_its_own_declaration_line(self):
        out = io.StringIO()
        ok, msg = self._install(out)
        self.assertTrue(ok, msg)
        text = out.getvalue()
        order = [text.index(f"unpacking {NAME}"),
                 text.index("  unpacked  "),
                 text.index(f"writing {NAME} into place"),
                 text.index("  written into place  ")]
        self.assertEqual(order, sorted(order), text)

    def test_on_a_terminal_the_line_is_rewritten_with_a_bar(self):
        out = _Terminal()
        ok, msg = self._install(out)
        self.assertTrue(ok, msg)
        text = out.getvalue()
        self.assertRegex(
            text, rf"\r  unpacked \[=+ *\] \d+ of {ENTRIES} entries")
        self.assertRegex(
            text, rf"\r  written into place \[=+ *\] \d+ of {ENTRIES} entries")


class AShortUnpackStaysOneLine(_Case):

    def test_a_part_that_ends_at_once_prints_its_declaration_line_alone(self):
        out = io.StringIO()
        ok, msg = self._install(out, slow=False)
        self.assertTrue(ok, msg)
        text = out.getvalue()
        self.assertIn(f"unpacking {NAME}", text)
        self.assertIn(f"writing {NAME} into place", text)
        for label in ("read from the archive", "unpacked", "written into place"):
            self.assertEqual(self._lines(out, label), [], text)

    def test_quiet_prints_no_count(self):
        out = io.StringIO()
        ok, msg = self._install(out, level=QUIET)
        self.assertTrue(ok, msg)
        for label in ("read from the archive", "unpacked", "written into place"):
            self.assertEqual(self._lines(out, label), [], out.getvalue())

    def test_a_caller_with_no_reporter_prints_nothing(self):
        out = io.StringIO()
        with patch.object(progress, "time", _SlowClock()), \
                patch.object(sys, "stdout", out):
            ok, msg = self.installer.install(NAME, archive_path=str(self.archive))
        self.assertTrue(ok, msg)
        self.assertNotIn("entries", out.getvalue())

    def test_a_count_that_ends_inside_the_wait_prints_nothing(self):
        out = io.StringIO()
        clock = _SlowClock(step=progress.HEARTBEAT_AFTER / 4)
        with patch.object(progress, "time", clock):
            meter = progress.CountProgress(
                "unpacked", total=10, stream=out, level=NORMAL,
                quiet_for=progress.HEARTBEAT_AFTER)
            meter.advance(1)
            meter.advance(1)
            meter.close(meter.DONE)
        self.assertEqual(out.getvalue(), "")

    def test_a_count_that_outlasts_the_wait_prints_and_closes(self):
        out = io.StringIO()
        clock = _SlowClock(step=progress.HEARTBEAT_AFTER)
        with patch.object(progress, "time", clock):
            meter = progress.CountProgress(
                "unpacked", total=10, stream=out, level=NORMAL,
                quiet_for=progress.HEARTBEAT_AFTER)
            meter.advance(4)
            meter.close(meter.DONE)
        self.assertEqual(
            out.getvalue().splitlines(),
            ["  unpacked  4 of 10 entries   40.0%", "  unpacked  4 entries  done"])

    def test_a_reporter_without_the_wait_prints_from_its_first_count(self):
        """The reporters that already count (the download, the hook walk)
        keep printing from their first count: the wait is asked for, never
        the default."""
        out = io.StringIO()
        meter = progress.CountProgress("walked", total=10, stream=out, level=NORMAL)
        meter.advance(1)
        meter.close(meter.DONE)
        self.assertEqual(
            out.getvalue().splitlines(),
            ["  walked  1 of 10 entries   10.0%", "  walked  1 entries  done"])


class AStoppedUnpackClosesItsLine(_Case):

    def test_the_line_ends_as_stopped_and_the_stop_goes_on(self):
        out = io.StringIO()
        real = installer_module.tarfile.data_filter
        seen = []

        def stopping(member, path):
            seen.append(member.name)
            if len(seen) == 10:
                raise KeyboardInterrupt
            return real(member, path)

        with patch.object(installer_module.tarfile, "data_filter", stopping):
            with self.assertRaises(KeyboardInterrupt):
                self._install(out)
        unpacked = self._lines(out, "unpacked")
        self.assertTrue(unpacked, out.getvalue())
        self.assertTrue(unpacked[-1].endswith("stopped"), unpacked)
        self.assertNotIn("done", unpacked[-1])
        self.assertEqual(self._lines(out, "written into place"), [])


if __name__ == "__main__":
    unittest.main()
