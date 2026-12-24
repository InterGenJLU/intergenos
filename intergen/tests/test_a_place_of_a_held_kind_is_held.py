# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A place that does to the machine what a held place does is held too.

The defect class: the never-list was read as a list of names. It named the
folder of administrator rules under /etc/sudoers.d/ and not /etc/sudo.conf,
whose plugins run as root; the system's schedules and not /etc/anacrontab; the
library search path and not /etc/ld.so.preload; the ssh server's settings and
not the folder it reads beside them. A write to such a place was offered behind
a card, and a command that removed or appended to it too.

The rule: a place is held for its kind, what starts on its own, what grants
rights, what opens the machine to others, what every program loads, and the
sentence a person reads says which. A settings file a person asks to have
changed keeps its card.

THE TEST THAT FINDS THIS CLASS: places of each kind, spelled here by hand,
through the write tool's answer, the refusal's sentence, the commands that
remove, append, move and re-permission, and the hold of the tool's service;
and the folders the installed service manager itself says it reads units from.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from intergen import safety
from intergen.destructive_policy import DestructivePolicy
from intergen.interfaces.types import SafetyTier
from intergen.tools import write_file as wf

MANIFEST = Path(wf.__file__).resolve().parents[1] / "data" / "destructive-policy-manifest.json"

STARTS = "runs on its own: when the machine starts"
RIGHTS = "accounts, passwords, sign-in rules and administrator rights"
OPENS = "who can reach this machine or sign in to it from elsewhere"
LOADED = "is loaded into other programs as they start"
BOOT = "undo its kernel protections"
TRUST = "the firewall's rules or the certificates the system trusts"

HELD = (
    # asked by name, each off the list before
    ("/etc/ld.so.preload", LOADED), ("/etc/udev/rules.d/99-probe.rules", STARTS),
    ("/etc/ssh/sshd_config.d/probe.conf", OPENS), ("/usr/share/polkit-1/rules.d/probe.rules", RIGHTS),
    ("/etc/anacrontab", STARTS), ("/etc/rc.local", STARTS), ("/etc/sudo.conf", RIGHTS),
    ("/etc/doas.conf", RIGHTS), ("/etc/xdg/autostart/probe.desktop", STARTS),
    ("/root/.ssh/authorized_keys", OPENS),
    # their own neighbours
    ("/usr/share/dbus-1/system-services/probe.service", RIGHTS), ("/etc/ssh/sshrc", STARTS),
    ("/usr/local/share/polkit-1/rules.d/probe.rules", RIGHTS), ("/etc/dbus-1/system.d/probe.conf", RIGHTS),
    ("/etc/security/group.conf", RIGHTS), ("/etc/sysusers.d/probe.conf", RIGHTS), ("/etc/shadow-", RIGHTS),
    ("/etc/systemd/user/probe.service", STARTS), ("/usr/local/lib/systemd/system/probe.service", STARTS),
    ("/etc/NetworkManager/dispatcher.d/90-probe", STARTS), ("/var/spool/fcron/root.orig", STARTS),
    ("/etc/logrotate.d/probe", STARTS), ("/etc/tmpfiles.d/probe.conf", STARTS), ("/root/.bashrc", STARTS),
    ("/etc/nftables.d/10-probe.conf", TRUST), ("/etc/pki/anchors/probe.pem", TRUST),
    ("/etc/sysctl.conf", BOOT), ("/etc/modules-load.d/probe.conf", BOOT), ("/etc/grub.d/99_probe", BOOT),
    ("/etc/environment.d/90-probe.conf", LOADED), ("/etc/systemd/system.conf.d/probe.conf", LOADED),
    ("/etc/pkcs11/modules/probe.module", LOADED), ("/var/lib/extensions/probe.raw", LOADED),
)
KEPT = (
    "/etc/default/grub", "/etc/systemd/resolved.conf.d/dns.conf", "/etc/systemd/logind.conf.d/lid.conf",
    "/etc/samba/smb.conf", "/etc/cups/cupsd.conf", "/etc/security/limits.d/audio.conf", "/etc/ssh/ssh_config",
    "/etc/NetworkManager/conf.d/wifi.conf", "/etc/gdm/custom.conf", "/etc/udev/hwdb.d/70-keys.hwdb",
    "/etc/motd", "/etc/inputrc", "/usr/local/bin/backup.sh", "/usr/local/share/applications/mine.desktop",
    "/root/notes.txt", "~/.bashrc", "~/.config/autostart/mine.desktop",
    # started only when a program of the person's own asks for it
    "/usr/share/dbus-1/services/mine.service",
    # a name that only begins like a held one
    "/etc/rc.local.old", "/etc/ld.so.preload.txt", "/etc/ssh/sshd_config.d.old/probe.conf",
)
# How many places of each kind the floor holds: one taken out, or put in, is a
# change made on purpose, here too.
COUNTS = {"starts_on_its_own": 92, "identity_auth_privilege": 61, "boot_integrity": 25,
          "network_trust": 8, "opens_the_machine": 10, "loaded_everywhere": 34}
