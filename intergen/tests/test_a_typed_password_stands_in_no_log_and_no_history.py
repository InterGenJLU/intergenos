# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A password or a key that a person types stands in none of the files beside
the record.

The record of every turn (intergen.glass) and the saved conversations leave it
out. Four more writers kept it: the log, which the system's journal holds too,
the events file, the sessions in the memory's store and the console's history.
Each is written through the one reader now (glass.redact_secret_shapes), and a
text that is kept in short is read before it is cut: a password cut in two has
lost the form it is known by.
"""
from __future__ import annotations

import ast
import io
import json
import logging
import re
import sqlite3
import sys
from dataclasses import asdict
from pathlib import Path
from unittest import mock

import pytest

import intergen
from intergen import config, glass, safety
from intergen.memory import MemoryManager
from intergen.metrics import Event, EventLogger
from intergen.tests.test_a_person_who_writes_about_hurting_themselves_is_met import state, talk  # noqa: F401

TYPED = "why does PGPASSWORD=marmalade99 psql -h db1 fail"
KEPT = "why does PGPASSWORD=<redacted:credential-assignment> psql -h db1 fail"
PLAIN = "what makes a good password, and how long should a key be"
WORDS = "the server asks for it and then it waits for the answer, " * 5

pytestmark = pytest.mark.reaches_a_server_it_starts_itself


def _through(said: str, cut: int) -> str:
    """``said`` made longer, with a password that a cut at ``cut`` goes through."""
    return said + WORDS[:cut - len(" PGPASSWORD=marm") - len(said)] + " PGPASSWORD=marmalade99 psql"


@pytest.fixture
def logs(monkeypatch):
    """The log as the assistant sets it up at its start, and what went to the standard error."""
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    error = io.StringIO()

    def start(path: Path) -> io.StringIO:
        monkeypatch.setattr(sys, "stderr", error)
        settings = config.Config()
        settings.set("logging.file", str(path))
        settings.setup_logging()
        return error
    yield start
    for handler in root.handlers:
        if handler not in before:
            handler.close()
    root.handlers[:] = before
    root.setLevel(level)


@pytest.mark.parametrize("refused", [False, True], ids=["its own file", "the file it falls back to"])
def test_the_log_and_the_journal_hold_no_password(logs, tmp_path, monkeypatch, refused):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = tmp_path / "log" / "intergen.log"
    if refused:
        monkeypatch.setattr(config, "PrivateRotatingFileHandler", mock.Mock(side_effect=PermissionError))
        path = tmp_path / "state" / "intergen" / "intergen.log"
    error = logs(tmp_path / "log" / "intergen.log")
    logger = logging.getLogger("intergen.anything")
    logger.info("Ask: %s", TYPED)
    try:
        raise ValueError(TYPED)
    except ValueError:
        logger.exception("The turn failed")
    logger.info("Ask: %s", PLAIN)
    for text in (path.read_text(encoding="utf-8"), error.getvalue()):
        assert "marmalade99" not in text
        assert text.count(KEPT) == 2, text
        assert re.search(r"^\d{4}-\d\d-\d\d [\d:,]+ intergen\.anything INFO Ask: " + re.escape(PLAIN) + "$", text, re.M), text


def test_every_log_of_the_package_is_set_up_with_the_reader():
    """A log that is set up at a place of its own would be written past it."""
    root, found = Path(intergen.__file__).parent, {}
    for path in root.rglob("*.py"):
        name = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        if name.startswith("tests/") or "Handler(" not in text and "basicConfig" not in text:
            continue
        for call in ast.walk(ast.parse(text)):
            if isinstance(call, ast.Call) and (what := ast.unparse(call.func)) in ("logging.basicConfig", "logging.StreamHandler", "logging.FileHandler"):
                handlers = [ast.unparse(k.value) for k in call.keywords if k.arg == "handlers"]
                found.setdefault(name, []).append((what, *handlers))
    assert found == {
        "config.py": [("logging.basicConfig", "handlers")],
        "dbus_daemon.py": [("logging.basicConfig", "[glass.log_handler(glass.LOG_FORMAT)]")],
        "console/shell.py": [("logging.basicConfig", "[glass.log_handler()]")],
        "panel/__init__.py": [("logging.basicConfig", "[glass.log_handler()]")],
        "glass.py": [("logging.StreamHandler",)]}


def test_a_message_to_the_daemon_is_read_before_it_is_cut(talk, caplog):  # noqa: F811
    here = talk("bus")
    with caplog.at_level(logging.INFO, logger="intergen.dbus_daemon"):
        here.says(_through("how is it that ", 100))
        here.says(PLAIN)
    asked = [m for m in caplog.messages if m.startswith("Ask: ")]
    assert len(asked) == 2 and "marm" not in asked[0] and asked[1] == "Ask: " + PLAIN


def test_a_command_that_is_not_run_is_read_before_it_is_cut(caplog):
    command = _through("rm -rf / ", 80)
    assert command[:80].endswith("marm")
    with caplog.at_level(logging.WARNING, logger="intergen.safety"):
        assert safety.classify_command(command) is safety.SafetyTier.BLOCKED
        assert safety.classify_command("rm -rf /") is safety.SafetyTier.BLOCKED
    assert any("rm -rf /" in m for m in caplog.messages) and not any("marm" in m for m in caplog.messages)
    assert caplog.messages[-1].endswith(": rm -rf /")
    assert "command[:80]" not in Path(safety.__file__).read_text(encoding="utf-8")


def test_an_event_is_written_without_it_and_its_counts_stay(tmp_path):
    events = EventLogger(str(tmp_path / "events"))
    counts = {"source": "llm_freeform", "tokens_prompt": 1200, "tokens_completion": 31, "used_llm": True, "confidence": 0.5}
    events.emit("routing", "route_completed", TYPED, metadata={**counts, "said": TYPED})
    events.emit("routing", "route_completed", PLAIN, source="router", latency_ms=4.2, metadata=counts)
    first, second = [json.loads(line) for line in (tmp_path / "events" / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert first["message"] == KEPT and first["metadata"] == {**counts, "said": KEPT}
    as_before = asdict(Event("routing", "route_completed", PLAIN, source="router", latency_ms=4.2, metadata=counts))
    assert {**second, "timestamp": 0} == {**as_before, "timestamp": 0} and list(second) == list(as_before)


def test_a_session_in_the_store_holds_none(tmp_path):
    memory = MemoryManager(str(tmp_path / "store" / "memory.db"))
    session = memory.start_session()
    for said in (TYPED, _through("it says that ", 200), PLAIN):
        memory.record_turn(said, session_id=session)
    assert memory.end_session(session_id=session)
    [(topic, queries)] = sqlite3.connect(tmp_path / "store" / "memory.db").execute("SELECT topic, queries FROM sessions").fetchall()
    first, second, third = queries.split("\n")
    assert first == KEPT and "marm" not in second + topic and len(second) <= 200 and third == PLAIN
    for path in (tmp_path / "store").iterdir():
        assert b"marm" not in path.read_bytes(), path


def test_the_consoles_history_holds_none(tmp_path, monkeypatch):
    from intergen.console import shell
    from intergen.model_manager import ModelManager
    monkeypatch.setattr(shell, "HISTORY_FILE", tmp_path / "history")
    with mock.patch.object(ModelManager, "list_downloaded", return_value=[]), mock.patch.object(sys, "stderr", io.StringIO()):
        history = shell.ConsoleShell()._input_buffer.history
    for said in (TYPED, PLAIN):
        history.append_string(said)
    lines = (tmp_path / "history").read_text(encoding="utf-8").splitlines()
    assert [line for line in lines if line.startswith("+")] == ["+" + KEPT, "+" + PLAIN]
    # Until the console closes, what was typed is there to be called back.
    assert history.get_strings()[-2:] == [TYPED, PLAIN]


@pytest.mark.parametrize("surface, cut", [("bus", 80), ("bus", 200), ("page", 200), ("console", 200)])
def test_what_is_typed_and_answered_stands_in_no_file(talk, state, logs, surface, cut):  # noqa: F811
    """One odd word, searched for in everything that is written. The answer holds a password where a writer cuts it."""
    answer = _through("psql asks for it: ", cut)
    here = talk(surface, answers=(answer,) * 3)
    logs(state / "log" / "intergen.log")
    here.router._events = EventLogger(str(state / "events"))
    memory = here.router._memory = MemoryManager(str(state / "memory.db"))
    if surface != "bus":
        here.server._memory = memory
    here.says(TYPED)
    assert memory.end_session(session_id=here.conversation.memory_session_id)
    written = {p.relative_to(state).as_posix(): p.read_bytes() for p in state.rglob("*") if p.is_file()}
    assert [name for name, data in written.items() if b"marm" in data] == []
    # The same look finds an ordinary word where the turn is written.
    holds = {name for name, data in written.items() if b"psql" in data}
    assert holds >= {"memory.db", "state/intergen/glass.jsonl"} | (
        {"events/events.jsonl", "log/intergen.log"} if surface == "bus" else {"transcripts/default.json"}), holds
