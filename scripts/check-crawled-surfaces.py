#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""check-crawled-surfaces.py — the SERVED pages must state the release the tree declares.

WHY THIS EXISTS. Two gates already read release claims, and neither reads what a
visitor or a crawler actually gets:

  * scripts/check-doc-claims.py reads README.md, SECURITY.md, docs/release-policy.md
    and the CHANGELOG **in the tree** at publish time, and says so in its own
    docstring: it does not fetch or verify served bytes, the website or the wiki.
  * scripts/check-release-identity.py reads the four identity files, the chroot, the
    ISO name and the stamp **at image build**.

The website and the rendered wiki are the surfaces the outside world reads, and
nothing checked them. Measured 2026-09-17: the served site states R001.2 while the
tree declares R001.3, and the rendered wiki carries R001.1 and R001.2 in equal
measure. Independent reviewers reading only those surfaces described the project by a
release string the tree does not contain at all.

WHAT IT CHECKS. For every page listed in each surface's OWN sitemap:

  release strings   every `RNNN` or `RNNN.N` in the page text must equal the single
                    declaration in packages/core/intergenos-base-files/files/etc/igos-release
                    — the same file check-release-identity.py reads — unless it sits
                    inside a DATED HISTORY ENTRY and names an OLDER release, which is
                    what a news archive or a changelog is for.
  status sentences  a sentence that states what the current release IS must either name
                    the declared release or be the release-invariant form the tree uses
                    in SECURITY.md: the `RNNN.x` line, with the current release
                    delegated to the news page. A status sentence naming a point release
                    that is not the declared one is a stale claim about today.

KNOWN MENTIONS. Some places name another release, carry no date and are right as they
stand: planned work in the news, the title of an older advisories page, an example in the
manual. config/known-release-mentions.tsv lists them one by one, reviewed for one declared
release: page, release, the whole paragraph, heading or cell it stands in, reason. Only the
listed place passes, and only while that text is the reviewed one from its first word to its
last and the sentence right above or below it does not speak of today; every other place
stays a disagreement, a sentence that says which release is current cannot be listed, and a
listed place that is gone is named in the output.

FAIL-CLOSED, AND NEVER ON AN EMPTY READ. The page list comes from the sitemap each
surface serves, never from a list typed here — a hand-kept list silently stops
covering pages that are added later. A sitemap that cannot be fetched, cannot be
parsed, or yields no pages is a REFUSAL (exit 2), never an empty crawl reported as
clean: an instrument that saw nothing must not certify that it saw nothing wrong. The
fetched set and its count are printed, so a partial crawl is visible in the output
rather than hidden behind a verdict.

POLITENESS. Each surface's robots.txt is read and its Crawl-delay honoured (default
1 second when it states none). `--delay` overrides it, which is what the tests use
against their local fixture server.

Exit codes:
  0  every crawled page agrees with the declared release, or is a listed place
  1  disagreements, each named by URL and line
  2  the gate could not measure (unreadable declaration, unfetchable or empty sitemap,
     a surface that served nothing, a list of known mentions that cannot be read)
