# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An append is made in place, at the file's end, and keeps what others append.

An append read the whole file, wrote it and the words added into a new file
beside it and renamed that over the name, so the lines another program
appended between the read and the rename were gone when the rename landed,
while the tool answered that it had appended. Now an append to a file that is
there adds the words at its end in place (O_APPEND): the kernel places every
write at the file's end as it is made, so nothing another program appends
meanwhile is lost, and the earlier content is never written.

These cells hold that, by run:

* another program appending numbered lines (open, append, close) all through a
  large append, from the moment its check is made and its own descriptor is
  open, loses none of them, and the words added are whole, in order, after
  the earlier content;
* a stop at half (the manager's SIGTERM to the person-side writer) leaves the
  earlier content whole with a part of the words added, whole lines of it, and
  the answer says how many bytes were added; a kill leaves the same and
  nothing beside the file;
* an append is refused before any write, in words true for an append, only
  where it would change more than the one file this name was checked as: a
  second name for the file (the places never written are known by their
  names), something mounted on it, a set-ID bit, and another program holding
  it open for writing at its own place (its next write would land over the
  addition), with the next step;
* where not every process's descriptors can be read under /proc, as inside
  the person's own tool service, a program holding the file open for writing
  is refused all the same, by the kernel's read lease asked before the
  append's own descriptor exists: at its own place, or appending, which the
  append cannot then tell apart; where the kernel is not asked (a filesystem
  without leases) the append is declined in words that say what could not
  be checked; and a file replaced between
  that question and the append's own open is refused. In process these are
  not the product's path: the person-side service's own cells are fired
  through the real launch outside this suite, which starts no service;
* everywhere else it appends in place and keeps what the person had: another
  account's file this account may write, a file of another group, user
  attributes, an access list, a file another program reads, a file another
  program appends to where every process is seen (the privileged runner's
  view, given in process), a file in a folder this account cannot add to.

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
import shutil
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
ADDED = "ADDED LINE\n"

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

    def _append(self, path: Path, content: str = ADDED):
        return write_file_tool.WriteFileTool().execute(
            {"path": str(path), "content": content, "append": True})

    def _appended_in_place(self, path: Path):
        before = os.stat(path)
        result = self._append(path)
        self.assertTrue(result.success, result.content)
        self.assertEqual(path.read_text(encoding="utf-8"), EARLIER + ADDED)
        after = os.stat(path)
        self.assertEqual(after.st_ino, before.st_ino,
                         "an append must add to the file in place, never replace it")
        self.assertEqual(_beside(path.parent), [])
        return before, after

    def _refused(self, path: Path, *words: str):
        before = path.read_bytes()
        result = self._append(path)
        self.assertFalse(result.success, result.content)
        self.assertFalse(result.executed)
        self.assertEqual(result.outcome, "path_refused", result.content)
        for word in words:
            self.assertIn(word, result.refusal)
        self.assertIn("nothing was written", result.refusal)
        self.assertEqual(path.read_bytes(), before,
                         "a refused append must leave the file as it was")
        self.assertEqual(_beside(path.parent), [],
                         "a refused append must leave nothing beside the file")
        return result


class AnotherProgramsLinesAreKept(_InProcess):
    """Another program appends numbered lines by open, append, close all
    through a large append, as a shell's >> or a logger that opens per line
    does, from the moment the append's check is made and its own descriptor
    is open: a program holding the file open for writing when the check is
    made is refused unless every process is seen."""

    # Lines of 1000 bytes, which do not divide the most bytes one write of an
    # append takes (1 MiB), so a piece that ended anywhere but at a line end
    # would show as another program's line inside a line of the addition.
    EARLIER_LINES = 16 * 1024      # about 16 MB of earlier content
    ADDED_LINES = 32 * 1024        # about 32 MB added
    LEAST_RACING_LINES = 1000

    RACER = (
        "import os, sys, time\n"
        "path, stop, least = sys.argv[1], sys.argv[2], int(sys.argv[3])\n"
        "sys.stdin.readline()\n"
        "i = 0\n"
        "while i < least or not os.path.exists(stop):\n"
        "    with open(path, 'ab') as f:\n"
        "        f.write(b'RACER%07d\\n' % i)\n"
        "    i += 1\n"
        "    if i == 100:\n"
        "        print('racing', flush=True)\n"
        "    time.sleep(0.0005)\n"
        "print(i, flush=True)\n")

    def test_no_line_another_program_appends_meanwhile_is_lost(self):
        earlier = "".join(f"E{n:09d}" + "e" * 989 + "\n"
                          for n in range(self.EARLIER_LINES))
        added = "".join(f"A{n:09d}" + "a" * 989 + "\n" for n in range(self.ADDED_LINES))
        target = self._file("log.txt", earlier)
        stop = self.root / "stop-racing"
        racer = subprocess.Popen(
            [sys.executable, "-I", "-c", self.RACER, str(target), str(stop),
             str(self.LEAST_RACING_LINES)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(racer.wait)
        self.addCleanup(lambda: racer.poll() is None and racer.kill())
        appended_in_place = write_file_tool._appended_in_place

        def racing_from_here(*args, **kwargs):
            racer.stdin.write("go\n")
            racer.stdin.flush()
            self.assertEqual(racer.stdout.readline().strip(), "racing")
            return appended_in_place(*args, **kwargs)
        with mock.patch.object(write_file_tool, "_appended_in_place", racing_from_here):
            result = self._append(target, added)
        racer.stdin.close()
        stop.touch()
        racer_lines = int(racer.stdout.readline().strip())
        self.assertEqual(racer.wait(timeout=60), 0)
        self.assertGreaterEqual(racer_lines, self.LEAST_RACING_LINES)
        self.assertTrue(result.success, result.content[:300])
        data = target.read_bytes()
        found = re.findall(rb"RACER(\d{7})\n", data)
        lost = sorted(set(range(racer_lines)) - {int(n) for n in found})
        self.assertEqual(lost, [], f"{len(lost)} of the {racer_lines} lines another "
                                   f"program appended were lost")
        self.assertEqual(len(found), racer_lines, "a racing line is there more than once")
        self.assertEqual(len(re.findall(rb"(?<=\n)RACER\d{7}\n", data)), racer_lines,
                         "another program's line must land between whole lines "
                         "of the addition, never inside one")
        self.assertEqual(re.sub(rb"RACER\d{7}\n", b"", data),
                         (earlier + added).encode(),
                         "the earlier content and the words added must both be "
                         "whole and in order once the racing lines are set aside")


class AStopReachesTheAppendAtHalf(unittest.TestCase):
    """The person-side writer, signalled the moment the file it appends to
    holds its earlier content and half of the words added."""

    LINES = 48 * 1024              # about 48 MB added, in lines of 1000 bytes,
                                   # which do not divide a piece (1 MiB)

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name)
        self.target = self.work / "notes.txt"
        self.target.write_text(EARLIER, encoding="utf-8")
        self.added = ("y" * 999 + "\n") * self.LINES

    def _append(self, signum: int) -> tuple[subprocess.CompletedProcess, dict | None]:
        request = json.dumps({"path": str(self.target), "content": self.added,
                              "append": True})
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.work), "LANG": "C.UTF-8"}
        writer = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", write_file_tool.PERSON_SIDE_LAUNCHER,
             str(REPO_ROOT)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, cwd=self.work)
        half = len(EARLIER) + len(self.added) // 2
        seen: dict = {}

        def watch() -> None:
            while writer.poll() is None:
                for entry in os.scandir(self.work):
                    try:
                        size = entry.stat(follow_symlinks=False).st_size
                    except FileNotFoundError:
                        continue
                    if size >= half:
                        seen.update(file=entry.name, bytes=size)
                        writer.send_signal(signum)
                        return
                time.sleep(0.0002)

        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        out, err = writer.communicate(request.encode(), timeout=120)
        watcher.join(timeout=5)
        self.assertTrue(seen, "the writer ended before any file in its folder held "
                              "half of the words added; nothing was measured")
        self.assertEqual(seen["file"], "notes.txt",
                         "the append was made in a file beside the target, not in place")
        lines = out.decode(errors="replace").strip().splitlines()
        try:
            result = json.loads(lines[-1]) if lines else None
        except ValueError:
            result = None
        return subprocess.CompletedProcess(writer.args, writer.returncode, out, err), result

    def _earlier_whole_and_a_part_added(self) -> int:
        data = self.target.read_bytes()
        self.assertTrue(data.startswith(EARLIER.encode()),
                        "the earlier content must stay whole")
        added = len(data) - len(EARLIER)
        self.assertEqual(data[len(EARLIER):], self.added.encode()[:added],
                         "what follows the earlier content must be the first part "
                         "of the words added")
        self.assertEqual(os.listdir(self.work), ["notes.txt"],
                         "an append in place leaves nothing beside the file")
        return added

    def test_a_stop_at_half_leaves_the_earlier_content_whole_and_says_what_was_added(self):
        completed, result = self._append(signal.SIGTERM)
        added = self._earlier_whole_and_a_part_added()
        self.assertGreater(added, 0)
        self.assertLess(added, len(self.added), "a stop at half must stop the append")
        self.assertEqual(added % 1000, 0, "the part added must end at a line end")
        self.assertIsNotNone(result, completed.stderr.decode(errors="replace"))
        self.assertEqual(result["outcome"], "stopped")
        self.assertTrue(result["executed"], "part of the words is in the file")
        self.assertFalse(result["success"])
        self.assertIn(f"Stopped part way: {added} of the {len(self.added)} bytes of "
                      f"the addition were added after the earlier content of "
                      f"{str(self.target)!r}, which is whole; the rest was not added",
                      result["content"])

    def test_a_kill_at_half_leaves_the_earlier_content_whole(self):
        completed, _result = self._append(signal.SIGKILL)
        self.assertEqual(completed.returncode, -signal.SIGKILL)
        self.assertLess(self._earlier_whole_and_a_part_added(), len(self.added))


