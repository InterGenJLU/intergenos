# SPDX-License-Identifier: GPL-3.0-or-later
"""Only a single visible file can supply a missing folder."""
import shlex
from itertools import product

import pytest

from intergen.class_routes import files
from intergen.interfaces.types import ToolResult
from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import _Router
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, the_model_drafts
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
        assert shlex.split(command)[0] in ("find", "ls")
        return ToolResult(call_id="", name="run_command", success=True,
                          content=_Router()._run_fixed_command(command))

    monkeypatch.setattr(RunCommandTool, "execute", run)
    return router, reads, cards


@pytest.mark.parametrize("locked", (True, False))
@pytest.mark.parametrize("question", ("read my notes", "summarize my notes.txt",
                                     "what does my notes.txt say about shopping?"))
def test_read_and_summary_keep_the_file_and_its_path(home, monkeypatch, question, locked):
    from intergen.spotlighting import is_wrapped

    router, reads, cards = _walk(locked, monkeypatch)
    target = home / "My Documents/notes.txt"
    target.write_text("buy milk\ncall the dentist\n")
    seen = []
    the_model_drafts(router, "The list says to buy milk.", locked=locked)
    chat = router._llm.chat

    def capture(messages, **kwargs):
        seen.append([message.content for message in messages])
        return chat(messages, **kwargs)

    monkeypatch.setattr(router._llm, "chat", capture)
    answer = router.route(question)
    assert str(target) in answer.text and "wrong" not in answer.text
    assert not cards and len(reads) == 1 and not router._conv.pending_action_offer
    assert "UNTRUSTED-INGRESS" not in answer.text and "File: " not in answer.text
    if question.startswith("read"):
        assert "buy milk\ncall the dentist" in answer.text and not seen
        assert is_wrapped(router._conv.history[-1].content)
        router._append_history(question, answer.text)
        assert len(router._conv.history) == 2 and is_wrapped(router._conv.history[-1].content)
        follow_up = "what do I need to buy?"
    else:
        assert "The list says to buy milk." in answer.text and "dentist" not in answer.text
        assert answer.used_llm and len(seen) == 1
        prompt = seen[0][-1]
        assert is_wrapped(prompt) and "call the dentist" in prompt and question in prompt
        follow_up = "make it one sentence"
    seen.clear()
    follow = router.route(follow_up)
    assert seen and "buy milk" in follow.text and len(reads) == 1
    assert any("buy milk" in m for m in seen[0])
    if question.startswith("read"):
        assert any(is_wrapped(m) for m in seen[0])
    assert "UNTRUSTED-INGRESS" not in follow.text and not cards


@pytest.mark.parametrize("locked", (True, False))
@pytest.mark.parametrize("reply", ("yes", "no"))
@pytest.mark.parametrize("permanent", (True, False))
def test_deletion_needs_the_exact_path_then_confirmation(home, monkeypatch, reply, locked, permanent):
    router, reads, cards = _walk(locked, monkeypatch)
    target = home / "Downloads/holiday.zip"
    answer = router.route(("permanently " if permanent else "") + "delete holiday.zip")
    assert str(target) in answer.text and len(reads) == 1 and not cards
    assert ("permanent" if permanent else "trash") in answer.text.lower()
    offer = router._conv.pending_action_offer
    command = ["rm"] if permanent else ["gio", "trash"]
    assert offer and shlex.split(offer[0]) == [*command, "--", str(target)]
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


_EARLIER = ("what's in my downloads", "read my notes", "do I have any zip files", "how many files are in my documents folder")


@pytest.mark.parametrize("locked", (True, False))
@pytest.mark.parametrize("earlier", _EARLIER)
def test_an_earlier_listing_or_reading_stops_no_file_named_after_it(home, monkeypatch, earlier, locked):
    (home / "Downloads/plan.txt").write_text("paint the fence\n")
    for request, words in (("read plan.txt", "paint the fence"), ("open plan.txt", "paint the fence"),
                           ("show me plan.txt", "paint the fence"), ("summarize plan.txt", "The fence is to be painted."),
                           ("what does plan.txt say about the fence?", "The fence is to be painted."),
                           ("open holiday.zip", "Double-click"), ("read missing.txt", "no file named")):
        router, _, cards = _walk(locked, monkeypatch)
        the_model_drafts(router, "The fence is to be painted.", locked=locked)
        router.route(earlier)
        answer = router.route(request)
        assert words in answer.text and "didn't search" not in answer.text, (earlier, request, answer.text)
        # And again behind that file, whose text is in the talk now.
        again = router.route("read my notes")
        assert "buy milk" in again.text, (earlier, request, again.text)
        assert not cards and not router._conv.pending_action_offer


