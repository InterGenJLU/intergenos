# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A path a tool opens is opened without waiting, and only as a regular file.

write_file read an existing target for its diff with an ordinary blocking
open and wrote it with a second one, so a FIFO at the path a call named held
the tool until something opened the FIFO's other end; read_file and
analyze_file looked at the path first and opened it afterwards, so a FIFO put
there in between held them the same way. Each of these opens now goes through
held_open.open_regular: a non-blocking open, the kind read from the
descriptor that opened, and a refusal in its own words for anything that is
not a regular file.

Every FIFO here is the test's own, in its own temporary directory, and every
call runs against a wall clock: it must answer within WAIT_S, or the cell
opens the FIFO's other end itself, so the call is let go, and fails.

* write_file naming a FIFO is refused at once, and the FIFO is left as it was
  (the diff read's open);
* write_file whose target is replaced by a FIFO after its diff read is refused
  at once (the write's open);
* read_file and analyze_file whose regular file is replaced by a FIFO after
  their own look at it are refused at once;
* the helper refuses a FIFO opened for reading, a FIFO opened for writing that
  no reader holds, a directory and a character device, and hands a regular
  file on blocking again;
* the honest paths: a regular file is updated with its diff and appended to
  as before, and read as before.
"""

from __future__ import annotations

import contextlib
import os
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from intergen import dispatch_token as dt
from intergen import held_open
from intergen import tool_process
from intergen.tools import analyze_file as analyze_file_tool
from intergen.tools import read_file as read_file_tool
from intergen.tools import write_file as write_file_tool

#: How long a call may take before the cell calls it held. A refusal answers
#: in milliseconds; a held open never answers at all.
WAIT_S = 10.0


def _let_go(fifo: Path, worker: threading.Thread) -> None:
    """Open the FIFO's other ends until the held call is let go."""
    end = time.monotonic() + WAIT_S
    while worker.is_alive() and time.monotonic() < end:
        for flags in (os.O_WRONLY | os.O_NONBLOCK, os.O_RDONLY | os.O_NONBLOCK):
            try:
                fd = os.open(fifo, flags)
            except OSError:
                continue
            os.close(fd)
        worker.join(0.1)


def _answered(call, fifo: Path):
    """The call's result, or a failure naming the hold when it is still held
    by `fifo` after WAIT_S."""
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
        self.dir = Path(self._tmp.name)
        stack = contextlib.ExitStack()
        # The signed never-list pinned absent, so a write measures this open
        # and not the manifest; no private /tmp, so a read reaches its open.
        stack.enter_context(mock.patch.object(write_file_tool, "_policy_loaded", True))
        stack.enter_context(mock.patch.object(write_file_tool, "_policy_cache", None))
        stack.enter_context(mock.patch.object(
            tool_process, "private_tmp_directories", return_value=()))
        self.addCleanup(stack.close)
        self.addCleanup(self._tmp.cleanup)

    def assert_refused_as_a_fifo(self, result, outcome: str, opening: str) -> None:
        self.assertFalse(result.success, result.content)
        self.assertFalse(result.executed, result.content)
        self.assertEqual(result.outcome, outcome, result.content)
        self.assertTrue(result.content.startswith(opening), result.content)
        self.assertIn("is a FIFO, not a regular file", result.refusal)
        self.assertIn("nothing was read or written", result.refusal)


class TheWriteTool(_Case):

    def _write(self, path: Path, content: str, **more):
        return write_file_tool.WriteFileTool().execute(
            {"path": str(path), "content": content, **more})

    def test_a_fifo_the_call_names_is_refused_at_once_and_left_as_it_was(self):
        fifo = self.dir / "named.txt"
        os.mkfifo(fifo)
        result = _answered(lambda: self._write(fifo, "words\n"), fifo)
        self.assert_refused_as_a_fifo(result, "path_refused", "Refused: ")
        self.assertTrue(stat.S_ISFIFO(os.lstat(fifo).st_mode))

    def test_a_target_replaced_by_a_fifo_after_the_diff_read_is_refused_at_once(self):
        target = self.dir / "notes.txt"
        target.write_text("old\n", encoding="utf-8")
        real = dt.read_text_refusing_install_secrets

        def read_then_replace(path, **kwargs):
            text = real(path, **kwargs)
            os.unlink(path)
            os.mkfifo(path)
            return text

        with mock.patch.object(dt, "read_text_refusing_install_secrets",
                               side_effect=read_then_replace):
            result = _answered(lambda: self._write(target, "new\n"), target)
        self.assert_refused_as_a_fifo(result, "path_refused", "Refused: ")
        self.assertTrue(stat.S_ISFIFO(os.lstat(target).st_mode))

    def test_a_regular_file_is_updated_with_its_diff_as_before(self):
        target = self.dir / "notes.txt"
        target.write_text("one\n", encoding="utf-8")
        result = self._write(target, "two\n")
        self.assertTrue(result.success, result.content)
        self.assertIn("-one", result.content)
        self.assertIn("+two", result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "two\n")

    def test_an_append_to_a_regular_file_keeps_its_bytes_as_before(self):
        target = self.dir / "notes.txt"
        target.write_text("one\n", encoding="utf-8")
        result = self._write(target, "two\n", append=True)
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "one\ntwo\n")

    def test_a_new_file_is_created_as_before(self):
        target = self.dir / "new.txt"
        result = self._write(target, "fresh\n")
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "fresh\n")


