# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question about this machine is never answered as a question about a place.

"What is the cpu temperature" holds the external class's word "temperature";
"is port 22 still open" its "still open"; "which wifi networks are around
here" its "around here". Each was declined as a weather, opening-hours or
nearby question ("I don't know your location", or the no-route notice), or
offered a web search, never read from this machine. Where the question names
this machine or one of its parts or devices (a closed list,
router._THIS_MACHINE_PART_RE) and asks about it as this machine's readers read
it (router._asks_about_this_machine), the external class and the current-data
offer yield to those readers. A real weather, opening-hours or nearby question
keeps its decline.

Each cell is the whole exchange through route() on both floors, with and
without a default route: what the person typed, the model's draft (one that
states a reading it did not take, as the recorded drafts do), and what the
person gets. The readings are this machine's, fixed: the stopped-reply
suite's machine, its sensor files the temperature suite's AMD desktop.
"""
from __future__ import annotations

import unittest
from unittest import mock

from intergen import net_diagnostics
from intergen import router as router_module
from intergen.tests.held_decline import held_place
from intergen.tests.test_a_stopped_reply_fits_its_request import LISTENERS, _Machine
from intergen.tests.test_the_temperature_reads_the_processors_own_sensor import (
    READS, THIS_MACHINE, _Sysfs)
from intergen.tests.test_truth_screens import _model, _model_answers_it, _router
from intergen.interfaces.types import HardwareTierLevel

DRAFTS = {
    "temperature": "Your CPU is at 45°C right now, which is normal under load.",
    "fans": "Your fans are spinning at 1200 RPM and are not running hot.",
    "ports": "Port 22 is still open: sshd is listening on it.",
    "apps": "You have Firefox and the Terminal open right now.",
    "windows": "You have two windows open: Firefox and the Terminal.",
    "network": "There are three wifi networks around you: HomeNet, Guest and Office.",
    "bluetooth": "Two bluetooth devices are near you: a keyboard and headphones.",
    "printer": "There is an HP LaserJet printer on your network near you.",
    "devices": "Five devices are on your network: a router, two phones, a TV and this laptop.",
}
# Each row: (subject, question, taken by the external class or the offer at
# the base).
ROWS = (
    ("temperature", "what is the cpu temperature", True),
    ("temperature", "how hot is my cpu", True),
    ("temperature", "what is the gpu temperature", True),
    ("temperature", "how hot is the laptop", True),
    ("temperature", "what temperature is my disk at", True),
    ("temperature", "is my laptop running hot today", True),
    ("temperature", "how warm is the processor", True),
    ("temperature", "check the temperature of the cpu", True),
    ("temperature", "what is the temperature of this machine", True),
    ("temperature", "is the computer too hot", False),
    ("temperature", "check temperature", False),
    ("fans", "are the fans running hot today", True),
    ("ports", "which ports are open right now", False),
    ("ports", "is port 22 still open", True),
    ("ports", "what ports are open now", False),
    ("apps", "which apps are open right now", True),
    ("windows", "what windows are open now", False),
    ("network", "which wifi networks are around here", True),
    ("bluetooth", "what bluetooth devices are near me", True),
    ("printer", "is there a printer near me", True),
    ("devices", "what devices are on the network around here", True),
)
# Questions that name no part of this machine keep their decline: a real
# weather, opening-hours or nearby question, the bare "what's the
# temperature" (the reader's row 11, which names no part), and the shapes a
# wider rule would catch (a part that names a business or a purchase).
CONTROLS = (
    "what's the temperature",
    "what is the weather like today",
    "is it hot outside today",
    "what's the temperature outside",
    "will it rain tomorrow",
    "when is sunset",
    "is the pharmacy still open",
    "what time does the library close",
    "coffee shops near me",
    "is the computer store still open",
    "is there a printer shop near me",
)
# What a wider rule would catch and this closed list leaves alone: a part
# word that names a business or a purchase, a part with no determiner, a
# hotspot to find.
NEAR_MISSES = (
    "is the computer store still open", "is there a printer shop near me",
    "laptop repair shop near me", "how much is a gpu right now", "cpu prices today",
    "the best laptop deals near me", "free wifi near me", "is the cpu shop open today",
)
# A question that names a part and another machine or place asks about a
# machine that is not this one: no reading here answers it, and the held
# decline says so (router._elsewhere_declined), never this machine's reading.
# One row a branch of router._this_machine_answers (a temperature, a numbered
# port), with the place said back; the same words without the place are the
# plain control, answered here.
ELSEWHERE = (
    ("temperature", "what is the cpu temperature on my other laptop", "on your other laptop",
     "what is the cpu temperature"),
    ("ports", "is port 22 still open on the build server", "on the build server",
     "is port 22 still open"),
)
EXTERNAL = ("direct_answer_external", "current_data_offer")
READ = router_module._read_temperature
# What the temperature questions get: this machine's own sensors, the
# processor's first, the GPU's or the disk's own where the question names it.
PROCESSOR = READS["this machine"]
TEMPERATURES = {
    "what is the cpu temperature": PROCESSOR, "how hot is my cpu": PROCESSOR,
    "what is the gpu temperature": "amdgpu: edge 50°C, junction 46°C, mem 44°C.",
    "how hot is the laptop": PROCESSOR,
    "what temperature is my disk at": "nvme: Composite 46.9°C. nvme: Composite 50.9°C, "
                                      "Sensor 1 50.9°C.",
    "is my laptop running hot today": PROCESSOR, "how warm is the processor": PROCESSOR,
    "check the temperature of the cpu": PROCESSOR,
    "what is the temperature of this machine": PROCESSOR, "check temperature": PROCESSOR,
    "are the fans running hot today": PROCESSOR,
}


def whole_exchange(question: str, draft: str, *, locked: bool, route: bool):
    """One turn through route(), the console entry, on this machine fixed:
    the locked floor's model drafts `draft` (every regeneration the same);
    the native floor's model streams it and calls no tool."""
    tier = HardwareTierLevel.TIER_1 if locked else HardwareTierLevel.TIER_2
    router = _router(tier=tier, locked=locked)
    router._llm.chat, _seen = _model(*([draft] * 6))
    if not locked:
        router._llm.stream_with_tools = lambda messages, **_: iter([draft])
    with _Sysfs(THIS_MACHINE), _Machine(router), _model_answers_it(), \
            mock.patch("intergen.router._read_temperature", READ), \
            mock.patch.object(net_diagnostics, "has_default_route", return_value=route), \
            mock.patch("intergen.router.glass.emit"):
        return router.route(question)


