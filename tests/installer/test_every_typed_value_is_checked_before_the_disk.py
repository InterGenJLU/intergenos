# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A value the install cannot use is refused before the disk is touched.

Until 2026-12-22 the orchestrator checked the host name, the package groups and
the signing-key passphrase, and nothing else a person types. A short password,
a user name the system already uses, or a language that does not exist was
found out by the step that needed it, after the disk had been erased: the
install then stopped, and what was on the disk was gone.

The first class hands each bad value to run_install, the one function both
installers and the installer's bus service call, with the disk step replaced by
one that says it was reached. The second reads what the graphical installer
offers in its lists: nothing it offers may be refused. The third reads the
accounts and groups this tree's packages declare: each of those names must be
refused as a user name, so a package that adds one cannot be forgotten.
"""

import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from installer.backend import _validators as checks
from installer.backend import install
from installer.frontend import tui
from installer.frontend.gui import locale_data

REPO = Path(__file__).resolve().parents[2]

CFG = {"version": 1, "locale": "en_US.UTF-8", "timezone": "America/Chicago",
       "hostname": "intergenos", "package_groups": ["core", "base"],
       "keymap": "us"}
IO = {"disk": "/dev/sda", "username": "anna",
      "user_password": "anna-Password-1", "root_password": "root-Password-1",
      "mok_password": "enroll-Password-1",
      "mok_key_passphrase": "signing-Passphrase-1"}

#: field, a value the install cannot use, and words its refusal carries
BAD = (
    ("locale", "en_US;id", "nl_NL.UTF-8"),
    ("locale", "en_ZZ.UTF-8", "en_ZZ.UTF-8"),
    ("locale", "nl_NL", "nl_NL.UTF-8"),
    ("locale", "nl_NL.utf8", "nl_NL.UTF-8"),
    ("locale", "en_US.UTF-8\n", "nl_NL.UTF-8"),
    ("locale", None, "nl_NL.UTF-8"),
    ("timezone", "Mars/Phobos", "Mars/Phobos"),
    ("timezone", "America", "America"),
    ("timezone", "../../../etc/hostname", "Pacific/Auckland"),
    ("timezone", "/etc/localtime", "Pacific/Auckland"),
    ("timezone", "zone1970.tab", "zone1970.tab"),
    ("keymap", "us;id", "keyboard"),
    ("keymap", "us\nFONT=x", "keyboard"),
    ("username", "root", "reserved"),
    ("username", "users", "reserved"),
    ("username", "atd", "reserved"),
    ("username", "/tmp/pwn", "lowercase"),
    ("username", "Anna", "lowercase"),
    ("user_password", "hunter2", "at least 8 characters"),
    ("root_password", "hunter2", "at least 8 characters"),
    ("mok_password", "short1", "8-256 characters"),
    ("hostname", "foo.bar", "hostname"),
)

REACHED = "the disk step was reached"


def install_with(**changed):
    """run_install with the good values and `changed`, up to the disk step."""
    cfg, io = dict(CFG), dict(IO)
    for field, value in changed.items():
        (cfg if field in cfg else io)[field] = value

    def disk_step(*args, **kwargs):
        raise RuntimeError(REACHED)

    with tempfile.TemporaryDirectory() as scratch, \
            patch.object(install.disks, "establish_target_disk",
                         return_value=(1, 2, 3)), \
            patch.object(install.disks, "partition_disk", disk_step), \
            patch.object(install.disks, "is_efi", return_value=True), \
            patch.object(install.bootloader, "verify_shim_assets_present"), \
            patch.object(install, "preflight_check_binaries"):
        path = Path(scratch) / "install.yaml"
        path.write_text(yaml.safe_dump(cfg))
        return install.run_install(path, io, None, None,
                                   target=str(Path(scratch) / "target"))


class TestABadValueStopsBeforeTheDisk(unittest.TestCase):
    def test_good_values_reach_the_disk_step(self):
        self.assertIn(REACHED, install_with().error_message)

    def test_each_bad_value_is_refused_first(self):
        for field, value, words in BAD:
            with self.subTest(field=field, value=value):
                said = install_with(**{field: value}).error_message
                self.assertNotIn(REACHED, said)
                self.assertIn(field, said)
                self.assertIn(words, said)

    def test_every_problem_is_named_at_once(self):
        said = install_with(username="root", root_password="hunter2",
                            timezone="Mars/Phobos").error_message
        for words in ("username", "root_password", "timezone"):
            self.assertIn(words, said)

    def test_what_may_be_left_empty_still_may(self):
        # No enrolment password means no enrolment; no keyboard layout means us.
        for changed in ({"mok_password": ""}, {"mok_password": None}):
            self.assertIn(REACHED, install_with(**changed).error_message)
        cfg = {k: v for k, v in CFG.items() if k != "keymap"}
        with patch.dict(CFG, cfg, clear=True):
            self.assertIn(REACHED, install_with().error_message)


class TestNothingTheListsOfferIsRefused(unittest.TestCase):
    def test_languages(self):
        offered = locale_data.list_locales()
        self.assertIn("en_US.UTF-8", offered)
        self.assertGreater(len(offered), 100)
        offered += [tag for tag, _ in tui.LOCALES if tag != "other"]
        self.assertEqual([], [n for n in offered if checks.validate_locale(n)])
        for always_there in ("C", "POSIX"):
            self.assertIsNone(checks.validate_locale(always_there))

    def test_time_zones(self):
        offered = list(locale_data._load_zone1970())
        self.assertGreater(len(offered), 100)
        offered += [tag for tag, _ in tui.TIMEZONES_COMMON if tag != "other"]
        self.assertEqual([], [n for n in offered if checks.validate_timezone(n)])

    def test_keyboards(self):
        offered = [code for code, _ in locale_data.list_keyboard_layouts()]
        self.assertIn("us", offered)
        self.assertEqual([], [n for n in offered if checks.validate_keymap(n)])


#: a sysusers.d line that makes a user or a group: u or g, a name, an id or -
_DECLARES = re.compile(
    r"^\s*[ug]!?[ \t]+([a-z_][a-z0-9_-]*)[ \t]+(?:-|\d+)(?:[ \t]|$)", re.M)


def declared_accounts():
    """Every account and group name the recipes and their files declare."""
    names = set()
    for top in ("packages", "assets"):
        for path in (REPO / top).rglob("*"):
            if ("sysusers" in path.relative_to(REPO).as_posix()
                    or path.name == "build.sh") and path.is_file():
                names |= set(_DECLARES.findall(
                    path.read_text(encoding="utf-8", errors="replace")))
    skeleton = (REPO / "packages/core/intergenos-base-files/files/usr/share"
                "/intergenos-base-files/account-skel")
    for name in ("passwd", "group"):
        names |= {line.split(":")[0]
                  for line in (skeleton / name).read_text().splitlines()
                  if ":" in line}
    return names


class TestTheNamesTheSystemUsesAreReserved(unittest.TestCase):
    def test_every_declared_account_and_group_is_refused(self):
        names = declared_accounts()
        # The reader reads: one name from each kind of place it looks in.
        self.assertLessEqual(
            {"wheel", "gdm", "chronicle", "nvidia-persistenced"}, names)
        self.assertEqual([], sorted(
            n for n in names if checks.validate_username(n) is None))

    def test_the_groups_no_recipe_declares_are_refused(self):
        # Made by the files systemd, libvirt and pcsc-lite ship themselves,
        # read from an installed system on 2026-12-22.
        for name in ("render", "sgx", "empower", "libvirt", "virtlogin",
                     "pcscd"):
            with self.subTest(name=name):
                self.assertIsNotNone(checks.validate_username(name))

    def test_an_ordinary_name_is_taken(self):
        for name in ("anna", "user", "j_smith", "group9"):
            self.assertIsNone(checks.validate_username(name))


if __name__ == "__main__":
    unittest.main()
