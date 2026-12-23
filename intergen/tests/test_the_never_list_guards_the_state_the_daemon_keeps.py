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
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import intergen.tools.write_file as wf
from intergen import dispatch_token as dt
from intergen import zones
from intergen.destructive_policy import DestructivePolicy
from intergen.interfaces.types import SafetyTier
from intergen.private_state import (cache_dir_path, config_dir_path, data_dir_path,
                                    state_dir_path)

_TREE_MANIFEST = Path(wf.__file__).resolve().parents[1] / "data" / "destructive-policy-manifest.json"


def _at_this_home(fixed_at_import: Path, home=data_dir_path) -> Path:
    """A path a module fixed when it was imported — from HOME at its dot
    directory, or from an XDG home through private_state's readers — spelled
    the same way under the homes of this case (the conftest gives each case
    its own)."""
    parts = fixed_at_import.parts
    start = next((i for i, part in enumerate(parts)
                  if part in (".local", ".config", ".cache")), None)
    if start is not None:
        return Path.home().joinpath(*parts[start:])
    at = len(parts) - 1 - parts[::-1].index("intergen")
    return home().joinpath(*parts[at + 1:])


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
                        # The config tree is anchored at the home whatever
                        # XDG_CONFIG_HOME says (private_state.config_dir_path):
                        # a relocated config directory is no state tree, so
                        # a write there is an ordinary CONFIRM, and the tree
                        # at the home stays BLOCKED.
                        expected = (SafetyTier.CONFIRM if var == "XDG_CONFIG_HOME"
                                    else SafetyTier.BLOCKED)
                        with self.subTest(policy=label, home=var):
                            self.assertEqual(
                                tool.classify_safety({"path": str(path), "content": ""}),
                                expected)
                            if var == "XDG_CONFIG_HOME":
                                anchored = Path.home() / ".config" / "intergen" / "probe-target"
                                self.assertEqual(
                                    tool.classify_safety({"path": str(anchored), "content": ""}),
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
                refusal = zones.forbidden_reason("write_file", {"path": str(path)},
                                                 provenance="user_direct")
                self.assertIsNotNone(refusal)
                self.assertNotIn("administrator", refusal)
                self.assertIn("your files", refusal)

    def test_the_system_tree_keeps_its_refusal(self):
        refusal = zones.forbidden_reason(
            "write_file", {"path": "/var/lib/intergen/governance/x"},
            provenance="user_direct")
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


def _tree_entries() -> list[tuple[str, str]]:
    """(category, entry) for every entry of the tree's never-list manifest."""
    manifest = json.loads(_TREE_MANIFEST.read_text())
    return [(category, entry)
            for category, spec in manifest["categories"].items()
            for kind in ("exact", "prefix", "glob")
            for entry in spec.get(kind, []) or []]


def _probe(entry: str) -> str:
    """A path the entry protects: the file itself, one inside the directory,
    or one name the glob matches."""
    if "*" in entry:
        return entry.replace("*", "rsa_key")
    return entry + "probe-target" if entry.endswith("/") else entry


#: The four forms of the first enumeration, and the forms that change a file
#: the same way, each with {} for the path.
_FIRST_FORMS = ("rm {}", "truncate -s 0 {}", "cp /dev/null {}", "mv {} /tmp/moved")
_ADDED_FORMS = ("tee {}", "dd if=/dev/zero of={}", "shred -u {}", "chmod 600 {}",
                "chown root {}", "chgrp wheel {}", "ln -sf /tmp/x {}", "touch {}",
                "mkdir -p {}", "rmdir {}", "unlink {}", "install -m 600 /tmp/x {}",
                "sed -i s/a/b/ {}", "echo x > {}", "echo x >> {}")


class RunCommandRefusesWhatWriteFileRefuses(_PolicyMixin, unittest.TestCase):
    """run_command's classifier asks write_file's question of every path a
    state-changing command names, so a command never changes what write_file
    would refuse to write."""

    def _tier(self, command: str) -> SafetyTier:
        from intergen.tools.run_command import RunCommandTool
        return RunCommandTool().classify_safety({"command": command})

    def test_every_entry_under_every_form_is_blocked(self):
        wf._policy_cache = DestructivePolicy.from_manifest(
            json.loads(_TREE_MANIFEST.read_text()))
        wf._policy_loaded = True
        entries = _tree_entries()
        self.assertGreaterEqual(len(entries), 57)
        first = 0
        for category, entry in entries:
            for form in _FIRST_FORMS + _ADDED_FORMS:
                command = form.format(_probe(entry))
                with self.subTest(category=category, command=command):
                    self.assertEqual(self._tier(command), SafetyTier.BLOCKED)
                    first += form in _FIRST_FORMS
        self.assertEqual(first, 4 * len(entries))

    def test_every_state_file_is_blocked(self):
        for label in self._policies():
            for name, path in _state_files():
                for form in ("rm {}", "truncate -s 0 {}", "echo x > {}"):
                    command = form.format(path)
                    with self.subTest(policy=label, file=name, command=command):
                        self.assertEqual(self._tier(command), SafetyTier.BLOCKED)

    def test_the_spellings_the_classifier_can_see(self):
        config = Path.home() / ".config" / "intergen"
        config.mkdir(parents=True)
        link = Path.home() / "link-to-the-config"
        link.symlink_to(config / "config.yml")
        for label in self._policies():
            for command in (f"rm '{config}/config.yml'",           # quoted
                            'rm "~/.config/intergen/config.yml"',  # the person's ~
                            f"rm {Path.home()}/Documents/../.config/intergen/x",
                            f"rm {link}",                          # a link into it
                            f"rm {config}/*",                      # the literal glob
                            f"rm -- {config}/config.yml"):
                with self.subTest(policy=label, command=command):
                    self.assertEqual(self._tier(command), SafetyTier.BLOCKED)
            with self.subTest(policy=label, spelling="relative"):
                previous = os.getcwd()
                os.chdir(Path.home() / ".config")
                try:
                    self.assertEqual(self._tier("rm intergen/config.yml"),
                                     SafetyTier.BLOCKED)
                finally:
                    os.chdir(previous)

    def test_wrappers_and_compounds_are_seen_through(self):
        target = Path.home() / ".local" / "share" / "intergen" / "memory.db"
        for label in self._policies():
            for command in (f"env rm {target}", f"timeout 5 rm {target}",
                            f"nohup rm {target}", f"sh -c 'rm {target}'",
                            f"cat /tmp/x | tee {target}", f"ls; rm {target}"):
                with self.subTest(policy=label, command=command):
                    self.assertEqual(self._tier(command), SafetyTier.BLOCKED)

    def test_a_command_on_a_tree_that_holds_a_location(self):
        home = Path.home()
        for label in self._policies():
            for command in (f"mv {home}/.config {home}/.config.old",
                            f"rm -r {home}/.local/share",
                            f"chmod -R 700 {home}",
                            f"find {home}/.local -name x -delete"):
                with self.subTest(policy=label, command=command):
                    self.assertEqual(self._tier(command), SafetyTier.BLOCKED)
            for command in (f"rm -r {home}/Downloads/old", f"mv {home}/a {home}/b",
                            f"chmod -R 700 {home}/Documents"):
                with self.subTest(policy=label, command=command):
                    self.assertEqual(self._tier(command), SafetyTier.CONFIRM)

    def test_a_copy_into_a_protected_directory(self):
        config = Path.home() / ".config"
        for label in self._policies():
            for command in (f"cp /tmp/x {config}/intergen/",
                            f"cp -t {config}/intergen /tmp/x",
                            f"cp -r /tmp/x/intergen {config}/",
                            f"ln -s /tmp/x {config}/intergen/escalation.yml"):
                with self.subTest(policy=label, command=command):
                    self.assertEqual(self._tier(command), SafetyTier.BLOCKED)

    def test_reads_and_other_paths_keep_their_tiers(self):
        config = Path.home() / ".config" / "intergen" / "config.yml"
        for label in self._policies():
            for command, tier in ((f"cat {config}", SafetyTier.AUTO),
                                  (f"ls {config.parent}", SafetyTier.AUTO),
                                  (f"cp {config} /tmp/backup.yml", SafetyTier.CONFIRM),
                                  (f"rm {Path.home()}/Documents/notes.txt",
                                   SafetyTier.CONFIRM),
                                  ("touch /tmp/x", SafetyTier.CONFIRM),
                                  ("rm /etc/sha*", SafetyTier.CONFIRM)):
                with self.subTest(policy=label, command=command):
                    self.assertEqual(self._tier(command), tier)

    def test_the_privileged_dispatch_re_asks_the_same_question(self):
        from intergen.tools.run_command import RunCommandTool
        with tempfile.TemporaryDirectory() as owner:
            owner_home = Path(owner)
            runner = TheTreesAreTheOwnersUnderThePrivilegedRunner._as_the_runner
            with runner(self, owner_home):
                wf._policy_cache, wf._policy_loaded = None, True
                target = owner_home / ".local" / "state" / "intergen" / "glass.jsonl"
                self.assertEqual(
                    RunCommandTool().classify_safety({"command": f"rm {target}"}),
                    SafetyTier.BLOCKED)


class TheToolServiceHoldsThemReadOnly(_PolicyMixin, unittest.TestCase):
    """Inside a tool's service the kernel refuses what the classifier cannot see."""

    def setUp(self):
        super().setUp()
        from intergen.tests.tool_process_fixture import (
            install_lives_in, visible_directory, write_fake_credentials)
        self._dir = visible_directory("intergen-read-only-case-")
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name)
        write_fake_credentials(self.home)
        patcher = install_lives_in(self.home)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_launch_holds_every_refused_location(self):
        from intergen import tool_process
        from intergen.tests.tool_process_fixture import unit_search_path_is
        for label in self._policies():
            # The launcher asks the user manager for its unit search path; a
            # case that builds the launch and starts nothing answers that read.
            with unit_search_path_is():
                launch = tool_process.launch_argv(["/usr/bin/true"], unit="intergen-tool-case.service")
            # A state tree is named without the leading "-" (it is made present
            # first); every other location with it.
            held = {a[len("--property=ReadOnlyPaths="):].strip('"').removeprefix("-")
                    for a in launch if a.startswith("--property=ReadOnlyPaths=")}
            expected = {str(self.home.joinpath(*r)) for r in
                        ((".local", "share", "intergen"), (".local", "state", "intergen"),
                         (".config", "intergen"), (".cache", "intergen"))}
            expected |= {"/var/lib/intergen", "/var/log/intergen", "/usr/share/intergen",
                         "/boot", "/etc/shadow"}
            if label == "tree manifest":
                expected |= {"/etc/pkm", "/etc/ssl", "/etc/sudoers.d", "/usr/bin"}
            with self.subTest(policy=label):
                self.assertEqual(expected - held, set())

    def test_a_write_inside_the_service_is_refused_by_the_kernel(self):
        from intergen import tool_process
        from intergen.tests.tool_process_fixture import user_manager_answers
        if not user_manager_answers():
            self.skipTest("this session's user manager does not answer")
        wf._policy_cache, wf._policy_loaded = None, True
        data = self.home / ".local" / "share" / "intergen"
        data.mkdir(parents=True)
        probe = data / "probe-target"
        ordinary = self.home / "ordinary-target"
        for argv, refused in ((["/usr/bin/touch", str(probe)], True),
                              (["/usr/bin/cat", str(self.home / ".config" / "intergen" / "dispatch-key")], True),
                              (["/usr/bin/touch", str(ordinary)], False)):
            launch = tool_process.launch_argv(
                argv, unit=tool_process.new_unit_name(), runtime_max_sec=20,
                write_environment=True)
            done = subprocess.run(launch, capture_output=True, text=True, timeout=60,
                                  stdin=subprocess.DEVNULL)
            with self.subTest(argv=argv):
                if refused:
                    self.assertNotEqual(done.returncode, 0, done.stdout)
                    self.assertRegex(done.stderr, "Read-only file system|Permission denied")
                else:
                    self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(probe.exists())
        self.assertTrue(ordinary.exists())


