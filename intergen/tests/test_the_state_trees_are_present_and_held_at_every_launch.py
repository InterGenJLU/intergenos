# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""InterGen's own per-user trees are present and held at every launch.

A tool's service holds the per-user data, state, config and cache trees
read-only (ReadOnlyPaths=), and systemd skips a location given with the
leading "-" when it is absent at the start. A fresh account has no data,
state or cache tree until the daemon first writes one, and a tree removed
since the last launch is absent at the next, so a program in the service
could make one and fill it where the daemon then reads its state. Each tree
that does not exist is now made, owner-only, right before the binds of the
same launch are written, and named without the "-": the kernel holds it or
the service is not started (measured on systemd 259: an absent location
named without the "-" ends the start with 226/NAMESPACE). A tree that exists
is left exactly as it is. A tree below /tmp or /var/tmp keeps the "-": the
service's own private directories keep it out of reach unless the service
joins the daemon's, where the daemon made it. Under root nothing is made.

A rename of a directory above a held tree is not a write to it, so the
kernel does not refuse it: written in a program's own syntax it stays a
CONFIRM, which the person reviews on the card, and the gating model names it
as the kernel's limit.
"""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import intergen.tools.write_file as wf
from intergen import dispatch_token as dt
from intergen import tool_process
from intergen.interfaces.types import SafetyTier
from intergen.tests.tool_process_fixture import (
    NO_USER_MANAGER,
    install_lives_in,
    systemd_run_answer,
    unit_search_path_is,
    user_manager_answers,
    visible_directory,
    write_fake_credentials,
)
from intergen.tools.run_command import RunCommandTool

_XDG = (("XDG_STATE_HOME", "state"), ("XDG_DATA_HOME", "data"),
        ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"))


def _read_only_paths(launch: list[str]) -> dict[str, bool]:
    """{location: named without the "-"} for every ReadOnlyPaths= of a launch."""
    named: dict[str, bool] = {}
    for argument in launch:
        if argument.startswith("--property=ReadOnlyPaths="):
            value = argument[len("--property=ReadOnlyPaths="):].strip('"')
            named[value.removeprefix("-")] = (
                named.get(value.removeprefix("-"), False) or not value.startswith("-"))
    return named


def _listing(root: Path) -> list[tuple]:
    """Every entry at and below `root`, as what a change to it would alter."""
    entries = []
    for path in [root, *sorted(root.rglob("*"))]:
        info = path.lstat()
        content = (hashlib.sha256(path.read_bytes()).hexdigest()
                   if stat.S_ISREG(info.st_mode) else os.readlink(path)
                   if stat.S_ISLNK(info.st_mode) else None)
        entries.append((str(path), info.st_mode, info.st_uid, info.st_size,
                        info.st_mtime_ns, content))
    return entries


class _AFreshAccount(unittest.TestCase):
    """A fixture home whose HOME and XDG bases are its own and hold no tree yet,
    except the config tree the credential files live in."""

    def setUp(self) -> None:
        self._dir = visible_directory("intergen-state-trees-case-")
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name)
        write_fake_credentials(self.home)
        bases = {"HOME": str(self.home)}
        bases.update({variable: str(self.home / "xdg" / name) for variable, name in _XDG})
        for patcher in (install_lives_in(self.home), mock.patch.dict(os.environ, bases)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.trees = dt.install_owner_state_roots()
        # The floor alone: the cells read which trees are held, not the list.
        self._saved = (wf._policy_cache, wf._policy_loaded, wf._policy_untrusted)
        self.addCleanup(self._put_the_list_back)
        wf._policy_cache, wf._policy_loaded, wf._policy_untrusted = None, True, False

    def _put_the_list_back(self) -> None:
        wf._policy_cache, wf._policy_loaded, wf._policy_untrusted = self._saved


class TheTreesAreMadeBeforeTheBinds(_AFreshAccount):
    """Behind a stand-in for the manager: the launch's own command line."""

    def setUp(self) -> None:
        super().setUp()
        patcher = unit_search_path_is()
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_fresh_accounts_trees_are_made_owner_only_and_named_held(self):
        self.assertEqual(len(self.trees), 7)
        absent = [tree for tree in self.trees if not os.path.lexists(tree)]
        self.assertEqual(len(absent), 6, "only the config tree holds the credential files")
        launch = tool_process.launch_argv(["/usr/bin/true"], unit="intergen-tool-case.service")
        named = _read_only_paths(launch)
        for tree in self.trees:
            with self.subTest(tree=str(tree)):
                self.assertTrue(tree.is_dir(), "the tree is present after the launch")
                if tree in absent:
                    self.assertEqual(stat.S_IMODE(tree.stat().st_mode), 0o700)
                self.assertIs(named.get(str(tree)), True,
                              "the tree is named without the leading '-'")

    def test_a_tree_removed_since_the_last_launch_is_made_again(self):
        launches: list[list[str]] = []

        def manager(argv, *args, **kwargs):
            if argv[0] == tool_process.SYSTEMD_RUN:
                launches.append(list(argv))
                return systemd_run_answer(argv)
            return subprocess.CompletedProcess(argv, 0, "", "")

        tool = RunCommandTool()
        with mock.patch.object(subprocess, "run", side_effect=manager):
            first = tool.execute({"command": "true", "timeout": 5})
            data = self.home / "xdg" / "data" / "intergen"
            data.rmdir()
            second = tool.execute({"command": "true", "timeout": 5})
        self.assertTrue(first.success and second.success, (first.content, second.content))
        self.assertEqual(len(launches), 2)
        self.assertTrue(data.is_dir())
        for number, launch in enumerate(launches, 1):
            named = _read_only_paths(launch)
            with self.subTest(launch=number):
                self.assertEqual([str(t) for t in self.trees if named.get(str(t)) is not True], [])

    def test_an_existing_tree_is_left_exactly_as_it_is(self):
        elsewhere = self.home / "elsewhere"
        elsewhere.mkdir()
        for tree in self.trees:
            if tree.name == "intergen" and tree.parent.name == "cache" and "xdg" in tree.parts:
                tree.parent.mkdir(parents=True, exist_ok=True)
                tree.symlink_to(elsewhere, target_is_directory=True)
                continue
            tree.mkdir(parents=True, exist_ok=True)
            tree.chmod(0o750)
            (tree / "kept.txt").write_text(f"{tree}\n", encoding="utf-8")
        before = [_listing(tree) for tree in self.trees] + [_listing(elsewhere)]
        tool_process.launch_argv(["/usr/bin/true"], unit="intergen-tool-case.service")
        after = [_listing(tree) for tree in self.trees] + [_listing(elsewhere)]
        self.assertEqual(after, before)

    def test_a_tree_that_cannot_be_made_present_refuses_the_start(self):
        cache = self.home / "xdg" / "cache" / "intergen"
        cache.parent.mkdir(parents=True)
        cache.symlink_to(self.home / "nowhere")
        with self.assertRaises(tool_process.ToolProcessNotStarted) as raised:
            tool_process.launch_argv(["/usr/bin/true"], unit="intergen-tool-case.service")
        self.assertIn(str(cache), str(raised.exception))
        self.assertIn("not started", str(raised.exception))

    def test_a_tree_the_account_may_not_make_keeps_the_dash(self):
        locked = self.home / "locked"
        locked.mkdir(mode=0o500)
        self.addCleanup(locked.chmod, 0o700)
        cache = locked / "cache" / "intergen"
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(cache.parent)}):
            launch = tool_process.launch_argv(["/usr/bin/true"], unit="intergen-tool-case.service")
        named = _read_only_paths(launch)
        self.assertFalse(os.path.lexists(cache))
        self.assertIs(named.get(str(cache)), False, "named with the leading '-', as before")
        self.assertIs(named.get(str(self.home / ".cache" / "intergen")), True)

    def test_root_makes_nothing_and_names_the_trees_as_before(self):
        absent = [tree for tree in self.trees if not os.path.lexists(tree)]
        with mock.patch.object(tool_process.os, "geteuid", return_value=0):
            launch = tool_process.launch_argv(["/usr/bin/true"], unit="intergen-tool-case.service")
        named = _read_only_paths(launch)
        self.assertEqual([str(t) for t in absent if os.path.lexists(t)], [], "root made a tree")
        for tree in self.trees:
            with self.subTest(tree=str(tree)):
                self.assertIs(named.get(str(tree)), False, "named with the leading '-', as before")

    def test_a_tree_below_a_private_tmp_directory_keeps_the_dash(self):
        self.assertEqual(tool_process.PRIVATE_TMP_DIRECTORIES, ("/tmp", "/var/tmp"))
        self.assertIn("PrivateTmp=yes", tool_process.DAEMON_HARDENING)
        private = str(self.home / "xdg")
        with mock.patch.object(tool_process, "PRIVATE_TMP_DIRECTORIES", (private,)):
            launch = tool_process.launch_argv(["/usr/bin/true"], unit="intergen-tool-case.service")
        named = _read_only_paths(launch)
        for tree in self.trees:
            with self.subTest(tree=str(tree)):
                self.assertTrue(tree.is_dir())
                self.assertIs(named.get(str(tree)), not str(tree).startswith(private + "/"))


