# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The installer says ONE thing about when MokManager asks for the password.

WHY THIS EXISTS. The confirm screen said "Queued — MokManager will prompt at
first boot." while the done screen said "Re-enable Secure Boot ... that is what
triggers MokManager", on the same install. The user guide states one of them:
MokManager is part of shim and runs only on a boot with Secure Boot on, so on
the supported install (Secure Boot off) it asks when Secure Boot is turned back
on, and until then the enrollment stays queued. On a machine installed with
Secure Boot already on, the done screen told the person to re-enable it.

WHAT THIS MEASURES. installer.backend.mok_guidance.mok_first_boot_line is the
one sentence, per Secure Boot state (on, off, unreadable); the guide's own
sentences it rests on are read from the guide; the confirm screen's queued
line, the done screen's reminder, the GUI password page's enrollment group and
the text installer's prompt and closing lines are each shown to carry that
sentence for the state they read (the confirm screen and the text installer's
closing lines by their source text; the confirm screen's rendering in
installer/tests/test_forge_ux_pair_frontend.py).
"""

from pathlib import Path
from unittest import mock

from installer.backend import mok_guidance
from installer.backend.mok_guidance import mok_first_boot_line

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs" / "users" / "secure-boot-and-mok.md"
STATES = (True, False, None)


def test_the_guide_still_says_what_the_line_rests_on():
    guide = " ".join(GUIDE.read_text().split())
    for said in ("Only with Secure Boot on does the firmware load shim, and "
                 "MokManager is part of shim.",
                 "**Turning Secure Boot back on is what triggers enrollment.**",
                 "the MokManager step never runs — the enrollment simply stays "
                 "queued, which is not a failure."):
        assert said in guide, said


def test_one_line_per_state_says_what_the_guide_says():
    on, off, unknown = (mok_first_boot_line(s) for s in STATES)
    assert "Secure Boot is on" in on and "first boot" in on
    assert "back on" not in on
    assert "turn Secure Boot back on" in off and "stays queued" in off
    assert "with Secure Boot on" in unknown and "if Secure Boot is off" in unknown
    assert len({on, off, unknown}) == 3


def test_the_text_installer_prompt_carries_the_line_for_its_state():
    from installer.frontend import tui
    with mock.patch.object(tui, "firmware_ca_line", return_value=""):
        for sb in STATES:
            text = " ".join(tui._mok_prompt_text(sb).split())
            assert mok_first_boot_line(sb) in text, sb
            assert "re-enable Secure Boot" not in text, sb


def test_the_text_installer_closing_lines_read_the_line_for_the_state():
    src = (ROOT / "installer" / "frontend" / "tui.py").read_text()
    assert "mok_first_boot_line(is_secure_boot_enabled())" in src
    assert "then re-enable Secure Boot" not in src


def test_the_done_screen_reminder_carries_the_line_for_its_state():
    from installer.tests.test_gui_done_rendered_string import _import_done_page
    done = _import_done_page()
    for sb in STATES:
        text = done._success_description(mok_reminder=True, sb_state=sb)
        assert mok_first_boot_line(sb) in text, sb


def test_the_gui_password_page_carries_the_line_for_the_state_it_reads():
    from installer.frontend.gui.screens import user as user_screen
    with mock.patch.object(user_screen, "firmware_ca_line", return_value=""):
        for sb in STATES:
            text = " ".join(user_screen._mok_group_description(sb).split())
            assert mok_first_boot_line(sb) in text, sb
            assert "re-enable Secure Boot" not in text, sb
    src = Path(user_screen.__file__).read_text()
    assert "mok_group.set_description(_mok_group_description(_secure_boot_state()))" in src


def test_the_confirm_screen_queued_line_reads_the_state_it_probed():
    src = (ROOT / "installer" / "frontend" / "gui" / "screens" / "confirm.py").read_text()
    assert '"Queued — " + mok_first_boot_line(state.secure_boot_enabled)' in src
    assert "MokManager will prompt at first boot" not in src
    assert mok_guidance.mok_first_boot_line is mok_first_boot_line
