# SPDX-License-Identifier: GPL-3.0-or-later
"""Answer questions about Trash with a fresh count, without exposing names."""
from itertools import product
from unittest.mock import patch

import pytest

from intergen.readings import trash
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.fixture
def home(tmp_path):
    env = tmp_path / "proc/self/environ"
    env.parent.mkdir(parents=True)
    env.write_bytes(b"HOME=/home/test\0XDG_DATA_HOME=/chosen\0")
    files = tmp_path / "chosen/Trash/files"
    files.mkdir(parents=True)
    read = trash.read
    with patch.object(trash, "read", side_effect=lambda root: read(tmp_path)) as reader:
        yield files, reader


def conversation(locked):
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "I did not check.", locked=locked)
    return router


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("question", [
    "Show me the trash folder", "Is my trash empty?", "What's in my trash?",
    "What's in the recycle bin right now?", "Can you check whether my trash is empty?",
    "How many items are in the trash?", "Please check my Trash.",
    "Is there anything in my trash?", "Show me what's in my trash.",
    "Does the Trash contain anything?", "Could you show me my Trash bin?",
    "Are there any files in the rubbish bin?",
])
def test_only_counts_are_shown(home, locked, question):
    files, reader = home
    (files / "private").mkdir()
    (files / "private/hidden").write_text("unread")
    (files / "another").touch()
    router = conversation(locked)
    with this_machine(router, route=True):
        reply = router.route(question)
    assert reader.call_count == 1, (reply.source, reply.text)
    assert reply.source == "direct_answer" and not reply.tool_calls
    assert "2 items" in reply.text and "Trash" in reply.text
    assert "Files" in reply.text and "other volumes" in reply.text.lower()
    assert all(x not in reply.text for x in ("private", "hidden", "unread", "another"))


@pytest.mark.parametrize("locked", [True, False])
def test_empty_is_measured_again_on_the_second_turn(home, locked):
    files, reader = home
    router = conversation(locked)
    with this_machine(router, route=False):
        first = router.route("Show me the trash folder")
        (files / "not-disclosed").touch()
        second = router.route("Is it empty?")
    assert reader.call_count == 2, (first.text, second.text)
    assert "is empty" in first.text and "1 item" in second.text
    assert "not-disclosed" not in second.text and "is empty" not in second.text


@pytest.mark.parametrize("locked", [True, False])
def test_other_topics_and_deletion_never_read_the_count(home, locked):
    _, reader = home
    router = conversation(locked)
    with this_machine(router, route=True):
        router.route("Show me the Downloads folder")
        router.route("Is it empty?")
        router.route("Is the trash on my other computer empty?")
        router.route("Show me the trash folder on my server")
        router.route("What's in the trash on my laptop?")
        refusal = router.route("Empty my Trash")
    assert "Nothing was deleted" in refusal.text
    reader.assert_not_called()


def test_absence_and_incomplete_results_do_not_claim_empty(home):
    files, reader = home
    files.rmdir()
    router = conversation(True)
    with this_machine(router, route=True):
        absent = router.route("Is my trash empty?")
        files.symlink_to(files.parent)
        failed = router.route("Is my trash empty?")
    assert reader.call_count == 2
    assert "not present" in absent.text and "is empty" not in absent.text
    assert "couldn't" in failed.text and "is empty" not in failed.text


def test_whole_questions_and_their_near_neighbors():
    from intergen.router import _home_trash_question

    for lead, ask, noun, end in product(
        ("", "Please ", "Can you ", "Could you please "),
        ("show me {}", "check {}", "tell me what's in {}", "check if {} is empty", "list {}"),
        ("the Trash", "my trash folder", "my recycle bin", "the rubbish bin", "my trash can"),
        ("", " right now?"),
    ):
        question = lead + ask.format(noun) + end
        assert _home_trash_question(question), question
        remote = lead + ask.format(noun + " on my other computer") + end
        assert not _home_trash_question(remote), remote
    for text in ("empty the trash", "don't show me the Trash folder", "is it empty?",
                 "is the kitchen trash empty?", "how do I check the trash?",
                 "show me the trash folder and empty it", "show me the trash folder on USB",
                 "search for my trash", "write a story about my trash", "show me trash.txt"):
        assert not _home_trash_question(text)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("ask,again", [
    ("Which items are in my Trash?", "And now?"),
    ("How many trashed items do I have?", "Still empty?"),
    ("Is there anything left in the bin?", "Check again please."),
    ("Show me the things I threw away", "Is there anything left in it?"),
    ("What did I put in the Recycle Bin?", "How about now, is it empty?"),
    ("Are my deleted files still there?", "What about now?"),
    ("How much space does my Trash use?", "How big is it now?"),
    ("How big is the bin on this computer?", "How many items?"),
    ("How much data is in the wastebasket?", "Can you check again?"),
    ("How old are the files in my Trash?", "What's there now?"),
    ("When was the oldest item put in the Trash?", "Is it still empty?"),
    ("How long have things been in my Trash?", "And is it empty now?"),
])
def test_subject_and_fresh_followup(home, locked, ask, again):
    files, reader = home
    (files / "private").write_bytes(b"12345678")
    router = conversation(locked)
    with this_machine(router, route=True):
        initial = router.route(ask)
        (files / "hidden").touch()
        follow = router.route(again)
    assert reader.call_count == 2, (initial.text, follow.text)
    assert "1 item" in initial.text and "2 items" in follow.text
    if any(word in ask for word in ("space", "big", "data")):
        assert "8 bytes" in initial.text and "apparent" in initial.text
    if any(word in ask for word in ("old", "When", "long")):
        assert "can't tell when" in initial.text
    for answer in (initial, follow):
        assert not answer.tool_calls
        assert "private" not in answer.text and "hidden" not in answer.text


def test_trash_reading_requires_one_local_subject():
    from intergen.router import _home_trash_question as asks

    for text in ("How many items are in my email trash?", "Show me the bin on my PC",
                 "How big is my kitchen trash?", "Is my phone's Trash full?",
                 "What is in /bin?", "What is Trash?", "What steps show me the Trash?",
                 "Show me my discarded files on this computer and my tablet",
                 "How do I see what is in the Trash?", "How can I empty my bin?",
                 "Can you empty the bin?", "Please restore my deleted files",
                 "Are you able to clear my Trash?", "Delete my Trash for good",
                 "Trash the files", "Show the trash then clear it", "What is in trash.txt?"):
        assert not asks(text), text


def test_changes_are_not_reading_followups(home):
    _, reader = home
    router = conversation(True)
    with this_machine(router, route=True):
        router.route("How full is my Trash?")
        for change in ("clear", "empty", "delete it", "restore it", "empty it now"):
            assert not router._continues_trash_reading(change)
    assert reader.call_count == 1
