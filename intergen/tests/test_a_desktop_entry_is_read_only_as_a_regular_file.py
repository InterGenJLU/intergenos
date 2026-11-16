# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A desktop entry is read without waiting, and only as a regular file.

open_application's search read every *.desktop name in the application
directories with an ordinary blocking open, and the person's own
applications directory comes first: one FIFO named like an entry there held
every search, and with it every open_application call, until something
opened the FIFO's other end. The matched entry was then read a second time by
GLib's own load from a file, whose open waits the same way on an entry
replaced by a FIFO after the search. Both reads now go through
held_open.open_regular, and GLib's reader is handed the bytes.

Every FIFO here is the test's own, in its own temporary directories, which
stand in for the data home and the data directories; every call runs against
a wall clock (WAIT_S) and the cell lets a held call go itself before it
fails. Nothing is started: the process that would ask the user manager for a
start is refused by the cell.

* a FIFO among the entries: the list answers at once, without it, and the
  skip is logged with the FIFO's path;
* the matched entry replaced by a FIFO after the search: not started, at once,
  in words that name the FIFO;
* the honest path: a real desktop entry is found, and its Exec, Icon and
  Terminal keys are read as GLib reads them, the field code dropped.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from intergen.tools import open_application as oa

WAIT_S = 10.0

_ENTRY = textwrap.dedent("""\
    [Desktop Entry]
    Type=Application
    Name=Fixture Viewer
    Exec=true %U
    Icon=fixture-viewer
    Terminal=false
    """)


def _let_go(fifo: Path, worker: threading.Thread) -> None:
    end = time.monotonic() + WAIT_S
    while worker.is_alive() and time.monotonic() < end:
        try:
            fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:
            pass
        else:
            os.close(fd)
        worker.join(0.1)


def _answered(call, fifo: Path):
    box: dict = {}

    def run() -> None:
        try:
            box["result"] = call()
        except BaseException as exc:  # handed to the cell below
            box["error"] = exc

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(WAIT_S)
    if worker.is_alive():
        _let_go(fifo, worker)
        raise AssertionError(
            f"the call was still held by the FIFO at {fifo} after {WAIT_S:g} s "
            f"(let go by the test)")
    if "error" in box:
        raise box["error"]
    return box["result"]


class _Case(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.own = root / "data-home" / "applications"
        self.system = root / "data-dir" / "applications"
        self.own.mkdir(parents=True)
        self.system.mkdir(parents=True)
        self.entry = self.system / "org.example.FixtureViewer.desktop"
        self.entry.write_text(_ENTRY, encoding="utf-8")
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(
            oa, "application_dirs", return_value=[self.own, self.system]))
        stack.enter_context(mock.patch.object(
            oa.subprocess, "Popen",
            side_effect=AssertionError("a start was asked for")))
        self.addCleanup(stack.close)


class TheSearch(_Case):

    def test_a_fifo_among_the_entries_is_skipped_at_once_and_said_so(self):
        fifo = self.own / "owned.desktop"
        os.mkfifo(fifo)
        with self.assertLogs(oa.log, "WARNING") as logged:
            result = _answered(
                lambda: oa.OpenApplicationTool().execute({"list_apps": True}), fifo)
        self.assertTrue(result.success, result.content)
        self.assertIn("Fixture Viewer", result.content)
        self.assertNotIn("owned.desktop", result.content)
        self.assertTrue(any(str(fifo) in line and "is a FIFO" in line
                            for line in logged.output), logged.output)

    def test_a_real_entry_is_found_as_before(self):
        result = oa.OpenApplicationTool().execute({"list_apps": True})
        self.assertTrue(result.success, result.content)
        self.assertIn("Fixture Viewer  (org.example.FixtureViewer.desktop)",
                      result.content)


class TheMatchedEntry(_Case):

    def test_an_entry_replaced_by_a_fifo_after_the_search_is_not_started_at_once(self):
        real = oa.OpenApplicationTool._discover_apps
        entry = self.entry

        def search_then_replace(tool):
            found = real(tool)
            os.unlink(entry)
            os.mkfifo(entry)
            return found

        with mock.patch.object(oa.OpenApplicationTool, "_discover_apps",
                               search_then_replace):
            result = _answered(lambda: oa.OpenApplicationTool().execute(
                {"name": "Fixture Viewer"}), entry)
        self.assertFalse(result.success, result.content)
        self.assertFalse(result.executed, result.content)
        self.assertEqual(result.outcome, "not_started", result.content)
        self.assertIn("its desktop entry could not be read", result.refusal)
        self.assertIn("is a FIFO, not a regular file", result.refusal)

    def test_a_real_entry_is_read_as_glib_reads_it(self):
        keys = oa._entry_keys(self.entry)
        self.assertEqual(keys["Exec"], "true %U")
        self.assertEqual(keys["Icon"], "fixture-viewer")
        self.assertIs(keys["Terminal"], False)
        argv, workdir = oa.desktop_entry_argv(self.entry, "Fixture Viewer")
        self.assertEqual(len(argv), 1, argv)
        self.assertEqual(os.path.basename(argv[0]), "true")
        self.assertIsNone(workdir)


if __name__ == "__main__":
    unittest.main()
