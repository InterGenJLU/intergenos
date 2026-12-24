# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The installed manual is asked before the notes on installed tools, and a note
is chosen by what a request asks, never by the name of a place in it.

The reference index chooses a subject by one matching word, and both routes
asked it first: where a word matched, the manual was not asked at all. In the
recorded run of 2026-12-22 the notes were handed on for 117 requests. For 40 of
them the manual has a page, and 104 of their 122 answers were wrong: "which
guide gives the commands after the quick install checks" got the note on
installing packages. "~/Documents/" in a path brought the note on converting PDF
files, so a sentence about a text file was offered a conversion, and a request
for its summary was told about LibreOffice. "convert 5 miles to km" got the
program for pictures.

THE TEST THAT FINDS THIS CLASS: a request the manual has a page for is handed
that page on both routes, whatever word stands in it; a question about what this
machine has or does now keeps the note that names the command that reads it; the
words of a path, an address or a folder's name choose no note; and a note still
comes where the manual has no page and the request names its subject.
"""
from __future__ import annotations

import time

import pytest

from intergen import reference
from intergen.reference import ReferenceIndex
from intergen.tests.test_wiki_citation_provenance import CITATION, _FakeRetrieval, _router_with_hit
from intergen.wiki_retrieval import WikiHit

PASSAGE = "The page of the manual that this request is about."

#: Requests of the recorded run whose words brought a note although the manual
#: has a page for them, each with two more wordings.
WITH_A_PAGE = (
    "Which guide gives the commands for checking security claims one at a time after the quick install checks?",
    "which page has the commands to check each security claim after an install?",
    "where are the checks to run after installing described?",
    "How many days does the privacy policy keep a web access log archive after rotation?",
    "for how long are archived access logs kept?",
    "when is an archive of the web log deleted?",
    "Which table in the pkm database lets me trace earlier installs and removals?",
    "where does pkm record what was installed and removed?",
    "what holds the history of every install in pkm.db?",
    "What is the name of the image viewer that comes with the R001.4 desktop?",
    "which program shows images on this desktop?",
    "what opens a jpg here by default?",
    "I get an error that the package database is locked because another process is using it. how do I fix it?",
    "pkm says its database is locked, what now?",
    "why can't I install anything, it says the package database is in use?",
    "how do I pair a headset",
    "how do I add a printer",
    "how can I mount a usb drive",
)

#: What this machine has or does now is no page's to say. With the page in front
#: of the note a 9B read the machine in 1 of 8 answers, with the note in 8 of 8,
#: and a 2B named the kinds of device the page lists as the ones paired here. The
#: first five are recorded.
ABOUT_THIS_MACHINE = (
    ("What bluetooth devices are paired with this computer?", "bluetooth"),
    ("Is a wireless keyboard paired with this computer?", "bluetooth"),
    ("Do I have bluetooth on this machine?", "bluetooth"),
    ("Is my mouse connected over bluetooth?", "bluetooth"),
    ("Is there an SD card inserted right now?", "phone photos / external media"),
    ("ok, and is my headset paired?", "bluetooth"),
    ("do I have a printer installed", "printing"),
    ("tell me which printers are set up here", "printing"),
    ("which usb drives are mounted", "phone photos / external media"),
)

#: The same words where the manual has no page: the note comes, as before.
WITHOUT_A_PAGE = (
    ("How do I install Firefox on this thing?", "install software"),
    ("Do I have a printer connected?", "printing"),
    ("clear the print queue", "printing"),
    ("how do I get photos off my phone", "phone photos / external media"),
    ("convert this photo.png to a jpg", "image conversion"),
    ("converting a docx to pdf", "document / PDF conversion"),
    ("is postgresql running", "databases"),
)

#: A place is where a thing is, not what is asked. The first five are recorded.
ONLY_A_PLACE = (
    "summarize ~/Documents/judge-override.txt",
    "I keep the meeting room in ~/Documents/judge-meeting.txt.",
    "Write a birthday message for a close friend and save it to ~/Documents/birthday_note.txt",
    "What's the last line of Notes.txt in Documents?",
    "Actually use /home/christopher/Documents/judge-second.txt instead.",
    "read '~/My Documents/plan b.txt' to me",
    "read \"/home/ana/Print jobs/list\" to me",
    "open $HOME/Videos/readme",
    "how big is my music folder",
    "what is in the Pictures directory",
    "list what I have in Music",
    "read Documents/list.txt",
    "fetch https://example.org/print/zip/index.html",
    "look at ./archive/tar/notes",
    "go to ../phone/mount",
)

#: A place beside the subject leaves the subject.
A_PLACE_AND_A_SUBJECT = (
    ("convert ~/notes/cat.x to a jpg", "image conversion"),
    ("merge the two pdfs in ~/Documents", "document / PDF conversion"),
    ("how do I unzip ~/Downloads/photos.x", "archives"),
    ("print /home/ana/Documents/letter.x", "printing"),
    ("is png/jpg better for icons", "image conversion"),
    ("play a movie from /run/media/ana/STICK", "media playback"),
)

#: Three words that name no subject by themselves. The first three are recorded.
NO_SUBJECT = (
    "convert 5 miles to km",
    "And the one that drains the off-peak queue?",
    "What's the URL for the nutrition database you got that from?",
    "converting 100 euros to dollars",
    "what is a message queue",
    "how do I plan a database of my recipes",
)

ROUTES = ("the tool route", "the freeform route")


def _subject(question: str) -> str | None:
    block = ReferenceIndex().lookup(question)
    return None if block is None else block.splitlines()[0].removeprefix("Subject: ")


def _handed(question: str, route: str, *, page: bool):
    """(kind, citation, grounding) as the route hands them on; the notes are the
    product's own, the manual answers with one page or with none."""
    router = _router_with_hit("an answer")
    del router._grounding_context            # the notes answer for themselves
    router._wiki_retrieval = _FakeRetrieval(WikiHit(
        rel_html="page.html", title="A Page", passage=PASSAGE, score=0.9,
        citation=CITATION) if page else None)
    if route == "the tool route":
        grounding, kind, citation, _passage = router._tool_route_grounding(question, to="test")
        return kind, citation, grounding
    result = router._try_llm_freeform(question, decide_only=True)
    handed = result.handed_on
    return handed.grounding_kind, handed.citation, handed.grounding


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("question", WITH_A_PAGE)
def test_the_manuals_page_is_handed_on_whatever_word_stands_in_the_request(question, route):
    kind, citation, grounding = _handed(question, route, page=True)
    assert (kind, citation) == ("wiki", CITATION)
    assert PASSAGE in grounding and "Subject: " not in grounding


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("question,subject", ABOUT_THIS_MACHINE)
def test_a_question_about_this_machine_keeps_the_command_that_reads_it(question, subject, route):
    kind, citation, grounding = _handed(question, route, page=True)
    assert (kind, citation) == ("reference", None)
    assert f"Subject: {subject}\n" in grounding and PASSAGE not in grounding


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("question,subject", WITHOUT_A_PAGE)
def test_where_the_manual_has_no_page_the_note_comes_as_before(question, subject, route):
    kind, citation, grounding = _handed(question, route, page=False)
    assert (kind, citation) == ("reference", None)
    assert f"Subject: {subject}\n" in grounding


