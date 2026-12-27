# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Free-form retrieval over the installed wiki — grounded, cited, fail-closed.

The curated teaching corpus (:mod:`intergen.howto`) answers the high-frequency,
high-risk how-tos with hand-verified answers. This module covers the LONG TAIL:
when no curated ``HowtoEntry`` matches, InterGen searches the INSTALLED wiki
(the ``intergenos-wiki`` package payload), retrieves the best-matching page
passage, and hands it back so the freeform answer is grounded in — and CITES —
real documentation instead of the 2B improvising from its weights.

SECURITY — the retrieval NEVER surfaces an unverified page. Both the page
inventory AND the per-page integrity pins come from the SAME signed manifest the
citation path already trusts (:mod:`intergen.wiki_citations`), so this module is
a *reader* of that trust chain, never a second implementation of it:

  * INDEX-BUILD gate — a page enters the retrieval index only via
    ``WikiCitations.read_verified_page`` (read-once-then-hash against the pinned
    sha256). A tampered / unsigned / unreadable page is excluded from the index
    entirely, so it can neither be RETRIEVED (grounded-from) nor CITED. This is
    the strict fail-closed reading: we do not merely withhold the citation, we
    refuse to launder unverifiable bytes into InterGen's voice at all.
  * CITE-TIME re-gate — a hit is only returned with a citation after
    ``WikiCitations.cite_page`` re-verifies the page. A verification failure
    yields NO hit (honest fallback), never a fabricated reference.
  * BELOW-THRESHOLD — a weak best-match is treated as "the wiki has no answer":
    :meth:`retrieve` returns ``None``. The caller then answers without a wiki
    citation (honest no-answer) rather than dressing a guess as a sourced fact.
  * ANSWER-SUPPORT gate — a hit means the RETRIEVER judged a page relevant and
    the passage went into the prompt. It does NOT mean the ANSWER used it: the
    model may ignore the passage entirely and answer from its own weights, and
    citing the page then claims a provenance the answer does not have. So the
    caller emits the citation only when :func:`answer_used_passage` says the
    answer text demonstrably draws on the passage; an answer that consulted
    nothing carries no Source block at all. Origin: a locally-served poem
    request that arrived with a citation to a provider-setup page it never read.

Retrieval reuses the howto machinery (RAG over the SAME injected ``nomic-embed``
callable, with a deterministic keyword-overlap fallback when the embedder is
down) so the daemon degrades gracefully and never goes dark. With no verified
manifest installed (dev/from-source box) the index is empty and every query
returns ``None`` — the feature is simply off, exactly like citations.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import stat
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from intergen import glass
from intergen.passage_words import PassageWords

if TYPE_CHECKING:  # numpy is an embedding-path-only dep (kept out of import)
    import numpy as np

    from intergen.wiki_citations import WikiCitations

logger = logging.getLogger(__name__)


def _np():
    """Import numpy lazily (embedding path only), mirroring intergen.howto /
    intergen.semantic — the module stays importable on a first-run box before the
    AI runtime deps land; retrieval degrades to the keyword fallback."""
    import numpy as np
    return np


# TWO SEARCHES, JOINED BY RANK. A passage is searched for by meaning (the cosine
# of the embeddings) and by the request's own words (intergen/passage_words.py),
# and the one that stands best in both is handed over: each search gives a
# passage 1 / (_JOINED_BY_RANK + its rank), and the sums are compared, so the two
# scores, which are on no common scale, never are.
_JOINED_BY_RANK = 60
# TWO FLOORS, and a passage under either is "the wiki has no answer": the caller
# then answers without a page rather than with one that is about something else.
# The first is on its cosine; the second is the part of the request's words, by
# weight, that stands on its page. Measured 2026-12-23 on the 131 requests of a
# full run that are the manual's to answer, each passage read against the
# request (the manual holds the answer to 95): 57 got the right passage and 18 a
# page about something else, where the cosine alone at its floor of 0.62 gave 47
# and 21. Only the right passage helps: of the answers written with it 128 of 181
# were right, with another passage of its page 1 of 30, with a wrong page 5 of 74.
DEFAULT_THRESHOLD = 0.59
LEAST_SHARE = 1 / 3
# The keyword fallback (embedder unavailable) is a coarser signal; require a
# stronger overlap before grounding a freeform answer off it.
KEYWORD_THRESHOLD = 0.45

# A retrieval hit puts a wiki passage in front of the model. Whether the ANSWER
# then used it is a separate question, and the citation is a claim about the
# answer, not about the retrieval. These two floors decide when that claim may be
# made; see :func:`answer_used_passage`.
#
# CALIBRATION (measured 2026-08-06 against the shipped 87-page book, 2093 indexed
# passages; harness: intergen/tools/wiki_citation_calibration.py):
#   * The case this gate exists for — a request for a short poem, answered from
#     the model's own weights, measured against the page it cited — shares
#     exactly ONE word with that page ("through"), for a support of 0.1667. Note
#     what that says: the FRACTION alone would not have rejected it. The
#     shared-word floor is what does, and it is the floor the rule needs.
#   * A lower-bound positive population: the 29 curated how-to answers whose
#     pinned wiki page is in the shipped book, each measured against the passage
#     retrieval returns for that page. These UNDERSTATE a grounded answer,
#     because a curated answer was authored independently and only has to AGREE
#     with the page, whereas a model answering from an injected passage tracks
#     its wording. They span 0.05-0.47, median 0.17, with 2-23 shared words.
# So MIN_SHARED_WORDS carries the rejection the rule actually asks for — it sits
# above the negative's 1 shared word and at the bottom of the positive
# population's 4-to-23 range — and MIN_ANSWER_SUPPORT sits BELOW that
# population's median, where it only rejects the pathological shape a word floor
# alone would miss: a long answer touching the passage in passing.
#
# RE-DERIVED 2026-11-03, when the words counted became the DISTINCTIVE words
# (_CLOSED_CLASS_WORDS excluded on both sides), and again the same day when the
# print view left the index (_PAGES_NOT_INDEXED), on the installed 88-page
# book: 1,102 passages from 87 pages, same harness. Negatives: the poem shares
# 0 distinctive words with its cited page and is cited to none of the 1,102
# passages (at most 2 shared with any); the measured false citation (a
# pkm-subcommand answer against a Verified Boot passage) shares 2 (install,
# run) where it shared 4 counting function words, and at most 3 with any
# passage. Positives: the retrieval winners 7 of 7 cited (5 to 14 shared;
# while the print view was indexed there were 2, the print view winning the
# retrieval for the other five); the 25 pinned-page answers 15 cited, from 4
# shared words up, against 14 under the former count on the same passages —
# taking function words out of the denominator raises the support of an answer
# that genuinely used its page.
# Both floors stand: 4 sits above every negative and at the bottom of the
# cited positives, and 0.15 still rejects only the long answers touching their
# page in passing (7 shared at 0.097, 6 at 0.122).
#
# WHAT THIS CANNOT DO, stated rather than implied: text overlap cannot tell
# "used the passage" apart from "independently knew the same material". It
# reliably rejects an answer with no connection to the page it would cite, which
# is the false-provenance case; it does not certify that a passing answer was
# caused by the passage.
MIN_ANSWER_SUPPORT = 0.15
MIN_SHARED_WORDS = 4

