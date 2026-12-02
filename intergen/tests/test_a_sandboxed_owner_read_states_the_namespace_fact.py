# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An owner read inside the assistant's sandbox is told as the namespace's fact.

A tool's process runs as a transient service of the user manager, and so does
the daemon; each runs in a user namespace that maps the account's own ids and
no other, so every file, directory and process owned by root or another account
reads there as 65534, named nobody and nogroup, and so do the account's other
groups. These cells hold that such a read reaches the person and the model as
the namespace's fact, never as the machine's state: one line after a tool's
result that names nobody, nogroup or 65534, once per result; the same fact
where the daemon names an owner it read that way; and every ownership
comparison made with root's id or the account's own, so that 65534 can only
refuse.

Where a cell needs the real namespace, unshare(1) starts it in a user namespace
that maps the account's ids alone, the mapping the daemon's unit gets
(/proc/<pid>/uid_map reads `1000 1000 1`); elsewhere the mapping is answered
from a file.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from intergen import privileged_request, tool_process
from intergen.mcp_client import MCPClient
from intergen.tests.tool_process_fixture import (
    systemd_run_answer, unit_search_path_is)
from intergen.tools.analyze_file import AnalyzeFileTool
from intergen.tools.read_file import ReadFileTool
from intergen.tools.run_command import RunCommandTool

#: The line, word for word, as the person reads it.
_FACT = ("Inside the assistant's sandbox every user and group except you and your "
         "main group reads as nobody or nogroup (65534), your other groups "
         "included, so nobody, nogroup or 65534 here does not tell you the real "
         "owner or group.")

_TREE = Path(__file__).resolve().parents[2]
_UNIT = "intergen-tool-0123456789abcdef.service"
_AS_ROOT = "run as root, every entry is root's"

#: What the tool's service printed for root's and another account's objects
#: (the reads of a tool's service on a reference machine, 2026-11-03).
_OVERFLOW_READS = {
    "ls -l /etc/sudoers": "-r--r----- 1 nobody nogroup 5050 Oct 27 05:56 /etc/sudoers\n",
    "ls -ln /etc/sudoers": "-r--r----- 1 65534 65534 5050 Oct 27 05:56 /etc/sudoers\n",
    "stat /etc/sudoers": (
        "  File: /etc/sudoers\n"
        "  Size: 5050      \tBlocks: 16         IO Block: 4096   regular file\n"
        "Device: 252,0\tInode: 60294313    Links: 1\n"
        "Access: (0440/-r--r-----)  Uid: (65534/  nobody)   Gid: (65534/ nogroup)\n"),
    "stat -c %U:%G /etc/sudoers": "nobody:nogroup\n",
    "stat -c %u:%g /etc/sudoers": "65534:65534\n",
    "find /etc/sudoers -maxdepth 0 -printf %u:%g": "nobody:nogroup",
    "ls -l /run/pcscd": (
        "total 4\n"
        "srw-rw-rw- 1 nobody nogroup 0 Nov  2 07:33 pcscd.comm\n"
        "-rw-r--r-- 1 nobody nogroup 6 Nov  2 07:33 pcscd.pid\n"),
    "ps -o user,group,pid,comm -p 1": (
        "USER     GROUP        PID COMMAND\nnobody   nogroup        1 systemd\n"),
    "id": "uid=1000(person) gid=1000(person) groups=1000(person),65534(nogroup)\n",
    "id -Gn": "person nogroup\n",
}

#: The same reads of the person's own objects, which the namespace maps.
_THE_PERSONS_READS = {
    "ls -l /home/person/.bashrc": "-rw-r--r-- 1 person person 61 Jul 19 08:48 /home/person/.bashrc\n",
    "ls -ln /home/person/.bashrc": "-rw-r--r-- 1 1000 1000 61 Jul 19 08:48 /home/person/.bashrc\n",
    "stat -c %U:%G /home/person/.bashrc": "person:person\n",
    "ps -o user,group,pid,comm -p 2954": (
        "USER     GROUP        PID COMMAND\nperson   person      2954 systemd\n"),
    "ls -l /home/person": (
        "total 4\ndrwxr-xr-x 2 person person 4096 Nov  3 12:00 nobody-was-here\n"
        "-rw-r--r-- 1 person person   12 Nov  3 12:00 nobodys-notes.txt\n"
        "-rw-r--r-- 1 person person   12 Nov  3 12:00 165534.log\n"),
}

