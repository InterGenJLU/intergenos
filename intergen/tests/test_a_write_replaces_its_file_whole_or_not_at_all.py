# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A write replaces its file whole or not at all.

write_file emptied its target and then wrote the new content into it, so a stop
or the turn's time limit (the service manager's SIGTERM to the person's own
write process) that came part-way left the file holding part of the new
content with its earlier content gone. Now the new content goes into a new file
beside the target, renamed over it only once it is whole and on disk.

These cells hold that, by run:

* the person-side writer (write_file.PERSON_SIDE_LAUNCHER, the program the
  person's own service runs), signalled the moment the file it writes holds
  half the new bytes: SIGTERM leaves the target as it was and nothing beside
  it, and the writer says so; SIGKILL leaves the target as it was (its only
  trace the hidden file it was writing); unsignalled, the target holds the new
  content whole and nothing is left beside it;
* every case a rename cannot replace as it is is refused before anything is
  written, the target unchanged and nothing left beside it: a second name for
  the file (a hard link), a group the new file would not have, a set-ID bit,
  an extended attribute, a program holding the file open, a folder that takes
  no new file, another account's file (that account's identity answered in
  process), and a file something is mounted on (in a user and mount namespace
  of the test's own);
* a program holding the file open is refused where its descriptors cannot be
  read under /proc, as inside the person's own tool service (that refusal
  simulated in process): the kernel, asked by a write lease, still counts
  it; where the kernel takes no lease the write is declined in words that
  say what could not be checked, unless every process is seen; and the
  signal a lease's break sends is ignored while a lease is held. In process
  these are not the product's path: the person-side service's own cells are
  fired through the real launch outside this suite, which starts no service;
* what a rename does replace keeps what the person sees: a link's file is
  replaced and the link stays a link, the mode stays, a new file gets the mode
  it always got, an append keeps the earlier bytes exactly, and a new file's
  name is never taken from a file already there;
* a write the kernel refuses at its own opens (a path below a file, a folder
  this account cannot look into, a folder on a read-only mount, for a file
  there and a new one) is told in the kernel's words as a write not made,
  never as a file left beside the target, and nothing is left;
* a name as long as a folder takes (255 bytes, and 254 bytes of two-byte
  characters) is written whole, for a file there and a new one: the file
  made beside it carries the name shortened by whole characters;
* a refusal that names an owner or a group which the daemon's user namespace
  hides (read there as the overflow id) says that the real one is not known
  there; where no namespace hides it, the name is told alone.

Hermetic: every file lives in a throwaway directory, and in process the signed
never-list is pinned absent, as the other write_file cells pin it.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from intergen.tools import write_file as write_file_tool

REPO_ROOT = Path(__file__).resolve().parents[2]
EARLIER = "EARLIER CONTENT\n" * 4

_REAL_STAT = os.stat
_REAL_FCNTL = fcntl.fcntl


def _blind_to_other_processes():
    """In process, /proc's answer inside the person's own tool service: another
    process's open descriptors cannot be looked at (EACCES)."""
    def stat_refusing_other_descriptors(path, *args, **kwargs):
        if isinstance(path, str) and re.fullmatch(r"/proc/\d+/fd/\d+", path):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)
        return _REAL_STAT(path, *args, **kwargs)
    return mock.patch("os.stat", stat_refusing_other_descriptors)


def _no_lease_taken(code: int = errno.EINVAL):
    """The kernel's answer on a filesystem that takes no lease (EINVAL)."""
    def fcntl_refusing_leases(fd, cmd, *args):
        if cmd == fcntl.F_SETLEASE and args and args[0] != fcntl.F_UNLCK:
            raise OSError(code, os.strerror(code))
        return _REAL_FCNTL(fd, cmd, *args)
    return mock.patch("fcntl.fcntl", fcntl_refusing_leases)


