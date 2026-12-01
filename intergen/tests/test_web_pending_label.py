# SPDX-License-Identifier: GPL-3.0-or-later
"""Each new chat send starts with the neutral pill, including its timers."""

import json
from pathlib import Path
import subprocess
import tempfile

import pytest

from intergen.tests.web_page_harness import APP_JS, HARNESS, NODE, connected


def run_page_record(steps, expected_logs=()):
    assert NODE, "node is required to run the shipped page"
    with tempfile.TemporaryDirectory(prefix="client-wait-") as directory:
        plan = Path(directory) / "plan.json"
        plan.write_text(json.dumps({"steps": connected() + steps, "token": "fixture-token"}))
        result = subprocess.run([NODE, str(HARNESS), str(APP_JS), str(plan)],
                                text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    record = json.loads(result.stdout)
    assert record["logged"] == list(expected_logs), record["logged"]
    return record


@pytest.mark.parametrize("previous", ["completed-work", "typing-tool", "counting-work"])
def test_a_send_replaces_the_previous_requests_label_and_timers(previous):
    steps = [{"type": "first request"}]
    if previous == "typing-tool":
        steps += [{"server": {"type": "tool_ack", "text": "Reading the earlier request"}},
                  {"wait": 20}]
    else:
        steps += [{"server": {"type": "work_under_way", "text": "Earlier work", "elapsed_s": 5}}]
        if previous == "completed-work":
            steps += [{"server": {"type": "response", "content": "done"}}]
    steps += [{"type": "next request"},
              {"server": {"type": "turn_ack", "turn_id": "next"}},
              {"wait": 1100 if previous == "counting-work" else 80},
              {"inspect": "#thinking-indicator .thinking-text"}]
    record = run_page_record(steps)
    assert record["inspected"][-1]["text"] == "InterGen is thinking…"
    assert [f["content"] for f in record["sent"] if f.get("type") == "message"] == ["first request", "next request"]


def test_new_work_still_replaces_the_neutral_label():
    record = run_page_record([
        {"type": "hello"},
        {"server": {"type": "work_under_way", "text": "Reading current work", "elapsed_s": 2}},
        {"inspect": "#thinking-indicator .thinking-text"},
    ])
    assert record["inspected"][-1]["text"].startswith("Reading current work · 2 s")
