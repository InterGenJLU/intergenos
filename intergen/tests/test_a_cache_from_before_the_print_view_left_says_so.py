# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A cache refused because the pages left out of the index changed says so.

The defect (found by probe 2026-11-03, before any machine met it). Once the
print view leaves the index, every on-disk index cache written while it was
indexed is refused at the next start, as it must be: its passages are not
the index's. But the cache recorded nothing about which verified pages were
left out, so the only cause the start could name was "the passage text
changed with the same verified pages (the text extraction changed)", a wrong
cause, in the log and in every grounding record, on every machine, once.

The pages left out are now part of what the cache records and of its key,
and a refusal they explain names them.

What is pinned here:

  * a cache written while the print view was indexed is refused naming the
    change in the pages left out, and not the text extraction;
  * a cache written by the same index is still read;
  * a cache whose passages changed for another reason still names that.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from intergen import wiki_retrieval as wr_mod
from intergen.tests.test_the_print_view_is_verified_and_not_indexed import _Book
from intergen.tests.test_wiki_retrieval import _fake_embed
from intergen.wiki_retrieval import WikiRetrieval

IDENTITY = "nomic-embed-text-v1.5:abc123"


def _start(book, cache):
    return WikiRetrieval(book.citations(), embedder=_fake_embed, cache_dir=cache,
                         embedder_identity=IDENTITY)


class ARefusedCacheNamesThePagesLeftOut(unittest.TestCase):

    def test_a_cache_from_while_the_print_view_was_indexed_names_that(self):
        with TemporaryDirectory() as tmp:
            book, cache = _Book(tmp + "/wiki"), Path(tmp) / "cache"
            with mock.patch.object(wr_mod, "_PAGES_NOT_INDEXED", frozenset()):
                before = _start(book, cache)
            self.assertEqual(before.chunk_count, 3)
            self.assertTrue(before.embeddings_ready)
            with self.assertLogs("intergen.wiki_retrieval", level="WARNING") as cm:
                after = _start(book, cache)
            said = "\n".join(r.getMessage() for r in cm.records)
            self.assertIn("the pages left out of the index changed (none -> "
                          "print.html)", said)
            self.assertNotIn("text extraction", said)
            self.assertIn("the pages left out of the index changed",
                          after._cache_at_start)
            self.assertEqual(after.chunk_count, 2)

    def test_a_cache_written_by_the_same_index_is_still_read(self):
        with TemporaryDirectory() as tmp:
            book, cache = _Book(tmp + "/wiki"), Path(tmp) / "cache"
            _start(book, cache)
            again = _start(book, cache)
            self.assertTrue(again._cache_at_start.startswith("loaded:"),
                            again._cache_at_start)
            self.assertTrue(again.embeddings_ready)

    def test_passages_changed_for_another_reason_still_name_that(self):
        with TemporaryDirectory() as tmp:
            book, cache = _Book(tmp + "/wiki"), Path(tmp) / "cache"
            _start(book, cache)
            with mock.patch.object(wr_mod, "html_to_text",
                                   lambda html, source="": "other words"):
                with self.assertLogs("intergen.wiki_retrieval",
                                     level="WARNING") as cm:
                    _start(book, cache)
            said = "\n".join(r.getMessage() for r in cm.records)
            self.assertIn("the text extraction changed", said)
            self.assertNotIn("left out of the index changed", said)


if __name__ == "__main__":
    unittest.main()
