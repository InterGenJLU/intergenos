# SPDX-License-Identifier: GPL-3.0-or-later
"""File kind questions and opening a local file never launch an application."""
from itertools import product

import pytest

from intergen.class_routes import files
from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import _Router, _tell
from intergen.tests.test_named_home_file import home, _walk


def test_collections_and_nearby_subjects(home):
    kinds = (("pdf files", "pdf"), ("PDFs", "pdf"), ("pictures", "png"),
             ("videos", "mp4"), ("music", "ogg"), ("spreadsheets", "ods"),
             ("zip files", "zip"), ("photos", "png"), ("songs", "ogg"), ("images", "jpg"))
    for _, suffix in kinds:
        (home / f"private.{suffix}").touch()
    other = ("open firefox", "open the settings", "open my downloads folder",
             "do I have any updates", "find pictures online", "open ./notes.txt",
             "do I have any pdf editors", "open notes.txt and delete it",
             "are there any pictures on my phone", "do I have any devices")
    failed = []
    for first, frame, index in product(("", "Please "), ("do I have any {}", "are there any {} on this computer",
                                                      "find my {}"), range(10)):
        kind, suffix = kinds[index]
        request = first + frame.format(kind)
        answer = _tell(request)
        if not answer or f"private.{suffix}" not in answer:
            failed.append(request)
        twin = first + other[index]
        reader = _Router()
        assert not files.named_action(twin)
        _tell(twin, reader)
        assert not any(cmd.startswith("find ") for cmd in reader.ran)
    assert not failed, failed
    assert "private.pdf" in _tell("any PDFs?")
    assert "private.ogg" in _tell("do I have any music?")


@pytest.mark.parametrize("locked", (True, False))
@pytest.mark.parametrize("question", ("do I have any pdf files", "open notes.txt", "open holiday.zip",
                                      "open the notes one", "show me my pdfs"))
def test_whole_request_reads_or_names_one_target(home, monkeypatch, locked, question):
    router, reads, cards = _walk(locked, monkeypatch)
    (home / "Documents").mkdir()
    (home / "Documents/invoice.pdf").touch()
    if question == "open the notes one":
        (home / "Documents/notes.txt").write_text("only here")
        before = router.route("what's in my documents folder")
        assert "notes.txt" in before.text
    result = router.route(question)
    if question == "open holiday.zip":
        assert str(home / "Downloads/holiday.zip") in result.text and "double-click" in result.text.lower()
    elif question == "open the notes one":
        assert "only here" in result.text and "buy milk" not in result.text
    elif question.startswith("open"):
        assert "buy milk" in result.text
    else:
        assert "invoice.pdf" in result.text
    assert not cards and not router._conv.pending_action_offer


def test_open_requires_a_single_match(home, monkeypatch):
    (home / "notes.txt").touch()
    router, _, cards = _walk(True, monkeypatch)
    result = router.route("open notes.txt")
    assert "Which" in result.text and "buy milk" not in result.text and not cards


def test_choose_between_two_listed_extensions(home, monkeypatch):
    folder = home / "Documents"
    folder.mkdir()
    for name in ("notes.txt", "notes.md"):
        (folder / name).write_text("not yet")
    router, reads, cards = _walk(True, monkeypatch)
    router.route("what's in my documents folder")
    result = router.route("open the notes one")
    assert "Which file" in result.text and "not yet" not in result.text
    assert not cards and len(reads) == 1