"""

from __future__ import annotations

import argparse
import html
import html.parser
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_SURFACES = (
    ("site", "https://intergenos.org/sitemap.xml"),
    ("wiki", "https://wiki.intergenos.org/sitemap.xml"),
)
DEFAULT_RELEASE_FILE = "packages/core/intergenos-base-files/files/etc/igos-release"
DEFAULT_KNOWN_FILE = "config/known-release-mentions.tsv"
DEFAULT_CRAWL_DELAY = 1.0
USER_AGENT = "InterGenOS-release-tail-gate/1 (+https://intergenos.org/)"

# A release string of this project's form: R001, R001.2. The `RNNN.x` LINE form is
# matched separately — it names the line, not a release, and is what the
# release-invariant status sentence is supposed to carry.
RELEASE_RE = re.compile(r"\bR(\d{3})(?:\.(\d+))?\b")
LINE_FORM_RE = re.compile(r"\bR\d{3}\.x\b")
DECLARATION_RE = re.compile(r"^R\d{3}(?:\.\d+)?$")

# A FORM EXAMPLE, not a claim: an enumeration that ends in an ellipsis, the way a
# documentation page explains how releases are named — "A major release (R001, R002, …)"
# and "A point release (R001.1, R001.2, …)". Measured on the served wiki 2026-09-17. The
# rule is deliberately narrow: the ellipsis must follow within the same enumeration, so
# "Download InterGenOS R001.2" and "the current release (R001)" are untouched by it.
EXAMPLE_ENUM_RE = re.compile(
    r"R\d{3}(?:\.\d+)?(?:\s*,\s*R\d{3}(?:\.\d+)?)*\s*,\s*(?:…|\.\.\.)")

# A dated history entry opens at a date the page itself carries: an ISO date, or the
# short `14 SEP` form the news page uses in its index. Everything from one date to the
# next belongs to that entry.
DATE_RE = re.compile(
    r"\b(?:20\d{2}-\d{2}-\d{2}"
    r"|\d{1,2}\s+(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)"
    r"|(?:January|February|March|April|May|June|July|August|September|October"
    r"|November|December)\s+\d{1,2},\s+20\d{2})\b",
    re.I,
)

# A sentence that tells the reader what the current release IS.
STATUS_MARKER_RE = re.compile(
    r"(?:current release|latest release|newest release|project status|release line)",
    re.I,
)
# The same without "release line", which can also name the series: a sentence that holds only
# that one passes where every other release in it is a listed place.
CURRENT_MARKER_RE = re.compile(
    r"(?:current release|latest release|newest release|project status)", re.I)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

# Tags whose CONTENT is not page text. Their bytes are blanked rather than removed, so
# every offset still maps to the source line it came from.
NON_TEXT_BLOCK_RE = re.compile(
    r"<(script|style|template)\b[^>]*>.*?</\1\s*>", re.I | re.S)
TAG_RE = re.compile(r"<[^>]*>", re.S)
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)


# The list of known mentions says which declared release it was reviewed for.
REVIEWED_FOR_RE = re.compile(r"^#\s*reviewed for:\s*(R\d{3}(?:\.\d+)?)\s*$")
# The words of a listed place, without the release itself: fewer would fit anywhere.
KNOWN_WORDS_MINIMUM = 12
# The tags a piece of text starts or ends at: what stands between two of them is read in
# one go, however its lines are broken in the source. A tag that is not named here ends
# nothing, so an unknown one makes a piece longer and never cuts one short.
TEXT_EDGE_RE = re.compile(
    r"</?(?:title|h[1-6]|p|li|ul|ol|dl|dt|dd|td|th|tr|table|thead|tbody|tfoot|caption|div"
    r"|section|article|header|footer|main|nav|aside|figure|figcaption|blockquote|pre"
    r"|details|summary|head|body|html|form|hr)\b[^>]*>", re.I)
# Words that say what holds today. In the sentence right above or right below a listed
# place they can make it a claim about the current release, so there it does not count.
# "current" counts alone or where it speaks of a release, not in "the current kernel".
TODAY_RE = re.compile(
    r"\b(?:currently|latest|newest|most recent|now|today|up[- ]to[- ]date|status|release line"
    r"|current(?=\s*(?:[^\w\s]|$)|(?:\W+\w+){0,4}?\W+"
    r"(?:releases?|versions?|images?|editions?|builds?|one|line|InterGenOS)\b))\b", re.I)
# A short label beside the place says the same with a wider word: "Download:", "Stable release".
LABEL_RE = re.compile(
    r"\W*(?:\w+\W+){0,3}(?:stable|recommended|supported|available|downloads?)"
    r"(?:\W+\w+){0,2}\W*", re.I)


class Unmeasurable(Exception):
    """The gate cannot see. Refuse; never report a clean crawl."""


@dataclass(frozen=True)
class Finding:
    url: str
    line: int
    kind: str
    claim: str
    expected: str


@dataclass(frozen=True)
class KnownMention:
    page: str
    release: str
    words: str
    reason: str


class KnownMentions:
    """The reviewed places that name another release and may stay as they are.

    A place is one mention: the page, the release and the WHOLE piece of text it stands in
    (a paragraph, a heading, a cell), compared literally. One word more in that text and
    the place is not the reviewed one; so is a place whose neighbour speaks of today. One
    row covers one mention. A place that is not listed stays a disagreement, a sentence that
    says which release is current can never be listed, and a listed place that is gone is
    named at the end, so the list cannot outlive its pages."""

    def __init__(self, rows=()):
        self.rows = list(rows)
        self.open = list(rows)
        self.beside: dict = {}

    def covers(self, url: str, release: str, pieces: list, offset: int) -> bool:
        at = next((i for i, piece in enumerate(pieces) if piece[0] <= offset < piece[1]), None)
        if at is None:
            return False
        for row in self.open:
            if (row.page, row.release, row.words) != (url, release, pieces[at][2]):
                continue
            above = pieces[at - 1][2] if at else ""
            below = pieces[at + 1][2] if at + 1 < len(pieces) else ""
            for side, text, sentence in (("above", above, SENTENCE_SPLIT_RE.split(above)[-1]),
                                         ("below", below, SENTENCE_SPLIT_RE.split(below)[0])):
                if any((other.page, other.words) == (url, text) for other in self.rows):
                    continue                           # the neighbour is a listed text, reviewed word by word
                if TODAY_RE.search(sentence) or LABEL_RE.fullmatch(sentence):
                    self.beside[row] = f"right {side} it: {sentence}"
                    return False
            self.open.remove(row)
            return True
        return False


def known_mentions(path: Path, declared: str) -> KnownMentions:
    """Reads the list; refuses one that is unreadable or says too little to be checked."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise Unmeasurable(f"the list of known mentions cannot be read: {path}: {exc}") from exc
    reviewed = [m.group(1) for m in map(REVIEWED_FOR_RE.match, lines) if m]
    if len(reviewed) != 1:
        raise Unmeasurable(f"{path} must say once which release it was 'reviewed for'")
    rows = []
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.startswith("#"):
            continue
        cells = [shown(cell) for cell in line.split("\t")]
        problem = None
        if len(cells) != 4 or not all(cells):
            problem = "needs four filled columns: page, release, words, reason"
        elif not DECLARATION_RE.match(cells[1]):
            problem = f"{cells[1]!r} is not a release"
        elif cells[1] not in [m.group(0) for m in RELEASE_RE.finditer(cells[2])]:
            problem = f"its words must name {cells[1]}"
        elif len(cells[2]) - len(cells[1]) < KNOWN_WORDS_MINIMUM:
            problem = "too few words to tell the place from others"
        if problem:
            raise Unmeasurable(f"{path}:{number}: {problem}")
        rows.append(KnownMention(*cells))
    if reviewed[0] != declared:
        print(f"known mentions   : not used, the list was reviewed for {reviewed[0]}")
        return KnownMentions()
    return KnownMentions(rows)


