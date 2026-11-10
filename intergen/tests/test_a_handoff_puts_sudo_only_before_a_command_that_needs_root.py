# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A handoff puts sudo only before a command its own program says needs root.

A held run_command the person declined was handed back as
"`sudo /usr/bin/systemctl --failed`": a read-only listing, given to the person
to run as root. The handoff put sudo before every command outside the AUTO
allowlist, because run_command's privileged tier — how a held call runs here,
through the system's authorization prompt — stood for what the command needs
at a terminal. It now puts sudo only before a command whose own program
classifies it as needing root: a pkm subcommand pkm's root gate refuses
without root, and a systemctl action the service tool classifies as a change.

Each read below is outside the AUTO allowlist, so the card still holds it; only
the line handed to the person changes. Each command that needs root keeps its
sudo. Being held is only a reason to ask: a held command runs as root only when
its act needs root, so the reads of the service manager, the journal, the loaded
modules and a repository run in the person's own process, and the package reads,
whose act is the system's packages, keep the privileged runner and its prompt, as
each command that needs root does.
"""

from __future__ import annotations

import unittest

from intergen import tool_registry as reg_mod
from intergen.interfaces.types import SafetyTier, ToolCall
from intergen.safety import classify_command
from intergen.tests.test_a_refusal_never_hands_over_the_refused_call import (
    D, _commands, _keyword, _line, _panel, _staged)

# Reads outside the AUTO allowlist: the recorded listing first.
READS = (
    "systemctl --failed",
    "systemctl status sshd",
    "systemctl show sshd",
    "systemctl cat sshd",
    "systemctl list-unit-files",
    "systemctl list-dependencies sshd",
    "journalctl -b",
    "pkm history",
    "pkm files htop",
    "pkm show htop",
    "pkm check-updates",
    "pkm upgrade --all --dry-run",
    "lsmod",
    "git status",
)
# Commands their own program classifies as needing root.
NEEDS_ROOT = (
    "systemctl restart sshd",
    "systemctl daemon-reload",
    "pkm install htop",
    "pkm remove htop",
    "pkm sync",
)
# The reads whose act is the system's packages, and the reads of the person's own.
PACKAGE_READS = tuple(command for command in READS if command.startswith("pkm "))
ACCOUNT_READS = tuple(command for command in READS if command not in PACKAGE_READS)


def _call(command: str) -> ToolCall:
    return ToolCall(name="run_command", arguments={"command": command},
                    source_of_request=D)


class TheCellsPremise(unittest.TestCase):
    # Being held is only a reason to ask: a held command runs as root only when
    # its act needs root.
    def test_every_command_is_held_at_its_confirm_tier(self):
        for command in READS + NEEDS_ROOT:
            with self.subTest(command):
                self.assertEqual(classify_command(command), SafetyTier.CONFIRM)

    def test_a_read_of_the_persons_own_runs_in_their_own_process(self):
        self.assertEqual(len(ACCOUNT_READS), 9)
        for command in ACCOUNT_READS:
            with self.subTest(command):
                self.assertFalse(reg_mod.describe_call(_call(command)).root)

    def test_a_package_read_and_a_command_that_needs_root_keep_the_prompt(self):
        self.assertEqual(len(PACKAGE_READS), 5)
        for command in PACKAGE_READS + NEEDS_ROOT:
            with self.subTest(command):
                self.assertTrue(reg_mod.describe_call(_call(command)).root)


class TheRegistrysLine(unittest.TestCase):
    def test_a_read_is_handed_without_sudo(self):
        for command in READS:
            with self.subTest(command):
                line = _line("run_command", {"command": command})
                self.assertTrue(line)
                self.assertNotIn("sudo", line)

    def test_a_command_that_needs_root_keeps_sudo(self):
        for command in NEEDS_ROOT:
            with self.subTest(command):
                self.assertTrue(
                    _line("run_command", {"command": command})
                    .startswith("sudo "))

    def test_the_decline_hands_the_read_back_without_sudo(self):
        result = reg_mod.ToolResult(call_id="", name="run_command",
                                    content="User denied via review modal",
                                    success=False, executed=False,
                                    outcome="denied")
        text = reg_mod.gate_refusal_message(_call("systemctl --failed"), result)
        self.assertEqual(_commands(text), ["/usr/bin/systemctl --failed"])
        self.assertIn("You declined it at the review card", text)
        self.assertNotIn("sudo", text)


class EveryDeclinePath(unittest.TestCase):
    """The web panel, the keyword path and an accepted offer, each declined
    at the card: a read comes back as the person's own command, and a command
    that needs root with sudo before it."""

    def _check(self, text, line, root):
        self.assertIn("You declined it at the review card", text)
        self.assertEqual(_commands(text), [f"sudo {line}" if root else line],
                         text)

    def test_the_panel_and_the_keyword_path(self):
        for command in READS + NEEDS_ROOT:
            root = command in NEEDS_ROOT
            line = _line("run_command", {"command": command})
            if root:
                line = line[len("sudo "):]
            for path, decline in (("panel", _panel), ("keyword", _keyword)):
                with self.subTest(command=command, path=path):
                    text = decline("run_command", {"command": command}, D,
                                   "deny")
                    self._check(text, line, root)

    def test_an_accepted_offer(self):
        for command in ("systemctl --failed", "systemctl status sshd",
                        "journalctl -b", "lsmod", "systemctl restart sshd"):
            with self.subTest(command):
                self._check(_staged(command, "deny"), command,
                            command == "systemctl restart sshd")


class ARunAsTheAccountAndAPreview(unittest.TestCase):
    def test_pkms_own_root_gate_decides(self):
        self.assertTrue(reg_mod.command_needs_root("pkm upgrade --all"))
        self.assertFalse(reg_mod.command_needs_root("pkm upgrade --all --dry-run"))
        self.assertTrue(reg_mod.command_needs_root("pkm refresh"))
        self.assertFalse(reg_mod.command_needs_root("pkm list"))

    def test_systemctl_s_change_against_its_reads(self):
        self.assertTrue(reg_mod.command_needs_root("systemctl enable --now sshd"))
        self.assertFalse(reg_mod.command_needs_root("systemctl is-failed sshd"))
        self.assertFalse(reg_mod.command_needs_root("systemctl"))

    def test_another_program_is_the_persons_own(self):
        for command in ("lsmod", "cp a b", "journalctl -b", ""):
            with self.subTest(command):
                self.assertFalse(reg_mod.command_needs_root(command))


if __name__ == "__main__":
    unittest.main()