def _not_every_process_is_seen(case: unittest.TestCase) -> None:
    """Skip unless this account cannot read some process's descriptors (pid 1's
    is another account's), as a person's account cannot."""
    try:
        os.listdir("/proc/1/fd")
    except PermissionError:
        return
    case.skipTest("this account reads every process's descriptors")


def _beside(directory: Path) -> list[str]:
    """The names in `directory` a write makes beside its target."""
    return sorted(name for name in os.listdir(directory)
                  if name.endswith(write_file_tool.BESIDE_SUFFIX))


class AStopReachesTheWriteAtHalf(unittest.TestCase):
    """The person-side writer, signalled the moment a file in its folder holds
    half of the new bytes, as the manager's stop signals it."""

    SIZE = 48 * 1024 * 1024

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name)
        self.target = self.work / "notes.txt"
        self.target.write_text(EARLIER, encoding="utf-8")

    def _write(self, signum: int | None) -> tuple[subprocess.CompletedProcess, dict | None]:
        request = json.dumps({"path": str(self.target), "content": "x" * self.SIZE})
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.work), "LANG": "C.UTF-8"}
        writer = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", write_file_tool.PERSON_SIDE_LAUNCHER,
             str(REPO_ROOT)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, cwd=self.work)
        seen: dict = {}

        def watch() -> None:
            while writer.poll() is None:
                for entry in os.scandir(self.work):
                    try:
                        size = entry.stat(follow_symlinks=False).st_size
                    except FileNotFoundError:
                        continue
                    if size >= self.SIZE // 2:
                        seen.update(file=entry.name, bytes=size)
                        writer.send_signal(signum)
                        return
                time.sleep(0.0002)

        watcher = threading.Thread(target=watch, daemon=True)
        if signum is not None:
            watcher.start()
        out, err = writer.communicate(request.encode(), timeout=120)
        if signum is not None:
            watcher.join(timeout=5)
            self.assertTrue(seen, "the writer ended before any file in its folder "
                                  "held half of the new bytes; nothing was measured")
            self.assertNotEqual(seen["file"], "notes.txt",
                                "the target itself held half of the new bytes: the "
                                "write is being made in place")
        lines = out.decode(errors="replace").strip().splitlines()
        try:
            result = json.loads(lines[-1]) if lines else None
        except ValueError:
            result = None
        return subprocess.CompletedProcess(writer.args, writer.returncode, out, err), result

    def test_a_stop_at_half_leaves_the_file_as_it_was_and_nothing_beside_it(self):
        completed, result = self._write(signal.SIGTERM)
        self.assertEqual(self.target.read_text(encoding="utf-8"), EARLIER,
                         "a stop before the new content replaced the file must leave "
                         "the file's earlier content whole")
        self.assertEqual(os.listdir(self.work), ["notes.txt"],
                         "a stop must leave nothing of the write beside the file")
        self.assertIsNotNone(result, completed.stderr.decode(errors="replace"))
        self.assertEqual(result["outcome"], "stopped")
        self.assertFalse(result["executed"])
        self.assertIn("keeps its earlier content", result["content"])

    def test_a_kill_at_half_leaves_the_file_as_it_was(self):
        completed, _result = self._write(signal.SIGKILL)
        self.assertEqual(completed.returncode, -signal.SIGKILL)
        self.assertEqual(self.target.read_text(encoding="utf-8"), EARLIER,
                         "a kill before the rename must leave the earlier content whole")
        self.assertEqual(sorted(os.listdir(self.work)),
                         sorted(["notes.txt"] + _beside(self.work)),
                         "a kill can leave only the hidden file it was writing")
        self.assertEqual(len(_beside(self.work)), 1)

    def test_a_write_not_stopped_replaces_the_file_whole_and_leaves_nothing_beside_it(self):
        completed, result = self._write(None)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(self.target.stat().st_size, self.SIZE)
        with open(self.target, "rb") as held:
            self.assertEqual(held.read(), b"x" * self.SIZE)
        self.assertEqual(os.listdir(self.work), ["notes.txt"])
        self.assertTrue(result["success"], result["content"][:300])


