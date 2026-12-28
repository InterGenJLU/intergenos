# SPDX-License-Identifier: GPL-3.0-or-later
"""Accessibility answers must describe the installed desktop and its limits."""

import pytest

from intergen.howto import HowtoCorpus
from intergen.tests.howto_content_helpers import DATA
from intergen.tests.test_truth_screens import _router


@pytest.fixture(scope="module")
def manual():
    return HowtoCorpus(data_dir=DATA, embedder=None)


# Three questions per topic that the manual does not list verbatim.
GUIDES = [
    ("access-reader", ("doesn’t include a screen reader", "Orca", "Seeing", "locked off"), (
        "how do i enable my screen reader",
        "where do i turn the screen reader off",
        "is orca included on intergenos",
    )),
    ("access-blind", ("screen reader", "spoken access", "text", "Super+Alt+8"), (
        "can a blind person use this desktop",
        "how can blind people use intergenos",
        "can i use this pc if i am blind",
    )),
    ("access-speech", ("doesn’t include a speech synthesizer", "type or paste"), (
        "can the computer read my text out loud",
        "how do i use text to speech here",
        "can you read text aloud for me",
    )),
    ("access-dictation", ("doesn’t include dictation", "speech-to-text", "Screen Keyboard"), (
        "how do i use dictation here",
        "can i dictate a letter",
        "how do i use speech to text",
    )),
    ("access-voice", ("doesn’t include voice control", "writing"), (
        "is voice control available here",
        "how can i use voice commands",
        "can i control my desktop with my voice",
    )),
    ("access-keyboard", ("Typing", "Screen Keyboard", "text field"), (
        "can i use a virtual keyboard",
        "how do i enable the screen keyboard",
        "how can i type without a physical keyboard",
    )),
    ("access-overview", ("Seeing", "Hearing", "Typing", "Pointing and Clicking", "Zoom"), (
        "which accessibility features do i have",
        "what are the accessibility options",
        "how do i get to accessibility settings",
    )),
    ("access-contrast", ("Seeing", "High Contrast"), (
        "is there a high contrast setting",
        "how can i enable high contrast",
        "how can i get higher contrast",
    )),
    ("access-zoom", ("Desktop Zoom", "Magnification Factor", "Super+Alt+8", "**=**", "minus"), (
        "where do i turn on desktop zoom",
        "how can i switch off the screen magnifier",
        "what is the shortcut to magnify the screen",
    )),
    ("access-sticky", ("Sticky Keys", "one at a time"), (
        "where can i enable sticky keys",
        "how to use sticky keys",
        "can i press shortcut keys one at a time",
    )),
    ("access-slow", ("Slow Keys", "Acceptance Delay", "stay down"), (
        "where can i turn on slow keys",
        "how can i disable slow keys",
        "can it ignore quick taps on keys",
    )),
    ("access-bounce", ("Bounce Keys", "Acceptance Delay", "second tap"), (
        "what does bounce keys do",
        "how can i use bounce keys",
        "where can i turn off bounce keys",
    )),
    ("access-mouse", ("Mouse Keys", "Num Lock off", "numeric keypad", "**5**"), (
        "how do i use mouse keys",
        "how do i move the mouse with a keypad",
        "how can i use the keyboard to control my mouse",
    )),
    ("access-hover", ("Hover Click", "Delay", "Motion Threshold"), (
        "how can i turn on hover click",
        "how do i use dwell click",
        "can i click by hovering the pointer",
    )),
    ("access-motion", ("Animation Effects", "off"), (
        "can i turn off desktop animations",
        "how can i reduce motion",
        "where are animation effects",
    )),
    ("access-alerts", ("Visual Alerts", "Entire Window", "Entire Screen", "Test Flash"), (
        "how can i set up visual alerts",
        "how do i make my window flash for alerts",
        "can i have a flash for alert sounds",
    )),
    ("access-colour", ("On/Off Shapes", "High Contrast", "Color Filters", "presets"), (
        "where are the colour filters",
        "is there a mode for colour blind people",
        "i am color blind can i tell when a switch is on",
    )),
]


@pytest.mark.parametrize("name, details, questions", GUIDES)
def test_accessibility_answers_without_a_model(manual, name, details, questions):
    item = next((entry for entry in manual._entries if entry.id == name), None)
    assert item and item.doc_source and item.action is None
    assert 6 <= len(item.triggers) <= 8
    for detail in details:
        assert detail in item.answer, (name, detail)
    for question in questions:
        assert manual.own_question(question) is None
        match, _ = manual.retrieve(question)
        assert match and match.id == name, (question, match)


@pytest.mark.parametrize("question", [
    "does firefox have a reader mode",
    "how do i turn off the screen",
    "how can i stop my screen locking",
    "where are my ssh keys",
    "can i make my keyboard click less",
    "what does a speech therapist do",
    "how do i record my voice",
    "how do i control the volume on a voice call",
    "how do i zoom out in firefox",
    "how do i zoom out of a pdf",
    "how do i install zoom",
    "how do i change the colour of a photo",
    "how do i change the contrast in a photograph",
    "how do i make an animation",
    "how do i turn off double click",
    "how do i stop pop up alerts",
    "what are the features of this computer",
    "how do i get a virtual machine",
    "how do i turn off the touchpad",
    "how do i turn on tap to click",
])
def test_other_tasks_do_not_get_accessibility_advice(manual, question):
    match, _ = manual.retrieve(question)
    assert match is None or match.domain != "accessibility", (question, match)


@pytest.mark.parametrize("locked", [True, False])
def test_screen_keyboard_is_distinct_from_touchpad(manual, locked):
    router = _router(locked=locked)
    router._howto = manual
    for question, label in (
        ("how do i turn on the on screen keyboard", "Screen Keyboard"),
        ("how do i turn off the touchpad", "Mouse & Touchpad"),
    ):
        router.reset_conversation_state()
        result = router.route(question)
        assert result.source == "explain" and label in result.text, question
        assert not result.tool_calls


def test_direction_of_speech_conversion_matters(manual):
    for question, name in (("is there speech to text", "access-dictation"),
                           ("is there text to speech", "access-speech")):
        match, _ = manual.retrieve(question)
        assert match and match.id == name


def test_reader_guidance_matches_the_installed_policy(manual):
    policy = (DATA.parents[2] / "packages/core/intergenos-default-settings"
              / "assets/dconf/db/local.d/locks/01-screen-reader-availability")
    if not policy.parents[6].is_dir():
        pytest.skip("the package recipes are not beside this tree")
    assert "/org/gnome/desktop/a11y/applications/screen-reader-enabled" in (
        policy.read_text(encoding="utf-8").splitlines())
    answer = manual.own_question("is there a screen reader")
    assert answer and "locked off" in answer.answer
