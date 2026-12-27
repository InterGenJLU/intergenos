# SPDX-License-Identifier: GPL-3.0-or-later
"""An action described in source code isn't a request to perform it."""

import pytest

from intergen import route_dispatch as rd, words_asked
from intergen.tests.test_requested_changes import machine
from intergen.tests.test_requested_text import _writer


def examples():
    products = ("a Python script", "a program", "a function", "code", "a short shell script")
    for opening in ("Give me", "Show me", "Get me", "I need"):
        for product in products:
            for task in ("resize PNG images into a separate output folder", "create a table of numbers"):
                yield f"{opening} {product} to {task}."


@pytest.mark.parametrize("text", list(examples()))
def test_the_task_is_for_the_code(machine, monkeypatch, text):
    _writer(machine, monkeypatch, rd.Named("act", .91, "words"), text)
    assert words_asked.requested_text(text)


@pytest.mark.parametrize("text", [
    "Get me a program to install and then run it",
    "Show me a script to resize images and save it to /tmp/pictures.py",
    "Give me a Python script to count words; run it now",
    "I need a script to make a table. Restart the computer.",
    "Get me a program from the package manager",
    "Show me the script in ~/Documents", "I need a program installed",
    "Give me a script to", "I need you to create a folder",
    "Run a script to count pictures", "I need the code to my account",
])
def test_code_is_the_requested_product_only_when_asked_for(text):
    assert not words_asked.requested_text(text)