#: /proc/1/status as a process that maps the account's ids alone reads it.
_PID1_STATUS = (
    "Name:\tsystemd\nUmask:\t0000\nState:\tS (sleeping)\nTgid:\t1\nPid:\t1\nPPid:\t0\n"
    "Uid:\t65534\t65534\t65534\t65534\nGid:\t65534\t65534\t65534\t65534\n"
    "FDSize:\t512\nGroups:\t\n")
_THE_PERSONS_STATUS_INSIDE = (
    "Name:\tsystemd\nPid:\t2954\nUid:\t1000\t1000\t1000\t1000\n"
    "Gid:\t1000\t1000\t1000\t1000\nGroups:\t65534 65534 65534 1000\n")
_THE_PERSONS_STATUS_OUTSIDE = (
    "Name:\tsystemd\nPid:\t2954\nUid:\t1000\t1000\t1000\t1000\n"
    "Gid:\t1000\t1000\t1000\t1000\nGroups:\t10 24 1000\n")


@contextlib.contextmanager
def _ids_mapped(uid_map: str, gid_map: str):
    """Answer this process's read of its own uid_map and gid_map."""
    with tempfile.TemporaryDirectory(prefix="intergen-id-maps-") as root:
        paths = []
        for name, text in (("uid_map", uid_map), ("gid_map", gid_map)):
            path = Path(root, name)
            path.write_text(f"{text}\n", encoding="ascii")
            paths.append(str(path))
        with mock.patch.object(tool_process, "ID_MAPS", tuple(paths), create=True):
            yield


def _the_daemons_namespace():
    """The mapping the daemon's unit gets: the account's own ids alone."""
    return _ids_mapped(f"{os.getuid()} {os.getuid()} 1", f"{os.getgid()} {os.getgid()} 1")


def _the_initial_namespace():
    """The machine's own mapping, every id: here 65534 is the nobody account."""
    return _ids_mapped("0 0 4294967295", "0 0 4294967295")


def _ran(command: str, stdout: str, stderr: str = "", code: int = 0):
    """run_command's result for `command`, its service answering with `stdout`."""
    def launch(_command, *, unit, **_kwargs):
        return ["systemd-run", f"--unit={unit}", "/usr/bin/true"]

    def answer(argv, **_kwargs):
        if "show" in argv:
            return subprocess.CompletedProcess(
                argv, 0, "LoadState=loaded\nActiveState=failed\n"
                f"Result=exit-code\nExecMainCode=1\nExecMainStatus={code}\n", "")
        if "reset-failed" in argv:
            return subprocess.CompletedProcess(argv, 0, "", "")
        return systemd_run_answer(argv, code, stdout, stderr)

    with mock.patch.object(tool_process, "launch_argv", side_effect=launch), \
            mock.patch("intergen.tools.run_command.subprocess.run", side_effect=answer):
        return RunCommandTool().execute({"command": command})


def _carries(output: str) -> str:
    return f"{output.rstrip(chr(10))}\n{_FACT}"


class ACommandThatReadsAnotherOwnerCarriesTheFactOnce(unittest.TestCase):
    """run_command: every form that prints an owner or a group, root's, another
    account's, and the person's own other groups."""

    def test_every_form_that_reads_the_overflow_id(self) -> None:
        for command, stdout in _OVERFLOW_READS.items():
            with self.subTest(command=command):
                result = _ran(command, stdout)
                self.assertTrue(result.success)
                self.assertEqual(result.content, _carries(stdout))

    def test_once_after_everything_however_many_lines_name_it(self) -> None:
        result = _ran("ls -l /etc/sudoers /etc/shadow /nonexistent",
                      "-r--r----- 1 nobody nogroup 5050 Oct 27 05:56 /etc/sudoers\n"
                      "-rw-r----- 1 nobody nogroup 1064 Oct 27 09:14 /etc/shadow\n",
                      "ls: cannot access '/nonexistent': No such file or directory\n", 2)
        self.assertEqual(result.content.count(_FACT), 1)
        self.assertTrue(result.content.endswith(f"[exit code: 2]\n{_FACT}"), result.content)

    def test_the_persons_own_read_is_unchanged(self) -> None:
        for command, stdout in _THE_PERSONS_READS.items():
            with self.subTest(command=command):
                self.assertEqual(_ran(command, stdout).content, stdout)