class TheReadTools(_Case):

    def _replaced_before_the_open(self):
        real = dt.read_text_refusing_install_secrets

        def replace_then_read(path, **kwargs):
            os.unlink(path)
            os.mkfifo(path)
            return real(path, **kwargs)

        return mock.patch.object(dt, "read_text_refusing_install_secrets",
                                 side_effect=replace_then_read)

    def test_read_file_whose_file_becomes_a_fifo_after_its_look_is_refused_at_once(self):
        target = self.dir / "read.txt"
        target.write_text("words\n", encoding="utf-8")
        with self._replaced_before_the_open():
            result = _answered(lambda: read_file_tool.ReadFileTool().execute(
                {"path": str(target)}), target)
        self.assert_refused_as_a_fifo(result, "invalid_arguments", "Not a regular file: ")

    def test_analyze_file_whose_file_becomes_a_fifo_after_its_look_is_refused_at_once(self):
        target = self.dir / "analyze.txt"
        target.write_text("words\n", encoding="utf-8")
        with self._replaced_before_the_open():
            result = _answered(lambda: analyze_file_tool.AnalyzeFileTool().execute(
                {"path": str(target), "question": "What is this?"}), target)
        self.assert_refused_as_a_fifo(result, "invalid_arguments", "Not a regular file: ")

    def test_read_file_reads_a_regular_file_as_before(self):
        target = self.dir / "read.txt"
        target.write_text("first line\nsecond line\n", encoding="utf-8")
        result = read_file_tool.ReadFileTool().execute({"path": str(target)})
        self.assertTrue(result.success, result.content)
        self.assertIn("first line", result.content)
        self.assertIn("second line", result.content)


class TheHelper(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _refused(self, path, flags: int, kind: str) -> None:
        with self.assertRaises(held_open.HeldOpenRefused) as caught:
            _answered(lambda: held_open.open_regular(path, flags), Path(path))
        self.assertEqual(caught.exception.refusal, "kind")
        self.assertIn(f"is {kind}, not a regular file", str(caught.exception))

    def test_a_fifo_opened_for_reading_is_refused_at_once(self):
        fifo = self.dir / "r.fifo"
        os.mkfifo(fifo)
        self._refused(fifo, os.O_RDONLY, "a FIFO")

    def test_a_fifo_opened_for_writing_with_no_reader_is_refused_at_once(self):
        fifo = self.dir / "w.fifo"
        os.mkfifo(fifo)
        self._refused(fifo, os.O_WRONLY, "a FIFO")

    def test_a_directory_is_refused(self):
        self._refused(self.dir, os.O_RDONLY, "a directory")

    def test_a_character_device_is_refused(self):
        self._refused("/dev/null", os.O_RDONLY, "a character device")

    def test_a_regular_file_is_handed_on_blocking_again(self):
        path = self.dir / "plain.txt"
        path.write_bytes(b"bytes")
        fd = held_open.open_regular(path, os.O_RDWR)
        try:
            self.assertTrue(os.get_blocking(fd))
            self.assertTrue(stat.S_ISREG(os.fstat(fd).st_mode))
            self.assertEqual(os.read(fd, 16), b"bytes")
        finally:
            os.close(fd)


if __name__ == "__main__":
    unittest.main()
