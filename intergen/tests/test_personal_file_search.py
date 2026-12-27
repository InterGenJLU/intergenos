# SPDX-License-Identifier: GPL-3.0-or-later
"""A whole question about personal files reaches one local reading."""
import os
import shlex
from datetime import date, datetime
from itertools import product

import pytest

from intergen import route_dispatch
from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import (
    _Router, _tell)
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, the_model_drafts


@pytest.fixture
def papers(tmp_path, monkeypatch):
    home = tmp_path / "my things"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / "State"))
    for name in (
            "Documents/new-lease.txt", "Downloads/lease.pdf", "Downloads/invoice-42.PDF",
            "Documents/invoice.docx", "household-budget.ods", "Documents/letter-bank.md",
            "recipes.txt", "Documents/tenancy_agreement.odt", "camping-checklist.md",
            "Documents/bike receipt.pdf", "Pictures/holiday.jpg", "Pictures/older.png",
            "Documents/Summer Plans.rtf", "Documents/summer-plans.txt", "landlord-letter.txt",
            ".local/share/Trash/files/lease.txt", ".lease.txt", "State/intergen/glass.jsonl",
            "State/intergen/lease.txt", "Documents/.old/lease.txt", "Documents/.lease.txt"):
        path = home / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("a rental deposit\n")
    (home / "Documents/notes.txt").write_text("taxes for the year\nPASTA recipe\nprivate detail\n")
    (home / "Documents/travel.txt").write_text("My last trip\n")
    (home / "Documents/link.txt").symlink_to(home / ".lease.txt")
    (home / "Documents/other").symlink_to(tmp_path)
    (home / "Documents/tool-dispatch.jsonl").touch()
    (home / "Downloads/lease.txt").touch()
    (home / "Documents/insurance.md").write_text("Rental deposit\n")
    (home / "Documents/taxes.pdf").touch()
    (home / "Documents/saved today.txt").touch()
    today = date.today()
    summer = datetime(today.year - (today.month < 9), 7, 1).timestamp()
    os.utime(home / "Pictures/holiday.jpg", (summer, summer))
    os.utime(home / "Pictures/older.png", (1, 1))
    return home


# The same subject can be mistaken for a web request or a second request.
# Use a confident first choice even where the real choice was uncertain.
QUESTIONS = (
    ("search my documents for the lease", None, "new-lease.txt", "~/Downloads"),
    ("where is the file called budget?", "read", "household-budget.ods", "lease.pdf"),
    ("search my downloads for invoices", "two", "invoice-42.PDF", "invoice.docx"),
    ("look for photos from last summer", "web", "holiday.jpg", "older.png"),
    ("do I have any files about taxes?", "read", "taxes.pdf", "lease.pdf"),
    ("which files did I change today?", "read", "saved today.txt", "older.png"),
    ("find the letter I wrote to the bank", None, "letter-bank.md", "landlord-letter"),
    ("search my home folder for recipe", None, "recipes.txt", "lease.pdf"),
    ("Where did I save the tenancy agreement?", "self", "tenancy_agreement.odt", "lease.pdf"),
    ("Which of my files mention a rental deposit?", "read", "insurance.md", "notes.txt"),
    ("Can you find any text files about my last trip?", "self", "travel.txt", "older.png"),
    ("Where have I put my camping checklist?", "self", "camping-checklist.md", "lease.pdf"),
    ("Is there a copy of my bike receipt in Documents?", None, "bike receipt.pdf", "lease.pdf"),
    ("Find the nearest match for my household budget filename.", None, "household-budget.ods", "lease.pdf"),
    ("Can you check my notes for a pasta recipe?", "self", "notes.txt", "lease.pdf"),
    ("Do I have any PDFs with invoice in their names?", "read", "invoice-42.PDF", "invoice.docx"),
    ("Find the pictures I renamed after the holiday.", "memory", "rename", "lease.pdf"),
    ("Can you look for a file with the exact words summer plans in its name?", "web", "Summer Plans.rtf", "summer-plans"),
    ("I need to find a draft letter to my landlord.", None, "landlord-letter.txt", "letter-bank"),
)


