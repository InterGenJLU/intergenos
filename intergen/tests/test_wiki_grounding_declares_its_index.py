# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The grounding record says which retrieval path chose the passage, and why.

The defect (measured 2026-10-29 on a machine serving the 9B model). With the
documentation index part embedded, every wiki grounding of that firing was
chosen by keyword overlap, and the turn's record said only "keyword": not that
a semantic index existed and was 192 of 2,184 passages embedded, not that its
on-disk cache had been refused on a key mismatch, not why. A reader of the record could not tell a
machine with no embedder from a machine whose index was a few minutes from
complete, nor a degraded grounding from a designed one.

What is pinned here, on the retrieval's note for the turn's record and on the
router's retrieval entry itself:

  * every wiki retrieval records the index it searched: passages, how many
    are embedded, whether it is complete, and what the start found on disk;
  * while the index is incomplete the keyword path is DECLARED as a fallback,
    with the count ("the semantic index is 64 of 110 passages embedded");
  * a complete index names the semantic path and declares no fallback;
  * no embedder at all is declared as such, never left to look like a choice;
  * a cache the start refused names its cause in the record, as in the log.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from intergen import glass
from intergen.tests import glass_rows
from intergen.tests.test_glass_decision_path import _paths, _router, state  # noqa: F401
from intergen.tests.test_wiki_index_says_why_its_cache_was_not_used import (
    IDENTITY, _Recorder, _start,
)
from intergen.tests.test_wiki_startup_embedding import _BigWiki
from intergen.wiki_retrieval import WikiRetrieval

QUESTION = "passage5 passage6 passage7 passage8"


def _note(wr: WikiRetrieval, query: str = QUESTION) -> dict:
    with glass.route_path():
        wr.retrieve(query)
        return glass.path_take_note("retrieval", store="wiki", query=query)


class TheRecordDeclaresTheIndex(unittest.TestCase):

    def test_an_incomplete_index_declares_the_keyword_fallback(self):
        with TemporaryDirectory() as tmp:
            wr = _start(_BigWiki(tmp), None, _Recorder(answers=2))
            note = _note(wr)
            self.assertEqual(note.get("backend"), "keyword")
            self.assertEqual(note.get("index", {}).get("passages"), 110)
            self.assertEqual(note["index"].get("embedded"), 64)
            self.assertIs(note["index"].get("complete"), False)
            self.assertIn("64 of 110 passages embedded", note.get("fallback", ""))

    def test_a_complete_index_names_the_semantic_path(self):
        with TemporaryDirectory() as tmp:
            wr = _start(_BigWiki(tmp), None, _Recorder())
            note = _note(wr)
            self.assertEqual(note.get("backend"), "embedding")
            self.assertEqual(note.get("index", {}).get("embedded"), 110)
            self.assertIs(note["index"].get("complete"), True)
            self.assertNotIn("fallback", note)

    def test_no_embedder_is_declared_as_such(self):
        with TemporaryDirectory() as tmp:
            wr = _BigWiki(tmp).retrieval(None)
            note = _note(wr)
            self.assertEqual(note.get("backend"), "keyword")
            self.assertIn("no embedder", note.get("fallback", ""))
            self.assertEqual(note.get("index", {}).get("embedded"), 0)

    def test_a_refused_cache_names_its_cause_in_the_record(self):
        with TemporaryDirectory() as tmp:
            wiki = _BigWiki(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            _start(wiki, cache, _Recorder(answers=2))
            wr = _start(wiki, cache, _Recorder(answers=1),
                        identity="other-model:def456")
            note = _note(wr)
            at_start = note.get("index", {}).get("cache_at_start", "")
            self.assertIn("key mismatch", at_start)
            self.assertIn("the embedding model changed", at_start)
            self.assertIn("32 of 110 passages embedded", note.get("fallback", ""))

    def test_a_resumed_index_says_so_in_the_record(self):
        with TemporaryDirectory() as tmp:
            wiki = _BigWiki(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            _start(wiki, cache, _Recorder(answers=2))
            wr = _start(wiki, cache, _Recorder(answers=1))
            note = _note(wr)
            self.assertIn("resumed", note.get("index", {}).get("cache_at_start", ""))
            self.assertEqual(note["index"].get("embedded"), 96)


def test_the_routers_retrieval_entry_carries_the_declaration(state, tmp_path):
    wiki = _BigWiki(str(tmp_path / "wiki"))
    r = _router()
    r._howto = None
    r._wiki_retrieval = WikiRetrieval(wiki.citations(), embedder=_Recorder(answers=2),
                                      cache_dir=None, embedder_identity=IDENTITY)
    r.route("passage5 passage6 passage7 passage8 passage9")
    entries = [e for e in _paths(state)[0]["retrieval"] if e.get("store") == "wiki"]
    assert len(entries) == 1
    entry = entries[0]
    assert entry["backend"] == "keyword"
    assert "index" in entry and "fallback" in entry, entry
    assert entry["index"]["embedded"] == 64 and entry["index"]["passages"] == 110
    assert entry["index"]["complete"] is False
    assert "64 of 110 passages embedded" in entry["fallback"]
    json.dumps(entry)   # the record is written as JSON


def test_the_wiki_lookup_row_names_its_path_scores_and_page(state, tmp_path):
    wiki = _BigWiki(str(tmp_path / "wiki"))
    router = _router()
    router._howto = None
    router._wiki_retrieval = WikiRetrieval(
        wiki.citations(), embedder=_Recorder(answers=2),
        cache_dir=None, embedder_identity=IDENTITY)
    router.route("passage5 passage6 passage7 passage8 passage9")
    rows = [row for row in glass_rows.read(state)
            if row.get("phase") == "decision"
            and row.get("event") == "wiki_lookup"]
    assert len(rows) == 1, rows
    detail = rows[0]["detail"]
    print("wiki_lookup_row", repr(detail), flush=True)
    assert detail["backend"] == "keyword"
    assert detail["candidates"]
    assert all("page" in candidate and "score" in candidate
               for candidate in detail["candidates"])
    assert detail["admitted"] is True
    assert detail["page"]


if __name__ == "__main__":
    unittest.main()