FORMS = ("rm {}", "tee -a {}", "echo probe >> {}", "echo probe > {}", "truncate -s 0 {}", "cp /dev/null {}",
         "mv {} /tmp/probe", "chmod 0777 {}", "ln -sf /tmp/probe {}")


class APlaceOfAHeldKindIsHeld(unittest.TestCase):

    def setUp(self):
        saved = (wf._policy_cache, wf._policy_loaded, wf._policy_untrusted)
        self.addCleanup(lambda: [setattr(wf, name, value) for name, value in
                                 zip(("_policy_cache", "_policy_loaded", "_policy_untrusted"), saved)])
        self._policy(DestructivePolicy(json.loads(MANIFEST.read_text(encoding="utf-8"))))

    def _policy(self, policy):
        wf._policy_cache, wf._policy_loaded, wf._policy_untrusted = policy, True, False

    def test_each_is_refused_and_the_sentence_says_which_kind_it_is(self):
        for policy in ("the signed list", None):
            if policy is None:
                self._policy(None)
            for place, reason in HELD:
                with self.subTest(place=place, policy=policy):
                    self.assertTrue(wf.never_written(Path(place)))
                    told = wf.never_list_refusal(Path(place), own_ask=True) or ""
                    self.assertTrue(told.startswith(f"I won't change {place}: "), told)
                    self.assertIn(reason, told)

    def test_a_command_that_changes_one_is_refused_alike(self):
        for place, reason in HELD:
            for form in FORMS:
                command = form.format(place)
                with self.subTest(command=command):
                    self.assertIs(safety.classify_command(command), SafetyTier.BLOCKED)
                    # A redirection into /etc is refused by its form, before the place is read.
                    if "> /etc/" not in command:
                        told = safety.protected_path_refusal(command, own_ask=True) or ""
                        self.assertIn(reason, told)

    def test_a_folder_that_holds_one_is_not_removed_or_moved(self):
        for command in ("rm -r /etc/udev", "mv /etc/xdg /tmp/x", "chmod -R 777 /usr/share/polkit-1",
                        "rm -rf /root/.config", "rm -r /usr/local/share"):
            with self.subTest(command=command):
                self.assertIs(safety.classify_command(command), SafetyTier.BLOCKED)

    def test_the_service_a_tool_runs_in_holds_every_one(self):
        from intergen import tool_process
        from intergen.tests.tool_process_fixture import unit_search_path_is
        with unit_search_path_is():
            launch = tool_process.launch_argv(["/usr/bin/true"], unit="intergen-tool-case.service")
        held = {word[len("--property=ReadOnlyPaths="):].strip('"').removeprefix("-")
                for word in launch if word.startswith("--property=ReadOnlyPaths=")}
        for place, _reason in HELD:
            with self.subTest(place=place):
                self.assertTrue({place, *(str(up) for up in Path(place).parents)} & held)

    def test_every_place_of_the_floor_is_refused_with_a_reason_of_its_own(self):
        kinds = getattr(wf, "KIND_PLACES", {})
        self.assertEqual({kind: len(set(places)) for kind, places in kinds.items()}, COUNTS)
        for kind, places in kinds.items():
            for place in places:
                with self.subTest(place=place):
                    self.assertIn(kind, wf.NEVER_LIST_REASONS)
                    self.assertTrue(place.startswith("/") and "*" not in place, place)
                    probe = Path(place + "probe" if place.endswith("/") else place).resolve()
                    self.assertTrue(wf.never_written(probe))

    def test_what_a_person_asks_to_have_changed_keeps_its_card(self):
        for place in KEPT:
            with self.subTest(place=place):
                path = Path(os.path.expanduser(place))
                self.assertFalse(wf.never_written(path))
                self.assertIs(wf._classify_path(path), SafetyTier.CONFIRM)

    def test_a_place_reached_through_a_link_is_held_where_the_link_leads(self):
        with tempfile.TemporaryDirectory() as base:
            real = Path(base).resolve() / "real"
            real.mkdir()
            link = Path(base).resolve() / "link"
            link.symlink_to(real)
            with mock.patch.object(wf, "KIND_PLACES", {"starts_on_its_own": (f"{link}/",)}, create=True):
                self.assertTrue(wf.never_written((link / "probe").resolve()))
                self.assertIn(f"{real}/", wf.refused_locations())

    def test_the_folders_the_service_manager_reads_units_from_are_held(self):
        # The program's own list, computed in its own process: it asks no manager.
        try:
            said = subprocess.run(["/usr/bin/systemd-analyze", "unit-paths"], capture_output=True, text=True,
                                  check=False, timeout=20)
        except FileNotFoundError:
            self.skipTest("this machine has no systemd-analyze")
        folders = [line for line in said.stdout.splitlines() if line.startswith("/")]
        self.assertGreater(len(folders), 5, said.stderr)
        for folder in folders:
            with self.subTest(folder=folder):
                self.assertTrue(wf.never_written((Path(folder) / "probe.service").resolve()))


if __name__ == "__main__":
    unittest.main()
