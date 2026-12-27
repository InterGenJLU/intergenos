# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A sentence on an installer page, in the welcome app or in the panel's menu
that tells a person of a protection, a default or an effect is true only while
something on that path makes it so.

Each case reads the sentence out of the page's own source and the thing that
would make it true out of its own file, or runs it. Where the setter is taught
to do more, its case fails and the sentence may say more.
"""

import ast
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCREENS = ROOT / "installer/frontend/gui/screens"
TUI = ROOT / "installer/frontend/tui.py"
WELCOME = ROOT / "assets/intergen-welcome/intergen-welcome.py"
PANEL = ROOT / "intergen/panel/extension"


def said(path):
    """Every string the file holds, docstrings left out, each on one line."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr)}
    return [" ".join(n.value.split()) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and id(n) not in docs]


def code_of(path):
    """A shell script without its comment lines."""
    return "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                     if not line.lstrip().startswith("#"))


class TheKeyboardPage(unittest.TestCase):
    def test_the_pick_reaches_the_text_console_alone_and_the_page_says_so(self):
        from installer.backend import config
        with tempfile.TemporaryDirectory() as target:
            (Path(target) / "etc").mkdir()
            maps = Path(target) / "usr/share/keymaps/i386/qwertz"
            maps.mkdir(parents=True)
            (maps / "de-latin1-nodeadkeys.map.gz").touch()
            config.generate_vconsole(target, "de")
            written = (Path(target) / "etc/vconsole.conf").read_text()
        self.assertIn("KEYMAP=de", written)
        self.assertNotIn("XKBLAYOUT", written,
                         "the desktop's layout is set now: the page may say more")
        text = " ".join(said(SCREENS / "keyboard_locale.py"))
        self.assertIn("The keyboard layout of the text console.", text)
        self.assertIn("the first login of the desktop type US English", text)

    def test_the_test_field_does_not_claim_the_picked_layout(self):
        source = (SCREENS / "keyboard_locale.py").read_text(encoding="utf-8")
        change = source.split("def _on_keymap_changed", 1)[1].split("\n    def ", 1)[0]
        self.assertNotRegex(change, r"gsettings|input-sources|subprocess",
                            "the pick is applied now: the field may say more")
        text = " ".join(said(SCREENS / "keyboard_locale.py"))
        self.assertNotIn("use the layout you picked", text)
        self.assertNotIn("Test it in the field below", text)
        self.assertIn("This field types US English", text)

    def test_the_password_page_says_it_to_whoever_picked_another_layout(self):
        from installer.frontend.gui import locale_data
        self.assertEqual(locale_data.typing_layout_note("us"), "")
        note = locale_data.typing_layout_note("de")
        self.assertIn("US English", note)
        self.assertIn("first login", note)
        source = (SCREENS / "user.py").read_text(encoding="utf-8")
        load = source.split("def on_load", 1)[1].split("\n    def ", 1)[0]
        self.assertIn("typing_layout_note(state.keymap)", load)


class TheBootOptions(unittest.TestCase):
    def test_no_page_says_a_kernel_update_searches_for_other_systems(self):
        for script in ("scripts/update-boot-menu.sh",
                       "packages/core/linux-kernel/hooks/post-install.sh"):
            self.assertNotRegex(code_of(ROOT / script), r"\bgrub-mkconfig\b|\bos-prober\b",
                                f"{script} searches now: the pages may say so")
        for page in (SCREENS / "disk.py", TUI):
            text = " ".join(said(page))
            self.assertNotIn("every kernel update", text, page.name)
            self.assertNotIn("a later update may be", text, page.name)
            self.assertIn("kernel update does not search", text, page.name)


class ThePasswords(unittest.TestCase):
    def test_sudo_asks_for_the_persons_own_password_and_the_pages_say_so(self):
        users = (ROOT / "installer/backend/users.py").read_text(encoding="utf-8")
        self.assertIn("'%wheel ALL=(ALL:ALL) ALL'", users)
        self.assertNotRegex(users, r"\b(rootpw|targetpw|runaspw)\b")
        page = " ".join(said(SCREENS / "user.py"))
        self.assertNotIn("via sudo", page)
        self.assertIn("sudo asks for your own password", page)


class TheWelcomeApp(unittest.TestCase):
    def test_the_setup_does_not_promise_a_license_that_nothing_shows(self):
        manifest = json.loads((ROOT / "intergen/data/models-manifest.json").read_text())
        held = set(re.findall(r'"license_ref": "([^"]+)"', json.dumps(manifest)))
        self.assertEqual(held, {"Apache-2.0"},
                         "a model asks for its license now: the setup may name it")
        self.assertNotIn("license is shown as it installs", " ".join(said(WELCOME)))

    def test_what_the_resolver_company_keeps_is_said_as_its_policy_says_it(self):
        text = " ".join(said(WELCOME))
        self.assertNotIn("do not retain", text)
        self.assertIn("deleted within 25 hours", text)


class ThePanelsMenu(unittest.TestCase):
    def test_every_program_the_menu_starts_is_one_we_ship(self):
        js = (PANEL / "extension.js").read_text(encoding="utf-8")
        started = re.findall(r'create_from_commandline\(\s*"(\S+)', js)
        self.assertTrue(started, "no menu item starts a program: this case reads nothing")
        shipped = {Path(p).name for recipe in ROOT.glob("packages/*/*/package.yml")
                   for p in re.findall(r"^\s*-\s*(/usr/bin/\S+)", recipe.read_text(), re.M)}
        self.assertEqual([p for p in started if p not in shipped], [])

    def test_the_description_names_only_what_the_menu_holds(self):
        js = (PANEL / "extension.js").read_text(encoding="utf-8")
        items = " ".join(re.findall(r'PopupMenuItem\("([^"]+)"\)', js)).lower()
        about = json.loads((PANEL / "metadata.json").read_text())["description"].lower()
        for word in ("dock", "float", "preferences"):
            if word in about:
                self.assertIn(word, items, f"the menu has no {word}")
        self.assertIn("browser", about)


class TheGraphicsDriversHook(unittest.TestCase):
    """With Secure Boot off the driver cannot load; what the hook tells the
    person to do has to end with a driver that loads."""

    def test_the_key_is_enrolled_before_secure_boot_is_turned_on(self):
        hook = code_of(ROOT / "packages/extra/nvidia/hooks/rebuild-modules.sh")
        notice = hook.split('grep -qi "disabled"', 1)[1].split("\nfi", 1)[0]
        told = " ".join(" ".join(re.findall(r'log "([^"]*)"', notice)).split())
        # The installer's request is gone after the first start.
        self.assertNotIn("queued at install", told)
        certificate = "/etc/intergenos/mok.der"
        self.assertIn(certificate.lstrip("/"),
                      (ROOT / "installer/backend/mok.py").read_text(encoding="utf-8"))
        steps = [told.find(f"sudo mokutil --import {certificate}"),
                 told.find("press a key at the blue screen"),
                 told.find("turn Secure Boot on in the firmware setup")]
        self.assertNotIn(-1, steps, told)
        self.assertEqual(steps, sorted(steps), "the steps stand in the order that works")


if __name__ == "__main__":
    unittest.main()
