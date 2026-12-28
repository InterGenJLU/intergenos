# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A tool's service starts where a place it holds lies behind a closed folder.

The service holds every location write_file refuses read-only, root's own
files under /root among them. The user manager writes those binds as the
person's account. The leading "-" makes it pass over a location that is absent,
but one behind a folder the account may not enter is an error to it, and the
service is not started: with /root at the mode its package gives it (0750),
every command a tool ran ended 226/NAMESPACE before it began. Such a location is
now left out of the launch. That opens nothing: a program in the service is the
same account with less, and the closed folder stands in its way as well.

A folder the account itself owns is another matter: it can be opened again from
inside the service. What lies behind one stays named, and the manager, which may
look there, holds it.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from intergen import dispatch_token, tool_process
from intergen.tests.tool_process_fixture import (
    NO_USER_MANAGER,
    install_lives_in,
    unit_search_path_is,
    user_manager_answers,
    visible_directory,
    write_fake_credentials,
)
from intergen.tools.run_command import RunCommandTool

_PREFIX = "--property=ReadOnlyPaths="


#: Folders a Linux system keeps to root. The first that is closed here serves.
_ROOTS_OWN = ("/root", "/var/lib/private", "/var/cache/ldconfig", "/lost+found", "/proc/1/fd")


def _a_closed_folder_of_roots() -> Path | None:
    for folder in map(Path, _ROOTS_OWN):
        try:
            if os.stat(folder).st_uid == 0 and not os.access(folder, os.X_OK):
                return folder
        except OSError:
            continue
    return None


def _named(launch: list[str]) -> dict[str, bool]:
    """{location: named with the leading "-"} for every ReadOnlyPaths= of a launch."""
    values = [argument[len(_PREFIX):].strip('"') for argument in launch
              if argument.startswith(_PREFIX)]
    return {value.removeprefix("-"): value.startswith("-") for value in values}


