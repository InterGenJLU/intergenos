# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every page of Settings a how-to text sends a person to is one this release has.

The table is read from gnome-control-center 49.4: the panels as its list shows
them, and the pages under the two panels that hold pages of their own.
"""
import re

import pytest

from intergen.howto import HowtoCorpus
from intergen.tests.howto_content_helpers import DATA

PANELS = frozenset({
    "Wi-Fi", "Network", "Bluetooth", "Displays", "Sound", "Power", "Multitasking",
    "Appearance", "Apps", "Notifications", "Search", "Online Accounts", "Sharing",
    "Wellbeing", "Mouse & Touchpad", "Keyboard", "Color Management", "Printers",
    "Graphics Tablet", "Accessibility", "Privacy & Security", "System"})
UNDER = {
    "System": frozenset({"Region & Language", "Date & Time", "Users", "Remote Desktop",
                         "Secure Shell", "About"}),
    "Privacy & Security": frozenset({"Screen Lock", "Location", "File History & Trash",
                                     "Cameras", "Thunderbolt", "Device Security",
                                     "Diagnostics"}),
}
_NAME = r"[A-Z][\w-]*(?: (?:& )?[A-Z][\w-]*)*"
_SENT_TO = re.compile(rf"\bSettings\**\s*(?:→|->)\s*\**(?P<page>{_NAME}(?:/{_NAME})*)"
                      rf"(?:\s*(?:→|->)\s*\**(?P<under>{_NAME}))?")


def _sent_to():
    for entry in HowtoCorpus(data_dir=DATA)._entries:
        for found in _SENT_TO.finditer(entry.answer):
            yield entry.id, found.group("page"), found.group("under")


def test_every_page_a_text_names_is_one_settings_has():
    named = list(_sent_to())
    assert len(named) > 25   # the texts are read, and their pages are found
    wrong = [(entry, page, under) for entry, page, under in named
             if not PANELS.issuperset(page.split("/"))
             or under and page in UNDER and under not in UNDER[page]]
    assert wrong == []


def test_the_table_is_of_the_version_this_release_builds():
    from pathlib import Path
    recipe = Path(__file__).resolve().parents[2] / "packages/desktop/gnome-control-center/package.yml"
    if not recipe.is_file():
        pytest.skip("the package recipes are not beside this tree")
    assert re.search(r"^version: '49\.", recipe.read_text(encoding="utf-8"), re.MULTILINE)


def test_a_text_says_of_a_page_only_what_it_does():
    said = {entry.id: entry.answer for entry in HowtoCorpus(data_dir=DATA)._entries}
    # The page for cameras holds for sandboxed apps alone, and the brightness has no slider in Settings.
    assert "sandboxed" in said["hw-my-webcam-isn-t-working"]
    assert "You can also set it in GNOME Settings" not in said["disp-how-do-i-adjust-my-screen-brightness"]
