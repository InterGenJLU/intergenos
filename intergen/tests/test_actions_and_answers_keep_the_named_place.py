# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A table never executes a local action for a request naming another place."""
from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere
from intergen.tests.held_decline import HELD, held_place


class PlaceActions(_Elsewhere):
    def test_an_action_elsewhere_builds_nothing_here(self):
        for action, tool in (("install nginx", "manage_packages"),
                             ("remove firefox", "manage_packages"),
                             ("upgrade my packages", "manage_packages"),
                             ("take a screenshot", "take_screenshot"),
                             ("open firefox", "open_application"),
                             ("kill firefox", "run_command")):
            for place in ("on that server", "at work", "at home", "on my other laptop"):
                with self.subTest(action=action, place=place):
                    question = action + " " + place
                    router = self._router()
                    self.assertIsNone(router._extract_arguments(tool, question))
                    result = (router._another_place_read(question, tool, "semantic")
                              if action == "upgrade my packages" else self._turn(router, question))
                    self.assertEqual(self.dispatched, [])
                    self.assertEqual(self.asked, [])
                    self.assertEqual(held_place(result.text, question),
                                     place.replace("my ", "your "), result.text)

    def test_a_platform_name_keeps_the_action(self):
        router = self._router()
        self.assertEqual(router._extract_arguments("manage_packages", "install firefox on linux"),
                         {"action": "install", "package": "firefox"})
        self._turn(router, "install firefox on linux")
        self.assertEqual(self.dispatched, [("manage_packages", {"action": "install", "package": "firefox"})])

    def test_a_read_is_identified_as_this_machines(self):
        result = self._asked_once("what's my hostname on that server?")
        self.assertEqual(result.text, "This is this machine's answer; I didn't look anywhere else: "
                         "This machine's hostname is box.")
        result = self._asked_once("what time is it on that server?")
        self.assertEqual(result.text,
                         "This is this machine's clock; I couldn't resolve 'that server' "
                         "in the time zone database: It's currently 2:50 PM CST.")

    def test_the_keyword_read_keeps_its_raw_output(self):
        router = self._router()
        result = router._another_place_read("what kernel am I running on that server?",
                                            "run_command", "keyword")
        self.assertIsNotNone(result)
        self.assertEqual(result.full_output, "6.18.0")

    def test_two_named_clocks_are_each_read(self):
        result = self._asked_once("what time is it in Paris and London?")
        self.assertEqual(self.asked, [])
        self.assertIn("Europe/Paris", result.text)
        self.assertIn("Europe/London", result.text)

    def test_file_search_keeps_the_requested_machine(self):
        result = self._asked_once("find the hidden files on that server")
        self.assertEqual(held_place(result.text, "find the hidden files on that server"),
                         "on that server", result.text)
        self.assertEqual(self.dispatched, [])
        self.assertEqual(self.asked, [])
        self._asked_once("find the hidden files in my home")
        self.assertTrue(any(tool == "run_command" and args.get("command", "").startswith("find ")
                            for tool, args in self.dispatched))
