# SPDX-License-Identifier: GPL-3.0-or-later
"""Carry a file selection only across the immediately adjacent exchange."""

import os

import pytest

from intergen.spotlighting import is_wrapped
from intergen.tests.test_named_home_file import _walk
from intergen.tests.whole_exchange_on_this_machine import the_model_drafts


@pytest.fixture
def folders(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    for name in ("Downloads/invoice-1042.pdf", "Downloads/holiday.zip", "Documents/notes.txt",
                 "Documents/report-draft.txt", "Documents/.hidden.txt", "Documents/old/other.txt",
                 "Pictures/cat.jpg"):
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("Buy oat milk." if path.name == "notes.txt" else "Quarterly report.")
    os.utime(home / "Documents/notes.txt", (1000, 1000))
    os.utime(home / "Documents/report-draft.txt", (2000, 2000))
    return home


READS = [
    ("how many files are in my downloads folder", "what are they?", ("holiday.zip", "invoice-1042.pdf")),
    ("what's in my downloads", "and in my documents?", ("notes.txt", "report-draft.txt")),
    ("what did I download yesterday?", "and today?", ("holiday.zip", "modification dates")),
    ("do I have a file about taxes?", "what about invoices?", ("invoice-1042.pdf", "plain text")),
    ("do I have any pictures", "how many are there?", ("1 picture", "cat.jpg")),
    ("what's in my documents folder", "which one is newer?", ("report-draft.txt", "modifi")),
    ("do I have any pictures", "what about PDFs?", ("invoice-1042.pdf",)),
    ("summarize report-draft.txt", "now read my notes", ("Buy oat milk.",)),
]


def exchange(router, locked, question):
    the_model_drafts(router, "The report contains a draft.", locked=locked)
    result = router.route(question)
    router._append_history(question, result.text)
    return result


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("first, second, expected", READS)
def test_read_again(folders, monkeypatch, locked, first, second, expected):
    router, reads, cards = _walk(locked, monkeypatch)
    before = exchange(router, locked, first)
    assert before.source == "direct_answer", before
    reads.clear()
    result = exchange(router, locked, second)
    assert result.source == "direct_answer" and not result.used_llm, result.text
    assert all(word in result.text for word in expected), result.text
    assert len(reads) == 1 and not cards and not router._conv.pending_action_offer
    assert router._conv.history[-2].content == second
    assert ".hidden" not in result.text
    # A date filters the home search. Comparing a listing concerns only
    # the entries of that one directory.
    assert ("other.txt" in result.text) == (second == "and today?")


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("first, second, content", [
    ("read report-draft.txt", "summarize it", "Quarterly report."),
    ("read my notes", "translate that into spanish", "Buy oat milk."),
    ("read my notes", "what is it about?", "Buy oat milk."),
    ("read my notes", "explain it", "Buy oat milk."),
])
def test_about_the_file_uses_the_marked_text_without_tools(folders, monkeypatch, locked, first, second, content):
    router, reads, cards = _walk(locked, monkeypatch)
    exchange(router, locked, first)
    reads.clear()
    seen = []
    chat = router._llm.chat

    def record(messages, **kwargs):
        seen.extend(m.content for m in messages)
        return chat(messages, **kwargs)

    monkeypatch.setattr(router._llm, "chat", record)
    answer = router.route(second)
    assert answer.source == "llm_freeform" and any(content in m and is_wrapped(m) for m in seen)
    assert not reads and not cards and not router._conv.pending_action_offer


def test_a_tie_is_not_an_order_and_new_files_are_read(folders, monkeypatch):
    router, reads, _ = _walk(True, monkeypatch)
    exchange(router, True, "what's in my documents folder?")
    os.utime(folders / "Documents/notes.txt", (2000, 2000))
    answer = exchange(router, True, "which is newer?")
    assert "share the latest modification time" in answer.text
    assert "report-draft.txt" in answer.text and "notes.txt" in answer.text
    assert "other.txt" not in answer.text and "-maxdepth 1" in reads[-1]


@pytest.mark.parametrize("reply", [
    "what about dinner?", "and in Berlin?", "what about invoices on the web?",
    "and in my documents and delete them", "list them without using tools",
    "list them and send them", "show their names on my phone", "what about my passwords?",
])
def test_another_subject_never_repeats_the_search(reply):
    from intergen.class_routes import files
    from unittest.mock import Mock

    router = Mock()
    for first, answer in [
        ("what's in my downloads", "The folder `~/Downloads` holds 2 files and no folders."),
        ("do I have a file about taxes?", "I searched your home folder, skipping hidden items and links."),
    ]:
        assert files._repeat(router, first, answer, reply) is None
    assert not router.mock_calls


@pytest.mark.parametrize("prefix", ["and ", "then ", "now ", "ok, "])
def test_an_opening_never_supplies_a_file_action(prefix):
    from intergen.class_routes import files
    assert files.named_action(prefix + "delete it") is None
    # "ok" is an existing courtesy for an explicitly named target.
    expected = ("remove", "notes.txt", "home") if prefix == "ok, " else None
    assert files.named_action(prefix + "delete notes.txt") == expected
    assert files.named_action(prefix + "read notes.txt and delete it") is None
    assert not files.file_follow_up(prefix + "translate that into Spanish and save it")
