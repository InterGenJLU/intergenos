# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Outbound attempts are visible before a transport can refuse them."""

import json
import threading
import urllib.error
from unittest import mock

import pytest

from intergen import glass, http_deadline, turn_wait, turn_work
from intergen.cloud.http_adapter import CloudAdapterError, HTTPCloudAdapter
from intergen.interfaces.cloud import ProviderConfig
from intergen.tools.web_search import WebSearchTool, _fetch_page_text


def test_planted_turn_names_each_outbound_attempt_and_removes_a_secret(
        tmp_path, monkeypatch):
    log = glass.GlassLogger(log_dir=str(tmp_path))
    monkeypatch.setattr(glass, "_glass", log)
    adapter = HTTPCloudAdapter(ProviderConfig(
        name="test", adapter="openai-compatible", model="test",
        api_key_keyring_id="test", base_url="https://example.invalid/v1"))
    secret = "postgresql://intergen:hunter2@localhost:5432/intergen"
    turn_id = "planted-outbound-attempts"

    with glass.turn(turn_id, "test"):
        with mock.patch.object(adapter, "_api_key", return_value="test-key"):
            with mock.patch.object(
                    adapter, "_open", side_effect=urllib.error.URLError("refused")):
                with pytest.raises(CloudAdapterError):
                    adapter._request({"messages": [{"role": "user",
                                                    "content": secret}]})
        with mock.patch.object(http_deadline, "open_url",
                               side_effect=OSError("refused")):
            # The registry runs a bounded tool in this worker, which must
            # keep the served turn's glass identity across the thread.
            work = turn_work.TurnWork()
            work.configure_waits(
                threading.Event(), turn_work.TurnBudget(work, 5.0))
            token = turn_work.bind(work)
            try:
                def searched():
                    assert http_deadline.current_action() is not None
                    assert turn_work.current() is None
                    assert glass.current_turn_id() == ""
                    return WebSearchTool()._search_ddg("ordinary lookup", 2)

                result = turn_wait.run(
                    searched, label="web_search", may_complete=True)
            finally:
                turn_work.unbind(token)
            serper = WebSearchTool()._search_serper(
                "ordinary lookup", 2, "test-key")
        assert not result.success
        assert serper is None
        with mock.patch.object(http_deadline, "_addresses", return_value=[]):
            with pytest.raises(ValueError):
                _fetch_page_text("https://example.invalid/page")
        empty = WebSearchTool().execute({"query": ""})
        assert not empty.executed
        with pytest.raises(ValueError):
            _fetch_page_text("file:///etc/passwd")

    path = tmp_path / "glass.jsonl"
    rows = [row for row in glass.read_rows(path)
            if row["turn_id"] == turn_id and row["phase"] == "egress"]
    assert len(rows) == 4, rows
    assert [row["event"] for row in rows] == ["attempt"] * 4
    assert [row["detail"]["kind"] for row in rows] == [
        "cloud", "web_search", "web_search", "web_page"]
    assert [row["detail"]["destination"] for row in rows] == [
        "https://example.invalid/v1/chat/completions",
        "https://html.duckduckgo.com/html/",
        "https://google.serper.dev/search",
        "https://example.invalid/page"]
    assert rows[1]["detail"]["query"] == "ordinary lookup"
    assert rows[2]["detail"]["query"] == "ordinary lookup"
    text = path.read_text()
    assert secret not in text
    assert "<redacted:url-with-password>" in text
    print("planted_outbound_attempts", json.dumps(rows, sort_keys=True))