def _blank(match: re.Match) -> str:
    """Replace a span with spaces of the same length, keeping newlines."""
    return re.sub(r"[^\n]", " ", match.group(0))


def page_text(html: str) -> str:
    """Page text with every non-text span blanked in place.

    Offsets are preserved exactly, so a match's line number is the line it occupies in
    the served bytes — which is what a person fixing the page needs to be told."""
    text = COMMENT_RE.sub(_blank, html)
    text = NON_TEXT_BLOCK_RE.sub(_blank, text)
    return TAG_RE.sub(_blank, text)


def shown(words: str) -> str:
    """The words as a reader sees them: one space between two, none beside a mark that a
    blanked tag left there."""
    return re.sub(r"(?<=[(\[]) | (?=[,.;:!?)\]])", "", " ".join(words.split()))


def text_pieces(page: str, text: str) -> list:
    """(start, end, words) of every piece of text on the page, in order: what stands
    between two block tags, its line breaks and entities resolved as a reader sees them."""
    tags = NON_TEXT_BLOCK_RE.sub(_blank, COMMENT_RE.sub(_blank, page))
    edges = [0] + [m.start() for m in TEXT_EDGE_RE.finditer(tags)] + [len(text)]
    pieces = [(start, end, shown(html.unescape(text[start:end])))
              for start, end in zip(edges, edges[1:])]
    return [piece for piece in pieces if re.search(r"\w", piece[2])]


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def declared_release(path: Path) -> str:
    try:
        raw = path.read_text().strip()
    except OSError as exc:
        raise Unmeasurable(
            f"the release declaration is not readable at {path}: {exc}. This gate "
            "compares served pages against it, so it refuses rather than assume one."
        ) from exc
    if not DECLARATION_RE.match(raw):
        raise Unmeasurable(
            f"{path} does not hold a single release declaration; it reads {raw!r}. "
            "A gate that cannot say what the release is must not pass pages."
        )
    return raw