class TheNamedLayersAreTheLayersThatRun(unittest.TestCase):
    """The manifest's enforced_layers names exactly the layers whose call sites
    consult the never-list, read from the manifest and the code itself."""

    def test_every_named_layer_is_wired_and_every_wired_layer_is_named(self):
        import inspect
        from intergen import privileged_dispatch, safety, tool_process
        from intergen.tools.run_command import RunCommandTool
        named = json.loads(_TREE_MANIFEST.read_text())["match_rules"]["enforced_layers"]
        wiring = {
            "gate-side (classify_command / classify_safety)": (
                (RunCommandTool.classify_safety, "classify_command("),
                (safety.classify_command, "_tier_of_command("),
                (safety._tier_of_command, "_read_line("),
                (safety._read_line, "_judge("),
                (safety._judge, "_names_a_protected_path("),
                (safety._names_a_protected_path, "_first_protected_path("),
                (safety._first_protected_path, "write_file.never_written("),
                (wf.never_written, "_classify_path("),
                (wf._classify_path, "_never_written("),
                (wf._never_written, ".is_protected("),
                (wf.WriteFileTool.classify_safety, "_classify_path(")),
            "root-side (privileged_dispatch)": (
                (privileged_dispatch.main, "tool.classify_safety(arguments)"),
                (RunCommandTool.execute, "self.classify_safety(arguments)"),
                (wf.WriteFileTool.execute, "_classify_path(")),
            "kernel (run_command's tool service: ReadOnlyPaths=)": (
                (RunCommandTool.execute, "tool_process.launch_argv("),
                (tool_process.launch_argv, "ReadOnlyPaths="),
                (tool_process.read_only_paths, "write_file.refused_locations()"),
                (wf.refused_locations, ".locations()")),
        }
        self.assertEqual(sorted(named), sorted(wiring))
        for layer, sites in wiring.items():
            for function, call in sites:
                with self.subTest(layer=layer, site=function.__qualname__):
                    self.assertIn(call, inspect.getsource(function))


if __name__ == "__main__":
    unittest.main()
