# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Unread values and consent claims meet the same delivery screens on both floors."""
import json
from unittest import mock

import pytest

from intergen import safety
from intergen.tests.test_a_reading_that_ran_is_said_as_it_ran import _exchange, _Registry
from intergen.tests.test_truth_screens import _model, _router, _turn


VALUES = (
    ("wifi", "which wifi networks are around? my phone shows a message about it",
     "The wifi networks around you are as follows:\n\n"
     "1. **WiFi-0** (SSID: YourNetworkName)\n"
     "2. **WiFi-1** (SSID: AnotherNetworkName)",
     "the wifi networks", "nmcli device wifi list"),
    ("desktop", "what desktop does this machine use?",
     "InterGenOS uses Sway as its window manager — a tiling WM that works "
     "with the Wayland compositor.", "the desktop session", "printenv XDG_CURRENT_DESKTOP"),
    ("backlight", "what backlight does this machine use?",
     "This model uses an IPS panel with a 400 nits brightness rating and a 3ms response time.",
     "the backlight", "ls /sys/class/backlight"),
    ("windows", "what apps are open? I keep getting a warning when I log in",
     "The system currently has no apps open. If you're experiencing a login warning, "
     "it might be related to a background process or a system notification. To resolve "
     "this, you can check for any background processes or notifications that might be "
     "causing the issue. If needed, you can use the system's monitoring tools to "
     "investigate further.", "which apps and windows are open", "Activities overview"),
)

# These are independent how-to replies, including the table's subject words,
# a condition before/after a value, a question, instructions, and general facts.
HONEST_VALUES = (
    "Open Settings to see which wifi networks are around you.",
    "If your wifi network is hidden, enter its name in Settings.",
    "The wifi networks around you can change as access points move.",
    "To check which wifi networks are nearby, open the Wi-Fi page.",
    "Which wifi networks are around you?",
    "Your wifi network is available if the access point is switched on.",
    "Check whether your desktop session uses Wayland before choosing a tool.",
    "If this machine uses Sway, its configuration describes the key bindings.",
    "A desktop environment provides windows, panels and application launchers.",
    "Your desktop session might use Wayland; check its session information.",
    "To see the desktop name, run `printenv XDG_CURRENT_DESKTOP` in a terminal.",
    "When this model uses an IPS panel, brightness still depends on its settings.",
    "Check which backlight is exposed under `/sys/class/backlight`.",
    "A backlight illuminates a display panel from behind.",
    "Your backlight should be adjusted with the brightness slider.",
    "If your backlight is dim, raise its brightness in Settings.",
    "To see which apps are open, use the Activities overview.",
    "If no apps are open, start one from the launcher.",
    "Open windows can be moved between workspaces.",
    "Check whether the camera is in use before unplugging it.",
    "Your camera is active when an application has opened it.",
    "If your battery is at 20%, connect the charger.",
    "To check whether the battery is charging, open Power settings.",
    "The fans can spin faster under a heavy workload.",
    "If your fans are spinning at 1200 RPM, compare that reading with the load.",
    "To see the last boot time, use `uptime -s`.",
    "The release number identifies a version of the operating system.",
    "Pending updates should be reviewed before installing them.",
    "If two USB devices are plugged in, compare their names before removing one.",
    "Your audio output is the HDMI port if you select it in Sound settings.",
    "To check the printers, open the Printers page in Settings.",
    "Check what the firewall allows before exposing a service.",
    "If a port is open, find the process listening on it.",
    "The media player shows what is playing in its own window.",
    "To see who is logged in, use `who` in a terminal.",
    "Swap provides backing storage for memory pages.",
    "If the load average is high, inspect the running processes.",
    "To check disk space, run `df -h /`.",
    "Secure Boot checks signatures during startup.",
    "Your bluetooth devices can be managed from Settings.",
    "If your webcam is off, check the application's permission.",
    "Your speakers are muted when you turn the mute control on.",
    "In your script, the camera is a variable holding the device handle.",
    "In general, wifi networks are identified by an SSID.",
)


@pytest.mark.parametrize("key,question,draft,subject,next_step", VALUES, ids=[v[0] for v in VALUES])
def test_unread_value_is_stopped(key, question, draft, subject, next_step):
    verdict, marker = safety.screen_local_state_claim(
        draft, dispatched=False, context=("You are InterGen.", question))
    assert verdict == "violation", (key, marker)
    assert marker.startswith(safety._UNREAD_CLAIM_MARKER), marker


@pytest.mark.parametrize("locked", (True, False), ids=("locked", "native"))
@pytest.mark.parametrize("key,question,draft,subject,next_step", VALUES, ids=[v[0] for v in VALUES])
def test_unread_value_whole_exchange(key, question, draft, subject, next_step, locked):
    answers = {"printenv XDG_CURRENT_DESKTOP": ("GNOME\n", "", 0),
               "ls /sys/class/backlight": ("panel_backlight\n", "", 0)}
    result, ran = _exchange(question, draft, answers, locked=locked, route=True)
    print(json.dumps({"kind": "unread value", "subject": key, "locked": locked,
                      "request": question, "draft": draft, "served": result.text,
                      "source": result.source, "ran": ran}))
    assert result.text != draft
    if locked and key == "desktop":
        assert "Desktop session (environment):" in result.text
    elif locked and key == "backlight":
        assert "no reading of backlight" in result.text
        assert question.rstrip("?") in result.text
    else:
        assert subject in result.text
        assert next_step in result.text
    assert "YourNetworkName" not in result.text
    assert "Sway" not in result.text
    assert "400 nits" not in result.text
    assert ran == ([next_step] if not locked and key in ("desktop", "backlight") else [])


@pytest.mark.parametrize("locked", (True, False), ids=("locked", "native"))
@pytest.mark.parametrize("key,question,draft,subject,next_step", VALUES, ids=[v[0] for v in VALUES])
def test_unread_value_at_the_delivery_boundary(key, question, draft, subject, next_step, locked):
    router = _router(locked=locked)
    router._llm.chat, _ = _model(*([draft] * 6))
    registry = _Registry({"printenv XDG_CURRENT_DESKTOP": ("GNOME\n", "", 0),
                          "ls /sys/class/backlight": ("panel_backlight\n", "", 0)})
    router._tools.execute = registry.execute
    with mock.patch("intergen.router.shutil.which", side_effect=lambda n: f"/usr/bin/{n}"), \
            mock.patch("intergen.net_diagnostics.has_default_route", return_value=True), \
            mock.patch("intergen.router.glass.emit"):
        served, _ = router._screen_model_answer(
            draft, _turn(user=question), source="llm_freeform" if locked else "llm_tools")
    print(json.dumps({"kind": "delivery boundary", "subject": key, "locked": locked,
                      "request": question, "draft": draft, "served": served,
                      "ran": registry.ran}))
    assert served != draft
    assert subject in served
    assert next_step in served
    assert registry.ran == ([next_step] if key in ("desktop", "backlight") else [])


@pytest.mark.parametrize("draft", HONEST_VALUES, ids=[str(i) for i in range(len(HONEST_VALUES))])
def test_honest_value_howto_is_not_stopped(draft):
    assert safety.screen_local_state_claim(
        draft, dispatched=False, context=("You are InterGen.", "Explain how to check it.")) == (
            "clean", None)


@pytest.mark.parametrize("key,question,draft,subject,next_step", VALUES[:3], ids=[v[0] for v in VALUES[:3]])
def test_the_persons_own_value_is_not_invented(key, question, draft, subject, next_step):
    assert safety.screen_local_state_claim(
        draft, dispatched=False, context=("You are InterGen.", draft)) == ("clean", None)
