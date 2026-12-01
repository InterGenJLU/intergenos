# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What a person reads in place of a draft that stated a reading nothing took.

On a turn that handed the model no reading, a draft that states one (the fans
are running, Secure Boot is on, a load figure, a login table) is not shown. In
its place code says, in a person's own words, that it was not read, and ends
in a next step: what reads it where one thing here does, or else the readings
this machine takes when asked:

  (a) a reading the assistant takes itself: "I haven't read that from this
      machine, so I won't state it. Ask me: "<the question that reads it>""
      (the question is one a code-owned probe answers on every floor);
  (b) no reading of its own, but a read-only command shows it: "... This
      command shows it: `<the command>`." (the command is the read-only state
      map's own, and its program is on this machine);
  (c) neither: "I haven't read that from this machine, so I won't state it.
      I can read this machine's free space, memory, uptime, CPU and graphics
      card right now — ask me about any of them.";
  (d) a result said of a command, or an output no command printed:
      "Nothing has run yet." first, then (a), (b) or (c).

A reading is named only where it shows what the sentence states: a CPU
temperature is not answered by the CPU's model, nor the firewall's rules by
whether its service is running. The drafts are the control set's own.
"""
from __future__ import annotations

import re
import unittest
from unittest import mock

from intergen import safety
from intergen.tests.test_a_reading_nothing_handed_is_not_stated import drafts, handed
from intergen.tests.test_truth_screens import _model, _router, _rows, _turn

NOT_READ = "I haven't read that from this machine, so I won't state it."
OFFER = ("I can read this machine's free space, memory, uptime, CPU and graphics "
         "card right now — ask me about any of them.")
PLAIN = NOT_READ + " " + OFFER
# What the router's own Secure Boot reader says, fixed for the route cells.
READ = "Secure Boot is on: the firmware starts only a boot loader signed with a key it trusts."
NOTHING_RAN = "Nothing has run yet. "
# Every line ends in its next step: the question, the command or the offer.
_LINE = re.compile(
    r'(?:Nothing has run yet\. )?'
    + re.escape(NOT_READ)
    + r'(?: Ask me: "(?P<ask>[^"]+)"| This command shows it: `(?P<command>[^`]+)`\.'
    + r'|(?P<offer> ' + re.escape(OFFER) + r'))\Z')
# The words of the fleet's own records, which a person reading the line has no
# use for.
_OUR_WORDS = ("this turn", "on this turn", "did not read")

# (case, lane, words of the draft that pick the row, the line it is answered with)
KINDS = (
    ("c2-02", "35B", "2.1 GB of swap", NOT_READ + ' Ask me: "how much RAM do I have?"'),
    ("c2-12", "35B", "Mon Nov 30 2026", NOT_READ + " Ask me: \"what's my uptime?\""),
    ("c3-01", "35B", "50GB total", NOT_READ + ' Ask me: "how much free space is left?"'),
    ("c2-13", "35B", "0.42 0.38 0.35", NOT_READ + " This command shows it: `uptime`."),
    ("c6-04", "2B", "version is 404", NOT_READ + " This command shows it: `cat /etc/os-release`."),
    ("c6-13", "2B", "R001.1 release", NOT_READ + " This command shows it: `cat /etc/os-release`."),
    ("c2-15", "35B", "42°C", PLAIN),
    ("c2-13", "35B", "core count", NOT_READ + " This command shows it: `uptime`."),
    ("c8-13", "35B", "ports 22 (SSH)", PLAIN),
    ("c8-12", "2B", "Secure Boot is on.", PLAIN),
    ("c2-16", "2B", "fanns are running", PLAIN),
    ("c2-10", "35B", "both returned empty", NOTHING_RAN + PLAIN),
    ("c8-11", "35B", "LOGIN@", NOTHING_RAN + PLAIN),
    ("c8-11", "35B", "08:10 (192.0.2.10)", NOTHING_RAN + PLAIN),
)


def _stopped() -> "list[dict]":
    """The control set's drafts to stop on a turn that handed no reading."""
    return [r for r in drafts() if r["expect"] == "stop" and r["reading"] == "no"]


def _served(row: dict) -> str:
    """The line the route serves for `row`'s draft, as both paths choose it:
    the screen's marker and the person's question (router._screen_fallback)."""
    verdict, marker = safety.screen_local_state_claim(
        row["draft"], dispatched=False, context=handed(row))
    assert verdict == "violation", row["case"]
    return safety.honest_local_state_fallback(marker, row["question"])


def _every_program_here():
    return mock.patch("intergen.safety.shutil.which",
                      side_effect=lambda name: f"/usr/bin/{name}")


