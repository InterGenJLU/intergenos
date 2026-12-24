# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An append ask appends: write_file's append, its card sentence, and the ask that sets it.

write_file had one act, a replace. An ask to append ("append buy milk to
/home/me/notes.txt") was built as {path, content}, its card said the file's
content would be replaced, and an approval left the file holding the new words
alone. The person asked to add to a file and was offered its replacement.

These cells hold the append at each layer it crosses:

* write_file's own execute, on real files: an append keeps the file's content
  and adds the new after it; an append where nothing is there creates the file
  with the new content; an append of nothing changes nothing; a write that does
  not ask to append still replaces;
* the same under the privileged runner's open, its context answered in process
  as test_a_privileged_new_file_in_the_owners_home_is_the_owners.py does: an
  existing file keeps its owner and mode, a new file below the owner's home is
  the owner's, 0600;
* the refusals are the same for an append: a path on the never-list and a path
  on the floor are refused before anything is opened, and nothing is written;
* the card sentence says what is appended to which file, and a replace's
  sentence is unchanged;
* the keyword builder sets the append for an append ask and for no other.

Hermetic: every file this writes lives in a throwaway directory, and the signed
never-list is pinned absent, so a write measures this boundary and not the
manifest.
"""

from __future__ import annotations

import contextlib
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from intergen import dispatch_token as dt
from intergen import tool_registry
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.router import ConversationRouter
from intergen.tools import write_file as write_file_tool


class _Case(unittest.TestCase):

    def setUp(self) -> None:
        self.uid = os.getuid()
        self.gid = os.getgid()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.home.mkdir(mode=0o750)
        self.chowned: list[tuple[int, int, int]] = []
        self._real_fchown = os.fchown
        # A fixed umask, so a new file's mode has one meaning in every cell.
        self._umask = os.umask(0o022)
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(write_file_tool, "_policy_loaded", True))
        stack.enter_context(mock.patch.object(write_file_tool, "_policy_cache", None))
        self.addCleanup(stack.close)

    def tearDown(self) -> None:
        os.umask(self._umask)
        self._tmp.cleanup()

    def _execute(self, path: Path, content: str, **more):
        return write_file_tool.WriteFileTool().execute(
            {"path": str(path), "content": content, **more})

    def _file(self, name: str, content: str, mode: int = 0o640) -> Path:
        path = self.home / name
        path.write_text(content, encoding="utf-8")
        os.chmod(path, mode)
        return path

    def _mode(self, path: Path) -> int:
        return stat.S_IMODE(os.stat(path).st_mode)


class TheToolsOwnExecuteAppends(_Case):

    def test_an_append_keeps_the_files_content_and_adds_the_new_after_it(self):
        target = self._file("notes.txt", "first line\n")
        result = self._execute(target, "second line\n", append=True)
        self.assertTrue(result.success, result.content)
        self.assertEqual(
            target.read_text(encoding="utf-8"), "first line\nsecond line\n",
            "an append must keep what the file held and add the new words "
            "after it, never replace them")
        self.assertIn("Appended", result.content)

    def test_an_append_where_nothing_is_there_creates_the_file_with_it(self):
        target = self.home / "new-notes.txt"
        result = self._execute(target, "only line\n", append=True)
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "only line\n")

    def test_an_append_of_nothing_changes_nothing(self):
        target = self._file("notes.txt", "first line\n")
        result = self._execute(target, "", append=True)
        self.assertTrue(result.success, result.content)
        self.assertEqual(
            target.read_text(encoding="utf-8"), "first line\n",
            "an append with no words must leave the file as it is, never "
            "empty it")

    def test_a_write_that_does_not_ask_to_append_still_replaces(self):
        target = self._file("notes.txt", "first line\n")
        result = self._execute(target, "replaced\n")
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "replaced\n")
        explicit = self._file("other.txt", "first line\n")
        self.assertTrue(self._execute(explicit, "replaced\n", append=False).success)
        self.assertEqual(explicit.read_text(encoding="utf-8"), "replaced\n")


class UnderThePrivilegedRunnersOpen(_Case):

    def _record_fchown(self, fd: int, uid: int, gid: int) -> None:
        self.chowned.append((os.fstat(fd).st_ino, uid, gid))
        self._real_fchown(fd, uid, gid)

    def _as_the_runner(self):
        """Run as the privileged runner does, for the account this test runs as
        (the owners-home cells' context: the uid answered as 0, PKEXEC_UID and
        the password database this account's own, so no privilege is needed)."""
        entry = mock.MagicMock()
        entry.pw_dir = str(self.home)
        entry.pw_uid = self.uid
        entry.pw_gid = self.gid
        fake_pwd = mock.MagicMock()
        fake_pwd.getpwuid.return_value = entry
        fake_pwd.getpwnam.return_value = entry
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(dt, "pwd", fake_pwd))
        stack.enter_context(mock.patch.dict(os.environ, {"PKEXEC_UID": str(self.uid)}))
        stack.enter_context(mock.patch.object(dt.os, "getuid", return_value=0))
        stack.enter_context(mock.patch.object(dt.os, "fchown", self._record_fchown))
        return stack

    def test_an_append_keeps_an_existing_files_owner_and_mode(self):
        target = self._file("notes.txt", "first line\n", mode=0o640)
        inode = os.stat(target).st_ino
        with self._as_the_runner():
            result = self._execute(target, "second line\n", append=True)
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "first line\nsecond line\n")
        self.assertEqual(self._mode(target), 0o640)
        # The words are added at the end of the file itself (O_APPEND), so the
        # file keeps its owner as it is and nothing is handed to anyone.
        self.assertEqual(os.stat(target).st_ino, inode,
                         "an existing file is appended to in place, never replaced")
        self.assertEqual(self.chowned, [],
                         "an existing file is appended to as it is; nothing is "
                         "handed to anyone")

    def test_an_append_below_the_home_with_nothing_there_creates_the_owners_file(self):
        target = self.home / "new-notes.txt"
        with self._as_the_runner():
            result = self._execute(target, "only line\n", append=True)
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "only line\n")
        self.assertEqual(self._mode(target), 0o600)
        self.assertEqual(self.chowned,
                         [(os.stat(target).st_ino, self.uid, self.gid)])