# Chunking: wiki pages are whole documents, so they are split into overlapping
# word windows for retrieval recall (a query usually matches ONE section, not the
# whole page). ~140 words ≈ a section/paragraph group; a 30-word overlap keeps a
# concept that straddles a boundary findable from either side.
_CHUNK_WORDS = 140
_CHUNK_OVERLAP = 30

# Verified pages the retrieval index leaves out. The book's single-page print
# view repeats every other page in one document: measured 2026-11-03 on the
# installed 88-page book, 1,055 of 2,157 passages, about half of what a machine
# embedded, a second copy of the book competing with the page each passage came
# from, and a citation of it named the whole book for a sentence of one page.
# It is still read and verified at every index build, like any other page: a
# tampered copy is reported, and the cache key still covers its pinned hash.
_PAGES_NOT_INDEXED = frozenset({"print.html"})

# STARTUP EMBEDDING. The installed wiki is large — 2 116 passages from 87 pages
# on a shipped system, 1 102 since the print view left the index — and the
# embedding server it is embedded against is started with --parallel 1 and
# reached through a client with a 30 s timeout.
# Sending the corpus as one request therefore fails every time, and fails
# expensively: the client gives up while the server keeps working through the
# batch, so the single slot is still occupied when the web server begins
# accepting turns, and the first thing a user asks queues behind an answer
# nobody is waiting for any more.
#
# So the corpus goes in bounded requests, and the work is bounded in time as
# well as in size: startup belongs to the daemon, and an index that cannot be
# finished now can be finished later rather than degrading to keyword matching
# until the machine is rebooted.
_EMBED_BATCH = 32          # passages per request to the embedding server

# The on-disk index cache. The computed passage vectors are written under
# the daemon's own state directory AS THEY ARE EMBEDDED — at the end of every
# pass that added any, and within a pass at most every
# _PROGRESS_SAVE_INTERVAL_S — and loaded at the next start when — and only
# when — everything they were computed from is unchanged. A complete set is
# the index; a partial one, a prefix of the passages in index order, is
# RESUMED: the next start embeds from the first passage it lacks. Until
# 2026-11-03 the cache was written only once the whole corpus was embedded,
# and a machine whose embedder needs some seventy passes for the corpus (one
# 32-passage request per pass) began again at passage 0 at every restart.
# The inputs the vectors are computed from: the VERIFIED page hashes of the signed manifest
# (a page that changed, or a manifest that no longer verifies, changes the
# key), the embedding model's identity (another model's vectors are not
# comparable), the passage text itself (a digest over every passage, in
# order, so a change of the text extraction or the chunker changes the key
# without anyone having to remember to bump a number), and this format
# version (bumped when the file layout changes). The header carries the key,
# the inputs it was computed from, the chunk count and the sha256 of the
# vectors file; a cache whose key, count or hash does not match is never
# loaded, and nothing world-writable is read. A cache that is present and
# not used is a WARNING naming the cause — the model, the pages by name, the
# passage text or the format — because what follows it is a stretch of
# keyword-only grounding, and an unnamed degradation is a silent one. A
# start that finds no usable cache embeds exactly as before and writes a
# fresh one.
_INDEX_FORMAT_VERSION = 2
_CACHE_HEADER_NAME = "index.json"
_CACHE_VECTORS_NAME = "index.npy"
_STARTUP_EMBED_BUDGET_S = 10.0   # how long index construction may spend embedding
_RESUME_EMBED_BUDGET_S = 2.0     # how long one resume_embedding() pass may spend
# How long a pass may run before the passages it has embedded are written,
# so a daemon that dies mid-pass loses at most this much embedding work. Each
# write rewrites the whole prefix (the vectors file and its header, each
# replaced atomically), so the interval also bounds how often that is done.
_PROGRESS_SAVE_INTERVAL_S = 5.0

_WORD_RE = re.compile(r"[a-z0-9]+")
# Same retrieval-noise stopwords as intergen.howto (kept local — the two indexes
# are independent and may diverge; a shared list would couple them).
_STOPWORDS = frozenset((
    "how", "do", "i", "to", "the", "a", "an", "my", "is", "what", "whats",
    "can", "you", "me", "of", "on", "in", "for", "and", "it", "this", "that",
    "with", "show", "tell", "explain", "command", "s", "are", "does", "where",
))

# mdBook renders the page body inside <main>; the sidebar nav, page header, and
# scripts are chrome we must NOT index (retrieving the nav would match every
# query). Content inside these tags is dropped wholesale.
_SKIP_TAGS = frozenset(("script", "style", "nav", "header", "footer", "head"))
# HOW MUCH OF ONE PAGE THIS MODULE WILL READ, AND PRODUCE.
# Until 2026-09-22 there was no answer to that question in the code: every
# verified page went into the extraction whole and came out whole, so the
# largest input was whatever the largest installed page happened to be. The
# wiki ships one page that is the entire book rendered as a single document,
# so that size grows with the wiki itself. Measured on the installed wiki on
# 2026-09-22: 88 verified pages, the largest 994,504 characters of markup
# giving 734,392 characters of text. The ceilings below are more than eight and
# more than five times those figures, so nothing shipped today is cut. A page
# that grows past one keeps only text that ends on a whole word, and the cut is
# LOGGED with the page, its size, the limit and the length kept; a page with no
# word boundary under a ceiling keeps none of its text rather than part of a
# word. A page silently losing its tail would make the retrieval quietly less
# complete, and half a word would put a word the page does not contain into the
# index: those are the two failures this is written to avoid.
_MAX_PAGE_HTML_CHARS = 8_000_000
_MAX_PAGE_TEXT_CHARS = 4_000_000
# Read after cut markup so that a comment or a tag still open at the cut ends
# there: the end of a comment, both quote marks (for a quoted attribute value)
# and the end of a tag. See _text_read_before_the_cut.
_CLOSING_MARKUP = "-->\"'>"

# Block-level tags whose boundaries should become whitespace so words on either
# side do not fuse ("...disk</li><li>Encryption..." -> two words, not one).
_BLOCK_TAGS = frozenset((
    "p", "div", "li", "ul", "ol", "br", "h1", "h2", "h3", "h4", "h5", "h6",
    "tr", "td", "th", "section", "article", "pre", "code", "table", "main",
))