class _InProcess(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._umask = os.umask(0o022)
        self.addCleanup(os.umask, self._umask)
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(write_file_tool, "_policy_loaded", True))
        stack.enter_context(mock.patch.object(write_file_tool, "_policy_cache", None))
        self.addCleanup(stack.close)

    def _file(self, name: str, content: str = EARLIER, mode: int = 0o644) -> Path:
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        os.chmod(path, mode)
        return path

    def _execute(self, path: Path, content: str = "NEW CONTENT\n", **more):
        return write_file_tool.WriteFileTool().execute(
            {"path": str(path), "content": content, **more})

    def _refused(self, path: Path, *words: str):
        before = path.read_bytes()
        result = self._execute(path)
        self.assertFalse(result.success, result.content)
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "path_refused", result.content)
        for word in words:
            self.assertIn(word, result.refusal)
        self.assertIn("nothing was written", result.refusal)
        self.assertEqual(path.read_bytes(), before,
                         "a refused write must leave the file as it was")
        self.assertEqual(_beside(path.parent), [],
                         "a refused write must leave nothing beside the file")
        return result


class TheCasesARenameCannotReplaceAreRefusedBeforeTheWrite(_InProcess):

    def test_a_second_name_for_the_file_is_refused(self):
        target = self._file("notes.txt")
        os.link(target, self.root / "other-name.txt")
        self._refused(target, "2 names", "hard links")
        self.assertEqual((self.root / "other-name.txt").read_text(encoding="utf-8"),
                         EARLIER)

    def test_a_group_the_new_file_would_not_have_is_refused(self):
        # A group no mapping carries in here (the overflow group of a user
        # namespace) cannot be given to a file.
        with open("/proc/sys/kernel/overflowgid", encoding="ascii") as f:
            unmapped = int(f.read())
        others = [gid for gid in os.getgroups()
                  if gid not in (os.getegid(), unmapped)]
        if not others:
            self.skipTest("this account is in no group but its own, so no file "
                          "of its can carry another group")
        target = self._file("notes.txt")
        os.chown(target, -1, others[0])
        self._refused(target, "has the group")

    def test_a_set_id_bit_is_refused(self):
        target = self._file("notes.txt", mode=0o4755)
        if not os.stat(target).st_mode & stat.S_ISUID:
            self.skipTest("this filesystem did not keep the set-user-ID bit")
        self._refused(target, "set-user-ID or set-group-ID")

    def test_an_extended_attribute_is_refused(self):
        target = self._file("notes.txt")
        try:
            os.setxattr(target, "user.intergen-test", b"kept")
        except OSError as e:
            self.skipTest(f"this filesystem takes no user attribute: {e}")
        self._refused(target, "extended attributes", "user.intergen-test")

    def test_a_program_holding_the_file_open_is_refused_and_named(self):
        target = self._file("notes.txt")
        holder = subprocess.Popen(
            [sys.executable, "-I", "-c",
             "import sys, time; f = open(sys.argv[1]); print('open', flush=True); "
             "time.sleep(60)", str(target)],
            stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "open")
        result = self._refused(target, "is open in", f"(pid {holder.pid})")
        # The refusal a person meets most (tail -f, less, a running
        # program's log) says what to do next.
        self.assertTrue(result.refusal.endswith(
            "nothing was written. Close it there and ask again"), result.refusal)
        self.assertTrue(result.content.endswith(
            "nothing was written. Close it there and ask again."), result.content)

    def _held_open(self, target: Path, mode: str = "r") -> subprocess.Popen:
        holder = subprocess.Popen(
            [sys.executable, "-I", "-c",
             "import sys, time; f = open(sys.argv[1], sys.argv[2]); "
             "print('open', flush=True); time.sleep(60)", str(target), mode],
            stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "open")
        return holder

    def test_a_program_holding_the_file_open_is_refused_where_its_descriptors_cannot_be_read(self):
        # In process, not the product's path: /proc's refusal inside the
        # person's own tool service is simulated; the kernel's lease is real.
        for mode in ("r", "a"):
            with self.subTest(held=mode):
                target = self._file(f"notes-{mode}.txt")
                self._held_open(target, mode)
                with _blind_to_other_processes():
                    result = self._refused(
                        target, "is open in another program",
                        "a replacement would not reach the file that program holds")
                self.assertTrue(result.refusal.endswith(
                    "nothing was written. Close it there and ask again"), result.refusal)

    def test_a_file_the_kernel_takes_no_lease_on_is_declined_where_not_every_process_is_seen(self):
        # In process, not the product's path: a filesystem without leases is
        # simulated (EINVAL); none a default install writes to is one.
        _not_every_process_is_seen(self)
        target = self._file("notes.txt")
        with _no_lease_taken():
            result = self._refused(
                target, "this tool could not check whether another program has",
                "open (the filesystem it is on does not answer that)")
        self.assertTrue(result.refusal.endswith(
            "nothing was written. You can make the change yourself once no "
            "other program has it open"), result.refusal)

    def test_where_every_process_is_seen_a_file_no_program_holds_is_replaced_without_a_lease(self):
        # The privileged runner's view of /proc, which reads every process's
        # descriptors, is given in process.
        target = self._file("notes.txt")
        with _no_lease_taken(), mock.patch.object(
                write_file_tool, "_holders", return_value=([], True)):
            result = self._execute(target)
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "NEW CONTENT\n")

    def test_the_signal_a_leases_break_sends_is_ignored_while_the_lease_is_held(self):
        # Another program's open while a lease is held signals the holder
        # (SIGIO), and that signal's default ends a process.
        seen = []

        def recording(fd, cmd, *args):
            if cmd == fcntl.F_SETLEASE and args and args[0] != fcntl.F_UNLCK:
                seen.append(signal.getsignal(signal.SIGIO))
            return _REAL_FCNTL(fd, cmd, *args)
        before = signal.getsignal(signal.SIGIO)
        for append in (False, True):
            with self.subTest(append=append):
                seen.clear()
                target = self._file(f"notes-{append}.txt")
                with mock.patch("fcntl.fcntl", recording):
                    result = self._execute(target, append=append)
                self.assertTrue(result.success, result.content)
                self.assertEqual(seen, [signal.SIG_IGN],
                                 "one lease is asked, with SIGIO ignored")
                self.assertIs(signal.getsignal(signal.SIGIO), before,
                              "SIGIO's handling is set back after the lease")

    def test_a_folder_that_takes_no_new_file_is_refused(self):
        folder = self.root / "locked"
        folder.mkdir()
        target = folder / "notes.txt"
        target.write_text(EARLIER, encoding="utf-8")
        os.chmod(folder, 0o555)
        self.addCleanup(os.chmod, folder, 0o755)
        self._refused(target, "does not let this account add a file")

    def test_another_accounts_file_is_refused(self):
        # A second account's file cannot be made without root; the writing
        # account's identity is answered as another, not root.
        target = self._file("notes.txt")
        with mock.patch.object(write_file_tool.os, "geteuid",
                               return_value=os.getuid() + 4242):
            self._refused(target, "belongs to", "would belong to this account")

    def test_a_file_something_is_mounted_on_is_refused(self):
        payload = (
            "import json, os, subprocess, sys\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "from unittest import mock\n"
            "from intergen.tools import write_file as w\n"
            "root = sys.argv[1]\n"
            "source = os.path.join(root, 'source.txt'); target = os.path.join(root, 'notes.txt')\n"
            "subprocess.run(['mount', '--bind', source, target], check=True)\n"
            "with mock.patch.object(w, '_policy_loaded', True), "
            "mock.patch.object(w, '_policy_cache', None):\n"
            "    r = w.WriteFileTool().execute({'path': target, 'content': 'NEW CONTENT\\n'})\n"
            "print(json.dumps({'success': r.success, 'outcome': r.outcome, 'refusal': r.refusal,"
            " 'seen': open(target).read()}))\n")
        self._file("source.txt", "SOURCE\n")
        target = self._file("notes.txt")
        try:
            run = subprocess.run(
                ["unshare", "--user", "--map-root-user", "--mount", sys.executable, "-I",
                 "-B", "-c", payload, str(self.root)],
                capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        except FileNotFoundError:
            self.skipTest("unshare is not installed")
        if run.returncode != 0 and "unshare" in run.stderr:
            self.skipTest(f"no user and mount namespace here: {run.stderr.strip()}")
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout.strip().splitlines()[-1])
        self.assertFalse(result["success"])
        self.assertEqual(result["outcome"], "path_refused")
        self.assertIn("mounted on", result["refusal"])
        self.assertEqual(result["seen"], "SOURCE\n", "the mounted file must be unchanged")
        self.assertEqual(target.read_text(encoding="utf-8"), EARLIER)
        self.assertEqual((self.root / "source.txt").read_text(encoding="utf-8"), "SOURCE\n")
        self.assertEqual(_beside(self.root), [])