def release_sort_key(major: str, point: str | None) -> tuple:
    return (int(major), int(point) if point is not None else -1)


def fetch(url: str, timeout: float) -> tuple[str, str]:
    """Returns (final_url, body). Redirects are followed by urllib and the final URL is
    reported, so a page that moved is named by where it actually is."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        charset = response.headers.get_content_charset() or "utf-8"
        return response.geturl(), body.decode(charset, errors="replace")


def crawl_delay_for(sitemap_url: str, timeout: float) -> float:
    """The surface's own robots.txt decides how fast this gate may read it."""
    parts = urllib.parse.urlsplit(sitemap_url)
    robots = urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", ""))
    try:
        _, body = fetch(robots, timeout)
    except (urllib.error.URLError, OSError, ValueError):
        return DEFAULT_CRAWL_DELAY
    match = re.search(r"^\s*Crawl-delay:\s*([0-9.]+)\s*$", body, re.M | re.I)
    if not match:
        return DEFAULT_CRAWL_DELAY
    try:
        return max(0.0, float(match.group(1)))
    except ValueError:
        return DEFAULT_CRAWL_DELAY


def sitemap_pages(sitemap_url: str, timeout: float, depth: int = 0) -> list:
    """Every page a surface lists, following a sitemap INDEX into the sitemaps it names.

    An index is the shape a growing site adopts without telling anyone. Read naively, its
    `<loc>` entries are sitemap URLs, and fetching them AS pages would find no release
    string in any of them and report the surface clean — a silent empty crawl wearing a
    pass. So the root element decides: `urlset` lists pages, `sitemapindex` lists
    sitemaps and is followed, and anything else is refused."""
    try:
        _, body = fetch(sitemap_url, timeout)
    except Exception as exc:                      # noqa: BLE001 — every failure refuses
        raise Unmeasurable(
            f"the sitemap {sitemap_url} could not be fetched: {exc}. A surface whose "
            "page list cannot be read is not a surface with no pages."
        ) from exc
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise Unmeasurable(
            f"the sitemap {sitemap_url} is not parseable XML: {exc}"
        ) from exc
    root_tag = root.tag.rsplit("}", 1)[-1]
    locs = [
        element.text.strip()
        for element in root.iter()
        if element.tag.rsplit("}", 1)[-1] == "loc" and element.text and element.text.strip()
    ]
    if root_tag == "sitemapindex":
        if depth >= 2:
            raise Unmeasurable(
                f"{sitemap_url} is a sitemap index nested more than two deep; refusing "
                "rather than following it further.")
        if not locs:
            raise Unmeasurable(
                f"the sitemap index {sitemap_url} names no sitemaps. An empty crawl must "
                "never be reported as a clean one.")
        pages: list = []
        for child in locs:
            pages.extend(sitemap_pages(child, timeout, depth + 1))
        return pages
    if root_tag != "urlset":
        raise Unmeasurable(
            f"the sitemap {sitemap_url} has root element {root_tag!r}; this gate reads "
            "`urlset` and `sitemapindex` documents and refuses anything else rather than "
            "guess what it is looking at.")
    if not locs:
        raise Unmeasurable(
            f"the sitemap {sitemap_url} lists no pages. An empty crawl must never be "
            "reported as a clean one."
        )
    return locs


