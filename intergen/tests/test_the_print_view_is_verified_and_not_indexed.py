# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The book's single-page print view is verified, and left out of the index.

The defect (measured 2026-11-03 on an installed wiki, 88 pages). The print
view, print.html, repeats every other page of the book in one document, so it
was 1,055 of the index's 2,157 passages: about half of everything a machine
embedded at every cold start was a second copy of the book. It competed with
the page a passage came from and won 2 of 6 semantic admissions and 1 of 7
keyword ones, and an answer grounded in it cited the whole book for a
sentence of one page.

What is pinned here:

  * no indexed passage comes from the print view, and the index is the one
    the same book builds without it;
  * a question whose words span two pages is answered from a page, where the
    print view, holding both, used to win;
  * the print view is still read and verified at every index build: a
    tampered copy is reported as one, it stays citable by its path while it
    verifies, and the cache key still covers its pinned hash.
"""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from intergen.tests.test_wiki_retrieval import _DISK_HTML, _PKG_HTML, _good_verify
from intergen.wiki_citations import WikiCitations
from intergen.wiki_retrieval import WikiRetrieval

PRINT = "print.html"
DISK = "install/disk-encryption.html"
PKG = "packages/package-manager.html"


def _main(html: str) -> str:
    return html.split("<main>", 1)[1].split("</main>", 1)[0]


# What the book builder writes: every page's article, one after the other.
_PRINT_HTML = ("<html><body><main>" + _main(_DISK_HTML) + _main(_PKG_HTML)
               + "</main></body></html>")


class _Book:
    """A throwaway installed wiki: two pages, optionally the print view, and a
    signed manifest pinning every page written."""

    def __init__(self, tmp: str, with_print: bool = True):
        self.root = Path(tmp)
        pages = {DISK: _DISK_HTML, PKG: _PKG_HTML}
        if with_print:
            pages[PRINT] = _PRINT_HTML
        pins = {}
        for rel, html in pages.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(html, encoding="utf-8")
            pins[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        (self.root / "pages-manifest.json").write_text(
            json.dumps({"manifest_version": 1, "pages": pins}), encoding="utf-8")
        (self.root / "pages-manifest.json.asc").write_text("sig", encoding="utf-8")
        self.pins = pins

    def citations(self) -> WikiCitations:
        return WikiCitations(doc_root=str(self.root), gpg_verify=_good_verify)

    def retrieval(self) -> WikiRetrieval:
        return WikiRetrieval(self.citations(), embedder=None)


def _passages(wr: WikiRetrieval) -> list[tuple[str, str]]:
    return [(c.rel_html, c.text) for c in wr._chunks]


class ThePrintViewIsNotIndexed(unittest.TestCase):

    def test_no_passage_comes_from_the_print_view(self):
        with TemporaryDirectory() as a, TemporaryDirectory() as b:
            with_print = _Book(a).retrieval()
            without = _Book(b, with_print=False).retrieval()
            self.assertNotIn(PRINT, {rel for rel, _ in _passages(with_print)})
            self.assertEqual(_passages(with_print), _passages(without))
            self.assertEqual(with_print.chunk_count, 2)

    def test_a_question_spanning_two_pages_is_answered_from_a_page(self):
        with TemporaryDirectory() as tmp:
            hit = _Book(tmp).retrieval().retrieve("cryptsetup firefox")
            self.assertIsNotNone(hit)
            self.assertIn(hit.rel_html, (DISK, PKG))

    def test_the_index_build_says_what_it_left_out(self):
        with TemporaryDirectory() as tmp:
            with self.assertLogs("intergen.wiki_retrieval", level="INFO") as cm:
                _Book(tmp).retrieval()
            said = "\n".join(r.getMessage() for r in cm.records)
            self.assertIn("indexed 2 passage(s) from 2 verified page(s)", said)
            self.assertIn("left out of the index: print.html", said)


class ThePrintViewIsStillVerified(unittest.TestCase):

    def test_a_tampered_print_view_is_reported_at_the_index_build(self):
        with TemporaryDirectory() as tmp:
            book = _Book(tmp)
            (book.root / PRINT).write_text(_PRINT_HTML + "<!-- x -->",
                                           encoding="utf-8")
            with self.assertLogs("intergen.wiki_citations", level="ERROR") as cm:
                wr = book.retrieval()
            self.assertTrue(any("print.html does not match its pinned sha256"
                                in r.getMessage() for r in cm.records),
                            [r.getMessage() for r in cm.records])
            self.assertEqual(wr.chunk_count, 2)

    def test_the_print_view_is_citable_by_its_path_only_while_it_verifies(self):
        with TemporaryDirectory() as tmp:
            book = _Book(tmp)
            citations = book.citations()
            self.assertIsNotNone(citations.cite_page(PRINT))
            (book.root / PRINT).write_text(_PRINT_HTML + "<!-- x -->",
                                           encoding="utf-8")
            with self.assertLogs("intergen.wiki_citations", level="ERROR"):
                self.assertIsNone(citations.cite_page(PRINT))

    def test_the_cache_key_still_covers_the_print_view(self):
        with TemporaryDirectory() as tmp:
            book = _Book(tmp)
            wr = WikiRetrieval(book.citations(), embedder=None,
                               embedder_identity="nomic-embed-text-v1.5:abc123")
            self.assertEqual(wr._material["pages"], dict(sorted(book.pins.items())))


if __name__ == "__main__":
    unittest.main()
