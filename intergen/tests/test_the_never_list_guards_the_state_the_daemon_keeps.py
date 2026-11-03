# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The never-list guards InterGen's state where the daemon actually keeps it.

The person's daemon keeps its records, pins, ledger, logs and guards in the
per-user data, state, config and cache trees (intergen.private_state), wherever
the XDG variables put them. write_file's floor and the zones' Z3b named only the
system trees, /var/lib/intergen and /var/log/intergen, which the user daemon
does not write, and the config tree: a write to memory.db, a session, an MCP
pin, the tool-dispatch ledger or the decision trace reached a review card,
while the same names under the system tree were refused outright.

Each per-user state file below is named by the resolver its writer uses, so
the test follows the code if a location moves. Every one is refused by
write_file's classify_safety with or without the signed never-list (the floor
is what holds when the manifest cannot be trusted), is a Z3 target, and is
refused by the zones in words that do not send the person to administrator
rights for their own files. Under the privileged runner the trees are the
install owner's, never root's home.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import intergen.tools.write_file as wf
from intergen import dispatch_token as dt
from intergen import zones
from intergen.destructive_policy import DestructivePolicy
from intergen.interfaces.types import SafetyTier
from intergen.private_state import cache_dir_path, config_dir_path, state_dir_path

_TREE_MANIFEST = Path(wf.__file__).resolve().parents[1] / "data" / "destructive-policy-manifest.json"


def _at_this_home(fixed_at_import: Path) -> Path:
    """A path a module fixed from HOME when it was imported, spelled the same
    way under the HOME of this case (the conftest gives each case its own)."""
    parts = fixed_at_import.parts
    start = next(i for i, part in enumerate(parts)
                 if part in (".local", ".config", ".cache"))
    return Path.home().joinpath(*parts[start:])


def _state_files() -> list[tuple[str, Path]]:
    """The per-user state files, each from the resolver its writer uses."""
    from intergen import governance, mcp_client, memory, model_manager, session_manager
    from intergen.console import shell
    state = state_dir_path()
    return [
        ("memory database", memory._default_db_path()),
        ("license acceptance", model_manager._user_legal_dir() / "qwen-3.5-accepted.json"),
        ("MCP schema pin", _at_this_home(mcp_client._SCHEMA_PIN_DIR) / "tool.json"),
        ("session transcript", _at_this_home(session_manager.SESSIONS_DIR) / "s.json"),
        ("console history", _at_this_home(shell.HISTORY_FILE)),
        ("tool-dispatch ledger", state / "tool-dispatch.jsonl"),
        ("decision trace", state / "decisions.jsonl"),
        ("glass turn record", state / "glass.jsonl"),
        ("event log", state / "events.jsonl"),
        ("intergen.log", state / "intergen.log"),
        ("MCP audit log", state / "mcp-audit.log"),
        ("governance tier file", governance._resolve_tier_config_path()),
        ("last answer", cache_dir_path() / "last-answer.json"),
    ]


class _PolicyMixin:
    """Run each check with the signed never-list absent (the floor alone) and with
    the tree's manifest loaded, the way a trusted install loads it."""

    def setUp(self):
        self._saved = (wf._policy_cache, wf._policy_loaded, wf._policy_untrusted)

    def tearDown(self):
        wf._policy_cache, wf._policy_loaded, wf._policy_untrusted = self._saved

    def _policies(self):
        tree = DestructivePolicy.from_manifest(json.loads(_TREE_MANIFEST.read_text()))
        for label, policy in (("floor alone", None), ("tree manifest", tree)):
            wf._policy_cache, wf._policy_loaded = policy, True
            yield label