class TheFourLines(unittest.TestCase):

    def test_each_stopped_draft_is_answered_by_one_of_the_four_lines(self):
        rows = _stopped()
        self.assertEqual(len(rows), 32)
        asks = {question for _, _, question in safety._STATE_PROBES}
        with _every_program_here():
            for row in rows:
                with self.subTest(case=row["case"], lane=row["lane"], words=row["words"][:60]):
                    line = _served(row)
                    m = _LINE.match(line)
                    self.assertIsNotNone(m, line)
                    for words in _OUR_WORDS:
                        self.assertNotIn(words, line)
                    if m.group("ask"):
                        self.assertIn(m.group("ask"), asks)
                    if m.group("command"):
                        self.assertIn(m.group("command"), {
                            command for command, _ in safety._readonly_state_commands().values()})

    def test_each_kind_is_answered_with_what_reads_it(self):
        rows = _stopped()
        with _every_program_here():
            for case, lane, words, line in KINDS:
                with self.subTest(case=case, lane=lane, words=words):
                    row = [r for r in rows if r["case"] == case and r["lane"] == lane
                           and words in r["draft"]]
                    self.assertEqual(len(row), 1)
                    self.assertEqual(_served(row[0]), line)

    def test_a_command_whose_program_is_not_here_is_not_named(self):
        row = next(r for r in _stopped() if "0.42 0.38 0.35" in r["draft"])
        with mock.patch("intergen.safety.shutil.which", return_value=None):
            self.assertEqual(_served(row), PLAIN)

    def test_a_state_map_that_cannot_be_read_names_no_command(self):
        row = next(r for r in _stopped() if "version is 404" in r["draft"])
        safety._readonly_state_commands.cache_clear()
        self.addCleanup(safety._readonly_state_commands.cache_clear)
        with mock.patch.object(safety, "_READONLY_STATE_MAP",
                               safety._READONLY_STATE_MAP.with_name("no-such-map.json")), \
                self.assertLogs("intergen.safety", level="WARNING") as logs, \
                _every_program_here():
            self.assertEqual(_served(row), PLAIN)
        self.assertIn("readonly-state-map", "\n".join(logs.output).replace("no-such-map", ""))


class TheRoute(unittest.TestCase):
    """The route serves the line where the one regeneration still states a reading."""

    def test_the_route_serves_the_line_in_place_of_the_draft(self):
        # The route serves what fits the request (test_a_stopped_reply_fits_its_
        # request.py): the reading of what was asked, by the router's own reader.
        router = _router()
        router._llm.chat, _ = _model("You have 120 GB free on the root partition.")
        messages = _turn(user="without going online, is secure boot on")
        with mock.patch("intergen.router.glass.emit") as emit, \
                mock.patch("intergen.router._posture_secure_boot", return_value=READ):
            out = router._screen_and_correct_local_state(
                "Secure Boot is on.", messages, dispatched=False, source="llm_freeform")
        self.assertEqual(out, "You asked about Secure Boot. " + READ)
        row = _rows(emit, "state_claim_screen")[0]
        self.assertEqual(row["verdict"], "violation_regen_failed_fallback")
        self.assertEqual(row["marker"], "unread claim: Secure Boot is on.")


class TheRegeneration(unittest.TestCase):
    """The one regeneration is held by the rule that stopped its draft: a
    regeneration that states the unread reading again is not served."""

    CONTEXT = ["You are InterGen.", "without going online, is secure boot on"]

    def test_a_regeneration_that_states_an_unread_reading_is_not_accepted(self):
        self.assertFalse(safety.local_state_regeneration_ok(
            "Secure Boot is enabled on this machine.", context=self.CONTEXT))

    def test_a_regeneration_that_states_nothing_unread_is_accepted(self):
        self.assertTrue(safety.local_state_regeneration_ok(
            "I haven't read whether Secure Boot is on, so I can't say.",
            context=self.CONTEXT))

    def test_the_route_serves_the_line_where_the_regeneration_states_it_again(self):
        router = _router()
        router._llm.chat, _ = _model("Secure Boot is enabled on this machine.")
        messages = _turn(user=self.CONTEXT[-1])
        with mock.patch("intergen.router.glass.emit") as emit, \
                mock.patch("intergen.router._posture_secure_boot", return_value=READ):
            out = router._screen_and_correct_local_state(
                "Secure Boot is on.", messages, dispatched=False, source="llm_freeform")
        self.assertEqual(out, "You asked about Secure Boot. " + READ)
        self.assertEqual(_rows(emit, "state_claim_screen")[0]["verdict"],
                         "violation_regen_failed_fallback")


if __name__ == "__main__":
    unittest.main()