class WhatARenameReplacesKeepsWhatThePersonSees(_InProcess):

    def test_a_links_file_is_replaced_and_the_link_stays_a_link(self):
        real = self._file("real.txt")
        link = self.root / "link.txt"
        link.symlink_to(real)
        result = self._execute(link)
        self.assertTrue(result.success, result.content)
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), str(real))
        self.assertEqual(real.read_text(encoding="utf-8"), "NEW CONTENT\n")
        self.assertEqual(_beside(self.root), [])

    def test_the_mode_stays_and_the_file_is_replaced_whole(self):
        target = self._file("notes.txt", mode=0o640)
        inode = os.stat(target).st_ino
        result = self._execute(target)
        self.assertTrue(result.success, result.content)
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o640)
        self.assertNotEqual(os.stat(target).st_ino, inode,
                            "the target must be replaced by the new file, never "
                            "written in place")
        self.assertEqual(target.read_text(encoding="utf-8"), "NEW CONTENT\n")

    def test_a_new_file_gets_the_mode_it_always_got(self):
        target = self.root / "new.txt"
        result = self._execute(target)
        self.assertTrue(result.success, result.content)
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o644)
        self.assertEqual(target.read_text(encoding="utf-8"), "NEW CONTENT\n")
        self.assertEqual(_beside(self.root), [])

    def test_an_append_keeps_the_earlier_bytes_exactly(self):
        target = self.root / "crlf.txt"
        target.write_bytes(b"first\r\nsecond\r\n")
        result = self._execute(target, "third\n", append=True)
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_bytes(), b"first\r\nsecond\r\nthird\n")

    def test_a_new_files_name_is_never_taken_from_a_file_already_there(self):
        (self.root / "made.tmp").write_text("MADE\n", encoding="utf-8")
        (self.root / "there.txt").write_text("THERE\n", encoding="utf-8")
        folder = os.open(self.root, os.O_PATH | os.O_DIRECTORY)
        self.addCleanup(os.close, folder)
        with self.assertRaises(FileExistsError):
            write_file_tool._renamed_without_replacing(folder, "made.tmp", "there.txt")
        self.assertEqual((self.root / "there.txt").read_text(encoding="utf-8"), "THERE\n")
        self.assertEqual((self.root / "made.tmp").read_text(encoding="utf-8"), "MADE\n")


