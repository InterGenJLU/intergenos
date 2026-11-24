# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The shipped login profile keeps what the shell's launcher passed in.

A desktop login runs the login profile: gnome-session relaunches itself
through the person's login shell, its argv[0] beginning with '-' and the
command given with -c, and bash is built to read /etc/profile and the
account's ~/.bash_profile (which reaches /etc/bashrc through ~/.bashrc) in
that form. The display manager passes the person's language in LANG. A
profile that set the system's locale whenever it ran would hand every app
of the session the system's language in place of the person's.

Every case runs bash itself on the recipe's own files. An unprivileged
user and mount namespace binds the recipe's etc/profile, etc/bashrc and
etc/profile.d over the host's, and a fixture's locale.conf over
/etc/locale.conf; HOME is a fixture directory holding the recipe's
etc/skel files. 'bash --login -c' reads the same startup files as the
desktop's relaunch: bash runs them for a login shell that is not
interactive when it is started with --login and, built as the bash recipe
builds it, when its argv[0] begins with '-'. A case's environment is HOME,
PATH and what the case passes in, nothing else, and the case reads what
the shell exports through env -0.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ETC = REPO_ROOT / "packages" / "core" / "intergenos-base-files" / "files" / "etc"
UNSHARE = "/usr/bin/unshare"
BASH = "/usr/bin/bash"
ENV = "/usr/bin/env"
SEARCH_PATH = "/usr/bin:/bin"
BIND_TARGETS = ("/etc/profile", "/etc/bashrc", "/etc/profile.d", "/etc/locale.conf")

SYSTEM_LANG = "fr_CA.UTF-8"   # the fixture's /etc/locale.conf
PERSON_LANG = "de_DE.UTF-8"   # what a launcher passes in
TERMINAL = "xterm-256color"

NON_INTERACTIVE_LOGIN = ["--login", "-c"]
INTERACTIVE_LOGIN = ["--login", "-i", "-c"]
INTERACTIVE = ["-i", "-c"]

# Run inside the namespace by a bash that reads no startup file: bind the
# recipe's files over the host's paths, then start the shell under test
# with the environment this process was given.
INNER = r'''
set -eu
fixture=$1; etc=$2; shift 2
mount --bind "$etc/profile" /etc/profile
mount --bind "$etc/bashrc" /etc/bashrc
mount --bind "$etc/profile.d" /etc/profile.d
mount --bind "$fixture/locale.conf" /etc/locale.conf
exec "$@"
'''


def _exports(passed: dict[str, str], shell_args: list[str]) -> dict[str, str]:
    """What a bash started with shell_args exports, given HOME, PATH and passed."""
    with tempfile.TemporaryDirectory() as tmp:
        fixture = Path(tmp)
        home = fixture / "home"
        home.mkdir()
        for name in (".bash_profile", ".bashrc"):
            shutil.copyfile(ETC / "skel" / name, home / name)
        (fixture / "locale.conf").write_text(f"LANG={SYSTEM_LANG}\n")
        out = fixture / "exports"
        env = {"HOME": str(home), "PATH": SEARCH_PATH, **passed}
        proc = subprocess.run(
            [UNSHARE, "--map-root-user", "--mount", BASH, "-c", INNER, "inner",
             str(fixture), str(ETC), BASH, *shell_args,
             f"{ENV} -0 > {shlex.quote(str(out))}"],
            env=env, cwd=home, stdin=subprocess.DEVNULL, capture_output=True,
            text=True, timeout=60)
        if proc.returncode != 0 or not out.exists():
            raise AssertionError(
                f"bash {shell_args} exited {proc.returncode}: {proc.stderr}")
        pairs = out.read_bytes().split(b"\0")[:-1]
        return dict(p.decode().split("=", 1) for p in pairs)


class TheHarnessRunsTheRecipesFiles(unittest.TestCase):

    def test_the_namespace_binds_the_recipes_files(self):
        """A harness that cannot build its namespace fails, never skips."""
        for target in BIND_TARGETS:
            self.assertTrue(os.path.exists(target),
                            f"{target} is absent: nothing to bind the recipe's file over")
        self.assertNotIn(SYSTEM_LANG, Path("/etc/locale.conf").read_text(),
                         "the host's locale.conf names the fixture's language, so "
                         "it cannot show which file the shell read")
        exported = _exports({"TERM": TERMINAL}, NON_INTERACTIVE_LOGIN)
        self.assertEqual(exported.get("LANG"), SYSTEM_LANG,
                         "the shell did not read the fixture's locale.conf")


