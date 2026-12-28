# SPDX-License-Identifier: GPL-3.0-or-later
"""A desktop's output and input settings belong to its own audio session."""

import pytest

from intergen.tests.test_requested_changes import machine


@pytest.mark.parametrize("text, expected", [
    ("Is my sound muted?", "get-volume @DEFAULT_AUDIO_SINK@"),
    ("What's my volume?", "get-volume @DEFAULT_AUDIO_SINK@"),
    ("What is my audio output?", "Output Device"),
    ("What speakers am I using?", "Output Device"),
    ("Is my mic muted?", "get-volume @DEFAULT_AUDIO_SOURCE@"),
    ("Is the sound on?", "get-volume @DEFAULT_AUDIO_SINK@"),
    ("How loud is my computer?", "get-volume @DEFAULT_AUDIO_SINK@"),
    ("Which microphone am I using?", "Input Device"),
    ("Which microphone is being used?", "Input Device"),
    ("What is my volume set to?", "get-volume @DEFAULT_AUDIO_SINK@"),
    ("Do I have speakers?", "Output Device"),
])
def test_settings_in_the_right_session(machine, text, expected):
    machine._fresh("")
    result = machine.router.route(text)
    assert "Settings → Sound" in result.text and expected in result.text
    assert "can't read" in result.text and "wpctl" in result.text
    assert not machine.calls and not result.tool_calls and not machine.model_calls["n"]


@pytest.mark.parametrize("text", [
    "Turn off the sound", "Can you mute my mic?", "Is my volume encrypted?",
    "Why is the volume low?", "Is the kitchen speaker on?", "Set my volume to 5",
    "What is an audio output?", "Which microphone should I buy?",
])
def test_no_change_or_unrelated_question_is_captured(text):
    from intergen.class_routes import attached_devices
    assert attached_devices.sound_settings(text) is None