class _WikiTextExtractor(HTMLParser):
    """Extract the visible body text of a rendered wiki page.

    On a page with a ``<main>`` region (mdBook's article body) only the text
    inside it is kept: text after it AND text before it. The text before it
    matters as much as the text after: a rendered page opens with the
    keyboard-help overlay, the theme menu and the menu bar's book title, ahead
    of the article and in no skipped tag, and until 2026-11-03 that furniture
    opened the first passage of 87 of the 88 installed pages. A page with no
    ``<main>`` keeps all of its non-chrome text. Dependency-free (stdlib
    ``html.parser``) — the mirror-first, no-new-runtime-dep path.

    Given ``cut``, the markup read before a cut, it also records the last
    construct that begins before the cut: where it begins, whether it is text,
    and how many parts had been collected before it (see
    _text_read_before_the_cut)."""

    def __init__(self, cut: "str | None" = None) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._has_main = False
        self._in_main_depth = 0
        self._parts: list[str] = []
        # Which of _parts are text read outside any <main> before the first
        # one began: dropped from text() once the page is known to have one.
        self._before_main: set[int] = set()
        # The cut as the parser counts positions: (line, column), lines from 1.
        self._cut_at: "tuple[int, int] | None" = None
        if cut is not None:
            self._cut_at = (cut.count("\n") + 1,
                            len(cut) - (cut.rfind("\n") + 1))
        self.last_before_cut: "tuple[tuple[int, int], bool, int] | None" = None

    def _begin(self, is_text: bool) -> None:
        """Note a construct beginning, when a cut is being watched for.

        The parser's position during a handler is where that construct
        begins. A start-and-end tag such as ``<br/>`` reaches two handlers at
        one position; the first is kept."""
        if self._cut_at is None:
            return
        at = self.getpos()
        if at < self._cut_at and (self.last_before_cut is None
                                  or at > self.last_before_cut[0]):
            self.last_before_cut = (at, is_text, len(self._parts))

    def handle_comment(self, data: str) -> None:
        self._begin(False)

    def handle_decl(self, decl: str) -> None:
        self._begin(False)

    def handle_pi(self, data: str) -> None:
        self._begin(False)

    def unknown_decl(self, data: str) -> None:
        self._begin(False)

    def handle_starttag(self, tag: str, attrs: object) -> None:
        self._begin(False)
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag == "main":
            self._has_main = True
            self._in_main_depth += 1
        if tag in _BLOCK_TAGS:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        self._begin(False)
        if tag in _SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag == "main" and self._in_main_depth:
            self._in_main_depth -= 1
        if tag in _BLOCK_TAGS:
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        self._begin(True)
        if self._skip_depth:
            return
        # Once a <main> has been seen, only its text counts (drop the sidebar).
        if self._has_main and self._in_main_depth == 0:
            return
        if not self._has_main:
            self._before_main.add(len(self._parts))
        self._parts.append(data)

    def text(self, parts: "int | None" = None) -> str:
        r"""The collected parts as one line of text, whitespace collapsed;
        with ``parts``, only that many of them, from the first. On a page
        that has a ``<main>``, the text read before it is left out (see the
        class docstring); the block separators read there are whitespace and
        stay, so no two words either side of what is left out are joined.

        ``str.split()`` with no argument splits on runs of whitespace and drops
        the leading and trailing runs, which is character for character what
        ``re.sub(r"\s+", " ", ...).strip()`` produced — proven over every
        Unicode code point in the tests, so this is not a behaviour change.

        The collapse is done with string methods, not with a regular-expression
        substitution, on purpose. On 2026-09-20 a full test run on one of this
        project's machines ended in a segmentation fault inside that
        substitution, running over a whole rendered page; it happened once in
        about twenty runs and has not been reproduced since, so it cannot be
        shown on demand and cannot be shown fixed. What can be done is to stop
        running a substitution over a whole document for work the interpreter's
        own string code does: a substitution that is never called cannot fault.
        This method calls nothing in the regular-expression engine. The
        standard HTML tokenizer this class is built on still does, to find tags,
        attributes and character references while a page is fed in."""
        kept = self._parts[:parts]
        if self._has_main:
            kept = [p for i, p in enumerate(kept) if i not in self._before_main]
        return " ".join("".join(kept).split())


def _cut_on_a_word_boundary(text: str, limit: int) -> str:
    """``text`` cut to at most ``limit`` characters, ending on a whole word.

    ``text`` is the extractor's output: words separated by single spaces. A
    cut in the middle of a word would put a word the page does not contain
    into the retrieval index, where it could be matched and then quoted back as
    the page's own wording. So the text up to the limit is kept when the
    character just past the limit is a space (the limit falls at the end of a
    word), and otherwise the cut goes back to the last space inside the limit.
    Text with no space inside the limit keeps NOTHING: its first word runs past
    the limit, and part of a word is never returned."""
    if len(text) <= limit:
        return text
    if text[limit] == " ":
        return text[:limit]
    space = text.rfind(" ", 0, limit)
    return text[:space] if space > 0 else ""


def _drop_the_last_word(text: str) -> str:
    """``text`` without its last word. Used only after the MARKUP was cut.

    ``text`` is what _text_read_before_the_cut kept: text of the page's own
    constructs, in the page's order, the last of which may run past the cut.
    Its last word may therefore continue past the cut, either in the same run
    of text or after an inline tag: ``abc<b>def</b>`` cut after its ``d``
    gives ``abcd``, a word the page does not contain.
    Whether the last word continues cannot be told from the text, so it is
    dropped. Every word before it is followed by whitespace that the whole
    page's text has at the same place, so every word kept is a whole word of
    the page, in the page's order."""
    space = text.rfind(" ")
    return text[:space] if space > 0 else ""


def _read(parser: _WikiTextExtractor, markup: str, *,
          close: bool) -> _WikiTextExtractor:
    """``parser`` after being fed ``markup``, and closed when ``close`` is
    true. Never raises: a malformed page yields whatever text parsed."""
    try:
        parser.feed(markup)
        if close:
            parser.close()
    except Exception:  # noqa: BLE001 — a broken page must not take retrieval down
        logger.debug("wiki-retrieval: HTML parse degraded; using partial text",
                     exc_info=True)
    return parser


def _text_read_before_the_cut(markup: str) -> str:
    """The text of ``markup``, the first part of a page cut at the markup
    ceiling, keeping only whole words of the page's text, in its order.

    WHAT THIS RESTS ON, measured on the standard tokenizer of Python 3.14.3.
    The tokenizer ends a comment at the first ``-->`` or ``--!>`` after it,
    and a tag at the first ``>`` outside its quoted attribute values; when
    that closing markup is inside the markup read, the construct ends in the
    same place in the whole page. Two constructs end differently when it is
    not. A comment that opens as ``<!-->`` or ``<!--->`` is ended at once when
    no ``-->`` follows it, and what follows is read as text; in a whole page
    that has a later ``-->``, the comment runs to it. A quoted attribute value
    still open at the cut, with whitespace or a quote mark just before its
    equals sign or whitespace just after it, lets the tag end at a ``>``
    inside the value, and the rest of the value is read as text; in the whole
    page, the value runs to its closing quote.

    So the markup is first read with ``_CLOSING_MARKUP`` after it, and the
    last construct that begins before the cut is recorded. With those
    characters present, no construct that ends inside the markup read can end
    in either of the two ways above: a comment always has a later ``-->``, and
    a quoted value always has its closing quote. Every construct before the
    recorded one ended inside the markup read, where the whole page ends it.
    If the recorded construct is text, the markup is read again on its own and
    the text that reading passes on is kept; otherwise the text collected
    before that construct is kept, and the construct and everything after it
    are left out. The last word is then dropped, because it may continue past
    the cut (see _drop_the_last_word).

    Nothing is closed here: the end of the markup read is the cut, not the end
    of the page, so what the tokenizer is holding at the cut is never passed
    on as text. A run it is still holding — one that may end in part of a
    character reference, or the content of an element such as a textarea — is
    left out with the construct it follows when that construct is the one
    recorded, and left out on its own when the recorded construct is the run
    itself: either way the text kept can stop short of the cut. What is kept
    is still the page's first words, in order, and the ceiling log line states
    the length kept."""
    probe = _read(_WikiTextExtractor(cut=markup), markup + _CLOSING_MARKUP,
                  close=False)
    last = probe.last_before_cut
    if last is None:
        return ""
    _, is_text, parts = last
    if is_text:
        text = _read(_WikiTextExtractor(), markup, close=False).text()
    else:
        text = probe.text(parts)
    return _drop_the_last_word(text)


