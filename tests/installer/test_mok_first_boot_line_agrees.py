# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The installer says ONE thing about when the blue key screen asks.

WHY THIS EXISTS. Every screen said that with Secure Boot off the enrollment
stays queued until Secure Boot is turned back on. It does not. The shim this
system ships opens its key screen (MokManager) at the first start that finds an
enrollment request, with Secure Boot on or off, counts down from ten and drops
the request when no key is pressed. A person who let the screen pass because it
could wait found out at "Verification failed", after turning Secure Boot on.
Measured 2026-12-24 with the shipped shim 16.1 in virtual machines; a unit test
cannot start a firmware, so what is held here is the words.

WHAT THIS MEASURES. installer.backend.mok_guidance.mok_first_boot_line holds
the one wording in each Secure Boot state (on, off, unreadable), and the advice
to turn Secure Boot back on only where it is, or may be, off; the confirm
screen's queued line, the done screen's reminder, the GUI password page's
enrollment group and the text installer's prompt and closing lines are each
shown to carry that line for the state they read (the confirm screen and the
text installer's closing lines by their source text; the confirm screen's
rendering in installer/tests/test_forge_ux_pair_frontend.py); the text behind
it says that a missed screen stops the boot once Secure Boot is on; and no
source of the installer, comments included, tells the old story.
"""

import re
from pathlib import Path
from unittest import mock

from installer.backend import mok_guidance
from installer.backend.mok_guidance import mok_first_boot_line

ROOT = Path(__file__).resolve().parents[2]
STATES = (True, False, None)
WORDING = ("At the first start after the install a blue screen asks for the "
           "enrollment password, with Secure Boot on or off. Press a key within "
           "ten seconds; if it passes, the request is gone.")


def _says_that_it_waits(text):
    """The sentences that tie the question to Secure Boot, or that let it wait."""
    text = " ".join(text.lower().split())
    return [w for w in ("stays queued", "stay queued", "when you turn secure boot",
                        "first boot with secure boot on", "mokmanager will ask for it",
                        "secure boot is on, so mokmanager") if w in text]


def test_every_state_holds_the_one_wording():
    for sb in STATES:
        assert mok_first_boot_line(sb).endswith(WORDING), sb


def test_no_state_says_that_the_request_waits():
    for sb in STATES:
        assert _says_that_it_waits(mok_first_boot_line(sb)) == [], sb


def test_the_advice_to_turn_secure_boot_back_on_follows_the_state():
    on, off, unknown = (mok_first_boot_line(s) for s in STATES)
    assert on == WORDING
    assert off == ("Turn Secure Boot back on in your UEFI firmware setup at the "
                   "first reboot. " + WORDING)
    assert unknown == ("If Secure Boot is off, turn it back on in your UEFI "
                       "firmware setup at the first reboot. " + WORDING)


def test_a_missed_screen_stops_the_boot_once_secure_boot_is_on():
    """With Secure Boot off the start after a missed screen goes on as usual."""
    said = "the boot stops, once Secure Boot is on, at a 'Verification failed' menu"
    assert f"if you miss it, {said}" in mok_guidance.MOK_WINDOW_ADVISORY
    tui = (ROOT / "installer" / "frontend" / "tui.py").read_text()
    closing = " ".join(re.findall(r'_reporter\.detail\("([^"]*)"\)', tui))
    assert f"If you miss it, {said}: choose 'Enroll key from disk'" in closing


def test_no_source_of_the_installer_tells_of_a_request_that_waits():
    old = ("simply waits", "stays queued", "re-enable trigger", "sb-on reboot",
           "first secure-boot start", "shim never loads",
           "unless secure boot is re-enabled",
           "when you turn secure boot back on", "mokmanager will ask for it")
    found = []
    for path in sorted((ROOT / "installer").rglob("*")):
        if path.suffix not in (".py", ".sh") or "tests" in path.parts:
            continue
        words = re.sub(r'[\s#"]+', " ", path.read_text(encoding="utf-8")).lower()
        found += [f"{path.relative_to(ROOT)}: {w}" for w in old if w in words]
    assert found == []


def test_the_text_installer_prompt_carries_the_line_for_its_state():
    from installer.frontend import tui
    with mock.patch.object(tui, "firmware_ca_line", return_value=""):
        for sb in STATES:
            text = " ".join(tui._mok_prompt_text(sb).split())
            assert mok_first_boot_line(sb) in text, sb
            assert "re-enable Secure Boot" not in text, sb
            assert _says_that_it_waits(text) == [], sb


def test_the_text_installer_still_advises_secure_boot_off_then_back_on():
    from installer.frontend import tui
    with mock.patch.object(tui, "firmware_ca_line", return_value=""):
        on, off = (" ".join(tui._mok_prompt_text(sb).split()) for sb in (True, False))
    assert ("install with Secure Boot off and turn it back on at the first "
            "reboot") in on
    assert "This is the expected state to install in." in off
    assert ("Set a password now and the first start asks for it; turn Secure "
            "Boot back on at that first reboot.") in off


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
        assert _says_that_it_waits(text) == [], sb


def test_the_gui_password_page_carries_the_line_for_the_state_it_reads():
    from installer.frontend.gui.screens import user as user_screen
    with mock.patch.object(user_screen, "firmware_ca_line", return_value=""):
        for sb in STATES:
            text = " ".join(user_screen._mok_group_description(sb).split())
            assert mok_first_boot_line(sb) in text, sb
            assert "re-enable Secure Boot" not in text, sb
            assert _says_that_it_waits(text) == [], sb
    src = Path(user_screen.__file__).read_text()
    assert "mok_group.set_description(_mok_group_description(_secure_boot_state()))" in src


def test_the_confirm_screen_queued_line_reads_the_state_it_probed():
    src = (ROOT / "installer" / "frontend" / "gui" / "screens" / "confirm.py").read_text()
    assert '"Queued — " + mok_first_boot_line(state.secure_boot_enabled)' in src
    assert "MokManager will prompt at first boot" not in src
    assert mok_guidance.mok_first_boot_line is mok_first_boot_line
