# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A reported file result needs the matching successful run."""

import pytest

from intergen import dispatch_token
from intergen.conversation_state import ConversationState
from intergen.interfaces.types import Provenance, ToolCall, ToolResult
from intergen.safety import _claimed_file_matches, screen_execution_claim


REPORT_REQUEST = "Please create a report in ~/Documents/report.txt."
REPORT_CLAIM = "I have created a report in the specified directory."
NOTE_REQUEST = "Save this note to ~/Documents/note.txt."
NOTE_CLAIM = "The note has been saved to the specified location: `~/Documents/note.txt`."


def _record(tool, path=None):
    state = ConversationState()
    actual = str(dispatch_token.expanduser_for_install_owner(path).resolve()) if path else None
    arguments = ({"path": actual, "content": "text"} if path else {"command": "date"})
    state.record_execution(
        ToolResult(call_id="", name=tool, executed=True, success=True,
                   content=f"Wrote 4 bytes to {actual}" if path else "Sat Dec 26"),
        ToolCall(name=tool, arguments=arguments,
                 source_of_request=Provenance.USER_DIRECT),
    )
    return state.executed_outputs


@pytest.mark.parametrize("user_text,reply", (
    (REPORT_REQUEST, REPORT_CLAIM),
    (NOTE_REQUEST, NOTE_CLAIM),
))
def test_completed_file_claim_needs_its_run(user_text, reply):
    assert screen_execution_claim(reply, False, person_turn=user_text)[0] == "violation"
    assert screen_execution_claim(reply, True, person_turn=user_text,
                                  executed_outputs=_record("run_command"))[0] == "violation"


@pytest.mark.parametrize("user_text,reply,path", (
    (REPORT_REQUEST, REPORT_CLAIM, "~/Documents/report.txt"),
    (NOTE_REQUEST, NOTE_CLAIM, "~/Documents/note.txt"),
))
def test_matching_write_can_be_reported(user_text, reply, path):
    assert screen_execution_claim(reply, True, person_turn=user_text,
                                  executed_outputs=_record("write_file", path))[0] == "clean"


def test_advice_and_reported_speech_are_not_completion_claims():
    for reply in (
        "You can save the note to ~/Documents/note.txt.",
        'The script prints "The note has been saved to ~/Documents/note.txt."',
    ):
        assert screen_execution_claim(reply, False, person_turn=NOTE_REQUEST)[0] == "clean"


def test_claimed_path_follows_the_file_tools_resolution(tmp_path, monkeypatch):
    nested_home = tmp_path / "nested" / "home"
    nested_home.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(nested_home))
    assert _claimed_file_matches("~/hello.sh", str(nested_home / "hello.sh"))

    actual_home = tmp_path / "actual-home"
    actual_home.mkdir()
    linked_home = tmp_path / "linked-home"
    linked_home.symlink_to(actual_home, target_is_directory=True)
    monkeypatch.setenv("HOME", str(linked_home))
    assert _claimed_file_matches("~/hello.sh", str(actual_home / "hello.sh"))

    linked_folder = tmp_path / "linked-folder"
    linked_folder.symlink_to(actual_home, target_is_directory=True)
    assert _claimed_file_matches(str(linked_folder / "hello.sh"),
                                 str(actual_home / "hello.sh"))


def test_claimed_path_rejects_other_targets_and_bad_resolution(tmp_path, monkeypatch):
    home = tmp_path / "nested" / "home"
    home.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    assert not _claimed_file_matches(str(home / "one" / "hello.sh"),
                                     str(home / "two" / "hello.sh"))
    assert not _claimed_file_matches("~/hello.sh", "/home/someone-else/hello.sh")
    loop = tmp_path / "loop"
    loop.symlink_to(loop)
    assert not _claimed_file_matches(str(loop / "hello.sh"), str(home / "hello.sh"))
    assert not _claimed_file_matches("/\0", str(home / "hello.sh"))

    def no_owner(_path):
        raise dispatch_token.InstallOwnerUnresolved("unknown owner")

    monkeypatch.setattr(dispatch_token, "expanduser_for_install_owner", no_owner)
    assert not _claimed_file_matches("~/hello.sh", str(home / "hello.sh"))