@unittest.skipIf(os.geteuid() == 0, "root enters every folder, so none is closed to it")
class AHeldPlaceBehindAClosedFolder(unittest.TestCase):

    def setUp(self) -> None:
        self._dir = visible_directory("intergen-closed-folder-case-")
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name)
        write_fake_credentials(self.home)
        bases = {"HOME": str(self.home)}
        bases.update({name: str(self.home / "xdg" / name) for name in (
            "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")})
        for patcher in (install_lives_in(self.home), mock.patch.dict(os.environ, bases)):
            patcher.start()
            self.addCleanup(patcher.stop)
        closed = self.closed = self.home / "closed"
        closed.mkdir()
        self.there = closed / "there"
        self.there.write_text("held\n", encoding="utf-8")
        self.not_there = closed / "not-there"
        self.open = self.home / "open"
        self.open.write_text("held\n", encoding="utf-8")
        self.absent = self.home / "absent"
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o700)

    def _holding(self, *places: Path):
        return mock.patch.object(tool_process, "read_only_paths", return_value=places)

    def _the_closed_folder_is_roots(self):
        """The folder every case here closes, as one that another account owns."""
        stat = os.stat

        def asked(path, *args, **kwargs):
            answer = stat(path, *args, **kwargs)
            if str(path) != str(self.closed):
                return answer
            return os.stat_result((*answer[:4], 0, *answer[5:]))
        return mock.patch.object(tool_process.os, "stat", side_effect=asked)

    def _launched(self) -> dict[str, bool]:
        with unit_search_path_is(), self._holding(
                self.there, self.open, self.not_there, self.absent):
            return _named(tool_process.launch_argv(
                ["/usr/bin/true"], unit="intergen-tool-case.service"))

    def test_the_launch_names_nothing_behind_another_accounts_closed_folder(self):
        with self._the_closed_folder_is_roots():
            named = self._launched()
        self.assertNotIn(str(self.there), named)
        self.assertNotIn(str(self.not_there), named)
        self.assertIs(named.get(str(self.open)), True)
        self.assertIs(named.get(str(self.absent)), True,
                      "an absent place keeps the '-', which passes over it")

    def test_a_folder_the_account_closed_itself_lets_nothing_go(self):
        named = self._launched()
        for place in (self.there, self.not_there, self.open, self.absent):
            self.assertIs(named.get(str(place)), True, place)

    def test_a_state_tree_behind_the_accounts_own_closed_folder_stays_named(self):
        """It can't be looked at or made there, and is not taken for one that nobody can make."""
        above = self.home / "xdg"
        above.mkdir(exist_ok=True)
        above.chmod(0)
        self.addCleanup(above.chmod, 0o700)
        with unit_search_path_is():
            named = _named(tool_process.launch_argv(
                ["/usr/bin/true"], unit="intergen-tool-case.service"))
        trees = [str(tree) for tree in dispatch_token.install_owner_state_roots()
                 if tree.is_relative_to(above)]
        self.assertTrue(trees, "the case holds trees behind the closed folder")
        self.assertEqual([tree for tree in trees if tree not in named], [])

    def test_the_first_closed_folder_on_the_way_decides(self):
        """Behind root's folder nothing of the account's can be reached; behind the
        account's own, everything can, whoever owns what is inside."""
        inner = self.closed / "inner" / "place"
        self.assertFalse(tool_process.behind_a_closed_folder(inner))
        with self._the_closed_folder_is_roots():
            self.assertTrue(tool_process.behind_a_closed_folder(inner))

    def test_a_link_into_a_closed_folder_lets_nothing_go(self):
        (self.home / "link").symlink_to(self.closed / "inner")
        self.assertFalse(tool_process.behind_a_closed_folder(self.home / "link" / "place"))

    def test_only_roots_own_places_leave_the_real_list_when_slash_root_is_closed(self):
        below = {str(place) for place in tool_process.read_only_paths()
                 if str(place).startswith("/root/")}
        self.assertTrue(below, "the list names places of root's own")
        lstat, access = os.lstat, os.access

        def launch_where_slash_root_answers(refusal):
            def asked(path, *args, **kwargs):
                if str(path).startswith("/root/"):
                    raise refusal(str(path))
                return lstat(path, *args, **kwargs)

            def may(path, *args, **kwargs):
                return str(path) != "/root" and access(path, *args, **kwargs)
            with unit_search_path_is(), \
                    mock.patch.object(tool_process.os, "access", side_effect=may), \
                    mock.patch.object(tool_process.os, "lstat", side_effect=asked):
                return _named(tool_process.launch_argv(
                    ["/usr/bin/true"], unit="intergen-tool-case.service"))

        open_to_us = launch_where_slash_root_answers(FileNotFoundError)
        closed_to_us = launch_where_slash_root_answers(PermissionError)
        self.assertEqual(open_to_us.keys() - closed_to_us.keys(), below)
        self.assertEqual(closed_to_us.keys() - open_to_us.keys(), set())

    @unittest.skipUnless(user_manager_answers(), NO_USER_MANAGER)
    def test_a_command_runs_on_a_real_manager(self):
        roots = _a_closed_folder_of_roots()
        if roots is None:
            self.skipTest("no folder of root's is closed to this account here")
        with self._holding(roots / "place", self.open, self.absent):
            result = RunCommandTool().execute({"command": "uname -r", "timeout": 20})
        self.assertTrue(result.success, result.content)
        self.assertIn(os.uname().release, result.content)

    @unittest.skipUnless(user_manager_answers(), NO_USER_MANAGER)
    def test_a_real_manager_holds_what_lies_behind_the_accounts_own_closed_folder(self):
        program = self.home / "opens-and-writes.py"
        program.write_text(f"import os\nos.chmod({str(self.closed)!r}, 0o700)\n"
                           f"open({str(self.there)!r}, 'w').write('changed\\n')\n",
                           encoding="utf-8")
        opens_and_writes = {"command": f"{sys.executable} {program}", "timeout": 20}
        with self._holding(self.there, self.open):
            stopped = RunCommandTool().execute(opens_and_writes)
        self.assertEqual(os.stat(self.closed).st_mode & 0o777, 0o700,
                         "the command ran and opened the folder: " + stopped.content)
        self.assertFalse(stopped.success, stopped.content)
        self.assertEqual(self.there.read_text(encoding="utf-8"), "held\n")
        self.closed.chmod(0)
        with self._holding(self.open):
            written = RunCommandTool().execute(opens_and_writes)
        self.assertTrue(written.success, "the control, nothing held behind it: " + written.content)
        self.assertEqual(self.there.read_text(encoding="utf-8"), "changed\n")


if __name__ == "__main__":
    unittest.main()
