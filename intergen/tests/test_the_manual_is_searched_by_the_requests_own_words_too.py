"""The manual is searched by meaning and by the request's own words, the two
joined by rank, and a page is handed over only above both floors: near enough in
meaning, and holding enough of what the request asks for."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from intergen import glass
from intergen.passage_words import PassageWords, asked_words
from intergen.wiki_retrieval import DEFAULT_THRESHOLD, LEAST_SHARE, WikiRetrieval

WELCOME, BOOT, GUESTS = "start-here/index.html", "install/recovery.html", "sysadmin/virtualization.html"
PAGES = {
    WELCOME: "The Welcome screen opens at the first start. Its button Skip Setup leaves the setup for another day.",
    BOOT: "The recovery entry of the boot menu starts a small shell. Press any key to go on.",
    GUESTS: "A guest runs on the bridge device. Its console opens from the list.",
}
BUTTON = "What button in the Welcome screen lets me leave setup for another day?"


def _searched(near: dict[str, float], *, embedder: bool = True) -> WikiRetrieval:
    """The three pages, with the likeness in meaning that each has to every
    request."""
    def embed(texts):  # noqa: ANN001, ANN202
        rows = []
        for text in texts:
            cosine = next((near[page] for page, said in PAGES.items() if said == text), None)
            rows.append([1.0, 0.0] if cosine is None else [cosine, (1 - cosine ** 2) ** 0.5])
        return rows
    book = SimpleNamespace(
        available=True, page_hashes=lambda: dict.fromkeys(PAGES, "0" * 64),
        read_verified_page=lambda page: f"<main><p>{PAGES[page]}</p></main>",
        cite_page=lambda page, title: f"Source: {title} ({page})")
    return WikiRetrieval(book, embedder=embed if embedder else None)


def _asked(search: WikiRetrieval, request: str) -> tuple:
    """The page handed over, or None, and what the search weighed."""
    with glass.route_path():
        hit = search.retrieve(request)
        weighed = glass.path_take_note("retrieval", store="wiki", query=request)
    return hit and hit.rel_html, weighed


def test_the_page_that_names_the_thing_goes_before_a_nearer_one_that_does_not():
    page, weighed = _asked(_searched({WELCOME: 0.60, BOOT: 0.70, GUESTS: 0.30}), BUTTON)
    assert page == WELCOME
    assert [row["page"] for row in weighed["candidates"]] == [BOOT, WELCOME, GUESTS]
    assert weighed["by_words"][0]["page"] == WELCOME
    assert weighed["best_score"] == pytest.approx(0.60) and weighed["share"] >= weighed["least_share"]


def test_a_page_too_far_in_meaning_is_not_handed_over_for_its_words():
    near = DEFAULT_THRESHOLD - 0.01
    page, weighed = _asked(_searched({WELCOME: near, BOOT: 0.2, GUESTS: 0.1}), BUTTON)
    assert page is None and weighed["reason"] == "the best score is below the threshold"


def test_a_page_near_in_meaning_that_holds_too_little_of_the_request_is_not_handed_over():
    page, weighed = _asked(_searched({WELCOME: 0.70, BOOT: 0.2, GUESTS: 0.1}),
                           "Which page opens how to feed a sourdough starter with rye?")
    assert page is None and weighed["share"] < LEAST_SHARE
    assert weighed["reason"] == "too few of the request's own words stand on the best page"


def test_a_request_that_names_nothing_gets_no_page():
    assert _asked(_searched({WELCOME: 0.70, BOOT: 0.2, GUESTS: 0.1}), "?")[0] is None


def test_without_an_embedder_the_words_that_stand_on_a_page_decide_as_before():
    page, weighed = _asked(_searched({}, embedder=False), BUTTON)
    assert page == WELCOME and weighed["backend"] == "keyword" and "share" not in weighed


def test_words_are_compared_by_their_stems_and_what_is_written_together_counts_whole_and_in_parts():
    assert asked_words("Which packages did the installer install, and how are they installed?") == [
        "packag", "installer", "install", "install"]
    assert asked_words("the pkm-check-updates timer of InterGenOS") == [
        "pkm-check-updat", "pkm", "check", "updat", "timer"]


def test_a_rare_word_weighs_more_and_a_word_of_no_passage_weighs_most():
    words = PassageWords([("a", "disk disk space"), ("b", "disk keys"), ("c", "disk timer")])
    assert words.ranked("which timer watches the disk") == [2, 0, 1]
    assert words.ranked("nothing of it") == []
    assert words.share("the disk", "a") == 1.0
    assert words.share("timer of the disk", "a") < 0.5 < words.share("timer of the disk", "c")
    assert words.share("disk telescope", "a") < words.share("disk timer", "a") < 0.5
    assert words.share("what is it?", "a") == 0.0
    assert PassageWords(()).ranked("disk") == [] and PassageWords([("a", "")]).share("disk", "a") == 0.0
