# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A package search's term drops the courtesy the request closes with.

The normalizer strips one closing courtesy word from a whole turn, and only
when no mark follows it, so "search for vlc, thanks!" handed pkm the term
"vlc, thanks" (measured 2026-11-03).

THE TEST THAT FINDS THIS CLASS: each request, as the person writes it, through
the search reader the package route builds its query with
(ConversationRouter._extract_package_search_term); a request that closes with
no courtesy keeps its term.
"""
from __future__ import annotations

import pytest

from intergen.router import ConversationRouter


@pytest.mark.parametrize("request_,term", [
    ("search for vlc, thanks!", "vlc"),
    ("search for a markdown editor please?", "markdown editor"),
    ("find me a pdf reader for me please.", "pdf reader"),
    ("search for vlc", "vlc"),
    ("search for the package inkscape", "inkscape"),
])
def test_the_search_term_drops_the_closing_courtesy(request_, term):
    assert ConversationRouter._extract_package_search_term(request_) == term