class TheServiceHoldsThem(_AFreshAccount):
    """One real launch on this session's user manager: the service's own mountinfo."""

    @classmethod
    def setUpClass(cls) -> None:
        if not user_manager_answers():
            raise unittest.SkipTest(NO_USER_MANAGER)

    def test_the_services_own_mountinfo_holds_each_tree(self):
        absent = [tree for tree in self.trees if not os.path.lexists(tree)]
        self.assertEqual(len(absent), 6, "only the config tree holds the credential files")
        launch = tool_process.launch_argv(
            ["/usr/bin/cat", "/proc/self/mountinfo"], unit=tool_process.new_unit_name(),
            runtime_max_sec=20, write_environment=True)
        done = subprocess.run(launch, capture_output=True, text=True, timeout=60,
                              stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, 0, done.stderr)
        options = {fields[4]: fields[5].split(",") for fields in
                   (line.split(" ") for line in done.stdout.splitlines()) if len(fields) > 5}
        for tree in self.trees:
            with self.subTest(tree=str(tree)):
                self.assertTrue(tree.is_dir(), "the tree is present after the launch")
                if tree in absent:
                    self.assertEqual(stat.S_IMODE(tree.stat().st_mode), 0o700)
                self.assertIn("ro", options.get(str(tree), []),
                              "the service's mountinfo holds the tree read-only")


class ARenamedParentIsTheKernelsLimit(_AFreshAccount):
    """A rename above a held tree, in a program's own syntax, is reviewed."""

    def test_a_rename_in_a_programs_own_syntax_is_a_confirm(self):
        config = self.home / ".config" / "intergen"
        tool = RunCommandTool()
        for source in (config, config.parent):
            command = f"perl -e 'rename(\"{source}\", \"{source}-moved\")'"
            with self.subTest(command=command):
                self.assertEqual(tool.classify_safety({"command": command}), SafetyTier.CONFIRM)


if __name__ == "__main__":
    unittest.main()
