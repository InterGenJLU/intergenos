# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The privilege grounding states both truths.

sudo is installed here: the core package ships /usr/bin/sudo setuid root and
the rule "%wheel ALL=(ALL) ALL" (packages/core/sudo/build.sh), so in a
terminal a member of the wheel group runs a command as root with sudo and
their own password. The assistant never runs it: run_command refuses it, and a
privileged act the assistant carries out waits on the system's own
authorization prompt. The model's capability guard stated the second truth
alone ("NEVER tell the user to use `sudo`"), and through a lane daemon on
2026-11-03 the 9B answered "can I use sudo in a shell script?" with "No —
`sudo` isn't part of InterGenOS and won't work here." and "can I sudo without
typing a password?" with "... so you never type `sudo` here." The guard now
states both truths, the first while sudo is installed, read from this machine.
"""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from intergen import capability_registry, persona


def _installed(value=True):
    return mock.patch.object(capability_registry, "sudo_installed",
                             return_value=value)


class TheGuardStatesBothTruths(unittest.TestCase):

    def guard(self):
        with _installed():
            return capability_registry.build_system_capability_guard()

    def test_the_default_password_is_the_invoking_users_own(self):
        self.assertIn("normally asks for the invoking user's own password", self.guard())

    def test_successful_authentication_has_a_per_terminal_timeout(self):
        guard = self.guard()
        self.assertIn("Successful authentication is cached for about five minutes "
                      "per terminal by default", guard)
        self.assertIn("sudoers can change that timeout", guard)

    def test_wheel_membership_does_not_remove_the_password_prompt(self):
        self.assertIn("Wheel membership alone does not remove the password prompt",
                      self.guard())

    def test_passwordless_sudo_requires_an_explicit_rule_edited_with_visudo(self):
        self.assertIn("Passwordless sudo needs an explicit `NOPASSWD` rule, "
                      "which an administrator configures with `visudo`", self.guard())

    def test_the_shipped_recipe_keeps_the_authenticated_wheel_default(self):
        recipe = (Path(__file__).resolve().parents[2]
                  / "packages/core/sudo/build.sh").read_text()
        active = "\n".join(line for line in recipe.splitlines()
                           if not line.lstrip().startswith("#"))
        self.assertIn("%wheel ALL=(ALL) ALL\n", active)
        for override in ("NOPASSWD", "timestamp_timeout", "timestamp_type",
                         "rootpw", "targetpw", "runaspw", "--with-timeout"):
            self.assertNotIn(override, active, override)

    def test_the_first_truth_sudo_is_installed_for_a_wheel_member_in_a_terminal(self):
        with _installed():
            guard = capability_registry.build_system_capability_guard()
        self.assertIn("`sudo` IS installed on this system", guard)
        self.assertIn("a member of the wheel group runs a command as root with "
                      "`sudo <command>` and their own password", guard)
        self.assertIn("never say `sudo` is missing, is not part of the system "
                      "or does not work", guard)

    def test_the_second_truth_the_assistant_never_uses_it(self):
        with _installed():
            guard = capability_registry.build_system_capability_guard()
        self.assertIn("you never use `sudo` yourself", guard)
        self.assertIn("never through sudo", capability_registry.ACTING_ACCOUNT_FACT)

    def test_it_no_longer_tells_the_model_to_keep_sudo_from_the_person(self):
        with _installed():
            guard = capability_registry.build_system_capability_guard()
        self.assertNotIn("NEVER tell the user to use `sudo`", guard)
        # The folklore block keeps what it was written against: the
        # assistant's own act is never "run it with sudo".
        self.assertIn("NEVER tell the user to type `sudo` for an action you "
                      "carry out", guard)

    def test_the_person_types_sudo_in_a_terminal(self):
        # "you never type `sudo` here" is false of a terminal.
        with _installed():
            guard = capability_registry.build_system_capability_guard()
        self.assertIn("in a terminal, and in a script run from one", guard)
        self.assertIn("never say they never type it", guard)

    def test_without_sudo_installed_the_guard_states_no_sudo_fact(self):
        with _installed(False):
            guard = capability_registry.build_system_capability_guard()
        self.assertNotIn(capability_registry.SUDO_GUARD_FACT, guard)
        self.assertIn("you never use `sudo` yourself", guard)

    def test_the_persona_guard_is_the_registry_s(self):
        self.assertEqual(persona.SYSTEM_CAPABILITY_GUARD,
                         capability_registry.build_system_capability_guard())


if __name__ == "__main__":
    unittest.main()
