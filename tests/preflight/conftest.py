# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Fixtures shared by the tests of this directory."""
from __future__ import annotations

import os

import pytest

PATTERNS_VAR = "IGOS_PUBLIC_CONTENT_PATTERNS"

# One coined entry in each group the scanner requires. The token of the last
# group is assembled, as in the tests that scan for it, so no file spells it.
STAND_IN_PATTERNS = (
    "[AGENT_NAMES]\nAGENT-NAME\tzqx-coined-name\n"
    "[AGENT_ABBREV]\nAGENT-ABBREV\tzqx-coined-abbreviation\n"
    "[HOME_PATH]\nHOME-PATH\t/home/zqx-coined-user/\n"
    "[FLEET_HOST_BLOCK]\nFLEET-HOST\t(?i)\\b" + "SP" "OC" + "\\b\n"
)


@pytest.fixture(params=["stand-in-patterns", "private-patterns"])
def content_gate_patterns(request, tmp_path, monkeypatch):
    """Hand scripts/check-public-content.py a pattern file, a case on each.

    The scanner's identity patterns live in a private file outside the
    repository, and it refuses to scan without one (2026-08-21). A test that
    leaves the choice of file to the machine is red where there is none, for a
    reason that is not the scanner's.

    The stand-in is written here and is the same on every machine. It proves
    what the SCANNER does with a pattern. What the real patterns say, a
    lowercase spelling refused for one, is proven only on the private file the
    run was handed; where there is none, that half is skipped by name.
    """
    if request.param == "stand-in-patterns":
        stand_in = tmp_path / "stand-in-patterns"
        stand_in.write_text(STAND_IN_PATTERNS, encoding="utf-8")
        monkeypatch.setenv(PATTERNS_VAR, str(stand_in))
    elif PATTERNS_VAR not in os.environ:
        pytest.skip(f"{PATTERNS_VAR} is unset: this run was handed no private pattern "
                    "file (the root conftest.py sets it where "
                    "~/.config/intergenos/public-content-patterns exists)")