@pytest.mark.parametrize("locked", [True, False])
def test_a_whole_question_goes_to_the_local_reader(papers, locked, monkeypatch):
    router = router_without_a_model(locked=locked)
    reader = _Router()
    monkeypatch.setattr(router, "_run_fixed_command", reader._run_fixed_command)
    monkeypatch.setattr(router, "_run_fixed_call", reader._run_fixed_call)
    failures = []
    for question, kind, wanted, unwanted in QUESTIONS:
        the_model_drafts(router, "No reading.", locked=locked)
        monkeypatch.setattr(router, "_named", lambda text: route_dispatch.Named(kind, 0.95, "read"))
        reader.ran.clear()
        result = router.route(question)
        if (wanted not in result.text or unwanted in result.text or "private detail" in result.text
                or not reader.ran or not reader.ran[0].startswith("find ") or result.used_llm):
            failures.append((question, result.source, result.text[:120], reader.ran[:1]))
        assert not router._conv.pending_action_offer
        router._conv.history.clear()
    assert not failures, (len(failures), failures)


def test_places_names_and_kinds_with_unrelated_twins(papers):
    failures = []
    pairs = (
        ("search my Documents for leases", "new-lease.txt", "search the web for leases"),
        ("look for my bike receipt in Documents", "bike receipt.pdf", "look for my bike receipt on my phone"),
        ("find the file named budget", "household-budget.ods", "find the file named budget and delete it"),
        ("search in Downloads for invoices", "invoice-42.PDF", "search for a package named invoices"),
        ("find photos from last summer", "holiday.jpg", "find photos from last summer online"),
        ("check my notes for pasta", "notes.txt", "check my spelling for pasta"),
        ("look for files about taxes", "taxes.pdf", "look for advice about taxes"),
        ("find my letter to the bank", "letter-bank.md", "write my letter to the bank"),
        ("find PDFs with invoice in the name", "invoice-42.PDF", "find a PDF reader"),
        ("find files modified today", "saved today.txt", "find files modified today on the server"),
    )
    for first, last, (question, expected, other) in product(
            ("", "Please ", "Can you ", "Could you ", "I want to "),
            ("", "?", " please", " for me."), pairs):
        text = first + question + last
        answer = _tell(text)
        if not answer or expected not in answer:
            failures.append((text, answer))
        reader = _Router()
        twin = first + other + last
        if _tell(twin, reader) is not None or reader.ran:
            failures.append((twin, reader.ran))
    assert not failures, (len(failures), failures[:5])


@pytest.mark.parametrize("locked", [True, False])
def test_second_turn_reads_again_through_the_registry(papers, locked, monkeypatch):
    from intergen.interfaces.types import ToolResult
    from intergen.tools.run_command import RunCommandTool

    reader = _Router()

    def command(tool, arguments):
        return ToolResult(call_id="", name="run_command", success=True,
                          content=reader._run_fixed_command(arguments["command"]))

    monkeypatch.setattr(RunCommandTool, "execute", command)
    router = router_without_a_model(locked=locked)
    text = "Which of my files mention a rental deposit?"
    the_model_drafts(router, "No reading.", locked=locked)
    first = router.route(text)
    assert "insurance.md" in first.text and "notes.txt" not in first.text
    router._append_history(text, first.text)
    (papers / "Documents/notes.txt").write_text("rental deposit")
    again = router.route("check again")
    assert "notes.txt" in again.text and len(reader.ran) == 2
    assert not any("deposit" in cmd for cmd in reader.ran)


def test_scope_and_wording_of_the_report(papers):
    answer = _tell("search my home folder for lease")
    assert "new-lease.txt" in answer and "Downloads/lease" in answer
    assert "State/" not in answer and ".lease" not in answer and ".local" not in answer
    assert ".old" not in answer and "link.txt" not in answer
    answer = _tell("Which of my files mention a rental deposit?")
    assert "State/" not in answer and ".lease" not in answer and ".local" not in answer
    assert "link.txt" not in answer and "tool-dispatch" not in answer
    assert "modifi" in _tell("look for photos from last summer")
    assert "modifi" in _tell("which files did I change today?")
    assert "saved today.txt" in _tell("which files changed today")
    assert "rename" in _tell("find pictures I renamed after the holiday")
    assert "no " in _tell("search my documents for platypus").lower()


@pytest.mark.parametrize("text", (
    "How can I see what printer queues I have?", "Check the manual for that command.",
    "I can't tell which kernel I'm on. Could you check?",
    "My screen flickers sometimes. Can you check what graphics hardware I have?",
    "search my documents for ../letters", "search my .config for invoices",
    "search my documents for receipts and send them", "search my downloads for *.zip",
    "find the file called budget on another computer", "find my email",
    "do not search my documents for leases", "search my documents for leases without running commands",
    "find my letter to the bank and print it", "search my files for notes; open one",
    "find the file named .netrc", "find photos from last summer on the web",
))
def test_other_requests_do_not_read_personal_files(papers, text):
    reader = _Router()
    assert _tell(text, reader) is None and not reader.ran


