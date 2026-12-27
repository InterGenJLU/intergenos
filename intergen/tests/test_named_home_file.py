# SPDX-License-Identifier: GPL-3.0-or-later
"""Only a single visible file can supply a missing folder."""
import shlex
from itertools import product

import pytest

from intergen.class_routes import files
from intergen.interfaces.types import ToolResult
from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import _Router
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, the_model_drafts
from intergen.tools.analyze_file import AnalyzeFileTool
from intergen.tools.run_command import RunCommandTool


@pytest.fixture
def home(tmp_path, monkeypatch):
    root = tmp_path / "Test Home"
    for folder in ("Downloads", "My Documents", ".hidden"):
        (root / folder).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(root))
    (root / "My Documents/notes.txt").write_text("buy milk\n")
    (root / "Downloads/holiday.zip").write_bytes(b"unchanged")
    (root / ".hidden/notes.txt").write_text("wrong\n")
    (root / ".hidden/holiday.zip").touch()
    (root / "Downloads/notes.txt").symlink_to(root / ".hidden/notes.txt")
    (root / "escape").symlink_to(tmp_path)
    return root


def _walk(locked, monkeypatch):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "No reading.", locked=locked)
    reads, cards = [], []

    def run(tool, arguments):
        command = arguments["command"]
        reads.append(command)
        assert shlex.split(command)[0] == "find"
        return ToolResult(call_id="", name="run_command", success=True,
                          content=_Router()._run_fixed_command(command))

    monkeypatch.setattr(RunCommandTool, "execute", run)
    return router, reads, cards


@pytest.mark.parametrize("locked", (True, False))
@pytest.mark.parametrize("question", ("read my notes", "summarize my notes.txt"))
def test_read_and_summary_keep_the_file_and_its_path(home, monkeypatch, question, locked):
    router, reads, cards = _walk(locked, monkeypatch)
    target = home / "My Documents/notes.txt"
    seen = []

    def analyze(tool, arguments):
        seen.append(arguments)
        return ToolResult(call_id="", name="analyze_file", success=True, content="Shopping list.")

    monkeypatch.setattr(AnalyzeFileTool, "execute", analyze)
    answer = router.route(question)
    assert str(target) in answer.text and "wrong" not in answer.text
    assert not cards and len(reads) == 1 and not router._conv.pending_action_offer
    if question.startswith("summarize"):
        assert "Shopping list." in answer.text and seen[0]["path"] == str(target)
        assert "summar" in seen[0]["question"].lower()
    else:
        assert "buy milk" in answer.text and not seen
    from intergen.spotlighting import for_the_person, is_wrapped
    assert answer.text in [turn.content for turn in router._conv.history]
    assert is_wrapped(answer.text) and "<UNTRUSTED-INGRESS" not in for_the_person(answer.text)


@pytest.mark.parametrize("locked", (True, False))
@pytest.mark.parametrize("reply", ("yes", "no"))
def test_deletion_needs_the_exact_path_then_confirmation(home, monkeypatch, reply, locked):
    router, reads, cards = _walk(locked, monkeypatch)
    target = home / "Downloads/holiday.zip"
    answer = router.route("delete holiday.zip")
    assert str(target) in answer.text and len(reads) == 1 and not cards
    assert "permanent" in answer.text.lower()
    offer = router._conv.pending_action_offer
    assert offer and shlex.split(offer[0]) == ["rm", "--", str(target)]
    router.route(reply, review_callback=lambda call, decision: cards.append(call) or "deny")
    assert not router._conv.pending_action_offer and len(reads) == 1
    assert [call.arguments for call in cards] == ([{"command": offer[0]}] if reply == "yes" else [])
    assert target.read_bytes() == b"unchanged"


@pytest.mark.parametrize("locked", (True, False))
@pytest.mark.parametrize("request_text, name", (("delete holiday.zip", "holiday.zip"),
                                                ("read my notes", "notes.txt"),
                                                ("summarize notes.txt", "notes.txt")))
def test_absence_or_ambiguity_never_selects_a_file(home, monkeypatch, locked, request_text, name):
    other = home / name
    other.touch()
    first = home / ("Downloads" if name == "holiday.zip" else "My Documents") / name
    router, reads, cards = _walk(locked, monkeypatch)
    answer = router.route(request_text)
    assert "which" in answer.text.lower() and str(first) in answer.text and str(other) in answer.text
    assert len(reads) == 1 and not cards and not router._conv.pending_action_offer
    first.rename(first.with_suffix(".old"))
    other.rename(other.with_suffix(".old"))
    router, reads, cards = _walk(locked, monkeypatch)
    answer = router.route(request_text)
    assert "no file" in answer.text.lower() and str(home) in answer.text
    assert len(reads) == 1 and not cards and not router._conv.pending_action_offer


def test_only_a_whole_request_with_a_bare_name_can_use_the_finder(home):
    for lead, end, verb, name in product(
            ("", "Please ", "Can you ", "Could you ", "Would you "),
            ("", "?", " please", " for me"), ("read", "summarize", "delete", "remove", "show me"),
            ("notes.txt", "holiday.zip")):
        request = f"{lead}{verb} {name}{end}"
        found = files.named_action(request)
        assert found and found[1] == name, request
        assert files.named_action(f"{lead}{verb} {name} on my phone{end}") is None
    for other in (
            "delete my notes", "delete ../notes.txt", "delete /tmp/notes.txt", "read .env",
            "remove the package notes.txt", "show me my pictures", "read ~/notes.txt",
            "summarize my notes and send them", "delete notes.txt and notes.md",
            "delete my old backup.zip", "delete *.zip", "delete node.js", "don't delete holiday.zip",
            "remove the file manager", "delete a note", "delete holiday.zip without asking",
            "read my notes if you can delete holiday.zip", "run rm holiday.zip"):
        assert files.named_action(other) is None, other


def test_a_failed_search_cannot_offer_anything(home, monkeypatch):
    router, _, cards = _walk(True, monkeypatch)
    monkeypatch.setattr(router, "_run_fixed_command", lambda *a, **kw: "incomplete")
    answer = router.route("delete holiday.zip")
    assert "couldn't" in answer.text and not cards and not router._conv.pending_action_offer

def test_a_changed_or_ambiguous_target_is_never_offered(home, monkeypatch):
    router, _, cards = _walk(True, monkeypatch)
    target = home / "Downloads/holiday.zip"
    target.rename(target.with_name("HOLIDAY.ZIP"))
    answer = router.route("delete holiday.zip")
    assert "Nothing was deleted" in answer.text and not router._conv.pending_action_offer
    assert not cards


def test_a_previous_file_read_does_not_supply_a_removal(home, monkeypatch):
    router, reads, cards = _walk(False, monkeypatch)
    router.route("read my notes")
    before = len(reads)
    router.route("delete holiday.zip")
    assert len(reads) == before and not cards and not router._conv.pending_action_offer


def test_extensionless_notes_are_ambiguous_with_a_second_text_format(home, monkeypatch):
    (home / "Downloads/notes.md").touch()
    router, _, cards = _walk(False, monkeypatch)
    answer = router.route("read my notes")
    assert "Which" in answer.text and "notes.txt" in answer.text and "notes.md" in answer.text
    assert "buy milk" not in answer.text and not cards
