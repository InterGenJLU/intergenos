# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A place must belong to the whole question a local table answers."""
import tempfile
from pathlib import Path
from unittest import mock

from intergen import intents, router as router_module
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere


class PlaceQuestions(_Elsewhere):
    @mock.patch('intergen.intents._is_local_interface',
                side_effect=lambda name: name in {'wlan0', 'eth0', 'enp3s0'})
    def test_local_names_are_not_other_places(self, _interface):
        for place in ("on localhost", "on intergenos", "on linux", "in the terminal",
                      "in my downloads", "in my documents", "on wlan0", "on eth0",
                      "on enp3s0", "in the background", "in bash", "in gnome",
                      "on my sd card", "on my usb stick", "on my external", "on my lan",
                      "under systemd", "on your end", "on your side", "in your system",
                      "on my account"):
            with self.subTest(place=place):
                self.assertIsNone(intents.another_place_named("what's my hostname " + place + "?"))

    def test_knowledge_questions_are_not_answered_by_a_local_read(self):
        for question in ("what's the date of easter?", "what's the date of easter in greece?",
                         "what's the time of the kickoff in london?",
                         "what is the time complexity of quicksort?", "what's the time limit?",
                         "what is the date format?", "what's the time signature?",
                         "what is the ip address of google.com?",
                         "how much disk space does steam need on linux?",
                         "how much ram for a server?", "what time is it in Tokyo tomorrow?",
                         "what time is it in 24 hour format?", "what's the date in two weeks?"):
            with self.subTest(question=question):
                result = self._asked_once(question)
                self.assertEqual(self.dispatched, [], result.text)
                self.assertTrue(self.asked, result.text)

    def test_places_with_internal_prepositions_remain_whole(self):
        for place in ("the isle of man", "the united states of america"):
            with self.subTest(place=place):
                self.assertEqual(intents.another_place_named("what time is it in " + place + "?"),
                                 "in " + place)

    def test_leading_place_and_short_clock_questions(self):
        for question in ("in Tokyo, what time is it?", "time in Tokyo?", "Tokyo time?",
                         "what day of the week is it in Tokyo?",
                         "what's the current date and time in Tokyo?"):
            with self.subTest(question=question):
                result = self._asked_once(question)
                self.assertEqual(self.asked, [])
                self.assertIn("Asia/Tokyo", result.text)
                self.assertTrue(any("TZ=Asia/Tokyo" in a.get("command", "")
                                    for _, a in self.dispatched))

    def test_missing_zone_tables_are_retried(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with mock.patch.object(router_module, "_ZONEINFO_DIR", root):
                self.assertIsNone(router_module._zone_named("Tokyo"))
                (root / "Asia").mkdir()
                (root / "Asia/Tokyo").write_text("zone fixture")
                (root / "zone.tab").write_text("JP\t+3539+13944\tAsia/Tokyo\n")
                (root / "iso3166.tab").write_text("JP\tJapan\n")
                self.assertEqual(router_module._zone_named("Tokyo"), ("Asia/Tokyo", "Tokyo", 1))

    def test_an_article_does_not_turn_a_common_noun_into_a_city(self):
        result = self._asked_once("what time is it at the center?")
        self.assertFalse(any("TZ=" in a.get("command", "") for _, a in self.dispatched))
        self.assertTrue(result.text.startswith("This is this machine's clock;"))

    def test_a_combined_clock_with_no_known_zone_has_one_local_answer(self):
        result = self._asked_once("what's the current date and time in Nowhere?")
        self.assertEqual(result.text.count("This is this machine's clock;"), 1)
        self.assertIn("Tuesday, November 3, 2026", result.text)
        self.assertIn("2:50 PM CST", result.text)

    def test_a_format_or_device_part_is_not_the_plain_reading(self):
        for question in ("what time is it in military time?",
                         "what's today's date in ISO 8601?",
                         "how much free memory do I have in KB?",
                         "what time is it in french?",
                         "how much memory in my graphics card?"):
            with self.subTest(question=question):
                result = self._asked_once(question)
                self.assertEqual(self.dispatched, [], result.text)
                self.assertTrue(self.asked, result.text)

    def test_a_purpose_keeps_the_present_accountless_value(self):
        for question in ("how many cores do I have for compiling?",
                         "how much memory do I have for gaming?",
                         "what's my hostname for ssh?", "what's today's date for the log?",
                         "what time is it without a password?",
                         "what's my hostname without sudo?"):
            with self.subTest(question=question):
                result = self._asked_once(question)
                self.assertEqual(self.asked, [], result.text)
                self.assertTrue(result.text.startswith(("This is this machine's answer;",
                                                       "This is this machine's clock;")), result.text)
                self.assertTrue(self.dispatched, result.text)

    def test_an_unresolved_clock_names_the_place_and_the_clock_scope(self):
        result = self._asked_once("what time is it in the United States of America?")
        self.assertEqual(result.text,
                         "This is this machine's clock; I couldn't resolve 'the United States of America' "
                         "in the time zone database: It's currently 2:50 PM CST.")
        self.assertEqual(self.asked, [])
