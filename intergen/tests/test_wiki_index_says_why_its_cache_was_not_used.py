# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A documentation-index cache that is not used says exactly why.

The defect (measured 2026-10-29 on a machine serving the 9B model). A cache
that was present but not used was one INFO line naming three possible causes
at once ("the verified pages, the embedding model or the index format
changed"); on that machine it sent every grounding of the firing through the
keyword path with nothing saying which of the three it was. And the key was computed from the page hashes, the model and
a format number, not from the passage text the vectors were computed over, so
a change of the text extraction with the same verified pages would have loaded
vectors of the old text — unless someone remembered to bump the number.

What is pinned here, on a throwaway verified wiki with a recording embedder:

  * the key binds the passage text itself: an extraction change with the same
    verified pages is never served from the old vectors, and says so;
  * a cache that is not used is a WARNING naming the cause — the model, the
    pages by name, the passage text or the index format;
  * a first start with no cache at all is not a warning.
"""

from __future__ import annotations

import json
import logging
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from intergen import wiki_retrieval as wr_mod
from intergen.tests.test_wiki_retrieval import _Fixture
from intergen.wiki_retrieval import WikiRetrieval

IDENTITY = "nomic-embed-text-v1.5:abc123"
LOGGER = "intergen.wiki_retrieval"


class _ProcessKilled(BaseException):
    """The daemon dying mid-request: nothing after it runs."""


class _Recorder:
    """An embedder that answers ``answers`` requests and then nothing (the
    server went away), or dies on request ``dies_on``; records the texts of
    every request it answered."""

    DIM = 8

    def __init__(self, answers: "int | None" = None, dies_on: "int | None" = None):
        self.answers = answers
        self.dies_on = dies_on
        self.requests = 0
        self.embedded: list[str] = []

    def __call__(self, texts):
        self.requests += 1
        if self.dies_on is not None and self.requests == self.dies_on:
            raise _ProcessKilled()
        if self.answers is not None and self.requests > self.answers:
            return None
        self.embedded.extend(texts)
        return [[float((len(t) + i) % 11) + 1.0 for i in range(self.DIM)]
                for t in texts]


def _start(wiki, cache, embedder, identity=IDENTITY):
    return WikiRetrieval(wiki.citations(), embedder=embedder, cache_dir=cache,
                         embedder_identity=identity)


def _messages(cm, level: "str | None" = None) -> list[str]:
    return [r.getMessage() for r in cm.records
            if level is None or r.levelname == level]


class ACacheThatIsNotUsedSaysWhy(unittest.TestCase):

    def test_a_changed_model_is_named(self):
        with TemporaryDirectory() as tmp:
            fx = _Fixture(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            _start(fx, cache, _Recorder())
            emb = _Recorder()
            with self.assertLogs(LOGGER, level="INFO") as cm:
                _start(fx, cache, emb, identity="other-model:def456")
            self.assertGreater(emb.requests, 0)
            self.assertTrue(any("the embedding model changed" in m
                                and IDENTITY in m and "other-model:def456" in m
                                for m in _messages(cm, "WARNING")), _messages(cm))

    def test_the_key_binds_the_passage_text(self):
        with TemporaryDirectory() as tmp:
            fx = _Fixture(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            _start(fx, cache, _Recorder())
            real = wr_mod.html_to_text
            emb = _Recorder()
            with mock.patch.object(wr_mod, "html_to_text",
                                   lambda html, source="": real(html, source=source)
                                   + " an extraction change"):
                with self.assertLogs(LOGGER, level="INFO") as cm:
                    wr = _start(fx, cache, emb)
            self.assertGreater(emb.requests, 0,
                               "vectors of the old passage text were loaded")
            self.assertTrue(wr.embeddings_ready)
            self.assertTrue(any("the passage text changed" in m
                                for m in _messages(cm, "WARNING")), _messages(cm))

    def test_a_changed_page_is_named(self):
        with TemporaryDirectory() as tmp:
            fx = _Fixture(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            _start(fx, cache, _Recorder())
            fx._write(fx.pkg_rel, "<html><body><main><h1>Package Manager</h1>"
                      "<p>pkm now also upgrades packages.</p></main></body></html>")
            pages = {fx.disk_rel: fx._sha(fx.disk_rel), fx.pkg_rel: fx._sha(fx.pkg_rel)}
            (fx.root / "pages-manifest.json").write_text(
                json.dumps({"manifest_version": 1, "pages": pages}), encoding="utf-8")
            with self.assertLogs(LOGGER, level="INFO") as cm:
                _start(fx, cache, _Recorder())
            warned = _messages(cm, "WARNING")
            self.assertTrue(any("1 verified page changed" in m
                                and fx.pkg_rel in m and fx.disk_rel not in m
                                for m in warned), _messages(cm))

    def test_a_cache_of_the_previous_format_is_named(self):
        with TemporaryDirectory() as tmp:
            fx = _Fixture(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            wr = _start(fx, cache, _Recorder())
            header = json.loads((cache / "index.json").read_text())
            (cache / "index.json").write_text(json.dumps({
                "format": 1, "key": "0" * 64, "embedder": IDENTITY,
                "chunks": wr.chunk_count,
                "vectors_sha256": header["vectors_sha256"]}))
            emb = _Recorder()
            with self.assertLogs(LOGGER, level="INFO") as cm:
                _start(fx, cache, emb)
            self.assertGreater(emb.requests, 0)
            self.assertTrue(any("index format 1" in m
                                for m in _messages(cm, "WARNING")), _messages(cm))

    def test_a_cache_not_read_for_any_reason_is_a_warning(self):
        with TemporaryDirectory() as tmp:
            fx = _Fixture(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            _start(fx, cache, _Recorder())
            header = json.loads((cache / "index.json").read_text())
            header["chunks"] += 1
            (cache / "index.json").write_text(json.dumps(header))
            with self.assertLogs(LOGGER, level="INFO") as cm:
                _start(fx, cache, _Recorder())
            not_read = [r for r in cm.records if "not read" in r.getMessage()]
            self.assertTrue(not_read, _messages(cm))
            self.assertTrue(all(r.levelno == logging.WARNING for r in not_read),
                            [(r.levelname, r.getMessage()) for r in not_read])

    def test_a_first_start_with_no_cache_is_not_a_warning(self):
        with TemporaryDirectory() as tmp:
            fx = _Fixture(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            with self.assertLogs(LOGGER, level="INFO") as cm:
                _start(fx, cache, _Recorder())
            self.assertEqual(_messages(cm, "WARNING"), [])
            self.assertTrue(any("no index cache" in m for m in _messages(cm)))


if __name__ == "__main__":
    unittest.main()
