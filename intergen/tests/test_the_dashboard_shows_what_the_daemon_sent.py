# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The Operations dashboard draws what the daemon sent, read by type.

The dashboard read the daemon's values by truthiness, so a legitimate 0, a
false or an absent field became a definite state: the default tier OBSERVE,
sent as 0, drew as tier 2 with PROPOSE lit and three tiers titled Unlocked; a
report from a server with no governance engine (no tier fields at all) drew
PROPOSE and the alarm "HASH MISMATCH — TAMPER DETECTED", with the tab's dot
red; an absent cooldown count drew "All categories clear"; a route latency of
0, or none, was charted and shown as 4; a health check with an empty status
drew green.

Each value is now read by its type. An absent governance field draws the
not-available state the chat page already uses for the tier, in its words;
the alarm is drawn only for a mismatch the daemon states. The cases run the
shipped dashboard.js whole under node (web_page_harness.js).
"""

from __future__ import annotations

import shutil
import unittest

from intergen.tests.web_page_harness import DASHBOARD_JS, NEEDS_NODE, run_page

NOT_AVAILABLE = "not available: no governance engine is running"
TIERS = ["OBSERVE", "ADJUST", "PROPOSE", "ARCHITECT", "OWNER"]
DOT = '.tab-btn[data-tab="governance"]'


def _report(**fields) -> dict:
    """A governance_report as web_server._build_governance_report sends it:
    with an engine every field; with none only the type and the time."""
    return {"type": "governance_report", "timestamp": "2026-11-18T13:00:00-0600",
            **fields}


def _engine(tier: int, hash_verified: bool = True, **more) -> dict:
    return _report(autonomy_tier=tier, autonomy_tier_name=TIERS[tier],
                   hash_verified=hash_verified, hash_path="governance.py",
                   active_cooldowns=more.pop("active_cooldowns", 0),
                   commandments=[], **more)


def _dashboard(*frames, inspect=(), fetch=None) -> dict:
    """The page opened, the frames delivered, then the elements inspected. The
    page fetches its metrics on open: with no body named, each fetch is
    refused, as a page whose metrics are not served yet sees it."""
    steps = [{"open": True}] + [{"server": f} for f in frames]
    steps += [{"wait": 20}] + [{"inspect": sel} for sel in inspect]
    record = run_page(steps, script=DASHBOARD_JS, by_id=True,
                      fetch=fetch if fetch is not None else {},
                      computed_style={"--accent": "#0099ff"})
    return {i["selector"]: i for i in record["inspected"]}


def _segments(seen: dict) -> list:
    """(name, classes, checked) for each segment of the tier bar."""
    out = []
    for child in seen["#tier-bar"]["children"]:
        name = next((t for t in TIERS if f">{t}<" in child["html"]), "?")
        out.append((name, set(child["classes"].split()), "✓" in child["html"]))
    return out


@unittest.skipUnless(shutil.which("node"), NEEDS_NODE)
class TheTierIsReadByType(unittest.TestCase):

    def test_the_default_tier_observe_draws_as_observe(self):
        seen = _dashboard(_engine(0), inspect=["#tier-display", "#tier-bar"])
        self.assertIn("(0/4)", seen["#tier-display"]["html"])
        segs = _segments(seen)
        self.assertEqual([n for n, c, _ in segs if "active" in c], ["OBSERVE"],
                         f"tier 0 drew another tier active: {segs!r}")
        self.assertEqual([n for n, c, _ in segs if "unlocked" in c], [],
                         f"tier 0 drew tiers above it unlocked: {segs!r}")
        self.assertEqual([n for n, _, ch in segs if ch], ["OBSERVE"])

    def test_no_governance_engine_draws_the_tier_as_not_available(self):
        seen = _dashboard(_report(), inspect=["#tier-display", "#tier-bar"])
        display = seen["#tier-display"]["html"] + seen["#tier-display"]["text"]
        self.assertIn(NOT_AVAILABLE, display)
        self.assertNotIn("PROPOSE", display)
        for name, classes, checked in _segments(seen):
            self.assertFalse(classes & {"active", "unlocked"} or checked,
                             f"{name} was drawn as a state with no engine: {classes}")

    def test_control_tier_owner_draws_as_owner(self):
        seen = _dashboard(_engine(4), inspect=["#tier-display", "#tier-bar"])
        self.assertIn("(4/4)", seen["#tier-display"]["html"])
        segs = _segments(seen)
        self.assertEqual([n for n, c, _ in segs if "active" in c], ["OWNER"])
        self.assertEqual(sum(1 for _, _, ch in segs if ch), 5)


@unittest.skipUnless(shutil.which("node"), NEEDS_NODE)
class TheAlarmIsOnlyForAStatedMismatch(unittest.TestCase):

    def test_no_governance_engine_is_not_an_alarm(self):
        # The hash line is drawn in its own words and with no style class:
        # neither VERIFIED nor the alarm, in its words or its colour.
        seen = _dashboard(_report(), inspect=["#hash-status"])
        status = seen["#hash-status"]
        self.assertEqual(status["text"], f"The hash check is {NOT_AVAILABLE}.")
        self.assertNotIn("VERIFIED", status["text"])
        self.assertNotIn("TAMPER", status["text"])
        self.assertEqual(status["classes"].split(), [],
                         f"the no-engine hash line took a state's style: {status['classes']!r}")

    def test_no_governance_in_the_status_gives_the_dot_no_colour(self):
        seen = _dashboard({"type": "system_status", "health": {}}, inspect=[DOT])
        classes = seen[DOT]["inner"][".tab-dot"]["classes"].split()
        self.assertEqual(classes, ["tab-dot"], f"the dot took a colour with no engine: {classes!r}")

    def test_control_a_stated_mismatch_is_the_alarm(self):
        seen = _dashboard(_engine(0, hash_verified=False),
                          {"type": "system_status", "health": {},
                           "governance": {"hash_verified": False}},
                          inspect=["#hash-status", DOT])
        self.assertIn("TAMPER DETECTED", seen["#hash-status"]["text"])
        self.assertIn("tampered", seen["#hash-status"]["classes"])
        self.assertIn("red", seen[DOT]["inner"][".tab-dot"]["classes"].split())

    def test_control_a_verified_hash_is_verified(self):
        seen = _dashboard(_engine(0),
                          {"type": "system_status", "health": {},
                           "governance": {"hash_verified": True}},
                          inspect=["#hash-status", DOT])
        self.assertIn("VERIFIED", seen["#hash-status"]["text"])
        self.assertIn("green", seen[DOT]["inner"][".tab-dot"]["classes"].split())


@unittest.skipUnless(shutil.which("node"), NEEDS_NODE)
class TheCountsAreReadByType(unittest.TestCase):

    def test_no_governance_engine_does_not_say_all_clear(self):
        seen = _dashboard(_report(), inspect=["#cooldown-list"])
        html = seen["#cooldown-list"]["html"]
        self.assertNotIn("All categories clear", html)
        self.assertIn(NOT_AVAILABLE, html)

    def test_a_present_count_other_than_0_is_not_drawn_as_not_available(self):
        # Only an absent count means no engine.
        for count in (2, "2"):
            with self.subTest(count=count):
                seen = _dashboard(_engine(0, active_cooldowns=count), inspect=["#cooldown-list"])
                html = seen["#cooldown-list"]["html"]
                self.assertNotIn(NOT_AVAILABLE, html)
                self.assertNotIn("All categories clear", html)

    def test_control_no_cooldowns_says_all_clear(self):
        seen = _dashboard(_engine(0, active_cooldowns=0), inspect=["#cooldown-list"])
        self.assertIn("All categories clear", seen["#cooldown-list"]["html"])

    def test_a_latency_of_0_and_an_absent_one_are_not_drawn_as_4(self):
        perf = {"latency": {"keyword_ms": 0, "cache_ms": 12.5},
                "counts": {"keyword": 3, "cache": 1}}
        seen = _dashboard(inspect=["#latency-chart"],
                          fetch={"/api/metrics/performance": perf,
                                 "/api/metrics/usage": {}})
        rows = seen["#latency-chart"]["html"].split('class="bar-row"')[1:]
        self.assertEqual(len(rows), 5)
        by_label = {r.split('class="bar-label">')[1].split("<")[0]: r for r in rows}
        self.assertIn("0.0ms", by_label["keyword"])
        self.assertIn("12.5ms", by_label["cache"])
        for label in ("semantic", "llm_tools", "llm_freeform"):
            self.assertNotIn("4.0ms", by_label[label])
            self.assertIn("not available", by_label[label])

    def test_an_empty_check_status_is_not_drawn_green(self):
        health = {"type": "health_report", "layers": [
            {"name": "Layer", "checks": [{"name": "check", "status": "", "summary": "s"},
                                         {"name": "control", "status": "green", "summary": "s"}]}]}
        seen = _dashboard(health, inspect=["#health-report"])
        html = seen["#health-report"]["html"]
        dots = [part.split('"')[0].split() for part in html.split('class="health-dot')[1:]]
        self.assertEqual(len(dots), 2)
        self.assertEqual(dots[0], [], f"an empty status drew a colour: {dots[0]}")
        self.assertEqual(dots[1], ["green"])


if __name__ == "__main__":
    unittest.main()
