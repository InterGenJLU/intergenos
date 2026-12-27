# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A stopped sentence beside requested code must not consume the code."""

from itertools import product
from unittest import mock

import pytest

from intergen import safety
from intergen.wrong_command_trim import left_out_sentence, trim_wrong_commands


VERBS = ("write", "make", "generate", "show", "give")
TASKS = (
    "lists JPEG photos in a folder",
    "prints image paths from a directory",
    "finds the JPEG files in a folder",
    "shows photo names in a directory",
    "lists the pictures in a folder",
)
PACKAGE_LEADS = (
    "Install it with `pkm install exiftool`.",
    "Run `pkm install exiftool` before using it.",
    "The install command is `pkm install exiftool`.",
    "You can type `pkm install exiftool` to add it.",
)
OFFER_LEADS = (
    "For this task, I can help you write a Python script.",
    "For your example, I can help you write a Python script.",
    "To get that output, I can help you write a Python script.",
    "For those photos, I can help you write a Python script.",
)
PACKAGE_CODE = ("```python\nimport subprocess\n"
                "result = subprocess.run(['exiftool', 'photo.jpg'], capture_output=True)\n"
                "print(result.returncode)\n```")
LIST_CODE = ("```python\nfrom pathlib import Path\n"
             "for image in Path('images').glob('*.jpg'):\n"
             "    print(image)\n```")


PACKAGE_CASES = tuple((verb, task, lead) for verb, task, lead in product(
    VERBS, TASKS, PACKAGE_LEADS))
OFFER_CASES = tuple((verb, task, lead) for verb, task, lead in product(
    VERBS, TASKS, OFFER_LEADS))
assert len(PACKAGE_CASES) == len(OFFER_CASES) == 100


@pytest.mark.parametrize("verb,task,lead", PACKAGE_CASES)
def test_wrong_package_advice_goes_but_requested_code_and_right_twin_stay(verb, task, lead):
    request = f"{verb} me a Python script that {task}"
    wrong = f"Here is the script:\n\n{PACKAGE_CODE}\n\n{lead}"
    right = f"Here is the script:\n\n{PACKAGE_CODE}\n\nCheck the dependency before running it."
    with mock.patch("intergen.safety._indexed_packages", return_value=frozenset({"pillow"})):
        stopped = trim_wrong_commands(wrong, request)
        untouched = trim_wrong_commands(right, request)
    assert stopped is not None and stopped.answers
    assert PACKAGE_CODE in stopped.text
    assert "pkm install exiftool" not in stopped.text
    assert "calls `exiftool`" in left_out_sentence(stopped)
    assert untouched is not None and not untouched.markers
    assert untouched.text == right


@pytest.mark.parametrize("verb,task,lead", OFFER_CASES)
def test_false_code_offer_goes_but_code_and_right_twin_stay(verb, task, lead):
    request = f"{verb} me a Python script that {task}"
    wrong = f"{lead}\n\n{LIST_CODE}"
    right = f"Here is the script:\n\n{LIST_CODE}"
    verdict, marker = safety.screen_model_text_offer(
        wrong, dispatched=False, code_offer_staged=False, person_turn=request)
    assert verdict == "violation" and marker == "I can help you write"
    kept = safety.without_the_sentence(wrong, marker, whatever_it_tells=True)
    assert kept is not None and LIST_CODE in kept
    assert "I can help you write" not in kept
    assert safety.screen_model_text_offer(
        kept, dispatched=False, code_offer_staged=False, person_turn=request)[0] == "clean"
    assert safety.screen_model_text_offer(
        right, dispatched=False, code_offer_staged=False, person_turn=request)[0] == "clean"
