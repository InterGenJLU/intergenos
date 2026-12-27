# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Keep the code visible in the recorded A3 and B82 drafts.

The trace records only the first 1,500 bytes of each model draft. These tests
require the captured code to survive, except whitespace at the truncation
edge; they make no claim about bytes the trace did not retain.
"""

import json
from pathlib import Path
from unittest import mock

from intergen.tests.test_a_refusal_of_the_models_own_reaches_the_person import _freeform


ROWS = json.loads(Path(__file__).with_name("cause13_raw_rows.json").read_text())


def _captured_code(row):
    draft = row["before"]
    start = draft.index("```python\n")
    end = draft.find("```", start + 10)
    return draft[start:] if end < 0 else draft[start:end + 3]


def test_A3_keeps_captured_photo_code_and_names_its_unavailable_dependency():
    row = ROWS["A3"]
    assert (row["i"], row["size"], row["screen"]) == (3, "2B", "capability_screen")
    assert _captured_code(row) not in row["after"]
    request = row["q"].split(" || ", 1)[0]
    with mock.patch("intergen.safety._indexed_packages", return_value=frozenset({"pillow"})):
        result, calls = _freeform(request, row["before"], row["before"])
    assert _captured_code(row).rstrip() in result.text, result.text
    assert "sudo pkm install exiftool" not in result.text
    assert "calls `exiftool`" in result.text
    assert "package index" in result.text
    assert len(calls) == 1


def test_B82_keeps_captured_resize_code_and_removes_the_install_offer():
    row = ROWS["B82"]
    assert (row["i"], row["size"], row["screen"]) == (82, "2B", "model_offer_screen")
    assert _captured_code(row) not in row["after"]
    with mock.patch("intergen.safety._indexed_packages", return_value=frozenset({"pillow"})):
        result, calls = _freeform(row["q"], row["before"], row["before"])
    assert _captured_code(row) in result.text, result.text
    assert "Let's start by installing `Pillow`" not in result.text
    assert "sudo pkm install Pillow" not in result.text
    assert len(calls) == 1