BLOCK_TAGS = {"article", "section", "li", "div", "tr", "td", "p", "main", "aside",
              "details", "blockquote", "header", "footer", "nav", "figure", "dd"}


class _Markup(html.parser.HTMLParser):
    """Block-element spans, and where the page MARKS UP a date.

    Two things are needed to decide whether a release string is history. Where the
    block elements begin and end, so a dated entry has an end — an earlier cut let an
    entry run from its date to the next date, and one date near the top of a page then
    exempted everything below it. And where the page itself says "this is a date":
    a `<time>` element, or an element whose class names a date, which is how both of
    this project's surfaces mark their entries. A bare date in a footer is not a mark;
    prose that dates itself is handled separately, sentence by sentence."""

    DATE_MARK_TAGS = {"time"}
    # A class TOKEN, never a substring: `class="updates"` contains the letters of
    # "date" and is a section heading a whole page hangs off. Measured — reading it as
    # a date mark exempted the served home page's hero and download block, which are
    # exactly the claims this gate exists to catch.
    DATE_MARK_CLASS_RE = re.compile(r"^(?:date|dates|pubdate|published|timestamp)$"
                                    r"|^date[-_]|[-_]date$", re.I)

    def __init__(self, text: str):
        super().__init__(convert_charrefs=False)
        self.text = text
        self.line_starts = [0]
        for index, char in enumerate(text):
            if char == "\n":
                self.line_starts.append(index + 1)
        self.stack: list = []
        self.spans: list = []
        self.date_marks: list = []

    def _offset(self) -> int:
        line, column = self.getpos()
        return self.line_starts[line - 1] + column

    def handle_starttag(self, tag, attrs):
        offset = self._offset()
        classes = " ".join(value or "" for name, value in attrs if name == "class")
        marked = any(self.DATE_MARK_CLASS_RE.search(token) for token in classes.split())
        if tag in self.DATE_MARK_TAGS or marked:
            self.date_marks.append(offset)
        if tag in BLOCK_TAGS:
            self.stack.append((tag, offset))

    def handle_endtag(self, tag):
        if tag not in BLOCK_TAGS:
            return
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                start = self.stack[index][1]
                del self.stack[index:]
                self.spans.append((start, self._offset()))
                return

    def close(self):
        super().close()
        for _, start in self.stack:
            self.spans.append((start, len(self.text)))
        self.stack = []


# A rail or byline holds the date and little else; the entry it belongs to is its
# parent. Measured on the served news page: `<div class="rail"><span class="date">…`
# beside a sibling `<div class="body">` that carries the entry's text.
RAIL_TEXT_LIMIT = 160


def dated_spans(text: str, raw_html: str) -> list:
    """The span of every DATED ENTRY: the element a marked-up date belongs to."""
    parser = _Markup(raw_html)
    try:
        parser.feed(raw_html)
        parser.close()
    except Exception:                                 # noqa: BLE001 — malformed markup
        pass
    blocks = sorted(parser.spans, key=lambda span: span[1] - span[0])
    entries = []
    for mark in parser.date_marks:
        containing = [span for span in blocks if span[0] <= mark < span[1]]
        if not containing:
            continue
        scope = containing[0]
        # Collapsed, because tags were blanked in place: the rail's span is mostly the
        # spaces its markup left behind, and len() of that would never look short.
        rail_text = " ".join(text[scope[0]:scope[1]].split())
        if len(rail_text) < RAIL_TEXT_LIMIT and len(containing) > 1:
            scope = containing[1]                     # the rail's entry, not the rail
        if not DATE_RE.search(text[scope[0]:scope[1]]):
            continue                                  # a date mark with no date in it
        entries.append(scope)
    return entries


