# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every colour the dashboard gives a tab's dot is one its stylesheet draws.

THE DEFECT. dashboard.js gave the Health tab's dot the class yellow when the
daemon reported a last error, and dashboard.css styles a tab dot only as
green, amber or red, so a last error left that dot without a colour: the
same as a tab with nothing to say.

THE RULE PINNED HERE. Each colour a setTabDot call in the shipped
dashboard.js can pass, read from the call's text, has a .tab-dot rule of
that name in the shipped dashboard.css; an empty name is no colour at all.
"""

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"


def _colours_passed() -> dict:
    js = (WEB / "dashboard.js").read_text(encoding="utf-8")
    calls = re.findall(r"setTabDot\('(\w+)',\s*(.+?)\);", js)
    assert calls, "dashboard.js makes no setTabDot call"
    return {tab: set(re.findall(r"'(\w*)'", expr)) - {""} for tab, expr in calls}


def _colours_styled() -> set:
    css = (WEB / "dashboard.css").read_text(encoding="utf-8")
    styled = set(re.findall(r"\.tab-dot\.(\w+)\s*\{", css))
    assert styled, "dashboard.css styles no tab-dot colour"
    return styled


def test_every_tab_dot_colour_is_styled():
    styled = _colours_styled()
    unstyled = {tab: sorted(colours - styled)
                for tab, colours in _colours_passed().items() if colours - styled}
    assert unstyled == {}, (
        f"a tab dot is given a colour the stylesheet does not draw: {unstyled} "
        f"(styled: {sorted(styled)})")


def test_the_reader_sees_the_health_dot():
    assert "health" in _colours_passed()
