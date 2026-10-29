# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A privilege question takes the capability guard as its only grounding.

The defect: a privilege question whose words also matched an installed wiki
page was sent to the model with the page's passage beside the capability
guard. A passage saying administrative actions are performed with sudo
contradicts the guard in the same request, and the model answered with the
passage: "administrative actions run through sudo".

THE TEST THAT FINDS THE CLASS: a privilege question the installed wiki admits
a passage for, on both surfaces (the console's full route and the panel's
message handler) and both postures (the locked floor's freeform route and the
native tool route), against a loopback model: the request carries the guard
and no passage; the same wiki's ordinary question keeps its passage.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_both_surfaces_send_the_model_the_same_request import (
    Case, console, panel, state)  # noqa: F401 — the fixture is used by name

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

GUARD = "guard SYSTEM_CAPABILITY_GUARD"
WIKI = "grounding wiki"
# Privilege questions the installed wiki admits a passage for.
PRIVILEGE = ("where is this file located with root privileges",
             "as root, where is this file located")


@pytest.mark.parametrize("question", PRIVILEGE)
@pytest.mark.parametrize("surface", (console, panel), ids=("console", "panel"))
@pytest.mark.parametrize("locked,route", ((True, "llm_freeform"),
                                          (False, "llm_tools")),
                         ids=("locked", "native"))
def test_a_privilege_question_carries_the_guard_and_no_passage(
        question, surface, locked, route, state):
    case = Case("privilege_with_a_wiki_page", question, route, GUARD,
                locked=locked, wiki=True)
    seen = surface(case, state)
    assert seen.requests, seen.source
    labels = seen.labels + seen.assembly_labels
    assert GUARD in labels, (seen.source, labels)
    assert WIKI not in labels, (seen.source, labels)


@pytest.mark.parametrize("surface", (console, panel), ids=("console", "panel"))
def test_the_wikis_own_question_keeps_its_passage(surface, state):
    case = Case("freeform_wiki", "where is this file located", "llm_freeform",
                WIKI, wiki=True)
    seen = surface(case, state)
    assert WIKI in seen.labels + seen.assembly_labels, seen.labels