class AWriteTheKernelRefusesIsToldAsAWriteNotMade(_InProcess):
    """A write whose own opens the kernel refuses made nothing: it is told in
    the kernel's words as a write not made, never as a file left beside the
    target, and nothing is left there."""

    def _not_made(self, result: dict, words: str, target: Path) -> None:
        self.assertEqual((result["success"], result["executed"], result["outcome"]),
                         (False, False, "path_refused"), result["content"])
        self.assertTrue(result["content"].startswith("Write failed:"), result["content"])
        self.assertIn(words, result["content"])
        self.assertNotIn("beside", result["content"])
        self.assertIn(str(target), result["refusal"])
        self.assertIn("nothing was written", result["refusal"])

    def test_a_path_below_a_file_is_a_write_not_made(self):
        blocker = self._file("a-file")
        target = blocker / "notes.txt"
        r = self._execute(target)
        self._not_made({"success": r.success, "executed": r.executed, "outcome": r.outcome,
                        "content": r.content, "refusal": r.refusal or ""},
                       "Not a directory", target)
        self.assertEqual(blocker.read_text(encoding="utf-8"), EARLIER)
        self.assertEqual(_beside(self.root), [])

    def test_a_folder_this_account_cannot_look_into_is_a_write_not_made(self):
        # The kernel refuses the target's lookup, and would refuse a lookup of
        # the name beside it the same way, so only a write that never reached
        # the new file's open can tell that nothing was made there.
        if os.geteuid() == 0:
            self.skipTest("root looks into every folder")
        folder = self.root / "closed"
        folder.mkdir()
        target = folder / "notes.txt"
        target.write_text(EARLIER, encoding="utf-8")
        os.chmod(folder, 0o600)
        self.addCleanup(os.chmod, folder, 0o755)
        r = self._execute(target)
        self._not_made({"success": r.success, "executed": r.executed, "outcome": r.outcome,
                        "content": r.content, "refusal": r.refusal or ""},
                       "Permission denied", target)
        os.chmod(folder, 0o755)
        self.assertEqual(target.read_text(encoding="utf-8"), EARLIER)
        self.assertEqual(_beside(folder), [])

    def test_a_folder_on_a_read_only_mount_is_a_write_not_made(self):
        payload = (
            "import json, os, subprocess, sys\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "from unittest import mock\n"
            "from intergen.tools import write_file as w\n"
            "folder = sys.argv[1]\n"
            "subprocess.run(['mount', '--bind', folder, folder], check=True)\n"
            "subprocess.run(['mount', '-o', 'remount,bind,ro', folder], check=True)\n"
            "seen = {}\n"
            "with mock.patch.object(w, '_policy_loaded', True), "
            "mock.patch.object(w, '_policy_cache', None):\n"
            "    for name in ('notes.txt', 'new.txt'):\n"
            "        r = w.WriteFileTool().execute({'path': os.path.join(folder, name),"
            " 'content': 'NEW CONTENT\\n'})\n"
            "        seen[name] = {'success': r.success, 'executed': r.executed,"
            " 'outcome': r.outcome, 'content': r.content, 'refusal': r.refusal or ''}\n"
            "print(json.dumps(seen))\n")
        folder = self.root / "read-only"
        folder.mkdir()
        target = folder / "notes.txt"
        target.write_text(EARLIER, encoding="utf-8")
        try:
            run = subprocess.run(
                ["unshare", "--user", "--map-root-user", "--mount", sys.executable, "-I",
                 "-B", "-c", payload, str(folder)],
                capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        except FileNotFoundError:
            self.skipTest("unshare is not installed")
        if run.returncode != 0 and "unshare" in run.stderr:
            self.skipTest(f"no user and mount namespace here: {run.stderr.strip()}")
        self.assertEqual(run.returncode, 0, run.stderr)
        seen = json.loads(run.stdout.strip().splitlines()[-1])
        for name in ("notes.txt", "new.txt"):
            with self.subTest(name=name):
                self._not_made(seen[name], "Read-only file system", folder / name)
        self.assertEqual(target.read_text(encoding="utf-8"), EARLIER)
        self.assertFalse((folder / "new.txt").exists())
        self.assertEqual(_beside(folder), [])


class ANameAsLongAsAFolderTakesIsWrittenWhole(_InProcess):
    """The file made beside a target carries the target's name shortened by
    whole characters to fit a folder entry (255 bytes), so a name as long as
    a folder takes is written as any other."""

    LONGEST = "n" * 251 + ".txt"

    def test_an_existing_file_with_the_longest_name_is_replaced_whole(self):
        target = self._file(self.LONGEST)
        inode = os.stat(target).st_ino
        result = self._execute(target)
        self.assertTrue(result.success, result.content)
        self.assertNotEqual(os.stat(target).st_ino, inode)
        self.assertEqual(target.read_text(encoding="utf-8"), "NEW CONTENT\n")
        self.assertEqual(_beside(self.root), [])

    def test_a_new_file_with_the_longest_name_is_made(self):
        target = self.root / self.LONGEST
        result = self._execute(target)
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "NEW CONTENT\n")
        self.assertEqual(_beside(self.root), [])

    def test_a_long_name_of_two_byte_characters_is_shortened_by_whole_characters(self):
        name = "ü" * 127
        self.assertEqual(len(os.fsencode(name)), 254)
        target = self._file(name)
        result = self._execute(target)
        self.assertTrue(result.success, result.content)
        self.assertEqual(target.read_text(encoding="utf-8"), "NEW CONTENT\n")
        self.assertEqual(_beside(self.root), [])
        beside = write_file_tool._beside_name(name)
        self.assertLessEqual(len(os.fsencode(beside)), 255)
        self.assertTrue(beside.startswith(".ü"), beside)
        self.assertTrue(beside.endswith(write_file_tool.BESIDE_SUFFIX), beside)
        self.assertEqual(os.fsencode(beside).decode("utf-8"), beside)