class AnAppendThatWouldReachMoreThanItsFileIsRefusedBeforeAnyWrite(_InProcess):

    def test_a_second_name_for_the_file_is_refused(self):
        target = self._file("notes.txt")
        os.link(target, self.root / "other-name.txt")
        self._refused(target, "2 names", "hard links",
                      "an append through this name would change it under its "
                      "other names too")
        self.assertEqual((self.root / "other-name.txt").read_text(encoding="utf-8"),
                         EARLIER)

    def test_a_set_id_bit_is_refused(self):
        target = self._file("notes.txt", mode=0o4755)
        if not os.stat(target).st_mode & stat.S_ISUID:
            self.skipTest("this filesystem did not keep the set-user-ID bit")
        self._refused(target, "set-user-ID or set-group-ID",
                      "an append would change what it runs")
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o4755,
                         "the refused append must leave the bit as it was")

    def test_a_program_writing_it_at_its_own_place_is_refused_with_the_next_step(self):
        target = self._file("notes.txt")
        holder = subprocess.Popen(
            [sys.executable, "-I", "-c",
             "import os, sys, time; fd = os.open(sys.argv[1], os.O_WRONLY); "
             "print('open', flush=True); time.sleep(60)", str(target)],
            stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "open")
        result = self._refused(target, "is open for writing in", f"(pid {holder.pid})",
                               "could write over what an append adds")
        self.assertTrue(result.refusal.endswith(
            "nothing was written. Close it there and ask again"), result.refusal)
        self.assertTrue(result.content.endswith(
            "nothing was written. Close it there and ask again."), result.content)

    def _held_for_writing(self, target: Path, flags: int) -> subprocess.Popen:
        holder = subprocess.Popen(
            [sys.executable, "-I", "-c",
             "import os, sys; fd = os.open(sys.argv[1], int(sys.argv[2])); "
             "print('open', flush=True); sys.stdin.readline(); "
             "os.write(fd, b'ITS OWN LINE\\n')", str(target), str(flags)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.addCleanup(lambda: holder.poll() is None and holder.kill())
        self.assertEqual(holder.stdout.readline().strip(), "open")
        return holder

    def _its_own_line_after(self, holder: subprocess.Popen) -> None:
        holder.stdin.write("write\n")
        holder.stdin.close()
        self.assertEqual(holder.wait(timeout=30), 0)

    def test_a_program_writing_it_at_its_own_place_is_refused_where_its_descriptors_cannot_be_read(self):
        # In process, not the product's path: /proc's refusal inside the
        # person's own tool service is simulated; the kernel's lease is real.
        target = self._file("notes.txt")
        holder = self._held_for_writing(target, os.O_WRONLY)
        with _blind_to_other_processes():
            result = self._refused(
                target, "is open for writing in another program",
                "cannot tell whether that program writes at its own place",
                "could write over what an append adds")
        self.assertTrue(result.refusal.endswith(
            "nothing was written. Close it there and ask again"), result.refusal)
        self._its_own_line_after(holder)

    def test_a_file_another_program_appends_to_is_refused_where_not_every_process_is_seen(self):
        # A writer the kernel counts may be one /proc does not show, so an
        # appending holder cannot be told from one at its own place.
        _not_every_process_is_seen(self)
        target = self._file("notes.txt")
        holder = self._held_for_writing(target, os.O_WRONLY | os.O_APPEND)
        self._refused(target, "is open for writing in another program",
                      "cannot tell whether that program writes at its own place")
        self._its_own_line_after(holder)
        self.assertEqual(target.read_text(encoding="utf-8"), EARLIER + "ITS OWN LINE\n")

    def test_a_file_the_kernel_takes_no_lease_on_is_declined_where_not_every_process_is_seen(self):
        # In process, not the product's path: a filesystem without leases is
        # simulated (EINVAL); none a default install writes to is one.
        _not_every_process_is_seen(self)
        target = self._file("notes.txt")
        with _no_lease_taken():
            result = self._refused(
                target, "this tool could not check whether another program has",
                "open for writing (the filesystem it is on does not answer that)")
        self.assertTrue(result.refusal.endswith(
            "nothing was written. You can make the change yourself once no "
            "other program has it open"), result.refusal)

    def test_a_file_replaced_between_the_check_and_the_append_is_refused(self):
        target = self._file("notes.txt")
        other = self._file("other.txt", "OTHER CONTENT\n")
        asked_before_appending = write_file_tool._asked_before_appending

        def replaced_after_the_check(path):
            asked = asked_before_appending(path)
            os.rename(other, target)
            return asked
        with mock.patch.object(write_file_tool, "_asked_before_appending",
                               replaced_after_the_check):
            result = self._append(target)
        self.assertFalse(result.success, result.content)
        self.assertEqual(result.outcome, "path_refused", result.content)
        self.assertIn("was replaced while this write was being made", result.refusal)
        self.assertIn("nothing was written", result.refusal)
        self.assertEqual(target.read_text(encoding="utf-8"), "OTHER CONTENT\n",
                         "the file now at the name must be left as it was")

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
            "    r = w.WriteFileTool().execute({'path': target, 'content': 'ADDED LINE\\n',"
            " 'append': True})\n"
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
        self.assertIn("something is mounted on", result["refusal"])
        self.assertIn("an append would change the file mounted there", result["refusal"])
        self.assertEqual(result["seen"], "SOURCE\n", "the mounted file must be unchanged")
        self.assertEqual(target.read_text(encoding="utf-8"), EARLIER)
        self.assertEqual((self.root / "source.txt").read_text(encoding="utf-8"), "SOURCE\n")


class AnAppendInPlaceKeepsWhatThePersonHad(_InProcess):

    def test_another_accounts_file_it_may_write_is_appended_to_and_keeps_its_owner(self):
        # A second account's file cannot be made without root; the writing
        # account's identity is answered as another, not root, as the
        # whole replacement's refusal of it is shown.
        target = self._file("notes.txt")
        with mock.patch.object(write_file_tool.os, "geteuid",
                               return_value=os.getuid() + 4242):
            before, after = self._appended_in_place(target)
        self.assertEqual((after.st_uid, after.st_gid), (before.st_uid, before.st_gid))

    def test_a_file_of_another_group_is_appended_to_and_keeps_its_group(self):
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
        before, after = self._appended_in_place(target)
        self.assertEqual(after.st_gid, others[0])

    def test_user_attributes_are_kept(self):
        target = self._file("notes.txt")
        try:
            os.setxattr(target, "user.xdg.origin.url", b"https://example.invalid/f")
        except OSError as e:
            self.skipTest(f"this filesystem takes no user attribute: {e}")
        self._appended_in_place(target)
        self.assertEqual(os.getxattr(target, "user.xdg.origin.url"),
                         b"https://example.invalid/f")

    def test_an_access_list_is_kept(self):
        target = self._file("notes.txt")
        setfacl = shutil.which("setfacl")
        if setfacl is None:
            self.skipTest("setfacl is not installed")
        made = subprocess.run([setfacl, "-m", "u:nobody:r", str(target)],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if made.returncode != 0:
            self.skipTest(f"this filesystem takes no access list: {made.stderr.strip()}")
        acl = os.getxattr(target, "system.posix_acl_access")
        self._appended_in_place(target)
        self.assertEqual(os.getxattr(target, "system.posix_acl_access"), acl)

    def test_a_file_another_program_reads_is_appended_to_and_it_sees_the_words(self):
        target = self._file("notes.txt")
        holder = subprocess.Popen(
            [sys.executable, "-I", "-c",
             "import sys; f = open(sys.argv[1]); print('open', flush=True); "
             "sys.stdin.readline(); f.seek(0); print(repr(f.read()), flush=True)",
             str(target)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.addCleanup(lambda: holder.poll() is None and holder.kill())
        self.assertEqual(holder.stdout.readline().strip(), "open")
        self._appended_in_place(target)
        holder.stdin.write("read\n")
        holder.stdin.flush()
        self.assertEqual(holder.stdout.readline().strip(), repr(EARLIER + ADDED),
                         "the program holding the file must read the words added")

    def test_a_file_another_program_appends_to_is_appended_to_where_every_process_is_seen(self):
        # The privileged runner's view of /proc, which reads every process's
        # descriptors and their flags, is given in process: the holder seen
        # appends, so it is no reason to refuse.
        target = self._file("notes.txt")
        holder = subprocess.Popen(
            [sys.executable, "-I", "-c",
             "import os, sys; fd = os.open(sys.argv[1], os.O_WRONLY | os.O_APPEND); "
             "print('open', flush=True); sys.stdin.readline(); "
             "os.write(fd, b'ITS OWN LINE\\n')", str(target)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.addCleanup(lambda: holder.poll() is None and holder.kill())
        self.assertEqual(holder.stdout.readline().strip(), "open")
        with mock.patch.object(write_file_tool, "_holders", return_value=([], True)):
            self._appended_in_place(target)
        holder.stdin.write("write\n")
        holder.stdin.close()
        self.assertEqual(holder.wait(timeout=30), 0)
        self.assertEqual(target.read_text(encoding="utf-8"),
                         EARLIER + ADDED + "ITS OWN LINE\n")

    def test_a_file_in_a_folder_this_account_cannot_add_to_is_appended_to(self):
        folder = self.root / "locked"
        folder.mkdir()
        target = folder / "notes.txt"
        target.write_text(EARLIER, encoding="utf-8")
        os.chmod(folder, 0o555)
        self.addCleanup(os.chmod, folder, 0o755)
        self._appended_in_place(target)


if __name__ == "__main__":
    unittest.main()