class AnMCPServersResultCarriesTheFact(unittest.TestCase):
    """An MCP server runs in its own service's namespace, as a command does."""

    def _called(self, text: str) -> str:
        guard = mock.MagicMock()
        guard.check_rate_limit.return_value = True
        client = MCPClient(mock.MagicMock(), guard)
        server = mock.MagicMock()
        server.call.return_value = text
        # A live connection: no turn's end has stopped its server, so the
        # call is made on it (mcp_client._MCPServerConnection.ended).
        server.ended = False
        client._servers["case"] = server
        result = client.call_tool("case", "stat", {"path": "/etc/sudoers"})
        self.assertTrue(result.success)
        return result.content

    def test_an_owner_read_as_nobody(self) -> None:
        text = "owner: nobody\ngroup: nogroup\nmode: 0440"
        self.assertEqual(self._called(text), _carries(text))

    def test_the_persons_own_is_unchanged(self) -> None:
        text = "owner: person\ngroup: person\nmode: 0644"
        self.assertEqual(self._called(text), text)


class TheDaemonsOwnReadCarriesTheFact(unittest.TestCase):
    """read_file and analyze_file read in the daemon itself: the line follows
    what they read when the daemon's own namespace hides other owners, and only
    then."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="intergen-owner-read-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def _file(self, name: str, text: str) -> str:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_read_file_in_the_daemons_namespace(self) -> None:
        for name, text in (("pid1-status", _PID1_STATUS),
                           ("own-status", _THE_PERSONS_STATUS_INSIDE)):
            with self.subTest(file=name), _the_daemons_namespace():
                result = ReadFileTool().execute({"path": self._file(name, text)})
                self.assertTrue(result.success)
                self.assertTrue(result.content.endswith(f"\tGroups:\t{text.rsplit(chr(9), 1)[-1]}{_FACT}"),
                                result.content)
                self.assertEqual(result.content.count(_FACT), 1)

    def test_read_file_in_the_initial_namespace_is_unchanged(self) -> None:
        for name, text in (("pid1-status", _PID1_STATUS),
                           ("own-status", _THE_PERSONS_STATUS_OUTSIDE)):
            with self.subTest(file=name), _the_initial_namespace():
                result = ReadFileTool().execute({"path": self._file(name, text)})
                self.assertNotIn(_FACT, result.content)

    def test_the_persons_own_status_without_other_groups_is_unchanged(self) -> None:
        with _the_daemons_namespace():
            result = ReadFileTool().execute(
                {"path": self._file("own-status", _THE_PERSONS_STATUS_OUTSIDE)})
        self.assertNotIn(_FACT, result.content)

    def test_a_large_read_keeps_the_line_in_the_models_view_too(self) -> None:
        text = _PID1_STATUS + "".join(f"line {i}\n" for i in range(5000))
        with _the_daemons_namespace():
            result = ReadFileTool().execute({"path": self._file("large", text)})
        self.assertTrue(result.content.endswith(f"\n{_FACT}"))
        self.assertIsNotNone(result.model_summary)
        self.assertTrue(result.model_summary.endswith(f"\n{_FACT}"), result.model_summary[-400:])
        self.assertLessEqual(len(result.model_summary), 4000)

    def test_analyze_file_tells_its_model_and_its_answer(self) -> None:
        asked = []

        def model(_tool, prompt, *, deadline=None):
            asked.append(prompt)
            return "The process runs as uid 65534 (nobody)."

        path = self._file("pid1-status", _PID1_STATUS)
        with _the_daemons_namespace(), mock.patch.object(AnalyzeFileTool, "_call_llm", model):
            result = AnalyzeFileTool().execute({"path": path, "question": "who runs this?"})
        self.assertIn(f"```\n\n{_FACT}\n\nProvide", asked[0])
        self.assertEqual(result.content, f"The process runs as uid 65534 (nobody).\n{_FACT}")

    def test_analyze_file_without_its_model_returns_the_file_and_the_line(self) -> None:
        path = self._file("pid1-status", _PID1_STATUS)
        with _the_daemons_namespace(), \
                mock.patch.object(AnalyzeFileTool, "_call_llm", return_value=None):
            result = AnalyzeFileTool().execute({"path": path})
        self.assertTrue(result.content.endswith(f"{_PID1_STATUS}\n{_FACT}"), result.content)

    def test_analyze_file_in_the_initial_namespace_is_unchanged(self) -> None:
        asked = []

        def model(_tool, prompt, *, deadline=None):
            asked.append(prompt)
            return "The process runs as uid 65534 (nobody)."

        path = self._file("pid1-status", _PID1_STATUS)
        with _the_initial_namespace(), mock.patch.object(AnalyzeFileTool, "_call_llm", model):
            result = AnalyzeFileTool().execute({"path": path})
        self.assertNotIn(_FACT, asked[0])
        self.assertEqual(result.content, "The process runs as uid 65534 (nobody).")


@contextlib.contextmanager
def _owned_by(root: str, uid: int):
    """Every entry at or below `root` read as owned by `uid`."""
    real = os.lstat

    def lstat(path, *args, **kwargs):
        st = real(path, *args, **kwargs)
        if os.fspath(path) == root or os.fspath(path).startswith(root + os.sep):
            fields = list(st)
            fields[4] = fields[5] = uid
            return os.stat_result(fields)
        return st

    with mock.patch("os.lstat", lstat):
        yield


@unittest.skipIf(os.geteuid() == 0, _AS_ROOT)
class TheDropInGateNamesAnOwnerItCannotSee(unittest.TestCase):
    """A drop-in directory read as 65534 in the daemon's namespace may be root's:
    the gate still refuses it, and says why it cannot tell."""

    def _refused(self, uid: int) -> tuple[Path, str]:
        directory = tempfile.TemporaryDirectory(prefix="intergen-unit-dirs-")
        self.addCleanup(directory.cleanup)
        units = Path(directory.name, "systemd", "user")
        entry = units / "intergen-tool-.service.d"
        entry.mkdir(parents=True)
        with unit_search_path_is(units), _owned_by(str(entry), uid), \
                self.assertRaises(tool_process.ToolProcessNotStarted) as caught:
            tool_process.check_unit_dropins(_UNIT)
        return entry, str(caught.exception)

    def test_in_the_daemons_namespace_it_names_the_namespace(self) -> None:
        with _the_daemons_namespace():
            entry, words = self._refused(65534)
        self.assertEqual(
            words,
            f"{entry} is a drop-in directory, whose files change the service, in the "
            f"user manager's unit search path and applied to the tool's service; "
            f"{entry} reads as owned by nobody (uid 65534), which is how every owner "
            f"other than you reads inside the assistant's sandbox, root included, so "
            f"whether it is root's alone cannot be checked from here, and the tool's "
            f"process was not started. Outside the sandbox, ls -ld {entry} in a "
            f"terminal shows its real owner.")

    def test_in_the_initial_namespace_65534_is_another_account(self) -> None:
        with _the_initial_namespace():
            entry, words = self._refused(65534)
        self.assertIn(f"{entry} is owned by another account (uid 65534), not root, so "
                      f"this account can change what it holds", words)
        self.assertTrue(words.endswith("Remove it if you did not create it."), words)

    def test_the_persons_own_entry_is_told_as_before(self) -> None:
        with _the_daemons_namespace():
            entry, words = self._refused(os.getuid())
        self.assertIn(f"{entry} is owned by this account (uid {os.getuid()}), not root, "
                      f"so this account can change what it holds", words)
        self.assertTrue(words.endswith("Remove it if you did not create it."), words)


@unittest.skipIf(os.geteuid() == 0, _AS_ROOT)
class TheRequestDirectoryNamesAnOwnerItCannotSee(unittest.TestCase):
    """The daemon writes a privileged request under the account's runtime
    directory, and refuses one it does not own, naming what it read."""

    def _refused(self, uid: int) -> str:
        directory = tempfile.TemporaryDirectory(prefix="intergen-runtime-")
        self.addCleanup(directory.cleanup)
        path = os.path.join(directory.name, privileged_request.RUNTIME_SUBDIR)
        os.makedirs(path, 0o700)
        real = os.stat

        def fake_stat(name, *args, **kwargs):
            st = real(name, *args, **kwargs)
            if os.fspath(name) == path:
                fields = list(st)
                fields[4] = uid
                return os.stat_result(fields)
            return st

        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": directory.name}), \
                mock.patch("os.stat", fake_stat), \
                self.assertRaises(privileged_request.RequestError) as caught:
            privileged_request._ensure_request_dir()
        return str(caught.exception)

    def test_in_the_daemons_namespace_it_names_the_namespace(self) -> None:
        with _the_daemons_namespace():
            words = self._refused(65534)
        self.assertIn(
            "is owned by uid 65534, which is how every owner other than you reads "
            "inside the assistant's sandbox, root included, so the real owner is not "
            f"known here, not this account ({os.getuid()}); refusing", words)

    def test_in_the_initial_namespace_it_is_told_as_before(self) -> None:
        with _the_initial_namespace():
            words = self._refused(65534)
        self.assertTrue(words.endswith(
            f"is owned by uid 65534, not this account ({os.getuid()}); refusing"), words)


def _unshare_argv() -> list[str]:
    return ["unshare", "--user", f"--map-user={os.getuid()}", f"--map-group={os.getgid()}"]


@unittest.skipIf(os.geteuid() == 0, _AS_ROOT)
class InANamespaceThatMapsTheAccountAlone(unittest.TestCase):
    """The real namespace, as the daemon's unit gets it: unshare(1) maps the
    account's uid and gid to themselves and nothing else."""

    @classmethod
    def setUpClass(cls) -> None:
        if shutil.which("unshare") is None:
            raise unittest.SkipTest("unshare(1) is not installed")
        probe = subprocess.run(_unshare_argv() + ["/bin/cat", "/proc/self/uid_map"],
                               capture_output=True, text=True, timeout=30,
                               stdin=subprocess.DEVNULL, check=False)
        if probe.returncode != 0 or probe.stdout.split() != [str(os.getuid())] * 2 + ["1"]:
            raise unittest.SkipTest(
                f"no user namespace mapping the account alone could be made here "
                f"(exit {probe.returncode}: {probe.stderr.strip() or probe.stdout.strip()})")

    def _inside(self, code: str) -> dict:
        script = (f"import json, sys\nsys.path.insert(0, {str(_TREE)!r})\n"
                  f"import intergen\nassert intergen.__file__.startswith({str(_TREE)!r})\n"
                  f"{code}")
        done = subprocess.run(_unshare_argv() + [sys.executable, "-I", "-B", "-c", script],
                              capture_output=True, text=True, timeout=120,
                              stdin=subprocess.DEVNULL, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout.splitlines()[-1])

    def test_roots_file_reads_as_65534_and_the_daemon_knows_it(self) -> None:
        seen = self._inside(
            "import os\nfrom intergen import tool_process\n"
            "print(json.dumps({'uid': os.stat('/etc/passwd').st_uid,"
            " 'hides': tool_process.hides_other_owners()}))")
        self.assertEqual(seen, {"uid": 65534, "hides": True})

    def test_read_file_on_pid_1s_status(self) -> None:
        seen = self._inside(
            "from intergen.tools.read_file import ReadFileTool\n"
            "r = ReadFileTool().execute({'path': '/proc/1/status'})\n"
            "print(json.dumps({'success': r.success, 'uid': [l for l in r.content.splitlines()"
            " if '\\tUid:' in l], 'last': r.content.splitlines()[-1]}))")
        self.assertTrue(seen["success"])
        self.assertIn("65534", seen["uid"][0])
        self.assertEqual(seen["last"], _FACT)

    def test_the_gate_refuses_a_shipped_root_drop_in_it_cannot_see(self) -> None:
        shipped = None
        for directory in ("/etc/systemd/user", "/usr/lib/systemd/user"):
            try:
                names = sorted(os.listdir(directory))
            except OSError:
                continue
            for name in names:
                stem, _, kind = name[:-2].rpartition(".")
                path = os.path.join(directory, name)
                if (name.endswith(".d") and stem and kind in tool_process._UNIT_TYPES
                        and not os.path.islink(path) and os.path.isdir(path)
                        and os.lstat(path).st_uid == 0 and os.lstat(directory).st_uid == 0):
                    shipped = (directory, name[:-2], path)
                    break
            if shipped:
                break
        if shipped is None:
            self.skipTest("this system ships no root-owned drop-in directory in "
                          "/etc/systemd/user or /usr/lib/systemd/user")
        directory, unit, path = shipped
        seen = self._inside(
            "from unittest import mock\nfrom intergen import tool_process\n"
            f"with mock.patch.object(tool_process, 'unit_search_path', return_value=[{directory!r}]):\n"
            "    try:\n"
            f"        tool_process.check_unit_dropins({unit!r})\n"
            "        words = None\n"
            "    except tool_process.ToolProcessNotStarted as exc:\n"
            "        words = str(exc)\n"
            "print(json.dumps({'words': words}))")
        words = seen["words"]
        self.assertIsNotNone(words, "the start went ahead beside a drop-in it cannot see")
        self.assertIn(f"{path} reads as owned by nobody (uid 65534), which is how every "
                      f"owner other than you reads inside the assistant's sandbox, root "
                      f"included, so whether it is root's alone cannot be checked from here",
                      words)
        self.assertNotIn("Remove it", words)
        self.assertNotIn("another account", words)


if __name__ == "__main__":
    unittest.main()
