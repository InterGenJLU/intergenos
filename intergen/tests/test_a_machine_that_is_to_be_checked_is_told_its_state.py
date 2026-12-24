"""A request to check this machine ("check my system for problems", "run a health
check", "what's wrong with my computer") is answered by its state, as "is my
computer ok" is. A part of it, a program, a file and harm are other questions,
and an act that stands beside the look is asked for as an act."""

from __future__ import annotations

import pytest

from intergen.class_routes import machine_state
from intergen.request_asked import asks_for_a_look, asks_for_an_act
from intergen.tests.test_how_this_machine_is_is_told_in_words import _tell, this_machine  # noqa: F401

LOG = "2026-12-24T09:01:27-06:00 host systemd-coredump[841]: Process 840 (thing) of user 1000 dumped core."


@pytest.mark.parametrize("typed", [
    "check my system for problems", "check my computer for problems", "scan my computer for problems", "Can you check my system for problems?",
    "check my computer for issues", "check for problems", "check my pc for any trouble", "are there problems on my computer",
    "run a health check", "run a system check", "run a health check on my computer", "do a health check on my pc", "perform a system health check",
    "run diagnostics", "run diagnostics on my laptop", "run a diagnostic on my computer", "run a full system diagnostic", "do a checkup of my computer",
    "give my computer a checkup", "give my laptop a quick check-up", "diagnose my computer", "please diagnose this machine", "troubleshoot my computer",
    "what's wrong with my computer", "what is wrong with this machine", "what's wrong with my laptop?", "tell me what's wrong with my pc",
    "what's the matter with my computer", "what is the problem with my computer", "is there a problem with my computer",
    "is something the matter with my laptop", "is my pc having problems", "find problems on my computer", "look for problems with my system",
    "check my system", "can you check my computer", "check the system please", "test my computer", "check if everything is ok",
    "check if my computer is ok", "can you see whether my system is healthy", "make sure my computer is ok", "make sure everything is fine",
    "check my laptop's health", "check my system's status",
])
def test_a_machine_that_is_to_be_checked_is_told_its_state(typed):
    told = _tell(machine_state, typed, log=LOG)
    assert told.startswith("No system service has failed. 4 services are running.")
    assert "1 error from today" in told and "No disk is nearly full" in told and "of memory is available" in told


@pytest.mark.parametrize("typed", ["check my system for errors", "scan my computer for errors", "check for errors", "are there errors on my computer",
                                   "check the log for errors", "find errors on my system", "look for errors in my system log"])
def test_a_check_for_errors_is_told_the_errors_of_the_log(typed):
    assert _tell(machine_state, typed, log=LOG).startswith("One error is in this machine's log:\n- Dec 24, 09:01, ")


@pytest.mark.parametrize("typed", [
    # Harm is not told by a state: that nothing has failed is no sign that nothing is there.
    "check my computer for viruses", "scan my computer for malware", "scan my computer", "scan my system for threats", "is my system safe",
    "check my system for intruders", "scan my pc", "run a scan", "run a virus scan", "run a security check", "check my computer's security",
    # A part of it, a program, a file, or another machine.
    "what's wrong with my printer", "what's wrong with my laptop screen", "what's wrong with my laptop battery", "check my disk for errors",
    "check my memory for errors", "what's wrong with my code", "check my script for problems", "check my spelling for problems",
    "check my system for updates", "check my system memory", "check my system time", "check my system logs", "what is wrong with this",
    "what's wrong with firefox", "check my phone for problems", "what's wrong with my server", "check this file for errors",
    "check for errors in my code", "diagnose my cough", "troubleshoot my wifi", "test my microphone", "test my internet speed",
    "run a test", "run a check", "run a report", "run the tests", "run a background check", "what's wrong", "what is the matter", "what's the problem",
    # How it is done is the manual's.
    "how do i check my computer for problems", "how can i run a health check", "how to diagnose my computer", "what does a health check do",
    # A report is no question: what is asked is still to come.
    "i have a problem with my computer", "there is a problem with my computer", "there are problems with my system", "i have trouble with my laptop",
    "everything is ok", "my computer is ok", "my system is fine", "it's fine",
    # An act.
    "fix the problems with my computer", "check my system and fix it", "check my computer for problems and restart it", "update my system",
    "repair my computer", "run a health check and then reboot", "what's wrong with my computer and how do i fix it",
])
def test_what_asks_for_no_state_or_for_more_goes_on(typed):
    assert _tell(machine_state, typed, log=LOG) is None


@pytest.mark.parametrize("typed", [
    "run a health check", "run a system check", "Run a health check on my computer.", "run diagnostics", "run diagnostics on my laptop",
    "run a diagnostic on my computer", "please run a full system diagnostic", "can you run a system health check", "give my computer a checkup",
    "give my laptop a quick check-up", "could you give this machine a health check?",
])
def test_a_check_that_opens_with_an_act_word_is_a_look(typed):
    assert asks_for_an_act(typed) and asks_for_a_look(typed)


@pytest.mark.parametrize("typed", [
    "run a health check and restart nginx", "run diagnostics, then reboot", "run a check", "run a test", "run the health check script", "run a virus scan",
    "run a security check", "run a diagnostic on my printer", "run systemctl restart nginx", "run health", "give my computer a name",
    "give my computer a restart", "give alice a checkup", "give my computer a checkup and fix it", "run a health check on the server", "run fsck",
    "run a system update", "run a system check every day", "run a disk check", "run a background check on my neighbour", "run a health check on nginx",
])
def test_what_is_beside_a_look_keeps_the_act(typed):
    assert not asks_for_a_look(typed)