def _kept(length: int) -> str:
    """The end of a ceiling log line: how much of the page's text was kept."""
    if length:
        return f"{length} characters of text, ending on a whole word"
    return ("0 characters of text: no word before the cut is known to be "
            "whole, and part of a word is never indexed")


def html_to_text(html: str, *, source: str = "") -> str:
    """Visible body text of a rendered wiki page (chrome stripped). Never raises —
    a malformed page yields whatever text parsed, never a daemon crash.

    BOUNDED, AND NEVER SILENTLY SO. At most ``_MAX_PAGE_HTML_CHARS`` of markup
    is read and at most ``_MAX_PAGE_TEXT_CHARS`` of text is returned, and what
    is returned is the first words of the page's text, each one whole, in the
    page's order:

    * markup over its ceiling is cut at the ceiling. Markup still open at the
      cut, such as a comment or a tag, is left out with everything after it;
      text the tokenizer is still holding at the cut — a run that may end in
      part of a character reference, or the content of an element such as a
      textarea — is left out too, so what is kept can stop short of the cut;
      the last word of what is kept is then dropped, because it may continue
      past the cut (_text_read_before_the_cut says what this rests on);
    * text over its ceiling is cut back to a word boundary inside it.

    A page with no word boundary under a ceiling keeps no text at all. Each cut
    is logged, after every cut has been made, with the page, its size, the
    limit and the length kept. ``source`` is the page name for those log lines
    and is only ever used to say which page was cut.

    The bound lives HERE, in the one function every caller goes through, rather
    than at any call site: a limit applied at one caller is not a limit on the
    function."""
    html = html or ""
    page = source or "(unnamed)"
    markup_size = len(html)
    markup_cut = markup_size > _MAX_PAGE_HTML_CHARS
    if markup_cut:
        text = _text_read_before_the_cut(html[:_MAX_PAGE_HTML_CHARS])
    else:
        # close() tells the parser that its input has ended, and it then
        # finishes what it was holding back: a run of text that could end in
        # part of a character reference, a lone "<", a "</" with nothing after
        # it and the unfinished content of an element such as a script are
        # passed on as text; a comment, declaration or processing instruction
        # left open is passed on as one; a tag left part-way is dropped. A
        # whole page is closed, because its last text can be held back until
        # then. A cut page is never closed (see _text_read_before_the_cut).
        text = _read(_WikiTextExtractor(), html, close=True).text()
    text_size = len(text)
    text_cut = text_size > _MAX_PAGE_TEXT_CHARS
    if text_cut:
        text = _cut_on_a_word_boundary(text, _MAX_PAGE_TEXT_CHARS)
    # Logged after every cut, so each line states the length actually kept.
    if markup_cut:
        logger.warning(
            "wiki-retrieval: page %s is %d characters of markup, over the "
            "%d-character ceiling; read the first %d and kept %s",
            page, markup_size, _MAX_PAGE_HTML_CHARS, _MAX_PAGE_HTML_CHARS,
            _kept(len(text)))
    if text_cut:
        logger.warning(
            "wiki-retrieval: page %s produced %d characters of text, over the "
            "%d-character ceiling; kept %s",
            page, text_size, _MAX_PAGE_TEXT_CHARS, _kept(len(text)))
    return text


def _chunk_words(text: str, size: int = _CHUNK_WORDS,
                 overlap: int = _CHUNK_OVERLAP) -> list[str]:
    """Split page text into overlapping word windows. A short page is one chunk."""
    words = text.split()
    if not words:
        return []
    if len(words) <= size:
        return [text]
    step = max(1, size - overlap)
    return [" ".join(words[i:i + size]) for i in range(0, len(words), step)
            if words[i:i + size]]


def _content_words(text: str) -> "set[str]":
    """The content words of a text: lowercased alphanumeric tokens minus the
    retrieval-noise stopwords."""
    return {w for w in _WORD_RE.findall((text or "").lower())
            if w not in _STOPWORDS}


# The closed-class words of English — determiners, pronouns, prepositions,
# conjunctions, auxiliary and modal verbs, negators, the existential "there"
# and the fragments the tokenizer cuts contractions into. Every passage of
# every page carries them, so a word of this set shared by an answer and a
# passage is evidence of nothing about where the answer came from, and the
# answer-support gate does not count it. Measured 2026-11-03: the answer
# "there is no such subcommand, and `pkm install htop` installs it" met the
# four-word floor against an unrelated Verified Boot passage on install, no,
# run and there, and was served with that page as its source.
_CLOSED_CLASS_WORDS = frozenset("""
a an the this that these those each every some any no none all both either
neither another other such own same few many much more most less least several
enough i me my mine myself you your yours yourself yourselves he him his himself
she her hers herself it its itself we us our ours ourselves they them their
theirs themselves one ones someone something anyone anything everyone everything
nobody nothing who whom whose which what whats when where why how whether
whatever whenever wherever there here in on at by for from of to with without
about above below into onto over under through throughout after before between
among against during within along across around behind beyond near off out up
down upon via per than like since toward towards and or but nor so yet if then
because while although though unless until as also too very just only even else
is are was were be been being am do does did done doing have has had having can
could will would shall should may might must not never don doesn didn isn aren
wasn weren hasn haven hadn couldn wouldn shouldn mustn dont doesnt didnt cant
wont isnt arent wasnt werent hasnt havent hadnt couldnt wouldnt shouldnt im ive
youre theyre thats lets t s ll re ve d m
""".split())


def _distinctive_words(text: str) -> "set[str]":
    """The words of a text that can show where an answer came from: its
    content words minus the closed-class words."""
    return _content_words(text) - _CLOSED_CLASS_WORDS


def answer_shared_words(answer: str, passage: str,
                        query: str = "") -> "tuple[set[str], set[str]]":
    """``(own, shared)``: the answer's own distinctive words — those the
    USER did not supply in ``query`` — and the ones ``passage`` also has.

    The one definition both citation floors are applied to, and the one the
    calibration harness reports, so a measured count and a decided count are
    the same count."""
    own = _distinctive_words(answer) - _content_words(query)
    return own, own & _distinctive_words(passage)


def answer_support(answer: str, passage: str, query: str = "") -> float:
    """How much of ``answer`` the ``passage`` actually supplies, in [0, 1].

    The share of the answer's own distinctive words that also appear in the
    passage. Words the USER supplied in ``query`` are excluded from both the
    numerator and the denominator, so an answer earns nothing for echoing the
    question back — only for material that could have come from the passage.
    Closed-class words count on neither side (_CLOSED_CLASS_WORDS).

    Deterministic and embedder-independent on purpose: this decides whether a
    provenance claim is made, so it must give the same verdict when the
    embedding server is down as when it is up.
    """
    own, shared = answer_shared_words(answer, passage, query)
    if not own:
        return 0.0
    return len(shared) / len(own)


