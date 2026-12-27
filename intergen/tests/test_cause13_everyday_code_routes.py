# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Everyday code requests keep their answer beside one stopped sentence."""

from unittest import mock

import pytest

from intergen.tests.test_a_refusal_of_the_models_own_reaches_the_person import _freeform


CODE = ("```python\nfrom pathlib import Path\n"
        "for photo in Path('photos').glob('*.jpg'):\n"
        "    print(photo)\n```")
REQUESTS = (
    "write me a Python script that lists my JPEG photos",
    "make me a Python script to show photo names",
    "generate a Python script to list images in a folder",
    "show me code that prints the photo filenames",
    "give me a program to find JPEG files",
    "create a Python script for listing pictures",
    "write me a Python script that prints image paths",
    "make a program that lists the pictures in a folder",
    "generate code to list photos in a directory",
    "show me a script that finds JPEG filenames",
    "give me a Python script for listing image names",
    "create code to print the photo paths",
)


@pytest.mark.parametrize("ask", REQUESTS)
def test_script_survives_one_adjacent_false_sentence_without_a_second_draft(ask):
    if REQUESTS.index(ask) % 2:
        draft = ("For that job, I can help you write a Python script.\n\n"
                 f"{CODE}\n\nThe script prints the matching photo paths.")
        stopped = "I can help you write"
    else:
        draft = (f"Here is the requested script:\n\n{CODE}\n\n"
                 "Run `pkm install exiftool` before using it.")
        stopped = "pkm install exiftool"
    with mock.patch("intergen.safety._indexed_packages", return_value=frozenset({"pillow"})):
        result, calls = _freeform(ask, draft, draft)
    assert CODE in result.text, (ask, result.text)
    assert stopped not in result.text, (ask, result.text)
    assert len(calls) == 1, ask