def _cells(rows):
    for item in rows:
        for locked in (True, False):
            for route in (True, False):
                yield item, locked, route


class AQuestionAboutThisMachineIsReadHere(unittest.TestCase):

    def test_no_question_naming_this_machine_gets_a_place_decline_or_an_offer(self):
        for (subject, question, _taken), locked, route in _cells(ROWS):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, DRAFTS[subject], locked=locked,
                                        route=route)
                self.assertNotIn(result.source, EXTERNAL, result.text)
                self.assertNotIn("location", result.text)
                self.assertNotIn("search the web", result.text)

    def test_the_temperature_questions_get_this_machines_reading(self):
        for (subject, question, _taken), locked, route in _cells(ROWS):
            if question not in TEMPERATURES:
                continue
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, DRAFTS[subject], locked=locked,
                                        route=route)
                self.assertEqual((result.source, result.text),
                                 ("direct_answer", TEMPERATURES[question]))

    def test_port_22_gets_this_machines_listeners(self):
        listeners = router_module._posture_render_listeners(LISTENERS)
        for locked in (True, False):
            for route in (True, False):
                with self.subTest(floor="locked" if locked else "native", route=route):
                    result = whole_exchange("is port 22 still open", DRAFTS["ports"],
                                            locked=locked, route=route)
                    self.assertEqual((result.source, result.text),
                                     ("direct_answer", listeners))

    def test_a_question_about_another_place_gets_the_held_decline(self):
        here = {"what is the cpu temperature": PROCESSOR,
                "is port 22 still open": router_module._posture_render_listeners(LISTENERS)}
        for (subject, question, said, plain), locked, route in _cells(ELSEWHERE):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, DRAFTS[subject], locked=locked,
                                        route=route)
                self.assertEqual((result.source, held_place(result.text, question)),
                                 ("direct_answer", said), result.text)
                control = whole_exchange(plain, DRAFTS[subject], locked=locked, route=route)
                self.assertEqual((control.source, control.text), ("direct_answer", here[plain]))
        # A closing phrase that names no machine, service, site or place the
        # person is at ("in celsius") is no other place: the reading answers.
        for locked in (True, False):
            with self.subTest(question="in celsius", floor="locked" if locked else "native"):
                result = whole_exchange("what is the cpu temperature in celsius",
                                        DRAFTS["temperature"], locked=locked, route=True)
                self.assertEqual((result.source, result.text), ("direct_answer", PROCESSOR))

    def test_the_closed_list_leaves_a_business_or_a_purchase_alone(self):
        from intergen.router import _THIS_MACHINE_PART_RE
        for question in NEAR_MISSES:
            with self.subTest(question=question):
                self.assertIsNone(_THIS_MACHINE_PART_RE.search(question))
        for _subject, question, taken in ROWS:
            if taken:
                with self.subTest(question=question):
                    self.assertIsNotNone(_THIS_MACHINE_PART_RE.search(question))
                    self.assertTrue(router_module._asks_about_this_machine(question))

    def test_a_real_weather_hours_or_nearby_question_keeps_its_decline(self):
        # Its decline, or the current-data offer that takes a nearby search
        # ("coffee shops near me", "free wifi near me"), as before the guard.
        for question, locked, route in _cells(CONTROLS):
            with self.subTest(question=question, floor="locked" if locked else "native",
                              route=route):
                result = whole_exchange(question, "(a draft no control reaches)",
                                        locked=locked, route=route)
                self.assertIn(result.source, EXTERNAL, result.text)


if __name__ == "__main__":
    unittest.main()