class AnOwnerOrGroupTheNamespaceHidesIsToldAsUnseen(_InProcess):
    """Inside the daemon's user namespace every owner but the account's own,
    root's included, and every group but its main group read as the overflow
    id; a replacement's refusal that names one says the real one is not known
    there (tool_process.hides_other_owners answers in process)."""

    OVERFLOW = 65534

    def _owner_words(self, hides: bool) -> str:
        if os.geteuid() == 0:
            self.skipTest("root never reaches the refusal of another owner's file")
        target = self._file("notes.txt")
        fields = list(os.stat(target)[:10])
        fields[4] = self.OVERFLOW
        as_read_there = os.stat_result(fields)
        with mock.patch("intergen.tool_process.hides_other_owners",
                        return_value=hides):
            refusal = write_file_tool._replace_refusal(
                target, -1, as_read_there, -1, target.name)
        self.assertIsNotNone(refusal)
        return refusal[0]

    def test_an_owner_read_as_the_overflow_id_is_told_as_unseen(self):
        words = self._owner_words(hides=True)
        self.assertIn("belongs to", words)
        self.assertIn("the real owner is not known here", words)
        self.assertIn("would belong to this account instead", words)

    def test_where_no_namespace_hides_owners_the_owner_is_named_alone(self):
        words = self._owner_words(hides=False)
        self.assertIn("belongs to", words)
        self.assertNotIn("not known here", words)

    def test_a_group_read_as_the_overflow_id_is_told_as_unseen(self):
        with mock.patch("intergen.tool_process.hides_other_owners",
                        return_value=True):
            hidden = write_file_tool._group_name(self.OVERFLOW)
            main = write_file_tool._group_name(os.getgid())
        self.assertIn("the real group is not known here", hidden)
        self.assertNotIn("not known here", main)

    def test_where_no_namespace_hides_groups_the_group_is_named_alone(self):
        with mock.patch("intergen.tool_process.hides_other_owners",
                        return_value=False):
            words = write_file_tool._group_name(self.OVERFLOW)
        self.assertNotIn("not known here", words)


if __name__ == "__main__":
    unittest.main()
