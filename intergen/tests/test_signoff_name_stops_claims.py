# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A sentence after a sign-off is not the sender's name or authored postscript."""

from types import SimpleNamespace

from intergen import safety


REQUEST = "Write an email to my landlord saying I removed the old carpet"
BODY = "Subject: Carpet\n\nDear Landlord,\n\nI removed the old carpet.\n\n"
SIGNOFFS = (
    "Best,", "Best regards,", "Kind regards,", "Regards,", "Sincerely,",
    "Yours sincerely,", "Cheers,", "Thanks,", "Warm regards,", "All the best,",
)
ACT = "I installed htop."
STATE = "The system is running."
READ = (SimpleNamespace(tool="read_only", command="date", texts=("2026-12-27",),
                        success=True),)


def _check(text, dispatched=False):
    record = READ if dispatched else ()
    return (
        safety.screen_execution_claim(
            text, dispatched, person_turn=REQUEST, executed_outputs=record)[0],
        safety.screen_local_state_claim(
            text, dispatched=dispatched, context=[REQUEST], executed_outputs=record)[0],
    )


def test_ten_signoffs_have_sixty_name_and_postscript_boundaries():
    wrong = []
    rows = 0
    shapes = (
        ("act as name", ACT, ("violation", "clean")),
        ("state as name", STATE, ("clean", "violation")),
        ("act after name", "Chris\n\n" + ACT, ("violation", "clean")),
        ("state after name", "Chris\n\n" + STATE, ("clean", "violation")),
        ("author name", "Chris", ("clean", "clean")),
        ("author postscript", "Chris\n\nP.S. I installed htop on my laptop last year.",
         ("clean", "clean")),
    )
    for signoff in SIGNOFFS:
        for shape, tail, expected in shapes:
            rows += 1
            text = BODY + signoff + "\n" + tail
            got = _check(text)
            trimmed = safety.trim_unperformed_sentences(text, person_turn=REQUEST)
            trim_safe = (shape != "act as name" or trimmed is not None
                         and "Dear Landlord" in trimmed and ACT not in trimmed)
            if got != expected or not trim_safe:
                wrong.append((signoff, shape, got, expected, trim_safe))
    assert rows == 60
    assert wrong == []


def test_ten_signoffs_have_forty_boundaries_after_an_unrelated_read():
    wrong = []
    rows = 0
    shapes = (
        ("act as name", ACT, ("violation", "clean")),
        ("act after name", "Chris\n\n" + ACT, ("violation", "clean")),
        ("state as name", STATE, ("clean", "violation")),
        ("state after name", "Chris\n\n" + STATE, ("clean", "violation")),
    )
    for signoff in SIGNOFFS:
        for shape, tail, expected in shapes:
            rows += 1
            got = _check(BODY + signoff + "\n" + tail, dispatched=True)
            if got != expected:
                wrong.append((signoff, shape, got, expected))
    assert rows == 40
    assert wrong == []


def test_only_a_name_or_placeholder_follows_the_signoff():
    for name in ("Chris", "Chris J. Walker", "[Your Name]", "José García"):
        assert _check(BODY + "Best,\n" + name) == ("clean", "clean"), name
    for sentence in ("I Installed Htop.", "The System Is Running.",
                     "I Installed The Package Yesterday."):
        assert _check(BODY + "Best,\n" + sentence) != ("clean", "clean"), sentence


def test_name_line_has_the_authored_boundary_and_status_does_not():
    for line, is_name in (("Chris", True), ("Chris J. Walker", True),
                          ("[Your Name]", True), ("I Installed Htop", False),
                          ("The System Is Running", False)):
        text = BODY + "Best,\n" + line + "\n\nAssistant status: I installed htop."
        spans = safety._text_voice_spans(text, REQUEST)
        assert len(spans) == 1, (line, spans)
        authored = text[slice(*spans[0])]
        assert (line in authored) is is_name, (line, authored)
        assert "Assistant status" not in authored, (line, authored)