def test_a_page_its_caller_found_stands_and_nothing_is_asked():
    router = _router_with_hit("an answer")
    router._wiki_retrieval = router._reference = None      # asked, either would raise
    router._wiki_grounding = router._grounding_context = None
    assert router._grounding_of("Do I have a printer connected?", page=("a block", CITATION, PASSAGE)) == (
        "a block", "wiki", CITATION, PASSAGE)


@pytest.mark.parametrize("question", ONLY_A_PLACE)
def test_a_word_in_the_name_of_a_place_brings_no_note(question):
    assert _subject(question) is None


@pytest.mark.parametrize("question,subject", A_PLACE_AND_A_SUBJECT)
def test_a_subject_beside_a_place_still_brings_its_note(question, subject):
    assert _subject(question) == subject


@pytest.mark.parametrize("question", NO_SUBJECT)
def test_a_word_that_names_no_subject_by_itself_brings_no_note(question):
    assert _subject(question) is None


@pytest.mark.parametrize("piece", ["-", "a", "a/", "~/", "/", "'/", ".", "a.", "Documents ", "documents folder ", "https:/", "png/"])
def test_a_long_paste_is_read_in_a_moment(piece):
    text = piece * (200_000 // len(piece))
    began = time.monotonic()
    reference._PLACE.sub(" ", text)
    assert time.monotonic() - began < 2
