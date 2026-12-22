# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The real disk page and confirm page say that another system is not added to
the boot menu.

Skipped, loudly, where the toolkit cannot start, as test_gui_user_page_builds.py
is; tests/installer/test_the_installers_say_what_happens_to_another_system.py
reads the same pages' text without it.
"""

import unittest
from unittest.mock import patch

try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk
    _TOOLKIT_READY = bool(Gtk.init_check())
    if _TOOLKIT_READY:
        Adw.init()
    _WHY = ""
except Exception as exc:  # noqa: BLE001 — any toolkit failure is a skip reason
    _TOOLKIT_READY = False
    _WHY = f"{type(exc).__name__}: {exc}"


@unittest.skipUnless(
    _TOOLKIT_READY,
    f"this machine cannot start GTK4/libadwaita, so the real pages cannot be "
    f"built here ({_WHY or 'Gtk.init_check() returned false'})")
class TestThePagesSayWhatHappens(unittest.TestCase):

    def test_the_disk_page(self):
        from installer.backend.bootloader import OTHER_SYSTEMS_NOT_ADDED
        from installer.frontend.gui.screens.disk import DiskPage
        page = DiskPage(None)
        self.assertIn(GLib.markup_escape_text(OTHER_SYSTEMS_NOT_ADDED),
                      page._dualboot_switch.get_subtitle())
        self.assertTrue(page._dualboot_switch.get_active())

    def test_the_confirm_page(self):
        from installer.backend.bootloader import OTHER_SYSTEMS_NOT_ADDED
        from installer.frontend.gui.screens import confirm
        from installer.frontend.gui.state import InstallerState
        page = confirm.ConfirmPage(None)
        with patch.object(confirm, "has_other_os_boot_entries",
                          return_value=False), \
                patch.object(confirm, "active_wifi_names", return_value=[]), \
                patch.object(confirm, "is_secure_boot_enabled",
                             return_value=False), \
                patch.object(confirm, "is_efi_firmware", return_value=True):
            page.on_load(InstallerState())
        self.assertIn(GLib.markup_escape_text(OTHER_SYSTEMS_NOT_ADDED),
                      page._dest_dualboot.get_subtitle())


if __name__ == "__main__":
    unittest.main()
