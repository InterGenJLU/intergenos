# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The Welcomer's SSH switch says which logins the server takes, and is right.

The row said "(key-only)" as a fixed word, and nothing behind the switch turned
passwords off: on a machine installed without an SSH key, any computer that
reached port 22 could try the person's password. The rule is the installer's:
only keys where the account holds a usable one; with none, passwords stay on
and the page says so.

The helper runs for real here, as an ordinary user, on a directory of its own
(INTERGEN_WELCOME_ROOT), with a stand-in service manager. The page is built for
real on a display this run starts for itself.
"""

import importlib.util
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HELPER = REPO / "assets/intergen-welcome/intergen-welcome-privhelper"
SCRIPT = REPO / "assets/intergen-welcome/intergen-welcome.py"
PACKAGED = REPO / "packages/core/openssh/files/etc/ssh/sshd_config.d"
NAME = "02-intergenos-keys-only.conf"
SSHD = shutil.which("sshd", path="/usr/sbin:/usr/bin")

# Keeps what the unit's state is, and writes down each call with whether the
# keys-only file stood at that moment.
SYSTEMCTL = r'''#!/bin/bash
f="$INTERGEN_WELCOME_ROOT/etc/ssh/sshd_config.d/02-intergenos-keys-only.conf"
printf '%s | %s\n' "$*" "$([ -e "$f" ] && echo file || echo none)" >> "$INTERGEN_WELCOME_ROOT/calls"
on="$INTERGEN_WELCOME_ROOT/on"
case "$*" in
    "is-active --quiet sshd.service"|"is-enabled --quiet sshd.service") [ -e "$on" ]; exit ;;
    "enable --now sshd.service") : > "$on" ;;
    "disable --now sshd.service") rm -f "$on" ;;
esac
exit 0
'''


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _installers_file():
    """The file as the installer writes it, bytes and mode."""
    from installer.backend import users
    with tempfile.TemporaryDirectory() as target:
        users._ship_ssh_keys_only_dropin(target)
        written = Path(target) / "etc/ssh/sshd_config.d" / NAME
        return written.read_bytes(), written.stat().st_mode & 0o777


@unittest.skipIf(os.geteuid() == 0, "the helper honours a root of the test's own only when it does not run as root")
class TheHelper(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="welcome-ssh-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / "bin").mkdir()
        stub = self.root / "bin/systemctl"
        stub.write_text(SYSTEMCTL, encoding="utf-8")
        stub.chmod(0o755)
        self.ssh = self.root / pwd.getpwuid(os.getuid()).pw_dir.lstrip("/") / ".ssh"
        self.ssh.mkdir(parents=True, mode=0o700)
        self.ssh.parent.chmod(0o755)
        self.keys = self.ssh / "authorized_keys"
        self.file = self.root / "etc/ssh/sshd_config.d" / NAME
        self.port = self.root / "etc/nftables.d/40-intergen-ssh.conf"

    def run_verb(self, verb):
        env = {"PATH": f"{self.root}/bin:/usr/bin:/usr/sbin:/bin:/sbin", "INTERGEN_WELCOME_ROOT": str(self.root), "LC_ALL": "C.UTF-8"}
        done = subprocess.run(["bash", str(HELPER), verb], capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def calls(self):
        return (self.root / "calls").read_text(encoding="utf-8").splitlines()

    def add_key(self, before=""):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "me@laptop", "-f", str(self.root / "mine")], check=True)
        self.keys.write_text(before + (self.root / "mine.pub").read_text(encoding="utf-8"), encoding="utf-8")
        self.keys.chmod(0o600)

    def test_with_a_key_it_writes_the_installers_file_before_the_server_starts(self):
        self.add_key("# my laptop\n\n")
        self.assertEqual(self.run_verb("ssh-logins"), "keys")    # what turning it on brings, said before it is turned on
        self.assertFalse(self.file.exists())                     # saying it writes nothing
        self.run_verb("enable-ssh")
        self.assertEqual((self.file.read_bytes(), self.file.stat().st_mode & 0o777), _installers_file())
        self.assertIn("enable --now sshd.service | file", self.calls())
        self.assertTrue(self.port.is_file())
        self.assertEqual(self.run_verb("ssh-logins"), "keys")

    def test_with_no_key_that_gets_in_it_writes_nothing_and_says_password(self):
        def none(): pass
        def empty(): self.keys.write_text("", encoding="utf-8")
        def no_key(): self.keys.write_text("my key\nssh-ed25519 AAAA broken\n", encoding="utf-8")
        def others_may_write_it(): self.add_key(); self.keys.chmod(0o666)            # sshd passes over such a file
        def others_may_write_its_folder(): self.add_key(); self.ssh.chmod(0o777)
        for state in (none, empty, no_key, others_may_write_it, others_may_write_its_folder):
            with self.subTest(state=state.__name__):
                shutil.rmtree(self.ssh); self.ssh.mkdir(mode=0o700)
                for left in ("mine", "mine.pub", "on"):
                    (self.root / left).unlink(missing_ok=True)
                state()
                self.assertEqual(self.run_verb("ssh-logins"), "password")
                self.run_verb("enable-ssh")
                self.assertFalse(self.file.exists())
                self.assertTrue(self.port.is_file())
                self.assertEqual(self.run_verb("ssh-logins"), "password")

    def test_a_key_added_while_it_is_on_counts_after_off_and_on(self):
        self.run_verb("enable-ssh")
        self.add_key()
        self.assertEqual(self.run_verb("ssh-logins"), "password")   # the running server still takes one
        self.run_verb("disable-ssh")
        self.run_verb("enable-ssh")
        self.assertEqual(self.run_verb("ssh-logins"), "keys")

    def test_a_server_that_ran_already_reads_the_file(self):
        self.add_key()
        (self.root / "on").touch()
        self.run_verb("enable-ssh")
        self.assertIn("reload sshd.service | file", self.calls())
        # One that was only just started is not told to read again: it may not be ready for the signal yet.
        (self.root / "calls").unlink()
        self.run_verb("disable-ssh")
        self.run_verb("enable-ssh")
        self.assertFalse([c for c in self.calls() if c.startswith("reload sshd")])

    def test_off_takes_away_the_file_it_wrote_and_no_other(self):
        self.add_key()
        self.run_verb("enable-ssh")
        self.run_verb("disable-ssh")
        self.assertFalse(self.file.exists())
        self.assertIn("disable --now sshd.service | file", self.calls())   # the server stops first
        self.assertFalse(self.port.exists())
        # the installer's own, there before the switch was moved
        self.file.write_bytes(_installers_file()[0])
        self.run_verb("enable-ssh")
        self.run_verb("disable-ssh")
        self.assertEqual(self.file.read_bytes(), _installers_file()[0])
        # one that was changed since the switch wrote it
        self.file.unlink()
        self.run_verb("enable-ssh")
        changed = self.file.read_bytes() + b"X11Forwarding no\n"
        self.file.write_bytes(changed)
        self.run_verb("disable-ssh")
        self.assertEqual(self.file.read_bytes(), changed)

    def test_a_file_somebody_set_to_passwords_is_left_and_told_as_it_is(self):
        self.add_key()
        self.file.parent.mkdir(parents=True)
        self.file.write_text("PasswordAuthentication yes\n", encoding="utf-8")
        self.assertEqual(self.run_verb("ssh-logins"), "password")
        self.run_verb("enable-ssh")
        self.assertEqual(self.file.read_text(encoding="utf-8"), "PasswordAuthentication yes\n")
        self.assertEqual(self.run_verb("ssh-logins"), "password")

    @unittest.skipUnless(SSHD, "no SSH server on this machine to ask")
    def test_the_server_itself_takes_what_the_switch_says(self):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.root / "host")], check=True)
        self.file.parent.mkdir(parents=True)
        for packaged in PACKAGED.glob("*.conf"):
            shutil.copy(packaged, self.file.parent)
        conf = self.root / "sshd_config"
        conf.write_text(f"Include {self.file.parent}/*.conf\nHostKey {self.root}/host\nUsePAM yes\n", encoding="utf-8")

        def takes_a_password():
            said = subprocess.run([SSHD, "-T", "-f", str(conf)], capture_output=True, text=True, timeout=30)
            self.assertEqual(said.returncode, 0, said.stderr)
            words = dict(line.split(" ", 1) for line in said.stdout.splitlines() if " " in line)
            return words["passwordauthentication"], words["kbdinteractiveauthentication"]

        self.run_verb("enable-ssh")
        self.assertEqual((self.run_verb("ssh-logins"), takes_a_password()), ("password", ("yes", "yes")))
        self.run_verb("disable-ssh")
        self.add_key()
        self.run_verb("enable-ssh")
        self.assertEqual((self.run_verb("ssh-logins"), takes_a_password()), ("keys", ("no", "no")))


# The row as drawn: in both states, with the switch off and on, and after it is moved while the state changes under it.
_PROBE = r'''
import importlib.util, itertools, json, os, time
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib
spec = importlib.util.spec_from_file_location("w", os.environ["IGOS_WELCOMER_SRC"])
w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
state = {"on": False, "logins": "password", "after": None, "ok": True}
w._service_enabled = lambda unit: state["on"] and unit == "sshd.service"
w._ssh_logins = lambda: state["logins"]


def apply(key, want_on):
    state["logins"] = state["after"] or state["logins"]
    return w.PrivilegedResult(state["ok"], 0 if state["ok"] else 1)


w._apply_service = apply
Adw.init()


def walk(widget):
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def row():
    win = Gtk.Window(); win.set_default_size(760, 720)
    page = w.build_services_page(); win.set_child(page); win.present()
    return win, next(x for x in walk(page) if isinstance(x, Adw.SwitchRow) and x.get_title() == "Enable SSH Server")


def settle(until):
    end = time.monotonic() + 10
    while time.monotonic() < end and not until():
        while GLib.MainContext.default().pending():
            GLib.MainContext.default().iteration(False)
        time.sleep(0.02)


out = []
for on, logins in itertools.product((False, True), ("password", "keys")):
    state.update(on=on, logins=logins, after=None)
    win, r = row(); out.append([f"drawn {'on' if on else 'off'} {logins}", r.get_subtitle()]); win.destroy()
for before, after in (("password", "keys"), ("keys", "password")):
    state.update(on=False, logins=before, after=after)
    win, r = row(); r.set_active(True); settle(r.get_sensitive); out.append([f"moved {before} {after}", r.get_subtitle()]); win.destroy()
print("REPORT " + json.dumps(out), flush=True)
'''


class TheRow(unittest.TestCase):
    def test_it_says_what_the_helper_says_before_and_after_it_is_moved(self):
        display = _module("welcome_ssh_display", Path(__file__).resolve().parent / "test_welcomer_after_the_driver_leg.py")
        with display._Broadway() as private:
            probe = subprocess.run([sys.executable, "-c", _PROBE], env=private.env(), capture_output=True, text=True, timeout=120)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        rows = json.loads(next(l for l in probe.stdout.splitlines() if l.startswith("REPORT "))[len("REPORT "):])
        self.assertEqual(len(rows), 6)
        for case, words in rows:
            with self.subTest(case=case):
                keys = case.endswith("keys")
                self.assertEqual("Only SSH keys are accepted" in words, keys, words)
                self.assertEqual("Your password is accepted too" in words, not keys, words)
                self.assertEqual("~/.ssh/authorized_keys" in words, not keys, words)   # how a key is added
                self.assertIn("Opens tcp/22", words)

    def test_no_answer_of_the_helper_is_told_as_a_password(self):
        welcome = _module("welcome_ssh", SCRIPT)
        welcome.PRIVHELPER = "/nonexistent/helper"
        self.assertEqual(welcome._ssh_logins(), "password")


class TheTextsBesideIt(unittest.TestCase):
    def test_the_firewall_file_makes_no_claim_about_logins(self):
        from installer.backend import users
        self.assertNotIn("key-only", users.SSH_FIREWALL_FRAGMENT)
        self.assertNotIn("(key-only", HELPER.read_text(encoding="utf-8"))
        self.assertNotIn("(key-only)", SCRIPT.read_text(encoding="utf-8"))

    def test_the_security_page_names_both_cases(self):
        page = (REPO / "docs/users/security-defaults.md").read_text(encoding="utf-8")
        line = next(l for l in page.splitlines() if l.startswith("- **Remote Login Posture**"))
        self.assertIn("With no key your password is accepted", line)


if __name__ == "__main__":
    unittest.main()