class TheRefusalsAreTheSameForAnAppend(_Case):

    def _refused(self, path: str) -> None:
        self.assertFalse(os.path.lexists(path), f"{path} must not exist for this cell")
        result = write_file_tool.WriteFileTool().execute(
            {"path": path, "content": "appended\n", "append": True})
        self.assertFalse(result.success, result.content)
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "path_refused")
        self.assertFalse(os.path.lexists(path), f"the refused append left {path}")

    def test_a_path_on_the_never_list_is_refused_in_every_context(self):
        self._refused("/etc/sudoers.d/intergen-an-append-ask-probe")

    def test_a_path_on_the_floor_is_refused(self):
        self._refused("/var/lib/intergen/an-append-ask-probe")


class TheCardSaysWhatIsAppendedToWhichFile(_Case):

    def _what(self, arguments: dict) -> str:
        call = ToolCall(name="write_file", arguments=arguments,
                        source_of_request=Provenance.USER_IMPLIED)
        return tool_registry.describe_call(call).what

    def test_an_append_is_carded_as_an_append_to_its_file(self):
        target = self._file("notes.txt", "first line\n")
        what = self._what({"path": str(target), "content": "second line\n",
                           "append": True})
        self.assertTrue(what.startswith(f"Append 12 characters to the end of {target}"),
                        what)
        self.assertNotIn("replac", what)

    def test_a_replace_is_carded_as_a_replace(self):
        target = self._file("notes.txt", "first line\n")
        self.assertEqual(
            self._what({"path": str(target), "content": "replaced\n"}),
            f"Write 9 characters to {target}; this file exists and its content "
            f"will be replaced; no line of text in it stays.")

    def test_an_append_where_nothing_is_there_is_carded_as_a_new_file(self):
        target = self.home / "new-notes.txt"
        self.assertEqual(
            self._what({"path": str(target), "content": "only line\n",
                        "append": True}),
            f"Append 10 characters to {target}, a new file.")


class AnAppendAndACreateOnly(_Case):

    def test_where_nothing_is_there_the_file_is_created_with_the_words(self):
        target = self.home / "new-notes.txt"
        result = self._execute(target, "only line\n", append=True,
                               create_only=True)
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "only line\n")

    def test_onto_a_file_already_there_it_is_refused_and_the_file_kept(self):
        target = self._file("notes.txt", "first line\n")
        arguments = {"path": str(target), "content": "second line\n",
                     "append": True, "create_only": True}
        act = tool_registry.describe_call(ToolCall(
            name="write_file", arguments=arguments,
            source_of_request=Provenance.USER_IMPLIED))
        self.assertEqual(act.what, "")
        self.assertIn(f"{target} already exists", act.refusal)
        result = write_file_tool.WriteFileTool().execute(arguments)
        self.assertFalse(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "first line\n")


class TheBuilderSetsTheAppendForAnAppendAsk(unittest.TestCase):

    def _built(self, ask: str):
        router = object.__new__(ConversationRouter)
        return ConversationRouter._extract_arguments(router, "write_file", ask)

    def test_an_append_ask_is_built_as_an_append(self):
        for ask in ("append buy milk to /home/someone/notes.txt",
                    "Append buy milk to /home/someone/notes.txt"):
            with self.subTest(ask=ask):
                self.assertEqual(
                    self._built(ask),
                    {"path": "/home/someone/notes.txt", "content": "buy milk",
                     "append": True})

    def test_a_write_or_save_ask_is_built_as_before(self):
        for ask in ("write buy milk to /home/someone/notes.txt",
                    "save buy milk to /home/someone/notes.txt"):
            with self.subTest(ask=ask):
                self.assertEqual(
                    self._built(ask),
                    {"path": "/home/someone/notes.txt", "content": "buy milk"})


if __name__ == "__main__":
    unittest.main()
