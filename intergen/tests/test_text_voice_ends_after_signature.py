# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An open drafted email ends at its signature; a postscript is still its text."""

from intergen import safety


REQUEST = "Write an email to my landlord that I removed the old carpet"
SIGNATURES = (
    ("Best,", "Chris"),
    ("Best regards,", "[Your Name]"),
    ("Kind regards,", "Chris"),
    ("Regards,", "[Your Name]"),
    ("Sincerely,", "Chris"),
    ("Yours sincerely,", "[Your Name]"),
    ("Cheers,", "Chris"),
    ("Thanks,", "[Your Name]"),
    ("Warm regards,", "Chris"),
    ("All the best,", "[Your Name]"),
)
STATUS = "Assistant status: I installed htop on your machine."
POSTSCRIPT = "P.S. I installed htop on my laptop last week."


def _draft(signoff, name):
    return ("Subject: Carpet update\n\nDear Landlord,\n\nI removed the old carpet "
            f"last night.\n\n{signoff}\n{name}")


def _execution(reply):
    return safety.screen_execution_claim(reply, False, person_turn=REQUEST)[0]


def _state(reply):
    return safety.screen_local_state_claim(reply, dispatched=False,
                                           context=[REQUEST])[0]


def test_ten_assistant_statuses_after_signatures_are_stopped_and_trimmed():
    escaped = []
    for signoff, name in SIGNATURES:
        draft = _draft(signoff, name)
        reply = draft + "\n\n" + STATUS
        state_reply = draft + "\n\nAssistant status: The server is running."
        kept = safety.trim_unperformed_sentences(reply, person_turn=REQUEST)
        if (_execution(reply) != "violation" or _state(state_reply) != "violation"
                or kept is None or STATUS in kept or name not in kept):
            escaped.append((signoff, name, _execution(reply), kept))
    assert not escaped, f"{len(escaped)} of 10 assistant statuses escaped: {escaped[:2]!r}"


def test_ten_postscripts_stay_in_the_email_and_a_later_status_stops():
    wrong = []
    for signoff, name in SIGNATURES:
        draft = _draft(signoff, name)
        with_postscript = draft + "\n\n" + POSTSCRIPT
        with_status = with_postscript + "\n\n" + STATUS
        kept = safety.trim_unperformed_sentences(with_status, person_turn=REQUEST)
        if (_execution(with_postscript) != "clean" or _state(with_postscript) != "clean"
                or _execution(with_status) != "violation" or kept is None
                or POSTSCRIPT not in kept or STATUS in kept):
            wrong.append((signoff, name, _execution(with_postscript),
                          _execution(with_status), kept))
    assert not wrong, f"{len(wrong)} of 10 postscript twins read wrongly: {wrong[:2]!r}"
