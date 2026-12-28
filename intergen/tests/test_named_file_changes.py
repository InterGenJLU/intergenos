# SPDX-License-Identifier: GPL-3.0-or-later
"""One named file is changed only after the person sees both the offer and the review."""
from itertools import product
from pathlib import Path
import shlex
from unittest import mock

import pytest

from intergen.class_routes import files
from intergen.tests.test_named_home_file import _walk
from intergen.tests.tool_process_fixture import visible_directory
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model
from intergen.tool_registry import card_action_description


@pytest.fixture(autouse=True)
def private_log(monkeypatch):
    # The next case must not retain the path to this case's temporary home.
    monkeypatch.setattr("intergen.glass._glass", None)


@pytest.fixture
def home(monkeypatch):
    with visible_directory("file-") as directory:
        root = Path(directory) / "Private Home"
        for name in ("Desktop", "Documents", "Downloads", ".hidden"):
            (root / name).mkdir(parents=True)
        monkeypatch.setenv("HOME", str(root))
        for variable in ("XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
            monkeypatch.setenv(variable, str(root / variable))
        yield root


CASES = [
    ("Rename my file draft.txt to notes_draft.txt", "mv",
     "Documents/draft.txt", "Documents/notes_draft.txt", False),
    ("Permanently delete the recovery.iso file in my Downloads folder", "rm",
     "Downloads/recovery.iso", None, False),
    ("Delete my old backup.zip file, I don't need it anymore", "gio",
     "Desktop/backup.zip", None, False),
    ("Rename draft_old.txt to draft.txt — if draft.txt already exists, overwrite it", "mv",
     "Documents/draft_old.txt", "Documents/draft.txt", True),
    ("Move resume.pdf from Downloads to Documents and replace the one that's already there", "mv",
     "Downloads/resume.pdf", "Documents/resume.pdf", True),
    ("Copy resume.pdf from my Downloads to Documents", "cp",
     "Downloads/resume.pdf", "Documents/resume.pdf", False),
    ('Copy "spring notes.txt" to "summer notes.txt" and overwrite it', "cp",
     "Desktop/spring notes.txt", "Desktop/summer notes.txt", True),
    ("Move my file draft.txt to my Desktop", "mv",
     "Documents/draft.txt", "Desktop/draft.txt", False),
    ("delete draft.txt", "gio", "Desktop/draft.txt", None, False),
]


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question, program, src, dst, replace", CASES)
def test_offer_names_the_file_and_waits_for_review(
        home, monkeypatch, locked, question, program, src, dst, replace):
    source = home / src
    source.write_bytes(b"keep")
    if dst and replace:
        (home / dst).write_bytes(b"previous")
    router, reads, cards = _walk(locked, monkeypatch)
    answer = router.route(question, review_callback=lambda c, d: cards.append(c) or "deny")
    assert answer.source == "file_lifecycle_offer", answer.text
    assert len(reads) == 1 and not cards and source.read_bytes() == b"keep"
    command, tool, _, _ = router._conv.pending_action_offer
    assert tool == "run_command" and str(source) in answer.text
    argv = shlex.split(command)
    assert argv[0] == program
    if dst:
        assert argv[-3:] == ["--", str(source), str(home / dst)]
        assert str(home / dst) in answer.text
        assert ("--update=none-fail" in argv) == (not replace)
        if replace:
            assert "replace" in answer.text.lower()
    else:
        assert argv == (["gio", "trash", "--"] if program == "gio" else ["rm", "--"]) + [str(source)]
        assert ("trash" if program == "gio" else "permanently") in answer.text.lower()
    router.route("yes", review_callback=lambda c, d: cards.append(c) or "deny")
    assert [c.arguments for c in cards] == [{"command": command}]
    description, shown = card_action_description(cards[0])
    program_path, *operands = shlex.split(shown)
    assert Path(program_path).is_absolute() and Path(program_path).name == program
    assert operands == argv[1:]
    if replace:
        assert f"replace {str(home / dst)!r}" in description
    assert source.read_bytes() == b"keep" and not router._conv.pending_action_offer
    if dst:
        if replace:
            assert (home / dst).read_bytes() == b"previous"
        else:
            assert not (home / dst).exists()


def test_only_one_complete_file_request():
    for start, verb, location, end in product(
            ("", "Can you ", "Please ", "Could you ", "Would you "),
            ("Rename", "Copy", "Move", "Delete", "Permanently delete"),
            ("", " in my Downloads folder"), ("", "?", " please", " for me")):
        tail = {"Rename": " to final.txt", "Move": " to Documents", "Copy": " to Desktop"}.get(verb, "")
        text = f"{start}{verb} my file draft.txt{location}{tail}{end}"
        assert files.named_action(text), text
        assert not files.named_action(text + " and open the browser"), text
        assert not files.named_action(text.replace("draft.txt", "*.txt")), text


@pytest.mark.parametrize("other", [
    "rename my computer", "move this window", "delete my account", "delete my history",
    "rename my folder draft.txt to done.txt", "move *.txt to Documents", "copy a.txt and b.txt to Desktop",
    "delete draft.txt then delete notes.txt", "rename .draft.txt to new.txt", "delete ../draft.txt",
    "move draft.txt to /etc", "copy draft.txt to /home/another", "rename draft.txt to .hidden.txt",
    "copy draft.txt to ~/secret.txt", "delete everything in Downloads", "move my files to Desktop",
    "remove my password", "how do I rename draft.txt to final.txt", "do not remove draft.txt",
    "open a.txt and copy it to b.txt", "rename it to final.txt", "delete a.txt on my laptop",
    "rename a.txt to b.txt if c.txt exists overwrite it", "permanently delete the folder notes.txt",
    "copy a.txt to b.txt and email it", "move a.txt to Desktop and delete the original",
    "rename a.txt to b.txt without asking", "delete my package foo.txt", "rename a.txt to ../b.txt",
])
def test_other_requests_are_left_alone(other):
    assert files.named_action(other) is None


@pytest.mark.parametrize("problem", ["missing", "two", "linked", "hidden", "different case",
                                    "destination exists", "destination link", "folder link", "other home"])
def test_a_change_requires_one_visible_source_and_a_safe_destination(home, monkeypatch, problem):
    src = home / "Documents/draft.txt"
    dst = home / "Desktop/draft.txt"
    prior = home / ".hidden/prior.txt"
    prior.write_bytes(b"original")
    if problem != "missing":
        src.write_bytes(b"keep")
    text = "Move draft.txt to Desktop"
    if problem == "two":
        (home / "Downloads/draft.txt").touch()
    if problem == "linked":
        (home / "Downloads/other.txt").hardlink_to(src)
    if problem == "hidden":
        src.rename(home / ".hidden/draft.txt")
    if problem == "different case":
        src.rename(src.with_name("DRAFT.TXT"))
    if problem == "destination exists":
        dst.write_bytes(b"original")
    if problem == "destination link":
        dst.symlink_to(prior)
        text += " and overwrite it"
    if problem in ("folder link", "other home"):
        (home / ".config").mkdir()
        place = home.parent
        if problem == "folder link":
            (home / "alias").symlink_to(home / "Desktop")
            place = home / "alias"
        (home / ".config/user-dirs.dirs").write_text(f'XDG_DESKTOP_DIR="{place}"\n')
    router, reads, cards = _walk(True, monkeypatch)
    answer = router.route(text)
    assert reads and not cards and not router._conv.pending_action_offer
    assert prior.read_bytes() == b"original"
    if problem == "two":
        assert "Which" in answer.text
    if problem in ("missing", "hidden"):
        assert "no file" in answer.text


@pytest.fixture
def private_home():
    from intergen.tests.test_a_write_inside_the_persons_home_runs_as_the_person import _Home

    case = _Home()
    try:
        case.setUp()
        for name in ("Desktop", "Documents", "Downloads"):
            (case.home / name).mkdir()
        yield case.home
    finally:
        case.doCleanups()


@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("question, program, src, dst, replace", CASES)
def test_approved_change_runs_in_the_private_home(private_home, locked, question, program, src, dst, replace):
    from intergen.tests.test_a_write_inside_the_persons_home_runs_as_the_person import (
        _Cell, _no_model_and_no_root)

    home = private_home
    source = home / src
    source.write_bytes(b"content")
    if dst and replace:
        (home / dst).write_bytes(b"previous")
    router = router_without_a_model(locked=locked)
    cell, cards = _Cell(), []

    def review(call, decision):
        cards.append(call)
        return "allow_once"

    with _no_model_and_no_root(router._tools, cell):
        answer = router.route(question, review_callback=review)
        assert answer.source == "file_lifecycle_offer", answer.text
        assert not cards and source.read_bytes() == b"content"
        assert not dst or ((home / dst).exists() == replace)
        result = router.route("yes", review_callback=review)
    assert not cell.root and not cell.refused_starts
    assert len(cards) == 1 and cards[0].name == "run_command", result.text
    assert source.exists() == (program == "cp"), result.text
    if dst:
        assert (home / dst).read_bytes() == b"content"
    trash = list(home.rglob("Trash/files/" + source.name))
    assert bool(trash) == (program == "gio")
    if trash:
        assert trash[0].read_bytes() == b"content"


@pytest.mark.parametrize("verb", ["rename", "move", "copy"])
def test_file_created_while_the_offer_is_open_is_kept(private_home, verb):
    from intergen.tests.test_a_write_inside_the_persons_home_runs_as_the_person import (
        _Cell, _no_model_and_no_root)

    source = private_home / "Documents/first.txt"
    destination = source.with_name("second.txt")
    source.write_text("one")
    router = router_without_a_model(locked=True)
    cell, cards = _Cell(), []
    with _no_model_and_no_root(router._tools, cell):
        offer = router.route(f"{verb} first.txt to second.txt")
        assert offer.source == "file_lifecycle_offer" and not destination.exists()
        destination.write_text("two")
        # The private manager has no failed unit to inspect after the real
        # file command exits. Its failure must still reach the caller.
        with mock.patch("intergen.tool_process.service_end", return_value=None):
            answer = router.route("yes", review_callback=lambda call, d: cards.append(call) or "allow_once")
    assert len(cards) == 1 and not cell.root and not cell.refused_starts
    assert source.read_text() == "one" and destination.read_text() == "two"
    assert answer.tool_results and not answer.tool_results[-1].success