def answer_used_passage(answer: str, passage: str, query: str = "", *,
                        minimum: "float | None" = None,
                        min_shared: "int | None" = None) -> bool:
    """Whether ``answer`` demonstrably drew on ``passage``.

    A retrieval hit means the RETRIEVER thought a page was relevant. It does not
    mean the ANSWER used that page: the passage is injected as grounding, and a
    model is free to ignore it entirely and answer from its own weights. Citing
    the page anyway states a provenance the answer does not have, which is a
    false claim about where the words came from — so the citation is emitted only
    when this check passes.

    Two conditions, both required, so neither a tiny answer nor a sprawling one
    can pass on coincidence alone: the fraction of the answer's own words that
    the passage supplies must reach :data:`MIN_ANSWER_SUPPORT`, AND at least
    :data:`MIN_SHARED_WORDS` distinct words must be shared.
    """
    thr = MIN_ANSWER_SUPPORT if minimum is None else minimum
    floor = MIN_SHARED_WORDS if min_shared is None else min_shared
    own, shared = answer_shared_words(answer, passage, query)
    if not own:
        return False
    return len(shared) >= floor and (len(shared) / len(own)) >= thr


def _material_key(material: dict) -> str:
    """The cache key: the sha256 of the cache's inputs, canonically encoded."""
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


# How many page names a mismatch cause lists before it only counts the rest.
_CAUSE_PAGES_NAMED = 5


def _pages_cause(names: "list[str]", what: str) -> str:
    """``3 verified pages changed (a, b, c)``, the list cut after a few."""
    shown = ", ".join(names[:_CAUSE_PAGES_NAMED])
    more = len(names) - _CAUSE_PAGES_NAMED
    if more > 0:
        shown += f" and {more} more"
    noun = "verified page" if len(names) == 1 else "verified pages"
    return f"{len(names)} {noun} {what} ({shown})"


def _mismatch_causes(stored: object, stored_key: object,
                     current: "dict | None") -> "list[str]":
    """Why a cache's key is not this index's key, read from the inputs the
    cache recorded beside it: each input that differs, by name.

    A header whose recorded inputs do not hash to its own key was altered or
    damaged after it was written; that is said instead of a comparison of
    inputs that are not the ones the key was computed from."""
    if current is None:
        return ["this index has no key (no verified pages or no embedder "
                "identity)"]
    if not isinstance(stored, dict):
        return ["the cache does not record the inputs its key was computed "
                "from"]
    if _material_key(stored) != stored_key:
        return ["the inputs the cache records do not hash to its key (the "
                "header was altered or damaged)"]
    causes = []
    if stored.get("embedder") != current["embedder"]:
        causes.append(f"the embedding model changed ({stored.get('embedder')} "
                      f"-> {current['embedder']})")
    if (stored.get("chunk_words"), stored.get("chunk_overlap")) != (
            current["chunk_words"], current["chunk_overlap"]):
        causes.append(
            f"the passage chunking changed ({stored.get('chunk_words')}/"
            f"{stored.get('chunk_overlap')} -> {current['chunk_words']}/"
            f"{current['chunk_overlap']} words)")
    old = stored.get("pages") if isinstance(stored.get("pages"), dict) else {}
    new = current["pages"]
    changed = sorted(p for p in new if p in old and old[p] != new[p])
    added = sorted(p for p in new if p not in old)
    removed = sorted(p for p in old if p not in new)
    if changed:
        causes.append(_pages_cause(changed, "changed"))
    if added:
        causes.append(_pages_cause(added, "added"))
    if removed:
        causes.append(_pages_cause(removed, "removed"))
    # A cache written before a page was left out records no such list.
    old_out = stored.get("not_indexed")
    old_out = old_out if isinstance(old_out, list) else []
    new_out = current["not_indexed"]
    out_changed = sorted(old_out) != new_out
    if out_changed:
        causes.append(f"the pages left out of the index changed "
                      f"({', '.join(sorted(old_out)) or 'none'} -> "
                      f"{', '.join(new_out) or 'none'})")
    if not (changed or added or removed or out_changed) and (
            stored.get("passages") != current["passages"]):
        causes.append("the passage text changed with the same verified pages "
                      "(the text extraction changed)")
    return causes or ["the key differs and no recorded input explains it"]


@dataclass(frozen=True)
class WikiChunk:
    """One retrievable passage: which verified page it came from + its text."""

    rel_html: str
    title: str
    text: str


@dataclass(frozen=True)
class WikiHit:
    """A retrieval result: the grounding passage, its score, and a VERIFIED
    citation line (re-checked at retrieve time) for the page it came from."""

    rel_html: str
    title: str
    passage: str
    score: float
    citation: str