def test_refusal_and_incomplete_search(papers, monkeypatch):
    reader = _Router()
    text = "search my documents for invoices"
    reader._turn_forbids_tools = True
    assert "ran nothing" in _tell(text, reader) and not reader.ran
    reader._turn_forbids_tools = False
    for output in (None, "bad", "1.0 /other/entry\0", "1.0 " + str(papers / "Documents/.secret") + "\0"):
        monkeypatch.setattr(reader, "_run_fixed_command", lambda *a, **kw: output)
        assert "couldn't" in _tell(text, reader)


def test_only_the_requested_folder_and_regular_files(papers, monkeypatch):
    reader = _Router()
    answer = _tell("search my downloads for invoices", reader)
    assert "invoice-42.PDF" in answer and "invoice.docx" not in answer
    assert str(papers / "Downloads") in shlex.split(reader.ran[0])
    (papers / "Desktop").symlink_to(papers.parent)
    before = len(reader.ran)
    assert "couldn't" in _tell("search my desktop for invoices", reader)
    assert len(reader.ran) == before
    monkeypatch.setattr(reader, "_run_fixed_call", lambda *a, **kw: None)
    answer = _tell("Which of my files mention a rental deposit?", reader)
    assert "couldn't" in answer and "found no" not in answer


@pytest.mark.parametrize("request_text, include, exclude", (
    ("What did I save in Documents today?", "saved today.txt", "invoice-42.PDF"),
    ("Search my Downloads for PDFs", "invoice-42.PDF", "lease.txt"),
    ("Which of my files contain the words rental deposit?", "insurance.md", "notes.txt"),
    ("Where can I find my camping checklist?", "camping-checklist.md", "lease.pdf"),
    ("Do I have a letter from the bank?", "letter-bank.md", "landlord-letter.txt"),
    ("What files have I changed today?", "saved today.txt", "older.png"),
    ("Find pictures I saved last summer", "holiday.jpg", "older.png"),
))
def test_additional_forms(papers, request_text, include, exclude):
    answer = _tell(request_text)
    assert include in answer and exclude not in answer


def test_search_respects_the_configured_folder_and_never_broadens_it(papers):
    config = papers / ".config/user-dirs.dirs"
    config.parent.mkdir()
    config.write_text('XDG_DOCUMENTS_DIR="$HOME/Downloads"\n')
    assert "invoice-42.PDF" in _tell("search my Documents for invoices")
    for target in ("$HOME", "$HOME/.local", "$HOME/Documents/other", "$HOME/.."):
        config.write_text(f'XDG_DOCUMENTS_DIR="{target}"\n')
        reader = _Router()
        assert "couldn't" in _tell("search my documents for invoices", reader)
        assert not reader.ran


def test_a_limit_is_explicit_and_contents_never_become_an_answer(papers):
    for i in range(50):
        (papers / f"additional-{i}.txt").write_text("not the right subject")
    reader = _Router()
    message = _tell("Which of my files mention a rental deposit?", reader)
    assert reader.ran.count("read_file") == 40
    assert "incomplete" in message and "private detail" not in message
    assert "not the right subject" not in message


def test_local_dates_have_both_boundaries():
    from intergen.personal_search import period

    today = date(2024, 3, 1)
    assert period("yesterday", today) == (date(2024, 2, 29), today)
    assert period("last month", today) == (date(2024, 2, 1), today)
    assert period("last summer", today) == (date(2023, 6, 1), date(2023, 9, 1))
    assert period("last winter", today) == (date(2023, 12, 1), today)
    assert period("last year", today) == (date(2023, 1, 1), date(2024, 1, 1))
    assert period("this week", today) == (date(2024, 2, 26), date(2024, 3, 4))


def test_a_file_name_cannot_contribute_its_own_content_match(papers):
    path = papers / "Documents/Fictional subject.txt"
    path.write_text("Other words\n")
    assert "Fictional subject.txt" not in _tell("Which files mention fictional subject?")
    path.write_text("An actual fictional subject in the text")
    assert "Fictional subject.txt" in _tell("Which files mention fictional subject?")


@pytest.mark.parametrize("text", ("what did I saves today?", "which files changes today?"))
def test_a_date_alone_does_not_turn_a_fragment_into_a_search(text):
    reader = _Router()
    assert _tell(text, reader) is None and not reader.ran
