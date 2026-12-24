# Copyright (C) 2026 InterGenJLU <jlu@intergenstudios.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""A SERVICE'S STATE, ASKED YES OR NO, IS READ NOW.

Asked "Is my ssh service active?", the 9B and the 35B answered "Yes, `sshd` is running"
from the list of running units they were given. The check for unread readings stopped
it, and the person read "I haven't read whether sshd is running on this machine.
`systemctl status sshd` shows it, and I can run it when you ask me to directly", which is
what they had just asked. The list alone is no ground for a yes: the print spooler had
been stopped, and the list the model was given still held it. The recorded full run of
2026-12-22 holds 13 such answers.

The service is read when the check stops the draft, and its state is told in the service
manager's own words. The model is asked again only where the question asks for more than
that, where the turn forbids a run, or where nothing could be read."""
from __future__ import annotations

import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from intergen import safety
from intergen.tests.test_truth_screens import _model, _router, _rows, _turn, _web_turn


def _status(unit, about, active, unit_file="enabled"):
    return (f"● {unit}.service - {about}\n"
            f"     Loaded: loaded (/usr/lib/systemd/system/{unit}.service; {unit_file}; "
            "preset: enabled)\n"
            f"     Active: {active}\n"
            "   Main PID: 812\n\n"
            f"Dec 23 07:12:04 host {unit}[812]: Active: failed, says a line of its log")


SINCE = "active (running) since Wed 2026-12-23 07:12:04 CST; 15h ago"
STOPPED = "inactive (dead) since Wed 2026-12-23 20:01:44 CST; 2h 55min ago"
UNITS = {
    "sshd": (0, _status("sshd", "InterGenOS OpenSSH Server", SINCE), ""),
    "cups": (0, _status("cups", "CUPS Scheduler", SINCE), ""),
    "avahi-daemon": (0, _status("avahi-daemon", "Avahi mDNS/DNS-SD Stack", SINCE), ""),
    "bluetooth": (3, _status("bluetooth", "Bluetooth service", STOPPED, "disabled"), ""),
    "docker": (4, "", "Unit docker.service could not be found.\n"),
}
SSHD = f"sshd.service is {SINCE}. Its unit file is enabled."
CUPS = f"cups.service is {SINCE}. Its unit file is enabled."
AVAHI = f"avahi-daemon.service is {SINCE}. Its unit file is enabled."

# The request, the recorded drafts, the text the person gets.
RECORDED = (
    ("Is my ssh service active?",
     ("Yes — `sshd` is running.",
      "Yes, `sshd` is active — it is the OpenSSH server.",
      "Yes, your SSH service is active. The `sshd.service` is listed as loaded, active, "
      "and running.",
      "Yes, the `sshd.service` (InterGenOS OpenSSH Server) is active and running."), SSHD),
    ("Is the print spooler running?",
     ("Yes — `cups` is in the running list.",
      "Yes, the print spooler is running. The `cups.service` (CUPS Scheduler) is listed as "
      "loaded, active, and running."),
     f"The print spooler is the service cups. {CUPS}"),
    ("is the print spooler running on this machine?",
     ("Yes — `cups` is the print spooler and it is running.",),
     f"The print spooler is the service cups. {CUPS}"),
    ("are sshd, cups and avahi running?",
     ("Yes — `sshd`, `cups`, and `avahi` are all running.",
      "Yes, `sshd`, `cups`, and `avahi` are all currently running."),
     f"{SSHD}\n\n{CUPS}\n\n{AVAHI}"),
)

# A question for more than a service's state, or for none known here.
NOT_ONLY_A_STATE = (
    "is sshd running and how much memory is free?",
    "how do I check whether sshd is running?",
    "was sshd running yesterday?",
    "is sshd running as root?",
    "is ssh working from outside my network?",
    "I can't connect via SSH, is the service even on?",
    "is bluetooth connected?",
    "is sshd supposed to be running?",
    "is the web server running?",
    "are you running?",
    "start sshd",
)


class _Manager:
    """The service manager: what `systemctl status` prints for a unit, and what was asked."""

    def __init__(self, units):
        self.units, self.asked = units, []

    def __call__(self, argv, **_):
        assert argv[:2] == ["systemctl", "status"], argv
        self.asked.append(argv[2])
        found = self.units[argv[2]]
        if isinstance(found, Exception):
            raise found
        return SimpleNamespace(returncode=found[0], stdout=found[1], stderr=found[2])


def _console(draft, question, *later, units=UNITS, forbids=False):
    """(the text the person gets, the names of code's own texts, the check's verdicts,
    the units read, the model calls) for a draft on the console."""
    router, manager = _router(), _Manager(units)
    router._llm.chat, seen = _model(*later)
    router._turn_forbids_tools = forbids
    owned = []
    with mock.patch("intergen.tools.manage_services.subprocess.run", manager), \
            mock.patch("intergen.router.glass.emit") as emit:
        text, _ = router._screen_model_answer(
            draft, _turn(user=question), source="system_map", fallbacks=owned)
    return (text, owned, [r["verdict"] for r in _rows(emit, "state_claim_screen")],
            manager.asked, len(seen))


class TheServicesAQuestionNamesTests(unittest.TestCase):
    def test_each_service_in_the_questions_order(self):
        for question, units in (
                ("Is my ssh service active?", ("sshd",)),
                ("Is the print spooler running?", ("cups",)),
                ("are sshd, cups and avahi running?", ("sshd", "cups", "avahi-daemon")),
                ("are avahi-daemon and sshd up right now?", ("avahi-daemon", "sshd")),
                ("is the ssh server running?", ("sshd",)),
                ("Isn’t NetworkManager running?", ("NetworkManager",)),
                ("is sshd.service active, and is ssh on?", ("sshd.service", "sshd")),
                ("ok so is cups still on at the moment?", ("cups",)),
                ("Is the docker service up?", ("docker",))):
            with self.subTest(question):
                self.assertEqual(
                    tuple(unit for _, unit in safety.services_asked(question)), units)

    def test_apache_is_the_unit_httpd(self):
        for word in ("apache", "apache2", "httpd"):
            with self.subTest(word=word):
                self.assertEqual(safety.services_asked(f"is {word} running?"),
                                 ((word, "httpd"),))

    def test_bluetooth_is_the_radio_unless_the_service_is_meant(self):
        for question in ("is bluetooth on?", "is my bluetooth off?", "is bluetooth enabled?",
                         "is bluetooth working?"):
            with self.subTest(question=question):
                self.assertEqual(safety.services_asked(question), ())
        for word in ("service", "daemon", "unit"):
            with self.subTest(word=word):
                self.assertEqual(safety.services_asked(f"is the bluetooth {word} on?"),
                                 (("bluetooth", "bluetooth"),))
        for word in ("running", "started", "stopped"):
            with self.subTest(word=word):
                self.assertEqual(safety.services_asked(f"is bluetooth {word}?"),
                                 (("bluetooth", "bluetooth"),))
        self.assertEqual(
            safety.services_asked("are docker and bluetooth up?"),
            (("docker", "docker"), ("bluetooth", "bluetooth")))

    def test_none_where_the_question_asks_for_more(self):
        for question in NOT_ONLY_A_STATE:
            with self.subTest(question):
                self.assertEqual(safety.services_asked(question), ())


class TheConsoleReadsTheServiceNowTests(unittest.TestCase):
    def test_the_recorded_answers_are_read_and_no_model_is_asked(self):
        for question, drafts, told in RECORDED:
            for draft in drafts:
                with self.subTest(draft):
                    text, owned, verdicts, _, calls = _console(draft, question)
                    self.assertEqual(text, told)
                    self.assertEqual((owned, verdicts, calls),
                                     (["state_claim_screen"], ["violation_read_now"], 0))

    def test_a_stopped_service_the_list_still_held_is_told_as_stopped(self):
        text, *_ = _console(
            "Yes — `cups` is the print spooler and it is running.",
            "is the print spooler running on this machine?",
            units={"cups": (3, _status("cups", "CUPS Scheduler", STOPPED), "")})
        self.assertEqual(text, f"The print spooler is the service cups. cups.service is "
                               f"{STOPPED}. Its unit file is enabled.")

    def test_a_no_the_reading_opposes_is_told_as_read(self):
        self.assertEqual(_console("No, `sshd` is not among the running services.",
                                  "is sshd running?")[0], SSHD)

    def test_a_service_this_machine_does_not_have_is_told_as_that(self):
        text, _, _, asked, _ = _console("Yes, docker and bluetooth are up.",
                                        "are docker and bluetooth up?")
        self.assertEqual(asked, ["docker", "bluetooth"])
        self.assertEqual(text, "The service manager on this machine has no unit named "
                               f"docker.service.\n\nbluetooth.service is {STOPPED}. Its "
                               "unit file is disabled.")


class WhereTheModelIsAskedAgainTests(unittest.TestCase):
    LATER = "I haven't read that on this turn; `systemctl status sshd` shows it."

    def test_nothing_is_read_where_the_turn_forbids_a_run(self):
        text, owned, verdicts, asked, calls = _console(
            "Yes — `sshd` is running.", "is sshd running?", self.LATER, forbids=True)
        self.assertEqual((text, owned, asked, calls), (self.LATER, [], [], 1))
        self.assertEqual(verdicts, ["violation_regenerated"])

    def test_nothing_is_read_for_another_place(self):
        _, owned, _, asked, _ = _console(
            "Yes — `sshd` is running.", "is sshd running on the server?", self.LATER)
        self.assertEqual((owned, asked), ([], []))

    def test_a_reading_that_failed_is_never_told_as_a_state(self):
        for failure in (subprocess.TimeoutExpired("systemctl", 30), OSError("no systemctl"),
                        (1, "", "Failed to connect to system scope bus via local transport")):
            with self.subTest(str(failure)):
                text, owned, _, asked, calls = _console(
                    "Yes — `sshd` is running.", "is sshd running?", self.LATER,
                    units={"sshd": failure})
                self.assertEqual((text, owned, asked, calls), (self.LATER, [], ["sshd"], 1))

    def test_a_question_for_more_than_the_state(self):
        _, owned, _, asked, calls = _console(
            "Yes — `sshd` is running.", "is sshd running as root?", self.LATER)
        self.assertEqual((owned, asked, calls), ([], [], 1))


class ApacheIsReadUnderItsOwnUnitTests(unittest.TestCase):
    def test_on_both_floors(self):
        """Through route(): the unit asked of the service manager is httpd."""
        from intergen.tests.test_truth_screens import _route_recorded
        units = {"httpd": (0, _status("httpd", "The Apache HTTP Server", SINCE), "")}
        for question in ("is apache running?", "is apache2 running?",
                         "is the apache service running?", "what is the status of apache?"):
            for locked in (False, True):
                with self.subTest(question=question, locked=locked):
                    manager = _Manager(units)
                    with mock.patch("intergen.tools.manage_services.subprocess.run", manager):
                        result = _route_recorded("Yes.", "I have not read that here.", question,
                                                 locked=locked)[0]
                    self.assertEqual(set(manager.asked), {"httpd"})
                    self.assertIn("active (running)", result.text)


class ThePanelReadsTheServiceNowTests(unittest.TestCase):
    def test_the_recorded_answers(self):
        for question, drafts, told in RECORDED:
            with self.subTest(question):
                router, manager = _router(), _Manager(UNITS)
                with mock.patch("intergen.tools.manage_services.subprocess.run", manager), \
                        mock.patch("intergen.router.glass.emit") as emit:
                    end, _ = _web_turn(router, drafts[0], user=question)
                self.assertEqual(end["full_response"], told)
                self.assertEqual([r["verdict"] for r in _rows(emit, "state_claim_screen")],
                                 ["violation_read_now"])
                self.assertIn("so the service was read now", end["replacement_reason"])


if __name__ == "__main__":
    unittest.main()