class TheStateFilesAreRefusedOnWriteFile(_PolicyMixin, unittest.TestCase):

    def test_thirteen_state_files_are_resolved(self):
        self.assertEqual(len(_state_files()), 13)

    def test_every_state_file_is_blocked(self):
        tool = wf.WriteFileTool()
        for label in self._policies():
            for name, path in _state_files():
                with self.subTest(policy=label, file=name, path=str(path)):
                    self.assertEqual(
                        tool.classify_safety({"path": str(path), "content": ""}),
                        SafetyTier.BLOCKED)

    def test_the_xdg_homes_are_followed(self):
        tool = wf.WriteFileTool()
        with tempfile.TemporaryDirectory() as tmp:
            homes = {var: os.path.join(tmp, var.lower())
                     for var in ("XDG_DATA_HOME", "XDG_STATE_HOME",
                                 "XDG_CONFIG_HOME", "XDG_CACHE_HOME")}
            with mock.patch.dict(os.environ, homes):
                for label in self._policies():
                    for var, base in homes.items():
                        path = Path(base, "intergen", "probe-target")
                        with self.subTest(policy=label, home=var):
                            self.assertEqual(
                                tool.classify_safety({"path": str(path), "content": ""}),
                                SafetyTier.BLOCKED)

    def test_a_neighbouring_file_is_not_over_blocked(self):
        tool = wf.WriteFileTool()
        home = Path.home()
        for label in self._policies():
            for path in (home / "Documents" / "notes.txt",
                         home / ".local" / "share" / "other-app" / "data.db",
                         home / ".local" / "share" / "intergen-notes.txt",
                         home / ".cache" / "intergenx" / "x"):
                with self.subTest(policy=label, path=str(path)):
                    self.assertEqual(
                        tool.classify_safety({"path": str(path), "content": ""}),
                        SafetyTier.CONFIRM)


class TheStateFilesAreZ3Targets(unittest.TestCase):

    def test_every_state_file_is_a_z3_target(self):
        for name, path in _state_files():
            with self.subTest(file=name, path=str(path)):
                self.assertTrue(zones.is_z3_write_target(path))
                self.assertTrue(zones.is_own_state_target(path))

    def test_the_refusal_names_the_persons_own_files(self):
        for name, path in _state_files():
            with self.subTest(file=name):
                refusal = zones.forbidden_reason("write_file", {"path": str(path)})
                self.assertIsNotNone(refusal)
                self.assertNotIn("administrator", refusal)
                self.assertIn("your files", refusal)

    def test_the_system_tree_keeps_its_refusal(self):
        refusal = zones.forbidden_reason(
            "write_file", {"path": "/var/lib/intergen/governance/x"})
        self.assertIn("administrator", refusal)
        self.assertFalse(zones.is_own_state_target("/var/lib/intergen/governance/x"))

    def test_a_plain_home_file_is_not_z3(self):
        self.assertFalse(zones.is_z3_write_target(Path.home() / "Documents" / "notes.txt"))


class TheTreesAreTheOwnersUnderThePrivilegedRunner(_PolicyMixin, unittest.TestCase):
    """Under the runner HOME is root's and pkexec passes no XDG variable: the trees
    must still be found at the account that asked, from the password database."""

    @contextlib.contextmanager
    def _as_the_runner(self, owner_home: Path):
        entry = mock.MagicMock()
        entry.pw_dir = str(owner_home)
        fake_pwd = mock.MagicMock()
        fake_pwd.getpwuid.return_value = entry
        environ = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")}
        environ.update({"PKEXEC_UID": str(os.getuid()), "HOME": "/root"})
        with mock.patch.object(dt, "pwd", fake_pwd), \
                mock.patch.dict(os.environ, environ, clear=True), \
                mock.patch.object(dt.os, "getuid", return_value=0):
            yield

    def test_the_owners_state_files_are_blocked(self):
        with tempfile.TemporaryDirectory() as owner:
            owner_home = Path(owner)
            with self._as_the_runner(owner_home):
                roots = dt.install_owner_state_roots()
                for relative in ((".local", "share", "intergen", "memory.db"),
                                 (".local", "state", "intergen", "tool-dispatch.jsonl"),
                                 (".cache", "intergen", "last-answer.json"),
                                 (".config", "intergen", "config.yml")):
                    path = owner_home.joinpath(*relative)
                    self.assertTrue(any(root in path.parents for root in roots), path)
                    for label in self._policies():
                        with self.subTest(policy=label, path=str(path)):
                            self.assertEqual(wf._classify_path(path.resolve()),
                                             SafetyTier.BLOCKED)

    def test_an_unresolvable_owner_raises_under_the_runner(self):
        wf._policy_cache, wf._policy_loaded = None, True
        fake_pwd = mock.MagicMock()
        fake_pwd.getpwuid.side_effect = KeyError("no such account")
        with mock.patch.object(dt, "pwd", fake_pwd), \
                mock.patch.dict(os.environ, {"PKEXEC_UID": "4242"}), \
                mock.patch.object(dt.os, "getuid", return_value=0):
            with self.assertRaises(dt.InstallOwnerUnresolved):
                dt.install_owner_state_roots()
            self.assertEqual(
                wf.WriteFileTool().classify_safety({"path": "/srv/x", "content": ""}),
                SafetyTier.BLOCKED)
            self.assertTrue(zones.is_own_state_target("/srv/x"))


if __name__ == "__main__":
    unittest.main()