def in_dated_entry(offset: int, spans: list) -> bool:
    return any(start <= offset < end for start, end in spans)


def dated_sentence(text: str, offset: int) -> bool:
    """True when the sentence around @offset carries its own date.

    Measured on the served wiki: "The first public release, R001, was published
    2026-08-16; for the current release, see the main repository README." The date
    follows the release string rather than opening an entry above it, and a sentence
    that says when something happened is a history entry the size of a sentence. The
    release still has to be OLDER than the declared one, which the caller checks, so
    this cannot exempt a stale claim about today."""
    start = max(text.rfind(". ", 0, offset), text.rfind("\n", 0, offset)) + 1
    end = text.find(". ", offset)
    end = len(text) if end < 0 else end + 1
    newline = text.find("\n", offset)
    if 0 <= newline < end:
        end = newline
    return bool(DATE_RE.search(text[start:end]))


def check_page(url: str, page: str, declared: str, findings: list,
               known: KnownMentions | None = None) -> int:
    """Appends findings; returns the number of release strings examined."""
    text = page_text(page)
    spans = dated_spans(text, page)
    pieces = text_pieces(page, text) if known is not None and known.open else []
    declared_key = release_sort_key(*RELEASE_RE.match(declared).groups())
    line_form = declared.split(".")[0] + ".x"
    examined = 0
    reviewed = set()                                   # where the listed places on this page stand

    example_spans = [(m.start(), m.end()) for m in EXAMPLE_ENUM_RE.finditer(text)]

    for match in RELEASE_RE.finditer(text):
        if LINE_FORM_RE.match(text, match.start()):
            continue                                   # `RNNN.x` names the line
        if any(start <= match.start() < end for start, end in example_spans):
            continue                                   # a naming-form example, not a claim
        examined += 1
        found = match.group(0)
        if found == declared:
            continue
        key = release_sort_key(match.group(1), match.group(2))
        if key < declared_key and (in_dated_entry(match.start(), spans)
                                   or dated_sentence(text, match.start())):
            continue                                   # history, correctly dated
        if known is not None and known.covers(url, found, pieces, match.start()):
            reviewed.add(match.start())
            continue                                   # a reviewed place, listed with its reason
        line = line_of(text, match.start())
        if in_dated_entry(match.start(), spans):
            expected = (f"{declared}, or an OLDER release inside this dated entry "
                        f"(this one is not older)")
        else:
            expected = f"{declared} (the tree's declaration), or a dated history entry"
        findings.append(Finding(url, line, "release string", found, expected))

    for sentence, offset in sentences(text):
        if not STATUS_MARKER_RE.search(sentence):
            continue
        points = [m for m in RELEASE_RE.finditer(sentence)
                  if not LINE_FORM_RE.match(sentence, m.start())]
        stale = [m.group(0) for m in points if m.group(0) != declared]
        if not stale:
            continue
        if not CURRENT_MARKER_RE.search(sentence) and all(
                offset + m.start() in reviewed for m in points if m.group(0) != declared):
            continue                                   # it speaks of the series, each release in it reviewed
        if line_form in sentence and "news" in sentence.lower():
            continue                                   # the release-invariant form
        if in_dated_entry(offset, spans):
            continue
        older = [p for p in stale
                 if release_sort_key(*RELEASE_RE.match(p).groups()) < declared_key]
        if len(older) == len(stale) and DATE_RE.search(sentence):
            continue                                   # a sentence that dates itself
        findings.append(Finding(
            url, line_of(text, offset), "status sentence",
            " ".join(sentence.split())[:200],
            f"a sentence naming {declared}, or the release-invariant "
            f"{line_form} form that delegates the current release to the news page"))
    return examined


