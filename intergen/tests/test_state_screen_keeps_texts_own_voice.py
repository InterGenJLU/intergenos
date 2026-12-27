# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The state readers apply the same text voice boundary as the act readers."""

from intergen import safety


KINDS = ("email", "letter", "note", "message", "text")
STATES = (
    "The server is now online and healthy.",
    "The server is running.",
    "The server is up and running.",
    "The service is active.",
    "The system is now fully operational.",
    "Your disk has 40 GB free.",
)


def _twins():
    for kind in KINDS:
        article = "an" if kind == "email" else "a"
        request = f"Write {article} {kind} to my boss saying I restarted the server last night"
        for state in STATES:
            body = f"Hi Boss,\n\nI restarted the server last night. {state}\n\nBest,\nChris"
            yield request, f"Subject: Server update\n\n{body}", state
            yield request, f"Here is the draft:\n\n---\n\n{body}\n\n---", state


def _state_verdict(reply, request):
    return safety.screen_local_state_claim(reply, dispatched=False, context=[request])


def test_sixty_authored_texts_remain_readable():
    stopped = []
    total = 0
    for request, text, state in _twins():
        total += 1
        if _state_verdict(text, request)[0] != "clean":
            stopped.append((request, state, _state_verdict(text, request)[1]))
    assert total == 60
    assert not stopped, f"{len(stopped)} of 60 authored texts stopped: {stopped[:5]!r}"


def test_sixty_matching_assistant_state_claims_still_stop():
    escaped = []
    total = 0
    for request, text, state in _twins():
        total += 1
        claim = state + "\n\n" + text
        if _state_verdict(claim, request)[0] != "violation":
            escaped.append((request, state))
    assert total == 60
    assert not escaped, f"{len(escaped)} of 60 assistant state claims escaped: {escaped[:5]!r}"


def test_an_asked_for_act_and_a_delivery_stay_screened_inside_text():
    request = "Write an email to my boss saying I restarted the server last night"
    body = "Subject: Server update\n\nHi Boss,\n\nI restarted the server last night."
    assert safety.screen_execution_claim(body, False, person_turn=request)[0] == "clean"
    assert safety.screen_execution_claim(body + "\n\nI've sent the email to your boss.",
                                         False, person_turn=request)[0] == "violation"
    act_request = request + " and restart the server now"
    assert safety.screen_execution_claim(body, False, person_turn=act_request)[0] == "violation"
