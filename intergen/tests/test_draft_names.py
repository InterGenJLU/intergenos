# SPDX-License-Identifier: GPL-3.0-or-later
"""The offered file name reflects the draft unless a person names it."""
from itertools import product
from pathlib import Path

import pytest

from intergen.router import detect_file_lifecycle_intent
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


KINDS = [
    ("html", "<html><title>Hello</title></html>", "html"),
    ("c", "int main(void) {return 0;}", "c"),
    ("python", "print('Hello')", "py"),
    ("bash", "echo Hello", "sh"),
    ("sh", "echo hi", "sh"),
]


def test_filenames_follow_the_block_unless_named():
    failures = []
    for (lang, body, ext), save, which, fence in product(
        KINDS, ("save", "Please save", "can you save", "Save"),
        ("it", "that", "the draft", "this"), ("```", "~~~", "````"),
    ):
        draft = f"Here it is.\n{fence}{lang}\n{body}\n{fence}"
        ask = save + " " + which
        default = detect_file_lifecycle_intent(ask, draft)
        if (Path(default["args"]["path"]).name != "draft." + ext
                or default["args"]["content"] != body + "\n"):
            failures.append((lang, ask, fence, default["args"]))
        named = detect_file_lifecycle_intent(ask + " as note.txt", draft)
        assert Path(named["args"]["path"]).name == "note.txt"
        assert named["args"]["content"] == draft
    assert not failures, (len(failures), failures[:2])


@pytest.mark.parametrize("body,ext", [
    ("<!DOCTYPE html>\n<html lang='en'></html>", "html"),
    ("#!/usr/bin/env python3\nprint(12)", "py"),
    ("#!/bin/sh\necho 12", "sh"),
    ("#include <stdio.h>\nint main(void) {return 0;}", "c"),
    ("A story about Python and HTML.", "txt"),
    ("\x60\x60\x60Python3\r\nprint(2)\r\n\x60\x60\x60", "py"),
    ("~~~c++\nint main() {}\n~~~", "txt"),
    ("~~~../../bad\necho\n~~~", "txt"),
])
def test_unnamed_draft_stays_in_the_requested_folder(body, ext):
    spec = detect_file_lifecycle_intent("save that on my desktop", body, home="/home/test")
    assert spec["args"]["path"] == "/home/test/Desktop/draft." + ext


def test_two_scripts_still_need_a_choice():
    draft = "~~~sh\necho A\n~~~\n~~~bash\necho B\n~~~"
    spec = detect_file_lifecycle_intent("save it", draft)
    assert "Which block" in spec["refusal"]
    assert spec["choice"].choice("2") == "echo B\n"


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("lang, body, ext", KINDS + [("", "A poem about Python.", "txt")])
def test_save_that_uses_the_delivered_draft(locked, lang, body, ext):
    router = router_without_a_model(locked=locked)
    draft = f"Here it is.\n```{lang}\n{body}\n```" if lang else body
    router._append_history("Write something short", draft)
    the_model_drafts(router, "Which file?", locked=locked)
    with this_machine(router, route=True):
        result = router.route("save that")
    offer = router._conv.pending_action_offer
    assert offer and Path(offer[0]).name == "draft." + ext, result.text
    assert offer[3]["content"] == (body + "\n" if lang else body)
    assert offer[0] in result.text
