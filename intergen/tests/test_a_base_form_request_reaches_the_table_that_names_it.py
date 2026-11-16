# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A base-form request reaches the keyword table whose grammar names it, and
is handed the object it names.

The defects, measured 2026-11-03 by the -ing forms' measurement, each read
through the whole route:

  * the package search, registered before web_search, claimed "search for a
    recipe for banana bread" and searched the package index for "recipe for
    banana bread", so web_search's own "search for <a document>" arm was
    never reached;
  * "perform a web search for X" and "make a web search for X" were claimed
    by web_search and handed to it whole as the query, the lead and all: the
    query's extractor read "do a web search" alone of the lead the keyword
    pattern admits;
  * run_command's leading "run", registered first, claimed "run a web search
    for X" ahead of web_search's own "run a web search" arm and built
    nothing, so the turn went to the model;
  * "see if gimp is installed" was claimed by the package pattern that reads
    "check if" and "see if" alike, and built nothing: the builder read "check
    if" alone.

The extractor of the web search's query is the explicit web search stage's
reading as well, so that stage now recognises these phrasings ahead of the
keyword stage too.

THE TEST THAT FINDS THIS CLASS: each request is asked of the keyword stage as
a turn reaches it, with the registry recording every call and running none,
and is handed exactly the call its table's grammar names; the controls beside
each keep the call they had.
"""
from __future__ import annotations

import pytest

from intergen.tests.test_the_keyword_builders_hand_each_tool_its_object import (  # noqa: F401
    _no_wiki_index, stage)

#: (the request, the call it is handed)
ROWS = (
    # A document to fetch is web_search's; a package search keeps its own.
    ("search for a recipe for banana bread",
     ("web_search", {"query": "a recipe for banana bread"})),
    ("search for a free sewing pattern",
     ("web_search", {"query": "a free sewing pattern"})),
    ("search for the package inkscape",
     ("manage_packages", {"action": "search", "query": "inkscape"})),
    ("search for a markdown editor",
     ("manage_packages", {"action": "search", "query": "markdown editor"})),
    # The whole lead of the web search pattern is set aside from the query.
    ("perform a web search for rust tutorials",
     ("web_search", {"query": "rust tutorials"})),
    ("make a web search for rust tutorials",
     ("web_search", {"query": "rust tutorials"})),
    ("run a web search for rust tutorials",
     ("web_search", {"query": "rust tutorials"})),
    ("run another web search for rust tutorials",
     ("web_search", {"query": "rust tutorials"})),
    ("do a web search for rust tutorials",
     ("web_search", {"query": "rust tutorials"})),
    ("run uptime", ("run_command", {"command": "uptime"})),
    # "see if" is read as "check if" is.
    ("see if gimp is installed",
     "gimp 1.0-1 is installed on this machine."),
    ("see whether the vlc package is installed",
     "vlc 1.0-1 is installed on this machine."),
    ("check if gimp is installed",
     "gimp 1.0-1 is installed on this machine."),
)


@pytest.mark.parametrize("request_,call", ROWS, ids=[r[0] for r in ROWS])
def test_the_request_is_handed_the_call_its_table_names(stage, request_, call):
    router, calls, _launcher = stage
    calls.clear()
    router._turn_typed_text = request_  # the turn's text as typed, as a routed turn holds it
    result = router._try_keyword_match(request_)
    if isinstance(call, str):
        assert calls == [] and result.text == call
        assert result.handled and not result.used_llm
        assert result.answer_linkage.renderer == "pkm_record"
    else:
        assert calls == [call], (request_, calls)