def sentences(text: str):
    """(sentence, offset) pairs, offsets into the original text."""
    for block in re.finditer(r"[^\n]+", text):
        cursor = block.start()
        for part in SENTENCE_SPLIT_RE.split(block.group(0)):
            if part.strip():
                yield part, block.start() + block.group(0).index(part, cursor - block.start())
            cursor += len(part) + 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--surface", action="append", metavar="NAME=SITEMAP_URL",
                        help="repeatable; defaults to the project's site and wiki")
    parser.add_argument("--release-file", type=Path,
                        default=REPO_ROOT / DEFAULT_RELEASE_FILE)
    parser.add_argument("--known", type=Path, default=REPO_ROOT / DEFAULT_KNOWN_FILE,
                        help="the reviewed mentions of other releases (default: "
                             f"{DEFAULT_KNOWN_FILE})")
    parser.add_argument("--delay", type=float,
                        help="seconds between page fetches, overriding robots.txt")
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args()

    surfaces = []
    for entry in (args.surface or []):
        name, _, sitemap = entry.partition("=")
        if not sitemap:
            print(f"  --surface expects NAME=SITEMAP_URL, got {entry!r}", file=sys.stderr)
            return 2
        surfaces.append((name, sitemap))
    surfaces = surfaces or list(DEFAULT_SURFACES)

    print("=" * 70)
    print("CRAWLED-SURFACE RELEASE GATE")
    print("=" * 70)

    findings: list = []
    fetched = 0
    examined = 0
    try:
        declared = declared_release(args.release_file)
        print(f"declared release : {declared}  ({args.release_file})")
        known = known_mentions(args.known, declared)
        for name, sitemap in surfaces:
            delay = args.delay if args.delay is not None else crawl_delay_for(sitemap, args.timeout)
            pages = sitemap_pages(sitemap, args.timeout)
            print()
            print(f"surface {name}: {sitemap} -> {len(pages)} pages, "
                  f"{delay:g}s between fetches")
            for index, page in enumerate(pages):
                if index and delay:
                    time.sleep(delay)
                try:
                    final_url, body = fetch(page, args.timeout)
                except Exception as exc:              # noqa: BLE001
                    findings.append(Finding(page, 0, "fetch", str(exc),
                                            "a page the sitemap lists must be servable"))
                    print(f"  FETCH FAILED  {page}: {exc}")
                    continue
                fetched += 1
                moved = "" if final_url == page else f"  (served from {final_url})"
                count = check_page(final_url, body, declared, findings, known)
                examined += count
                print(f"  {final_url}{moved}  [{count} release strings]")
    except Unmeasurable as exc:
        print("", file=sys.stderr)
        print("  REFUSING — the crawled-surface gate cannot measure:", file=sys.stderr)
        print(f"  {exc}", file=sys.stderr)
        return 2

    print()
    print(f"fetched {fetched} page(s); {examined} release string(s) examined")
    if not fetched:
        print("", file=sys.stderr)
        print("  REFUSING — no page was fetched at all; an empty crawl is not a clean "
              "one.", file=sys.stderr)
        return 2

    crawled = {urllib.parse.urlsplit(sitemap).netloc for _, sitemap in surfaces}
    gone = [row for row in known.open if urllib.parse.urlsplit(row.page).netloc in crawled]
    listed = [row for row in known.rows if urllib.parse.urlsplit(row.page).netloc in crawled]
    print(f"known mentions: {len(listed)} listed, {len(listed) - len(gone)} found")
    for row in gone:
        why = f"NOT COUNTED, {known.beside[row]}" if row in known.beside else "NO LONGER THERE"
        print(f"  {why}  {row.page}: {row.words}")

    if findings:
        print()
        print("=" * 70)
        print(f"DISAGREEMENTS — {len(findings)} found")
        print("=" * 70)
        for finding in findings:
            print(f"  {finding.url}:{finding.line}  [{finding.kind}]")
            print(f"      served   : {finding.claim}")
            print(f"      required : {finding.expected}")
        return 1

    print()
    print("=" * 70)
    print(f"CLEAN — every crawled page states {declared}")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
