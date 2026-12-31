#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The crawled-surface check passes a reviewed mention of another release, and only that one.

Served pages name other releases for good reasons without a date beside them: a planned
release in the news, the title of an older advisories page, an example in the manual.
config/known-release-mentions.tsv lists such places one by one, each with its page, the
release, the whole piece of text it stands in and the reason. Every place that is not
listed still stops the check, and so does a listed one whose text says anything more or
whose neighbour turns it into a claim about today.
"""

import functools
import http.server
import subprocess
import sys
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
GATE = REPO_ROOT / "scripts/check-crawled-surfaces.py"
SHIPPED_LIST = REPO_ROOT / "config/known-release-mentions.tsv"

CLEAN, FINDINGS, UNMEASURABLE = 0, 1, 2
DECLARED = "R001.3"
SITEMAP = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{}\n</urlset>\n')


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def site(tmp_path):
    """A local web surface with its own list of known mentions."""
    root = tmp_path / "www"
    root.mkdir()
    (tmp_path / "igos-release").write_text(DECLARED + "\n")
    httpd = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Quiet, directory=str(root)))
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    class Site:
        url = staticmethod(lambda name: f"{base}/{name}")

        def pages(self, **bodies):
            for name, body in bodies.items():
                (root / f"{name}.html").write_text(
                    f"<html><head><title>InterGenOS</title></head><body>\n{body}\n</body></html>")
            (root / "sitemap.xml").write_text(SITEMAP.format("\n".join(
                f"<url><loc>{base}/{name}.html</loc></url>" for name in bodies)))

        def run(self, *rows, reviewed=DECLARED, raw=None):
            listed = tmp_path / "known.tsv"
            listed.write_text(raw if raw is not None else
                              f"# reviewed for: {reviewed}\n" + "".join("\t".join(row) + "\n" for row in rows))
            return subprocess.run(
                [sys.executable, str(GATE), "--surface", f"fixture={base}/sitemap.xml",
                 "--release-file", str(tmp_path / "igos-release"), "--known", str(listed),
                 "--delay", "0", "--timeout", "10"], capture_output=True, text=True)

    try:
        yield Site()
    finally:
        httpd.shutdown()
        httpd.server_close()


PLANNED = "<p>Planned for R002: fuzzing across our own parsers.</p>"


def planned(site, page="news.html", words="Planned for R002: fuzzing across our own parsers."):
    return (site.url(page), "R002", words, "The news names the release after this one as planned work.")


def neighbour(site, words, page="news.html"):
    return site.url(page), DECLARED, words, "The text beside the reviewed label."


@pytest.mark.parametrize("above, label, listed", [
    ("", "InterGenOS R002", False),
    (DECLARED, "R002 · proposed", False),
    (f"Today {DECLARED}", "Ascension R002", True),
    (f"{DECLARED} is the current release RSS", "All releases R002", True),
])
def test_reviewed_preview_labels_and_release_filter(site, above, label, listed):
    site.pages(news=f"<div>{above}</div>\n<div>{label}</div>")
    rows = [planned(site, words=label)]
    if listed:
        rows.append(neighbour(site, above))
    done = site.run(*rows)
    assert done.returncode == CLEAN, done.stdout + done.stderr
    assert f"known mentions: {len(rows)} listed, {len(rows)} found" in done.stdout


def test_nine_other_characters_are_too_few(site):
    label = "Upcoming R002"
    assert len(label) - len("R002") == 9
    site.pages(news=f"<p>{label}</p>")
    done = site.run(planned(site, words=label))
    assert done.returncode == UNMEASURABLE
    assert "too few words" in done.stderr


@pytest.mark.parametrize("elsewhere", [True, False], ids=["another-page", "repeated"])
def test_a_short_label_is_covered_once_on_its_own_page(site, elsewhere):
    label = "Ascension R002"
    body = f"<p>{label}</p>"
    if elsewhere:
        site.pages(news=body, other=body)
    else:
        site.pages(news=body + body)
    done = site.run(planned(site, words=label))
    assert done.returncode == FINDINGS, done.stdout + done.stderr
    assert "known mentions: 1 listed, 1 found" in done.stdout
    assert "DISAGREEMENTS — 1 found" in done.stdout
    assert ("other.html" if elsewhere else "news.html") in done.stdout.split("DISAGREEMENTS")[1]


@pytest.mark.parametrize("sentence", [
    "Today R001.2",
    f"Available today {DECLARED}",
    "R001.2 is the current release.",
    f"is the current release, with {DECLARED} to follow.",
])
def test_an_unreviewed_claim_beside_a_listed_place_still_counts(site, sentence):
    site.pages(news=f"<p>{sentence}</p>\n{PLANNED}")
    done = site.run(planned(site))
    assert done.returncode == FINDINGS, done.stdout + done.stderr
    assert "right above it: " + sentence in done.stdout
    assert "served   : R002" in done.stdout


@pytest.mark.parametrize("above, below", [
    (f"{DECLARED} was replaced today by", ""),
    (f"Replace {DECLARED} now with", ""),
    ("", f"Replaces {DECLARED} today."),
    (f"After {DECLARED} the recommended download is now", ""),
    (f"{DECLARED} users, download now:", ""),
])
def test_a_replacement_or_download_claim_still_counts(site, above, below):
    site.pages(older=f"<p>{above}</p>\n<h1>{OLDER}</h1>\n<p>{below}</p>")
    done = site.run((site.url("older.html"), "R001.2", OLDER, "Archived title."))
    assert done.returncode == FINDINGS, done.stdout + done.stderr
    assert "served   : R001.2" in done.stdout
    assert (above or below) in done.stdout


@pytest.mark.parametrize("extra, page", [(" only", "news.html"), ("", "other.html")])
def test_a_reviewed_neighbour_needs_its_exact_words_and_page(site, extra, page):
    words = f"{DECLARED} is the current release RSS"
    site.pages(news=f"<div>{words}{extra}</div>\n{PLANNED}")
    done = site.run(planned(site), neighbour(site, words, page))
    assert done.returncode == FINDINGS, done.stdout + done.stderr
    assert f"right above it: {words}{extra}" in done.stdout
    assert "known mentions: 2 listed, 0 found" in done.stdout


def test_a_neighbour_away_from_a_listed_place_is_named(site):
    words = f"Today {DECLARED}"
    site.pages(news=f"<p>{words}</p><p>Archive</p>{PLANNED}")
    done = site.run(planned(site), neighbour(site, words))
    assert done.returncode == CLEAN, done.stdout + done.stderr
    assert "known mentions: 2 listed, 1 found" in done.stdout
    assert f"NO LONGER THERE  {site.url('news.html')}: {words}" in done.stdout


def test_a_reviewed_neighbour_does_not_excuse_the_other_side(site):
    words = f"Today {DECLARED}"
    site.pages(news=f"<p>{words}</p>{PLANNED}<p>is available now.</p>")
    done = site.run(planned(site), neighbour(site, words))
    assert done.returncode == FINDINGS, done.stdout + done.stderr
    assert "right below it: is available now." in done.stdout


def test_a_listed_mention_passes_and_is_counted(site):
    site.pages(news=PLANNED)
    done = site.run(planned(site))
    assert done.returncode == CLEAN, done.stdout + done.stderr
    assert "CLEAN" in done.stdout and "DISAGREEMENTS" not in done.stdout
    assert "known mentions: 1 listed, 1 found" in done.stdout


def test_an_unlisted_mention_on_the_same_page_still_stops_the_check(site):
    site.pages(news=PLANNED + "\n<p>Download InterGenOS R002 here.</p>")
    done = site.run(planned(site))
    assert done.returncode == FINDINGS
    assert "DISAGREEMENTS — 1 found" in done.stdout


def test_an_unlisted_mention_on_the_same_line_still_stops_the_check(site):
    site.pages(news=PLANNED + "<p>Download InterGenOS R002 here.</p>")
    done = site.run(planned(site))
    assert done.returncode == FINDINGS
    assert "DISAGREEMENTS — 1 found" in done.stdout


def test_the_same_words_on_another_page_still_stop_the_check(site):
    site.pages(news="<p>InterGenOS R001.3 is out.</p>", index=PLANNED)
    done = site.run(planned(site))
    assert done.returncode == FINDINGS
    assert "index.html" in done.stdout.split("DISAGREEMENTS")[1]
    assert "NO LONGER THERE" in done.stdout


def test_a_row_with_a_part_of_the_text_covers_nothing(site):
    """The listed words are history by their own date; the undated mention beside them is not."""
    site.pages(news="<p>On 2026-09-20 R001.1 came out for testers. Download InterGenOS R001.1 today.</p>")
    done = site.run((site.url("news.html"), "R001.1", "R001.1 came out for testers.", "History."))
    assert done.returncode == FINDINGS
    assert "DISAGREEMENTS — 1 found" in done.stdout


def test_one_row_covers_one_place(site):
    site.pages(news=PLANNED + "\n" + PLANNED)
    assert site.run(planned(site)).returncode == FINDINGS
    assert site.run(planned(site), planned(site)).returncode == CLEAN


def test_a_row_covers_its_own_release_and_no_other_in_the_same_text(site):
    words = "Missing since R001.1 and planned for R002: fuzzing across our own parsers."
    site.pages(news=f"<p>{words}</p>")
    done = site.run(planned(site, words=words))
    assert done.returncode == FINDINGS
    assert "served   : R001.1" in done.stdout and "served   : R002" not in done.stdout


OLDER = "InterGenOS R001.2 — published advisories at shipped versions"


@pytest.mark.parametrize("body", [
    f"<h1>The current release is\n{OLDER}</h1>",
    f"<h1>Current version: {OLDER}</h1>",
    f"<h1>We ship<br>{OLDER}</h1>",
    f"<h1>We ship <!-- <p> --> {OLDER}</h1>",
    f"<h1>We ship <b>{OLDER}</b></h1>",
    f"<h1>{OLDER} and this is what we ship</h1>",
], ids=["line above", "same line", "line break", "comment", "bold", "behind it"])
def test_one_word_more_in_the_same_text_stops_the_check(site, body):
    site.pages(older=body)
    done = site.run((site.url("older.html"), "R001.2", OLDER, "The heading of the page kept for that release."))
    assert done.returncode == FINDINGS, done.stdout
    assert "served   : R001.2" in done.stdout
    assert "known mentions: 1 listed, 0 found" in done.stdout


@pytest.mark.parametrize("body, said", [
    (f"<p>The current release is</p>\n<h1>{OLDER}</h1>", "right above it: The current release is"),
    (f"<div>We keep every page. Current version:</div><div> : </div><h1>{OLDER}</h1>", "right above it: Current version:"),
    (f"<h1>{OLDER}</h1>\n<p>is the current release. It is ready.</p>", "right below it: is the current release."),
    (f"<table><tr><td>Latest</td><td>{OLDER}</td></tr></table>", "right above it: Latest"),
    (f"<p>The current public InterGenOS release:</p><h1>{OLDER}</h1>", "right above it: The current public InterGenOS release:"),
    (f"<h1>{OLDER}</h1><p>Current</p>", "right below it: Current"),
    (f"<h2>Download:</h2><h1>{OLDER}</h1>", "right above it: Download:"),
], ids=["above", "above with a mark between", "below", "cell beside it", "words between", "one word", "download"])
def test_a_neighbour_that_speaks_of_today_stops_the_check(site, body, said):
    site.pages(older=body)
    done = site.run((site.url("older.html"), "R001.2", OLDER, "The heading of the page kept for that release."))
    assert done.returncode == FINDINGS, done.stdout
    assert said in done.stdout


def test_a_neighbour_that_speaks_of_something_else_changes_nothing(site):
    site.pages(older="<p>The current release is on the news page. Every download can be checked against its signature.</p>"
                     f"<h1>{OLDER}</h1><p>Four sources were read with the current Linux kernel. Only the latest release is supported.</p>")
    done = site.run((site.url("older.html"), "R001.2", OLDER, "The heading of the page kept for that release."))
    assert done.returncode == CLEAN, done.stdout + done.stderr


def test_the_same_text_with_other_line_breaks_and_marks_is_the_same_text(site):
    site.pages(news="<p>Planned for <strong>R002</strong>:\n     fuzzing &amp; review across&nbsp;our own parsers.</p>")
    done = site.run(planned(site, words="Planned for R002: fuzzing & review across our own parsers."))
    assert done.returncode == CLEAN, done.stdout + done.stderr


def test_a_listed_place_that_is_gone_is_named(site):
    site.pages(news="<p>InterGenOS R001.3 is out.</p>")
    done = site.run(planned(site))
    assert done.returncode == CLEAN, done.stdout + done.stderr
    assert "NO LONGER THERE" in done.stdout and "Planned for R002" in done.stdout
    assert "known mentions: 1 listed, 0 found" in done.stdout


def test_a_statement_of_the_current_release_cannot_be_listed(site):
    words = "The current release is R001.2 and it is ready."
    site.pages(index=f"<p>{words}</p>")
    done = site.run((site.url("index.html"), "R001.2", words, "It should never pass."))
    assert done.returncode == FINDINGS
    assert "[status sentence]" in done.stdout


SERIES = ("Up to R001.1 two patches fixed it. Since R001.2 the fix comes with the kernel itself: "
          "the release line follows the long-term series.")


def series(site, *releases):
    return [(site.url("news.html"), release, SERIES, "it says since when the kernel carries the fix")
            for release in releases]


def test_a_sentence_on_the_release_line_passes_where_its_releases_are_listed(site):
    site.pages(news=f"<p>{SERIES}</p>")
    done = site.run(*series(site, "R001.1", "R001.2"))
    assert done.returncode == CLEAN, done.stdout


def test_a_sentence_on_the_release_line_stops_the_check_where_its_release_is_not_listed(site):
    site.pages(news=f"<p>{SERIES}</p>")
    done = site.run(*series(site, "R001.1"))
    assert done.returncode == FINDINGS
    assert "status sentence" in done.stdout and "Since R001.2" in done.stdout


def test_every_release_in_a_sentence_on_the_release_line_has_to_be_listed(site):
    both = "The release line carries one half since R001.1 and the other since R001.2."
    site.pages(news=f"<p>{both}</p>")
    done = site.run((site.url("news.html"), "R001.1", both, "a reason"))
    assert done.returncode == FINDINGS
    assert "status sentence" in done.stdout


BESIDE = "R001 and R001.1 are affected."


def beside(site):
    return [(site.url("news.html"), release, BESIDE, "the advisory names the releases it concerns") for release in ("R001", "R001.1")]


def test_a_listed_neighbour_that_names_the_release_line_changes_nothing(site):
    site.pages(news=f"<p>{SERIES}</p><p>{BESIDE}</p>")
    done = site.run(*series(site, "R001.1", "R001.2"), *beside(site))
    assert done.returncode == CLEAN, done.stdout


def test_a_neighbour_that_is_listed_on_another_page_or_differs_by_a_word_still_counts(site):
    site.pages(news=f"<p>{SERIES} Today too.</p><p>{BESIDE}</p>", other=f"<p>{SERIES} Today too.</p>")
    rows = [(site.url("other.html"), release, f"{SERIES} Today too.", "a reason") for release in ("R001.1", "R001.2")]
    done = site.run(*rows, *series(site, "R001.1", "R001.2"), *beside(site))
    assert done.returncode == FINDINGS
    assert "right above it: Today too." in done.stdout


@pytest.mark.parametrize("claim", ["R001.2 is the current release line.", "The latest release of the release line is R001.2.",
                                   "Project status: the release line is at R001.2.",
                                   "The release line is currently at R001.2.", "The release line now stands at R001.2."])
def test_a_sentence_that_also_says_what_is_current_cannot_be_listed(site, claim):
    site.pages(news=f"<p>{claim}</p>")
    done = site.run((site.url("news.html"), "R001.2", claim, "a reason"))
    assert done.returncode == FINDINGS
    assert "status sentence" in done.stdout


def test_a_later_sentence_of_a_paragraph_is_named_at_its_own_line(site):
    body = "<p>" + "One sentence before it. " * 9 + "The current release is R001.2.</p>" + "\n<p>More.</p>" * 30
    site.pages(news=body)
    done = site.run()
    assert done.returncode == FINDINGS
    assert "news.html:2  [status sentence]" in done.stdout, done.stdout


def test_a_list_reviewed_for_another_release_is_not_used(site):
    site.pages(news=PLANNED)
    done = site.run(planned(site), reviewed="R001.2")
    assert done.returncode == FINDINGS
    assert "reviewed for R001.2" in done.stdout


@pytest.mark.parametrize("row, why", [
    ("{news}\tR002\tPlanned for R002: fuzzing across our own parsers.", "four filled columns"),
    ("{news}\tR002\tPlanned for R002: fuzzing across our own parsers.\t ", "four filled columns"),
    ("{news}\tsoon\tPlanned for R002: fuzzing across our own parsers.\tReason", "is not a release"),
    ("{news}\tR002\tPlanned work across all of our own parsers.\tReason", "must name R002"),
    ("{news}\tR002\tfor R002:\tReason", "too few words"),
])
def test_a_row_that_says_too_little_is_refused(site, row, why):
    site.pages(news=PLANNED)
    done = site.run(raw="# reviewed for: R001.3\n" + row.format(news=site.url("news.html")) + "\n")
    assert done.returncode == UNMEASURABLE, done.stdout + done.stderr
    assert why in done.stderr


def test_a_list_that_does_not_say_what_it_was_reviewed_for_is_refused(site):
    site.pages(news=PLANNED)
    done = site.run(raw="\t".join(planned(site)) + "\n")
    assert done.returncode == UNMEASURABLE
    assert "reviewed for" in done.stderr


def test_the_shipped_list_is_whole_and_only_names_our_own_pages():
    rows = [row.split("\t") for row in SHIPPED_LIST.read_text(encoding="utf-8").splitlines()
            if row.strip() and not row.startswith("#")]
    assert rows and all(len(row) == 4 and all(cell.strip() for cell in row) for row in rows)
    assert all(row[0].startswith(("https://intergenos.org/", "https://wiki.intergenos.org/")) for row in rows)
    assert len({tuple(row) for row in rows}) == len(rows)
