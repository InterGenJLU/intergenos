# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A rendered wiki page's indexed text is its article, and nothing before it.

The defect (measured 2026-11-03 on the installed wiki: 88 verified pages,
2,184 passages). The extractor keeps only ``<main>`` once it has seen one, but
it kept everything it had collected BEFORE the first ``<main>`` start tag. A
rendered mdBook page opens with three pieces of page furniture ahead of the
article: the keyboard-help overlay ("Keyboard shortcuts Press ← or → to
navigate between chapters ..."), the theme menu ("Auto Light Rust Coal Navy
Ayu") and the book title of the menu bar. None of them is in a skipped tag, so
all three opened the first passage of 87 of the 88 pages, 91 passages in all.

What it cost: on the keyword path the first passage of a page wins a tie among
that page's passages, so a question answered by a page's opening was grounded
on a passage whose first forty words are keyboard help. Two of the eight
questions probed on 2026-10-28 ("how does the assistant keep my data on this
machine", "how do I limit what the assistant is allowed to do") were grounded
that way on the Constraining page; the same two reproduce on a second
machine's installed wiki at score 0.75 and 0.667 against the 0.45 threshold.

What is pinned here, on pages shaped like the rendered book:

  * the text of a page with a ``<main>`` is the text inside it — the overlay,
    the theme menu and the menu title are not indexed;
  * a page with no ``<main>`` keeps its non-chrome text, as before;
  * the eight questions of that probe, over a wiki of such pages on the
    keyword path, are never handed a passage that carries the page furniture,
    and the two that were are each grounded on the article's opening.
"""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from intergen.tests.test_wiki_retrieval import _good_verify
from intergen.wiki_citations import WikiCitations
from intergen.wiki_retrieval import WikiRetrieval, html_to_text

# The furniture of a rendered page, in the order and nesting the book
# renders it ahead of the article (the installed assistant/constraining.html).
_BEFORE_THE_ARTICLE = """\
<!DOCTYPE HTML>
<html lang="en" class="navy sidebar-visible" dir="ltr">
    <head>
        <meta charset="UTF-8">
        <title>{title} - InterGenOS Wiki</title>
    </head>
    <body>
    <div id="mdbook-help-container">
        <div id="mdbook-help-popup">
            <h2 class="mdbook-help-title">Keyboard shortcuts</h2>
            <div>
                <p>Press <kbd>←</kbd> or <kbd>→</kbd> to navigate between chapters</p>
                <p>Press <kbd>S</kbd> or <kbd>/</kbd> to search in the book</p>
                <p>Press <kbd>?</kbd> to show this help</p>
                <p>Press <kbd>Esc</kbd> to hide this help</p>
            </div>
        </div>
    </div>
    <div id="mdbook-body-container">
        <script>let theme = localStorage.getItem('mdbook-theme');</script>
        <nav id="mdbook-sidebar" class="sidebar" aria-label="Table of contents">
            <div class="sidebar-scrollbox">Overview Install Packages Assistant</div>
        </nav>
        <div id="mdbook-page-wrapper" class="page-wrapper">
            <div class="page">
                <div id="mdbook-menu-bar" class="menu-bar">
                    <div class="left-buttons">
                        <ul id="mdbook-theme-list" class="theme-popup" aria-label="Themes" role="menu">
                            <li role="none"><button role="menuitem" class="theme">Auto</button></li>
                            <li role="none"><button role="menuitem" class="theme">Light</button></li>
                            <li role="none"><button role="menuitem" class="theme">Rust</button></li>
                            <li role="none"><button role="menuitem" class="theme">Coal</button></li>
                            <li role="none"><button role="menuitem" class="theme">Navy</button></li>
                            <li role="none"><button role="menuitem" class="theme">Ayu</button></li>
                        </ul>
                    </div>
                    <h1 class="menu-title">InterGenOS Wiki</h1>
                    <div class="right-buttons">
                        <a href="../print.html" title="Print this book" aria-label="Print this book"></a>
                    </div>
                </div>
                <div id="mdbook-search-wrapper" class="hidden">
                    <form id="mdbook-searchbar-outer" class="searchbar-outer">
                        <input type="search" id="mdbook-searchbar" name="searchbar" placeholder="Search this book ...">
                    </form>
                    <div id="mdbook-searchresults-outer" class="searchresults-outer hidden">
                        <div id="mdbook-searchresults-header" class="searchresults-header"></div>
                        <ul id="mdbook-searchresults"></ul>
                    </div>
                </div>
                <div id="mdbook-content" class="content">
                    <main>
"""
_AFTER_THE_ARTICLE = """\
                    </main>
                    <nav class="nav-wrapper" aria-label="Page navigation">Previous Next</nav>
                </div>
            </div>
        </div>
    </div>
    </body>
</html>
"""

# Words of the furniture that no article below contains.
_FURNITURE = ("Keyboard shortcuts", "navigate between chapters",
              "Press Esc to hide this help", "Auto Light Rust Coal Navy Ayu",
              "InterGenOS Wiki")


def _page(title: str, article: str) -> str:
    return _BEFORE_THE_ARTICLE.format(title=title) + article + _AFTER_THE_ARTICLE


def _filler(topic: str, count: int) -> str:
    return " ".join(f"{topic}{i}" for i in range(count))


# Three pages, each longer than one passage, whose OPENING answers the two
# questions that were grounded on the overlay, and whose later sections answer
# the others.
_CONSTRAINING = _page("Constraining", (
    "<h1>Constraining InterGen</h1>"
    "<p>This page covers three things: how the assistant already constrains "
    "itself, how you limit what it is allowed to do, and how it keeps your data "
    "on this machine. Everything it does runs on your own machine.</p>"
    f"<p>{_filler('limits', 150)}</p>"
    "<h2>Permission</h2><p>Updates and service changes need permission: they go "
    "through an authorization prompt, which is why you are asked before "
    "anything changes. Root access is never held by the assistant.</p>"
    f"<p>{_filler('policy', 150)}</p>"))
_EXPLANATIONS = _page("Explanations", (
    "<h1>Explanations</h1><p>The safety layer is the part of the assistant that "
    "screens each answer before you see it.</p>"
    f"<p>{_filler('screens', 150)}</p>"
    "<p>Why not just use sudo to update the system yourself? You can; the "
    "assistant will not do it for you.</p>"
    f"<p>{_filler('trust', 150)}</p>"))
_PROVIDER = _page("Frontier Provider Setup", (
    "<h1>Frontier Provider Setup</h1><p>What the assistant can send off this "
    "machine: nothing, unless you configure a provider and approve each "
    "request.</p>"
    f"<p>{_filler('provider', 150)}</p>"
    "<p>Disk space is shown by the storage tools.</p>"))

# The eight questions of the 2026-10-28 probe, in its order.
QUESTIONS = (
    "why do you need permission to change things",
    "why can't you just use sudo to update the system",
    "do you have root access on this system",
    "what's taking up all my disk space",
    "what does the assistant send off this machine",
    "how does the assistant keep my data on this machine",
    "what is the safety layer",
    "how do I limit what the assistant is allowed to do",
)
# The two the overlay grounded, and the page whose opening answers them.
OVERLAY_GROUNDED = {
    "how does the assistant keep my data on this machine":
        "assistant/constraining.html",
    "how do I limit what the assistant is allowed to do":
        "assistant/constraining.html",
}


class _RenderedWiki:
    def __init__(self, tmp: str):
        self.root = Path(tmp)
        pages = {}
        for rel, html in (("assistant/constraining.html", _CONSTRAINING),
                          ("assistant/explanations.html", _EXPLANATIONS),
                          ("assistant/frontier-provider-setup.html", _PROVIDER)):
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(html, encoding="utf-8")
            pages[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        (self.root / "pages-manifest.json").write_text(
            json.dumps({"manifest_version": 1, "pages": pages}), encoding="utf-8")
        (self.root / "pages-manifest.json.asc").write_text("sig", encoding="utf-8")

    def retrieval(self) -> WikiRetrieval:
        return WikiRetrieval(WikiCitations(doc_root=str(self.root),
                                           gpg_verify=_good_verify))


class TheIndexedTextIsTheArticle(unittest.TestCase):

    def test_the_text_before_main_is_not_kept(self):
        text = html_to_text(_CONSTRAINING, source="assistant/constraining.html")
        for words in _FURNITURE:
            self.assertNotIn(words, text)
        self.assertTrue(text.startswith("Constraining InterGen This page covers"),
                        text[:120])

    def test_a_page_with_no_main_keeps_its_text(self):
        text = html_to_text("<html><body><div>Before</div><p>The body text.</p>"
                            "<nav>Skipped chrome</nav></body></html>")
        self.assertEqual(text, "Before The body text.")

    def test_text_outside_main_is_dropped_on_either_side(self):
        text = html_to_text("<html><body><p>Lead text</p><main><h1>Title</h1>"
                            "<p>One <b>bold</b> word.</p></main><p>Tail</p>"
                            "</body></html>")
        self.assertEqual(text, "Title One bold word.")


class TheEightQuestionsAreGroundedOnTheArticle(unittest.TestCase):

    def test_no_passage_in_the_index_carries_the_furniture(self):
        with TemporaryDirectory() as tmp:
            wr = _RenderedWiki(tmp).retrieval()
            self.assertGreater(wr.chunk_count, 6)
            carrying = [c.rel_html for c in wr._chunks
                        if any(w in c.text for w in _FURNITURE)]
            self.assertEqual(carrying, [])

    def test_the_eight_questions_are_never_handed_the_furniture(self):
        with TemporaryDirectory() as tmp:
            wr = _RenderedWiki(tmp).retrieval()
            handed = {}
            for q in QUESTIONS:
                hit = wr.retrieve(q)
                if hit is not None:
                    handed[q] = hit
                    for words in _FURNITURE:
                        self.assertNotIn(words, hit.passage, q)
            for q, page in OVERLAY_GROUNDED.items():
                self.assertIn(q, handed, f"{q!r} was not grounded at all")
                self.assertEqual(handed[q].rel_html, page)
                self.assertTrue(handed[q].passage.startswith(
                    "Constraining InterGen This page covers"),
                    handed[q].passage[:120])


if __name__ == "__main__":
    unittest.main()