class WikiRetrieval:
    """Free-form retrieval over the verified installed wiki.

    Compose with a constructed :class:`~intergen.wiki_citations.WikiCitations`
    (the trust chain) and the SAME embedder callable the matcher/howto use
    (``list[str] -> list[list[float]] | None``; optional — without it the keyword
    fallback serves). The index is built ONCE at construction from the pages the
    manifest verifies; a page whose bytes do not verify is silently excluded."""

    def __init__(
        self,
        citations: "WikiCitations",
        embedder: "Callable[[list[str]], list[list[float]] | None] | None" = None,
        *,
        cache_dir: "str | os.PathLike[str] | None" = None,
        embedder_identity: str = "",
    ) -> None:
        self._citations = citations
        self._embedder = embedder
        # The on-disk cache (see _INDEX_FORMAT_VERSION): both must be given
        # for a cache to exist — the directory the daemon owns and the
        # identity of the model whose vectors these are.
        self._cache_dir = Path(cache_dir) if cache_dir is not None else None
        self._embedder_identity = str(embedder_identity or "")
        # What the cache key is computed from (see _cache_material), fixed
        # once the index is built: the inputs the vectors are OF.
        self._material: "dict | None" = None
        self._chunks: list[WikiChunk] = []
        self._own_words = PassageWords(())
        self._embeddings: "np.ndarray | None" = None
        # Partial embedding progress. _vectors holds one row per chunk already
        # embedded, in chunk order, so a pass that runs out of budget or meets a
        # server that is not up can be continued from where it stopped instead
        # of starting the whole corpus again.
        self._vectors: list[list[float]] = []
        # How many of _vectors the on-disk cache holds, and when progress was
        # last written (see _PROGRESS_SAVE_INTERVAL_S).
        self._saved_count = 0
        self._last_progress_save = 0.0
        # What the start found on disk, in words: carried on every grounding
        # record (see _index_record), so a refused cache is never visible
        # only in a log line nobody reads beside the turn.
        self._cache_at_start = "not consulted"
        self._embed_failed_logged = False
        self._build_index()

    # ── index ────────────────────────────────────────────────────────────────

    @property
    def pages(self) -> "tuple[str, ...]":
        """The pages of the manual it reads, each by its path there."""
        return tuple(dict.fromkeys(chunk.rel_html for chunk in self._chunks))

    def _build_index(self) -> None:
        """Read every VERIFIED page, extract body text, chunk it, and (if an
        embedder is available) embed the chunks. Fail-closed: a page that does not
        verify never enters the index. A page in _PAGES_NOT_INDEXED is read and
        verified like the others and then left out."""
        from intergen.wiki_citations import _title_for_page

        pages = self._citations.page_hashes()
        excluded = 0
        left_out: list[str] = []
        for rel_html in sorted(pages):
            html = self._citations.read_verified_page(rel_html)
            if html is None:
                # Not in the signed manifest / hash mismatch / unreadable — the
                # verify-then-cite gate already logged loud on tamper. Skip it.
                excluded += 1
                continue
            if rel_html in _PAGES_NOT_INDEXED:
                left_out.append(rel_html)
                continue
            text = html_to_text(html, source=rel_html)
            if not text:
                continue
            title = _title_for_page(rel_html)
            for chunk in _chunk_words(text):
                self._chunks.append(WikiChunk(rel_html, title, chunk))
        if self._chunks:
            logger.info("wiki-retrieval: indexed %d passage(s) from %d verified "
                        "page(s)%s", len(self._chunks),
                        len({c.rel_html for c in self._chunks}),
                        f"; verified and left out of the index: "
                        f"{', '.join(left_out)}" if left_out else "")
        elif self._citations.available:
            logger.info("wiki-retrieval: verified wiki present but no indexable "
                        "text extracted (%d page(s) excluded)", excluded)
        self._own_words = PassageWords((c.rel_html, c.text) for c in self._chunks)
        self._material = self._cache_material(pages, left_out)
        if self._chunks and self._load_cache():
            return
        self._embed_chunks()

    def _embed_chunks(self) -> None:
        """Embed as much of the corpus as the startup budget allows."""
        self._embed_pass(_STARTUP_EMBED_BUDGET_S, at_startup=True)

    # ── the on-disk index cache ────────────────────────────────────────────

    def _cache_material(self, pages: "dict[str, str]",
                        left_out: "list[str] | None" = None) -> "dict | None":
        """Everything the vectors are computed from, or None when no cache
        applies (no verified pages, no passages, no embedder identity).

        The passage digest is built in a loop, one passage at a time, in the
        index's order: what it covers is exactly the text that is embedded.
        The verified pages left out of the index are recorded beside it, so a
        refusal they explain can name them."""
        if not pages or not self._chunks or not self._embedder_identity:
            return None
        passages = hashlib.sha256()
        for chunk in self._chunks:
            passages.update(chunk.rel_html.encode("utf-8") + b"\0")
            passages.update(chunk.text.encode("utf-8") + b"\0")
        return {
            "format": _INDEX_FORMAT_VERSION,
            "chunk_words": _CHUNK_WORDS,
            "chunk_overlap": _CHUNK_OVERLAP,
            "embedder": self._embedder_identity,
            "pages": dict(sorted(pages.items())),
            "not_indexed": sorted(left_out or []),
            "passages": passages.hexdigest(),
        }

    def _cache_key(self) -> "str | None":
        """The key everything in the cache was computed from, or None when no
        cache applies (no verified pages, no embedder identity)."""
        if self._material is None:
            return None
        return _material_key(self._material)

    def _cache_not_read(self, reason: str) -> bool:
        """Say why a cache that is present is not used, and return False.

        A WARNING, whatever the reason: what follows is the corpus embedded
        again, and keyword-only grounding until it is. The same words are kept
        for the grounding record."""
        self._cache_at_start = f"not read: {reason}"
        logger.warning("wiki-retrieval: index cache not read: %s; embedding "
                       "the corpus", reason)
        return False

    @staticmethod
    def _writable_by_others(path: Path) -> bool:
        """True when ``path`` is group- or world-writable, a symbolic link, or
        cannot be inspected — none of which is read as the daemon's own."""
        try:
            st = os.lstat(path)
        except OSError:
            return True
        if stat.S_ISLNK(st.st_mode):
            return True
        return bool(st.st_mode & (stat.S_IWGRP | stat.S_IWOTH))

    def _load_cache(self) -> bool:
        """Load the vectors from the cache when its format, key, chunk count
        and file hash all match; otherwise say why (_cache_not_read: a key
        mismatch names the input that changed) and return False so the corpus
        is embedded from scratch. No cache at all is the ordinary first start
        and is said at INFO. Nothing world-writable is read."""
        if self._cache_dir is None:
            self._cache_at_start = "off: no cache directory is configured"
            return False
        key = self._cache_key()
        if key is None:
            self._cache_at_start = ("off: the embedding model's identity is "
                                    "unknown")
            return False
        header_path = self._cache_dir / _CACHE_HEADER_NAME
        vectors_path = self._cache_dir / _CACHE_VECTORS_NAME
        if not header_path.exists() or not vectors_path.exists():
            self._cache_at_start = "none on disk: the corpus is embedded anew"
            logger.info("wiki-retrieval: no index cache under %s; embedding "
                        "the corpus", self._cache_dir)
            return False
        for path in (self._cache_dir, header_path, vectors_path):
            if self._writable_by_others(path):
                return self._cache_not_read(
                    f"{path} is writable by others (or a link)")
        try:
            header = json.loads(header_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return self._cache_not_read(
                f"header unreadable ({type(exc).__name__})")
        if not isinstance(header, dict):
            return self._cache_not_read("header is not a JSON object")
        if header.get("format") != _INDEX_FORMAT_VERSION:
            return self._cache_not_read(
                f"key mismatch: the cache was written by index format "
                f"{header.get('format')}, and this build uses index format "
                f"{_INDEX_FORMAT_VERSION}")
        if header.get("key") != key:
            return self._cache_not_read(
                "key mismatch: " + "; ".join(_mismatch_causes(
                    header.get("material"), header.get("key"), self._material)))
        if header.get("chunks") != len(self._chunks):
            return self._cache_not_read(
                f"chunk count {header.get('chunks')} != {len(self._chunks)}")
        embedded = header.get("embedded")
        if (not isinstance(embedded, int) or isinstance(embedded, bool)
                or not 0 < embedded <= len(self._chunks)):
            return self._cache_not_read(
                f"the header does not record how many passages it holds "
                f"(embedded={embedded!r})")
        try:
            raw = vectors_path.read_bytes()
        except OSError as exc:
            return self._cache_not_read(
                f"vectors unreadable ({type(exc).__name__})")
        digest = hashlib.sha256(raw).hexdigest()
        if header.get("vectors_sha256") != digest:
            return self._cache_not_read("vectors file hash mismatch")
        try:
            import io
            np = _np()
            arr = np.load(io.BytesIO(raw), allow_pickle=False)
            if arr.ndim != 2 or arr.shape[0] != embedded:
                raise ValueError("shape mismatch")
            arr = np.asarray(arr, dtype=np.float32)
        except Exception as exc:  # noqa: BLE001 — a bad cache is never fatal
            return self._cache_not_read(
                f"vectors malformed ({type(exc).__name__})")
        self._vectors = arr.tolist()
        self._saved_count = embedded
        if embedded < len(self._chunks):
            # A partial index: the passages it lacks are embedded next, from
            # the first of them, within this start's budget and then between
            # turns — never from passage 0 again.
            self._cache_at_start = (f"resumed: {embedded} of "
                                    f"{len(self._chunks)} passages from the "
                                    f"on-disk cache")
            logger.info("wiki-retrieval: index resumed from the on-disk cache: "
                        "%d of %d passage(s) already embedded (key %s…); "
                        "embedding continues from passage %d", embedded,
                        len(self._chunks), key[:12], embedded)
            return False
        self._embeddings = arr
        self._cache_at_start = (f"loaded: the complete index ({embedded} "
                                f"passages) from the on-disk cache")
        logger.info("wiki-retrieval: index loaded from the on-disk cache "
                    "(%d passages, key %s…); no embedding request made",
                    arr.shape[0], key[:12])
        return True

    def _save_progress(self) -> None:
        """Write the passages embedded so far, when there are more of them
        than the cache already holds."""
        if len(self._vectors) > self._saved_count:
            self._save_cache()

    def _save_cache(self) -> None:
        """Write the vectors embedded so far and their header under the cache
        directory, owner-only, vectors first so the header's hash always
        names a file that exists: the whole index once it is complete, the
        prefix embedded so far before that (see _PROGRESS_SAVE_INTERVAL_S).
        Best-effort: a write failure is logged and the in-memory index is
        unaffected."""
        if self._cache_dir is None or not self._vectors:
            return
        key = self._cache_key()
        if key is None:
            return
        # Set before the write, so a cache that cannot be written is retried
        # at the save interval rather than after every request.
        self._last_progress_save = time.monotonic()
        try:
            import io
            from intergen.private_state import private_dir, private_open
            np = _np()
            arr = self._embeddings
            if arr is None:
                arr = np.asarray(self._vectors, dtype=np.float32)
                if arr.ndim != 2:
                    raise ValueError("shape mismatch")
            private_dir(self._cache_dir)
            # private_dir tightens only inside the daemon's owned trees; the
            # cache is owner-only wherever it is asked to live.
            if not os.path.islink(self._cache_dir):
                os.chmod(self._cache_dir, 0o700)
            buf = io.BytesIO()
            np.save(buf, arr, allow_pickle=False)
            raw = buf.getvalue()
            vectors_path = self._cache_dir / _CACHE_VECTORS_NAME
            header_path = self._cache_dir / _CACHE_HEADER_NAME
            tmp_v = vectors_path.with_suffix(".npy.tmp")
            with private_open(tmp_v, "wb") as fh:
                fh.write(raw)
            os.replace(tmp_v, vectors_path)
            header = {
                "format": _INDEX_FORMAT_VERSION,
                "key": key,
                "material": self._material,
                "embedder": self._embedder_identity,
                "chunks": len(self._chunks),
                "embedded": int(arr.shape[0]),
                "vectors_sha256": hashlib.sha256(raw).hexdigest(),
                "written_at": time.time(),
            }
            tmp_h = header_path.with_suffix(".json.tmp")
            with private_open(tmp_h, "w", encoding="utf-8") as fh:
                json.dump(header, fh, sort_keys=True)
            os.replace(tmp_h, header_path)
            self._saved_count = int(arr.shape[0])
            if self._embeddings is not None:
                logger.info("wiki-retrieval: index cache written under %s "
                            "(%d passages, key %s…)", self._cache_dir,
                            len(self._chunks), key[:12])
            else:
                logger.info("wiki-retrieval: index progress written under %s: "
                            "%d of %d passage(s) embedded (key %s…)",
                            self._cache_dir, self._saved_count,
                            len(self._chunks), key[:12])
        except Exception as exc:  # noqa: BLE001 — the cache is an optimisation
            logger.warning("wiki-retrieval: index cache not written (%s); the "
                           "next start resumes from what the cache last held, "
                           "or embeds the corpus again", type(exc).__name__)

    def resume_embedding(self) -> bool:
        """Continue embedding an index that started degraded. Returns True once
        the whole corpus is embedded.

        Safe to call repeatedly and cheap to call when there is nothing to do:
        a fully embedded index sends no request at all. That matters — the
        embedding server has one slot, and a recovery path that re-embedded on
        every call would compete with live turns for it.
        """
        if self.embeddings_ready:
            return True
        self._embed_pass(_RESUME_EMBED_BUDGET_S, at_startup=False)
        return self.embeddings_ready

    @property
    def embeddings_ready(self) -> bool:
        """True when EVERY passage is embedded and the embedding retrieval path
        is live. A partially embedded index still answers by keyword, so that a
        query is never scored against a corpus that is only half present."""
        return self._embeddings is not None

    def _embed_pass(self, budget_s: float, *, at_startup: bool) -> None:
        """Embed chunks in bounded requests until the corpus is done, the budget
        is spent, or the embedding server stops answering.

        Progress is kept either way, in memory and on disk: a pass that stops
        short writes what it embedded before it returns, and a long pass
        writes it at most every _PROGRESS_SAVE_INTERVAL_S as it goes, so the
        next start resumes rather than beginning again. The first request of
        a pass is always attempted, so a small wiki still embeds in exactly
        one call however tight the budget is."""
        if not self._chunks or self._embedder is None:
            return
        began = time.monotonic()
        total = len(self._chunks)
        while len(self._vectors) < total:
            if self._vectors and (time.monotonic() - began) >= budget_s:
                logger.info(
                    "wiki-retrieval: embedded %d of %d passage(s) within the "
                    "%.1fs budget; the rest are pending and the keyword path "
                    "serves until they are embedded",
                    len(self._vectors), total, budget_s)
                self._save_progress()
                return
            start = len(self._vectors)
            batch = [c.text for c in self._chunks[start:start + _EMBED_BATCH]]
            vectors = self._embedder(batch)
            if not vectors or len(vectors) != len(batch):
                # The server is down, or answered something unusable. Keep what
                # is already embedded and stop; resume_embedding() picks it up.
                if not self._embed_failed_logged:
                    self._embed_failed_logged = True
                    logger.warning(
                        "wiki-retrieval: embedding request for passages %d-%d "
                        "returned nothing usable; %d of %d embedded so far, "
                        "keyword fallback serves until the rest are embedded",
                        start, start + len(batch) - 1, len(self._vectors),
                        total)
                self._save_progress()
                return
            self._vectors.extend(vectors)
            if (len(self._vectors) < total and time.monotonic()
                    - self._last_progress_save >= _PROGRESS_SAVE_INTERVAL_S):
                self._save_progress()
        self._finalise_embeddings()

    def _finalise_embeddings(self) -> None:
        """Publish the completed vectors as the matrix retrieve() scores against."""
        try:
            np = _np()
            arr = np.asarray(self._vectors, dtype=np.float32)
            if arr.ndim != 2 or arr.shape[0] != len(self._chunks):
                raise ValueError("shape mismatch")
            self._embeddings = arr
        except (ValueError, TypeError) as exc:
            logger.warning("wiki-retrieval: malformed chunk embeddings (%s); "
                           "keyword fallback only", type(exc).__name__)
            self._embeddings = None
            self._vectors = []
            self._saved_count = 0
            return
        self._save_cache()

    def _index_record(self) -> dict:
        """The index a retrieval searched, for the grounding record: how many
        passages, how many embedded, whether complete, and what the start
        found on disk. Read from the same state the retrieval uses."""
        return {"passages": len(self._chunks), "embedded": len(self._vectors),
                "complete": self._embeddings is not None,
                "cache_at_start": self._cache_at_start}

    def _fallback_reason(self) -> str:
        """Why the keyword path serves, in words for the grounding record. A
        degraded grounding is declared where the grounding is recorded: a
        reader of the turn must be able to tell an index minutes from
        complete from a machine that has no embedder at all."""
        if self._embedder is None:
            return "no embedder is wired to the index; the keyword path serves"
        return (f"the semantic index is {len(self._vectors)} of "
                f"{len(self._chunks)} passages embedded; the keyword path "
                f"serves until it is complete")

    @property
    def available(self) -> bool:
        """True when at least one verified page passage is indexed."""
        return bool(self._chunks)

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    @property
    def embedded_count(self) -> int:
        """How many of them are embedded so far."""
        return len(self._vectors)

    # ── retrieval ──────────────────────────────────────────────────────────────

    def retrieve(self, query: str, *, threshold: "float | None" = None
                 ) -> "WikiHit | None":
        """The best verified-page passage for ``query``, or ``None``.

        ``None`` whenever: the index is empty (no verified wiki), the best score
        is below threshold (honest no-answer — the wiki does not cover this), or
        the winning page fails its cite-time re-verification (honest fallback, no
        fabricated reference). A non-``None`` hit ALWAYS carries a verified
        citation for the exact page its passage came from.

        While a turn's decision path is collecting, what the retrieval weighed —
        the backend, the threshold applied, the best candidates with their
        scores, why the winner was or was not admitted, the index it searched
        (its passages, how many are embedded, what the start found on disk)
        and, whenever the keyword path serves, the declared reason it does —
        is left as a note for the caller's retrieval entry (glass.path_note),
        keyed by the query. It is read from the same pass that decides the hit
        and decides nothing."""
        explain: "dict | None" = {} if glass.path_active() else None
        hit = self._retrieve(query, threshold, explain)
        if explain is not None:
            glass.path_note("retrieval", store="wiki", query=query, **explain)
        return hit

    def _retrieve(self, query: str, threshold: "float | None",
                  explain: "dict | None") -> "WikiHit | None":
        query = (query or "").strip()
        if not query or not self._chunks:
            if explain is not None:
                explain.update(chunks=len(self._chunks), reason=(
                    "an empty query" if not query
                    else "no verified wiki page is indexed"))
            return None
        if explain is not None:
            explain["index"] = self._index_record()
        if self._embeddings is not None:
            idx, score, keyword_path = self._retrieve_embedding(query, explain)
        else:
            if explain is not None:
                explain["fallback"] = self._fallback_reason()
            idx, score = self._retrieve_keyword(query, explain)
            keyword_path = True
        # The floor is the one on the scale the score was measured on: a
        # question whose own embedding failed was scored by keyword overlap,
        # and an overlap fraction is held to the keyword floor, not a cosine's.
        if threshold is not None:
            thr = threshold
        else:
            thr = KEYWORD_THRESHOLD if keyword_path else DEFAULT_THRESHOLD
        if explain is not None:
            explain.setdefault("backend",
                               "keyword" if keyword_path else "embedding")
            explain.update(chunks=len(self._chunks), threshold=thr,
                           best_score=score)
        if idx is None or score < thr:
            if explain is not None:
                explain["reason"] = ("no passage shares a content word"
                                     if idx is None else
                                     "the best score is below the threshold")
            return None
        chunk = self._chunks[idx]
        if not keyword_path:
            share = self._own_words.share(query, chunk.rel_html)
            if explain is not None:
                explain.update(share=round(share, 4), least_share=round(LEAST_SHARE, 4))
            if share < LEAST_SHARE:
                if explain is not None:
                    explain["reason"] = ("too few of the request's own words "
                                         "stand on the best page")
                return None
        # CITE-TIME re-gate: the page must STILL verify before we cite it. A page
        # that was verified at index build but tampered since yields no hit.
        citation = self._citations.cite_page(chunk.rel_html, title=chunk.title)
        if citation is None:
            logger.error("wiki-retrieval: top match %s failed cite-time "
                         "verification — refusing to cite (honest fallback).",
                         chunk.rel_html)
            if explain is not None:
                explain["reason"] = ("the best page failed its cite-time "
                                     "verification")
            return None
        if explain is not None:
            explain["reason"] = "the best score reached the threshold"
            explain["page"] = chunk.rel_html
        return WikiHit(rel_html=chunk.rel_html, title=chunk.title,
                       passage=chunk.text, score=float(score), citation=citation)

    # How many of the best candidates an explanation lists.
    _EXPLAIN_TOP = 5

    def _candidates(self, scored: "list[tuple[float, int]]") -> "list[dict]":
        return [{"page": self._chunks[i].rel_html, "title": self._chunks[i].title,
                 "score": round(float(s), 6)}
                for s, i in scored[:self._EXPLAIN_TOP]]

    def _retrieve_embedding(self, query: str, explain: "dict | None" = None
                            ) -> "tuple[int | None, float, bool]":
        """The passage that stands best by meaning and by the request's own words
        together, its cosine, and whether the score came from the KEYWORD
        fallback instead: the caller needs that to hold the score to the floor
        on its own scale when the question cannot be embedded."""
        vectors = self._embedder([query]) if self._embedder else None
        if not vectors:
            if explain is not None:
                explain["backend"] = "keyword (the embedder returned nothing)"
                explain["fallback"] = ("the embedder returned nothing for this "
                                       "question; the keyword path served it")
            # embedder went away this turn
            return (*self._retrieve_keyword(query, explain), True)
        try:
            np = _np()
            q = np.asarray(vectors, dtype=np.float32)[0]
        except (ValueError, TypeError):
            if explain is not None:
                explain["backend"] = "keyword (the embedding was unreadable)"
                explain["fallback"] = ("the question's embedding was unreadable; "
                                       "the keyword path served it")
            return (*self._retrieve_keyword(query, explain), True)
        np = _np()
        mat = self._embeddings
        sims = (mat @ q) / (np.linalg.norm(mat, axis=1) * np.linalg.norm(q) + 1e-8)
        by_meaning = [int(i) for i in np.argsort(-sims, kind="stable")]
        by_words = self._own_words.ranked(query)
        joined = np.zeros(len(self._chunks))
        for ranking in (by_meaning, by_words):
            joined[ranking] += 1.0 / (_JOINED_BY_RANK + np.arange(1, len(ranking) + 1))
        best = int(np.argmax(joined))
        if explain is not None:
            explain["candidates"] = self._candidates(
                [(float(sims[i]), i) for i in by_meaning])
            explain["by_words"] = self._candidates(
                [(float(sims[i]), i) for i in by_words])
        return best, float(sims[best]), False

    def _retrieve_keyword(self, query: str, explain: "dict | None" = None
                          ) -> "tuple[int | None, float]":
        """Deterministic fallback: best content-word overlap between the query and
        any chunk, normalized by the query's content words so a terse query that
        is fully covered by a passage scores high."""
        q_words = self._content_words(query)
        if not q_words:
            if explain is not None:
                explain["candidates"] = []
            return None, 0.0
        best_idx: "int | None" = None
        best_score = 0.0
        scored: "list[tuple[float, int]]" = []
        for i, chunk in enumerate(self._chunks):
            c_words = self._content_words(chunk.text)
            if not c_words:
                continue
            overlap = len(q_words & c_words)
            if not overlap:
                continue
            # Normalize by the QUERY's words (recall-oriented): a short query
            # whose every content word appears in the passage scores ~1.0, even
            # though the passage carries many more words than the query.
            score = overlap / len(q_words)
            if explain is not None:
                scored.append((score, i))
            if score > best_score:
                best_score = score
                best_idx = i
        if explain is not None:
            scored.sort(key=lambda si: -si[0])  # stable: ties keep page order
            explain["candidates"] = self._candidates(scored)
            # A password has its shape in the request and none among its words, so
            # it is left out before the words are taken apart.
            explain["query_words"] = sorted(self._content_words(glass.redact_secret_shapes(query)))
        return best_idx, best_score

    @staticmethod
    def _content_words(text: str) -> "set[str]":
        return {w for w in _WORD_RE.findall(text.lower()) if w not in _STOPWORDS}
