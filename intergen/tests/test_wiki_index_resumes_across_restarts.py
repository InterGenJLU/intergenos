# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The documentation index's embedding progress survives a restart.

The defect (measured 2026-10-29 on two installed machines). The on-disk cache
was written only once the WHOLE corpus was embedded. On a machine whose
embedder does one 32-passage request per pass, the 2,184 passages need about
seventy passes, so a daemon restarted before the last of them had embedded
nothing it could keep: every start began again at passage 0, and the keyword
path served for the whole of every daemon's life.

What is pinned here, on a throwaway verified wiki of 110 passages (four
requests of 32) with recording embedders:

  * a start that cannot finish writes what it embedded, owner-only, and the
    next start resumes from there: no passage is embedded twice across
    restarts, and a resumed index that completes is loaded whole next time;
  * progress is written within a pass as well as at its end, so a process
    that dies mid-pass keeps what it had embedded before the last write;
  * a partial index computed for another model, or whose vectors no longer
    match their hash, is never resumed, and the refusal is a WARNING that
    names why.
"""


from __future__ import annotations

import json
import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from intergen import wiki_retrieval as wr_mod
from intergen.tests.test_wiki_index_says_why_its_cache_was_not_used import (
    LOGGER, _ProcessKilled, _Recorder, _messages, _start,
)
from intergen.tests.test_wiki_startup_embedding import _BigWiki


class TheProgressSurvivesARestart(unittest.TestCase):

    def test_the_corpus_needs_four_requests(self):
        with TemporaryDirectory() as tmp:
            wr = _start(_BigWiki(tmp), None, _Recorder())
            self.assertEqual(wr.chunk_count, 110)

    def test_a_start_that_cannot_finish_writes_its_progress(self):
        with TemporaryDirectory() as tmp:
            cache = Path(tmp) / "state" / "wiki-index"
            wr = _start(_BigWiki(tmp), cache, _Recorder(answers=2))
            self.assertFalse(wr.embeddings_ready)
            header_path = cache / "index.json"
            self.assertTrue(header_path.exists(), "no progress was written")
            header = json.loads(header_path.read_text())
            self.assertEqual((header["embedded"], header["chunks"]), (64, 110))
            self.assertEqual(stat.S_IMODE(cache.stat().st_mode), 0o700)
            for p in cache.iterdir():
                self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600, p)

    def test_the_next_start_resumes_where_the_last_one_stopped(self):
        with TemporaryDirectory() as tmp:
            wiki = _BigWiki(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            first = _start(wiki, cache, _Recorder(answers=2))
            again = _Recorder()
            with self.assertLogs(LOGGER, level="INFO") as cm:
                wr = _start(wiki, cache, again)
            self.assertTrue(wr.embeddings_ready)
            self.assertEqual(again.embedded[0], first._chunks[64].text,
                             "the second start began again at passage 0")
            self.assertEqual(len(again.embedded), 110 - 64)
            self.assertTrue(any("resumed" in m and "64 of 110" in m
                                for m in _messages(cm)), _messages(cm))

    def test_a_resumed_index_that_completes_is_loaded_whole_next_time(self):
        with TemporaryDirectory() as tmp:
            wiki = _BigWiki(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            _start(wiki, cache, _Recorder(answers=2))
            _start(wiki, cache, _Recorder())
            third = _Recorder()
            wr = _start(wiki, cache, third)
            self.assertTrue(wr.embeddings_ready)
            self.assertEqual(third.requests, 0)

    def test_no_passage_is_embedded_twice_across_restarts(self):
        with TemporaryDirectory() as tmp:
            wiki = _BigWiki(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            seen: list[str] = []
            for _ in range(4):
                emb = _Recorder(answers=1)
                wr = _start(wiki, cache, emb)
                seen.extend(emb.embedded)
            self.assertTrue(wr.embeddings_ready)
            self.assertEqual(seen, [c.text for c in wr._chunks])

    def test_progress_is_kept_when_the_process_dies_mid_pass(self):
        with TemporaryDirectory() as tmp:
            wiki = _BigWiki(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            with mock.patch.object(wr_mod, "_PROGRESS_SAVE_INTERVAL_S", 0.0,
                                   create=True):
                with self.assertRaises(_ProcessKilled):
                    _start(wiki, cache, _Recorder(dies_on=3))
            again = _Recorder()
            wr = _start(wiki, cache, again)
            self.assertTrue(wr.embeddings_ready)
            self.assertEqual(len(again.embedded), 110 - 64,
                             "the work before the process died was lost")

    def test_a_partial_index_from_another_model_is_not_resumed(self):
        with TemporaryDirectory() as tmp:
            wiki = _BigWiki(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            first = _start(wiki, cache, _Recorder(answers=2))
            again = _Recorder()
            with self.assertLogs(LOGGER, level="INFO") as cm:
                _start(wiki, cache, again, identity="other-model:def456")
            self.assertEqual(again.embedded[0], first._chunks[0].text)
            warned = _messages(cm, "WARNING")
            self.assertTrue(any("the embedding model changed" in m
                                and "nomic-embed-text-v1.5:abc123" in m
                                and "other-model:def456" in m
                                for m in warned), _messages(cm))

    def test_a_tampered_partial_index_is_not_resumed(self):
        with TemporaryDirectory() as tmp:
            wiki = _BigWiki(tmp)
            cache = Path(tmp) / "state" / "wiki-index"
            first = _start(wiki, cache, _Recorder(answers=2))
            vec = cache / "index.npy"
            self.assertTrue(vec.exists(), "no progress was written")
            data = bytearray(vec.read_bytes())
            data[-1] ^= 0xFF
            vec.write_bytes(bytes(data))
            again = _Recorder()
            with self.assertLogs(LOGGER, level="INFO") as cm:
                _start(wiki, cache, again)
            self.assertEqual(again.embedded[0], first._chunks[0].text)
            self.assertTrue(any("hash" in m for m in _messages(cm, "WARNING")),
                            _messages(cm))


if __name__ == "__main__":
    unittest.main()
