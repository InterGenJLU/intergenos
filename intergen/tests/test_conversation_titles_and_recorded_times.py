# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A conversation keeps its opening words. Only the display converts time."""

import json
from datetime import datetime

import pytest

from intergen import audit_log, cli
from intergen.interfaces.provenance import AuditRecord
from intergen.session_manager import MAX_TITLE_LENGTH, SessionManager
from intergen.tests.web_page_harness import DASHBOARD_JS, NEEDS_NODE, NODE, run_page

STAMP = "2026-12-27T11:45:09.265209+00:00"


@pytest.mark.parametrize("opening", [
    "How much disk space do I have left?", "What is using the most memory?",
    "Can you list the files?", "Please help", "Hello there", "Hi there", "Hey you",
    "Where is my manual?", "How " + "long " * 25,
])
def test_the_first_line_names_the_session(tmp_path, opening):
    sessions = SessionManager(tmp_path / "sessions")
    first = {"role": "user", "content": f"  {opening}\nNext line"}
    sessions.save("one", [first])
    expected = opening.strip()
    if len(expected) > MAX_TITLE_LENGTH:
        expected = expected[:MAX_TITLE_LENGTH - 3] + "..."
    assert sessions.list_sessions()[0]["title"] == expected
    sessions.save("one", [first, {"role": "user", "content": "Next question"}])
    assert sessions.load("one")["title"] == expected


@pytest.mark.skipif(not NODE, reason=NEEDS_NODE)
@pytest.mark.parametrize("dashboard", [False, True])
def test_the_pages_show_the_recorded_instant_in_local_time(monkeypatch, dashboard):
    monkeypatch.setenv("TZ", "America/Chicago")
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    stamps = [STAMP, "2026-07-01T01:23:00Z", "bad timestamp", None]
    if dashboard:
        frame = {"type": "governance_report",
                 "recent_decisions": [{"timestamp": t} for t in stamps]}
        selector = "#decisions-table tbody"
    else:
        frame = {"type": "session_list",
                 "sessions": [{"title": "How <much>?", "updated": t} for t in stamps]}
        selector = "#session-list"
    options = {"script": DASHBOARD_JS, "by_id": True, "fetch": {}} if dashboard else {}
    page = run_page([{"open": True}, {"server": frame}, {"inspect": selector}], **options)
    winter, summer, bad, missing = [row["html"] for row in page["inspected"][0]["children"]]
    assert "Dec 27, 2026" in winter and "5:45" in winter and STAMP not in winter
    assert "Jun 30, 2026" in summer and "8:23" in summer
    assert "Time unavailable" in bad and "Time unavailable" in missing
    if not dashboard:
        assert "How &lt;much&gt;?" in winter


def test_tool_log_keeps_the_machine_timestamp_in_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    record = AuditRecord(timestamp=STAMP, tool_name="read_file", arguments={},
                         declared_provenance="user_direct", effective_provenance="user_direct",
                         ingress_tools_this_turn=[], user_decision="executed")
    assert audit_log.write_record(record)
    cli.cmd_tool_log([])
    shown = capsys.readouterr().out
    assert STAMP not in shown
    assert datetime.fromisoformat(STAMP).astimezone().strftime("%H:%M:%S") in shown
    with pytest.raises(SystemExit) as status:
        cli.cmd_tool_log(["--json"])
    assert status.value.code == 0
    assert json.loads(capsys.readouterr().out)["timestamp"] == STAMP