class TheProfileKeepsTheLocaleItsLauncherPassedIn(unittest.TestCase):

    def test_a_desktop_login_keeps_the_persons_language(self):
        exported = _exports({"TERM": TERMINAL, "LANG": PERSON_LANG},
                            NON_INTERACTIVE_LOGIN)
        self.assertEqual(exported.get("LANG"), PERSON_LANG)

    def test_an_interactive_login_keeps_the_language_passed_in(self):
        exported = _exports({"TERM": TERMINAL, "LANG": PERSON_LANG},
                            INTERACTIVE_LOGIN)
        self.assertEqual(exported.get("LANG"), PERSON_LANG)

    def test_a_login_started_without_lang_takes_the_systems(self):
        exported = _exports({"TERM": TERMINAL}, NON_INTERACTIVE_LOGIN)
        self.assertEqual(exported.get("LANG"), SYSTEM_LANG)

    def test_an_empty_lang_counts_as_unset(self):
        exported = _exports({"TERM": TERMINAL, "LANG": ""}, NON_INTERACTIVE_LOGIN)
        self.assertEqual(exported.get("LANG"), SYSTEM_LANG)

    def test_the_console_takes_c_utf8_over_a_language_passed_in(self):
        exported = _exports({"TERM": "linux", "LANG": PERSON_LANG,
                             "LC_ALL": PERSON_LANG}, NON_INTERACTIVE_LOGIN)
        self.assertEqual(exported.get("LANG"), "C.UTF-8")
        self.assertNotIn("LC_ALL", exported)

    def test_the_console_without_lang_takes_c_utf8(self):
        exported = _exports({"TERM": "linux"}, NON_INTERACTIVE_LOGIN)
        self.assertEqual(exported.get("LANG"), "C.UTF-8")


class OnlyAnInteractiveShellSetsTheEditorAndTheSortOrder(unittest.TestCase):
    """/etc/bashrc's EDITOR and LC_COLLATE are for the shell a person types
    in. The desktop session uploads its login shell's whole environment to
    the user manager, so a value the login shell exported would replace one
    the person set for the session (in ~/.config/environment.d)."""

    def test_a_desktop_login_exports_no_sort_order(self):
        exported = _exports({"TERM": TERMINAL, "LANG": PERSON_LANG},
                            NON_INTERACTIVE_LOGIN)
        self.assertNotIn("LC_COLLATE", exported)

    def test_a_desktop_login_exports_no_editor(self):
        exported = _exports({"TERM": TERMINAL, "LANG": PERSON_LANG},
                            NON_INTERACTIVE_LOGIN)
        self.assertNotIn("EDITOR", exported)

    def test_a_desktop_login_keeps_an_editor_and_a_sort_order_passed_in(self):
        exported = _exports({"TERM": TERMINAL, "LANG": PERSON_LANG,
                             "EDITOR": "vi", "LC_COLLATE": PERSON_LANG},
                            NON_INTERACTIVE_LOGIN)
        self.assertEqual(exported.get("EDITOR"), "vi")
        self.assertEqual(exported.get("LC_COLLATE"), PERSON_LANG)

    def test_a_shell_a_person_types_in_edits_with_nano_and_sorts_in_byte_order(self):
        for args in (INTERACTIVE, INTERACTIVE_LOGIN):
            with self.subTest(args=args):
                exported = _exports({"TERM": TERMINAL, "LANG": PERSON_LANG}, args)
                self.assertEqual(exported.get("EDITOR"), "nano")
                self.assertEqual(exported.get("LC_COLLATE"), "C")

    def test_a_shell_a_person_types_in_keeps_an_editor_passed_in(self):
        for args in (INTERACTIVE, INTERACTIVE_LOGIN):
            with self.subTest(args=args):
                exported = _exports({"TERM": TERMINAL, "LANG": PERSON_LANG,
                                     "EDITOR": "vi"}, args)
                self.assertEqual(exported.get("EDITOR"), "vi")

    def test_a_shell_a_person_types_in_keeps_a_sort_order_passed_in(self):
        for args in (INTERACTIVE, INTERACTIVE_LOGIN):
            with self.subTest(args=args):
                exported = _exports({"TERM": TERMINAL, "LANG": PERSON_LANG,
                                     "LC_COLLATE": PERSON_LANG}, args)
                self.assertEqual(exported.get("LC_COLLATE"), PERSON_LANG)


class OnlyAShellAPersonTypesInHasAPrompt(unittest.TestCase):
    """profile.d/prompt.sh sets PS1. A login shell that runs a command (the
    desktop's relaunch) reads /etc/profile.d twice, through /etc/profile and
    again through /etc/bashrc; a PS1 set in the first read let the completion
    loader, which tests PS1, load in the second, and the session's upload
    carried the prompt into every app's environment."""

    def test_a_desktop_login_has_no_prompt_and_a_person_s_shell_has_one(self):
        exported = _exports({"TERM": TERMINAL, "LANG": PERSON_LANG},
                            NON_INTERACTIVE_LOGIN)
        self.assertNotIn("PS1", exported)
        for args in (INTERACTIVE, INTERACTIVE_LOGIN):
            with self.subTest(args=args):
                exported = _exports({"TERM": TERMINAL, "LANG": PERSON_LANG}, args)
                self.assertIn("\\u", exported.get("PS1", ""))


if __name__ == "__main__":
    unittest.main()
