# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A conversation that the browser panel or the console saves holds no password
and no key that the assistant's own record leaves out.

The record of every turn (intergen.glass) leaves them out. The saved
conversations stood beside it with what was typed, whole and without an end in
time. Both are written through one reader now (glass.redact_persisted), and the
conversations an earlier version saved are gone through once.
"""

from __future__ import annotations

import json
import logging
import os

import pytest

from intergen import glass
from intergen.interfaces.types import Message, MessageRole
from intergen.session_manager import SessionManager
from intergen.tests.test_a_person_who_writes_about_hurting_themselves_is_met import (  # noqa: F401
    PARIS, state, talk)

TYPED = "why does PGPASSWORD=marmalade99 psql -h db1 fail"
KEPT = "why does PGPASSWORD=<redacted:credential-assignment> psql -h db1 fail"
OPTION = "mysql --password=marmalade99 -u root"
PLAIN = "what makes a good password, and how long should a key be"

pytestmark = pytest.mark.reaches_a_server_it_starts_itself


def _said(text: str) -> Message:
    return Message(role=MessageRole.USER, content=text)


@pytest.mark.parametrize("surface", ("page", "console"))
def test_what_is_typed_there_is_in_neither_place(talk, state, surface):  # noqa: F811
    here = talk(surface, answers=(PARIS,) * 2)
    here.tab.current_session_id = "s1"
    here.says(TYPED)
    [saved] = (here.root / "transcripts").glob("s1.json")
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert data["messages"][0]["content"] == KEPT and "marmalade99" not in saved.read_text(encoding="utf-8")
    record = (state / "state" / "intergen" / "glass.jsonl").read_text(encoding="utf-8")
    assert "PGPASSWORD=<redacted:credential-assignment>" in record and "marmalade99" not in record
    # The talk itself goes on with what was typed.
    assert here.tab.session_history[0].content == TYPED


def test_the_title_and_every_message_go_through_the_reader(tmp_path):
    kept = SessionManager(tmp_path / "sessions")
    kept.save("s1", [_said(TYPED), Message(role=MessageRole.ASSISTANT, content=f"Run {OPTION} again."), _said(PLAIN)])
    data = kept.load("s1")
    assert data["title"].lower() == KEPT.lower()
    assert "marmalade99" not in (tmp_path / "sessions" / "s1.json").read_text(encoding="utf-8")
    assert [m.content for m in data["messages"]] == [
        KEPT, "Run mysql --password=<redacted:password-option> -u root again.", PLAIN]


def test_it_is_the_reader_of_the_first_place():
    from intergen import session_manager
    assert session_manager.redact_persisted is glass.redact_persisted


def _saved_by_an_earlier_version(folder, name: str, *said: str):  # noqa: ANN202
    folder.mkdir(exist_ok=True)
    path = folder / f"{name}.json"
    path.write_text(json.dumps({
        "session_id": name, "source_interface": "web", "title": said[0], "category": "general", "is_live": True,
        "messages": [{"role": "user", "content": text} for text in said], "message_count": len(said)}, indent=2), encoding="utf-8")
    os.utime(path, (1_700_000_000, 1_700_000_000))
    return path


def test_what_an_earlier_version_saved_is_gone_through_once(tmp_path, monkeypatch):
    folder = tmp_path / "sessions"
    held, other = _saved_by_an_earlier_version(folder, "s1", TYPED, PLAIN), _saved_by_an_earlier_version(folder, "s2", PLAIN)
    before = other.read_bytes()
    kept = SessionManager(folder)
    data = json.loads(held.read_text(encoding="utf-8"))
    assert [m["content"] for m in data["messages"]] == [KEPT, PLAIN] and data["title"] == KEPT
    assert other.read_bytes() == before
    # The list of the conversations keeps its order, which is by their time.
    assert held.stat().st_mtime == 1_700_000_000
    assert {row["session_id"] for row in kept.list_sessions()} == {"s1", "s2"}
    # Once: the next start reads none of them.
    monkeypatch.setattr("intergen.session_manager.redact_persisted", lambda _data: pytest.fail("read again"))
    SessionManager(folder)


def test_a_file_that_cannot_be_read_stops_nothing_and_is_named(tmp_path, caplog):
    folder = tmp_path / "sessions"
    _saved_by_an_earlier_version(folder, "s1", TYPED)
    (folder / "s0.json").write_text("{ no", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="intergen.session_manager"):
        SessionManager(folder)
    assert "marmalade99" not in (folder / "s1.json").read_text(encoding="utf-8")
    assert (folder / "s0.json").read_text(encoding="utf-8") == "{ no" and "s0.json" in caplog.text
