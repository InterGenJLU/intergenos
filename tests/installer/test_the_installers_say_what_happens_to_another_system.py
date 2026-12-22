# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Neither installer promises a boot menu entry for Windows or another Linux.

Both offered to find other systems and add them to the boot menu, on by
default, and no entry ever appeared: os-prober opens a partition only through
grub-mount, and the grub package ships none. Until it does, both say what
happens instead, in one sentence they share: the other system is not in this
menu, and it is started from the firmware's own. The choice itself is unchanged.

The real graphical pages are read in
installer/tests/test_gui_pages_say_what_happens_to_another_system.py.
"""

import re
import unittest
from pathlib import Path
from unittest.mock import patch

from installer.backend.bootloader import OTHER_SYSTEMS_NOT_ADDED
from installer.frontend import tui

REPO = Path(__file__).resolve().parents[2]
PROMISE = re.compile(
    r"add boot menu entries|keep\w* (?:dual-boot|Windows)|will scan for Windows"
    r"|/ GRUB boot menu", re.I)


def questions():
    """Every question prompt_install_io asks, by title, on one line each."""
    seen = {}

    def dialog(*args):
        title = args[args.index("--title") + 1]
        kind = next(a for a in args
                    if a in ("--yesno", "--inputbox", "--passwordbox", "--msgbox"))
        seen[title] = " ".join(args[args.index(kind) + 1].split())
        if title.startswith("Full-disk encryption"):
            return 1, None
        return 0, {"--inputbox": "/dev/sda" if title == "Target disk" else "anna",
                   "--passwordbox": "a-Password-1"}.get(kind, "")

    with patch.object(tui, "_dialog", dialog), \
            patch.object(tui.disks, "detect_disks", return_value=[]), \
            patch.object(tui.disks, "is_efi", return_value=True), \
            patch.object(tui.mok, "export_enrolled_certificates",
                         return_value=[]), \
            patch.object(tui.bootloader, "has_other_os_boot_entries",
                         return_value=True), \
            patch.object(tui.netprobe, "active_wifi_names", return_value=[]), \
            patch("installer.backend.secureboot.is_secure_boot_enabled",
                  return_value=True):
        chosen = tui.prompt_install_io()
    return seen, chosen


class TestTheInstallersSayWhatHappens(unittest.TestCase):
    def test_the_text_installer(self):
        seen, chosen = questions()
        # First, because the box shows about six lines before it scrolls.
        self.assertTrue(seen["Dual-boot detection"].startswith(
            OTHER_SYSTEMS_NOT_ADDED), seen["Dual-boot detection"])
        self.assertIn("firmware boot menu", seen["Default boot target"])
        for title, text in seen.items():
            with self.subTest(title=title):
                self.assertNotRegex(text, PROMISE)
        # The choice is the one it was.
        self.assertIs(True, chosen["detect_other_oses"])

    def test_the_graphical_installer(self):
        for name in ("disk.py", "confirm.py"):
            source = (REPO / "installer/frontend/gui/screens" / name).read_text()
            text = " ".join(re.sub(r'"\s*\n\s*f?"', "", source).split())
            with self.subTest(page=name):
                self.assertIn("OTHER_SYSTEMS_NOT_ADDED", text)
                self.assertNotRegex(text, PROMISE)

    def test_the_sentence_is_true_while_grub_ships_no_grub_mount(self):
        for name in ("build.sh", "package.yml"):
            self.assertNotIn(
                "grub-mount",
                (REPO / "packages/core/grub" / name).read_text(),
                "grub ships grub-mount now, so os-prober can open another "
                "system's partition: read the menu it makes, and change "
                "OTHER_SYSTEMS_NOT_ADDED if the entry is there")


if __name__ == "__main__":
    unittest.main()