@pytest.mark.parametrize("locked", (True, False))
@pytest.mark.parametrize("reply", ("yes", "no"))
@pytest.mark.parametrize("earlier", _EARLIER)
def test_a_typed_name_behind_a_listing_is_offered_and_waits_for_the_card(home, monkeypatch, earlier, reply, locked):
    router, _, cards = _walk(locked, monkeypatch)
    target = home / "Downloads/holiday.zip"
    router.route(earlier)
    answer = router.route("delete holiday.zip")
    offer = router._conv.pending_action_offer
    assert str(target) in answer.text and "trash" in answer.text.lower() and not cards
    assert offer and shlex.split(offer[0]) == ["gio", "trash", "--", str(target)]
    router.route(reply, review_callback=lambda call, decision: cards.append(call) or "deny")
    assert [call.arguments for call in cards] == ([{"command": offer[0]}] if reply == "yes" else [])
    assert target.read_bytes() == b"unchanged" and not router._conv.pending_action_offer


@pytest.mark.parametrize("locked", (True, False))
def test_a_name_taken_from_an_earlier_answer_supplies_no_removal(home, monkeypatch, locked):
    router, reads, cards = _walk(locked, monkeypatch)
    router.route("what's in my downloads")
    before = len(reads)
    for typed in ("delete it", "delete the holiday one"):
        router._turn_typed_text = typed
        answer = router._file_by_name("delete the file holiday.zip in my downloads folder", 0.0)
        assert "type its full name" in answer.text and len(reads) == before
        assert not cards and not router._conv.pending_action_offer


def test_extensionless_notes_are_ambiguous_with_a_second_text_format(home, monkeypatch):
    (home / "Downloads/notes.md").touch()
    router, _, cards = _walk(False, monkeypatch)
    answer = router.route("read my notes")
    assert "Which" in answer.text and "notes.txt" in answer.text and "notes.md" in answer.text
    assert "buy milk" not in answer.text and not cards


@pytest.mark.parametrize("locked", (True, False))
def test_rejected_summary_does_not_display_the_tool_report(home, monkeypatch, locked):
    router, reads, cards = _walk(locked, monkeypatch)

    def rejected(question, tool, output, **kwargs):
        router._last_synthesis_rejection = "quality"
        return output

    monkeypatch.setattr(router, "_synthesize_tool_result", rejected)
    result = router.route("summarize my notes.txt")
    assert "couldn't" in result.text and "buy milk" not in result.text
    assert "UNTRUSTED-INGRESS" not in result.text and not cards and len(reads) == 1


def test_personal_questions_and_other_subjects(home):
    for lead, end, verb, topic in product(
            ("", "Please ", "Can you ", "Could you ", "Tell me "),
            ("", "?", " please", " for me"), ("say", "mention"),
            ("shopping", "dinner", "rent", "next week", "the trip")):
        question = f"{lead}what does my notes.txt {verb} about {topic}{end}"
        assert files.named_action(question) == ("analyze_file", "notes.txt", "home")
        assert files.named_action(question.replace("my notes.txt", "the manual")) is None


@pytest.mark.parametrize("locked", (True, False))
def test_removal_uses_only_the_named_folder(home, monkeypatch, locked):
    target = home / "Downloads/holiday.zip"
    second = home / "My Documents/holiday.zip"
    second.touch()
    router, reads, cards = _walk(locked, monkeypatch)
    answer = router.route("delete the file holiday.zip in my Downloads folder to free up disk space")
    assert str(target) in answer.text and str(second) not in answer.text
    assert router._conv.pending_action_offer and not cards
    assert str(target.parent) in shlex.split(reads[0])
    router.route("no")
    assert target.exists() and second.exists() and not router._conv.pending_action_offer
    router, reads, cards = _walk(locked, monkeypatch)
    answer = router.route("delete the file in my home folder called holiday.zip")
    assert str(target) in answer.text and str(second) in answer.text
    assert not router._conv.pending_action_offer and not cards


def test_two_places_or_an_extra_action_cannot_select_a_target():
    for text in ("delete the file in my home folder called notes.txt from Downloads",
                 "delete notes.txt on my phone", "delete notes.txt because my disk is full and reboot"):
        assert files.named_action(text) is None
