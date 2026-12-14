# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The glass command shows the recorded exchange, with explicit missing data."""
import contextlib
import hashlib
import io
import json
from unittest import mock

import pytest

from intergen import cli, glass
from intergen.semantic import SemanticMatcher


def row(phase, event, **detail):
    return {"turn_id": "turn", "phase": phase, "event": event,
            "detail": detail, "iface": "web"}


def page(rows, *options):
    output = io.StringIO()
    with mock.patch.object(glass, "read_rows", return_value=iter(rows)), \
            mock.patch.object(glass, "glass_enabled", return_value=True), \
            contextlib.redirect_stdout(output):
        cli.cmd_glass(["--turn", "turn", *options])
    return output.getvalue()


def exchange():
    messages = [{"role": "system", "content": "system-only-secret-marker"},
                {"role": "user", "content": "grounding, not conversation"},
                {"role": "user", "content": "earlier-person"},
                {"role": "assistant", "content": "earlier-answer"},
                {"role": "user", "content": "typed-request"}]
    return [row("route", "turn_start", user_msg="typed-request"),
            row("decision", "decompose", sub_queries=["first", "second"]),
            row("decision", "keyword_match", intent="read", tool="run_command",
                keyword_evidence={"words": "typed", "rule": "typed.*request"}),
            row("prompt", "assembled", messages=messages, history_msg_count=2,
                sources=[{"source": "system", "messages": 1},
                         {"source": "grounding:wiki", "messages": 1},
                         {"source": "history", "messages": 2},
                         {"source": "question", "messages": 1}]),
            row("model", "request", call_id="call-one",
                body=json.dumps({"messages": messages})),
            row("model", "complete", call_id="call-one", text="raw-" + "x" * 300),
            row("model", "request", call_id="call-two",
                body={"messages": [{"role": "user", "content": "retry-whole"}]}),
            row("model", "complete", call_id="call-two", text="raw-retry"),
            row("route", "decided", source="model", handled=True),
            row("decision", "path", stage_order=["first", "winner", "later"],
                ladder=[{"stage": "first", "outcome": "declined"},
                        {"stage": "winner", "outcome": "matched"},
                        {"stage": "later", "outcome": "not_reached"}],
                tools=[{"tool": "reading", "arguments": {"name": "root"},
                        "output": "complete-tool-result"}],
                screens=[{"screen": "example", "verdict": "changed",
                          "before": "screen-before", "after": "screen-after"}]),
            row("delivery", "final", text="shown-" + "z" * 300, source="model",
                answer_linkage={"kind": "model", "renderer": "stream"})]


def test_one_page_keeps_the_complete_exchange_in_the_persons_order():
    output = page(exchange())
    titles = ["Answer shown", "Request and earlier conversation", "Request split",
              "Keywords and patterns", "Ladder", "Route", "Tools and results",
              "Messages sent to the model", "Raw model replies", "Screens",
              "Raw to shown"]
    offsets = [output.index(title) for title in titles]
    assert offsets == sorted(offsets)
    for value in ["shown-" + "z" * 300, "raw-" + "x" * 300,
                  "typed-request", "earlier-person", "earlier-answer",
                  "first", "second", "typed.*request", "call-one", "call-two",
                  "retry-whole", "complete-tool-result", "screen-before",
                  "screen-after", "not_reached", "renderer"]:
        assert value in output
    assert "system-only-secret-marker" not in output
    assert "--full" in output
    assert "1 not reached" in output
    conversation = output.split("Request and earlier conversation", 1)[1].split(
        "Request split", 1)[0]
    assert "grounding, not conversation" not in conversation


def test_full_includes_the_whole_system_message_for_every_call():
    assert "system-only-secret-marker" in page(exchange(), "--full")


@pytest.mark.parametrize("rows", [[], [row("delivery", "final", text="orphan")],
                                  [row("route", "turn_start")]])
@pytest.mark.parametrize("options", [(), ("--json",)])
def test_a_turn_without_its_recorded_request_is_refused(rows, options):
    with pytest.raises(SystemExit) as error:
        page(rows, *options)
    assert error.value.code != 0


def test_missing_sections_are_named_without_inventing_an_earlier_conversation():
    output = page([row("route", "turn_start", user_msg="request"),
                   row("delivery", "final", text="answer", source="code")])
    assert "NOT RECORDED" in output
    assert "Earlier conversation: NOT RECORDED" in output
    for title in ["Request split", "Keywords and patterns", "Ladder", "Route",
                  "Tools and results", "Messages sent to the model",
                  "Raw model replies", "Screens", "Raw to shown"]:
        assert title in output


def test_a_late_discarded_answer_does_not_replace_the_answer_shown():
    rows = [row("route", "turn_start", user_msg="request"),
            row("delivery", "timeout", text="the-visible-timeout", source="timeout"),
            row("delivery", "terminal_after_terminal", text="late-not-shown",
                refused_terminal="final")]
    output = page(rows)
    assert "the-visible-timeout" in output
    assert "late-not-shown" not in output


def test_keyword_evidence_keeps_the_actual_words_and_rule_without_changing_match():
    matcher = SemanticMatcher(embedder=None)
    matcher.register_keyword_pattern("read", [r"\bkernel\b"], tool_name="run_command")
    match = matcher._match_keywords("which kernel is running?")
    assert (match.intent_id, match.tool_name, match.score, match.layer) == (
        "read", "run_command", 1.0, "keyword")
    assert match.keyword_evidence["words"] == "kernel"
    assert match.keyword_evidence["rule"] == r"\bkernel\b"
    assert match.keyword_evidence["matched_input"] == "which kernel is running?"


def test_keyword_decline_records_the_same_match_that_the_route_used():
    from intergen.tests.whole_exchange_on_this_machine import (
        router_without_a_model, the_model_drafts, this_machine)
    captured = []
    router = router_without_a_model(locked=True)
    the_model_drafts(router, "No current reading is attached.", locked=True)
    with this_machine(router, route=True), mock.patch.object(
            glass, "emit", side_effect=lambda phase, event, **kw:
            captured.append((phase, event, kw.get("detail", {})))):
        result = router.route("What kernel release is running on this machine right now?")
    declined = next(d for phase, event, d in captured if event == "keyword_dispatch_declined")
    matched = next(d for phase, event, d in captured if event == "keyword_match")
    assert declined["keyword_evidence"] == matched["keyword_evidence"]
    assert matched["keyword_evidence"]["words"]
    assert matched["keyword_evidence"]["rule"]
    assert result.text


def test_keyword_no_match_records_the_rules_and_words_it_tried():
    from intergen.tests.whole_exchange_on_this_machine import (
        router_without_a_model, the_model_drafts, this_machine)
    question = "What might an imaginary violet bell sound like?"
    captured = []
    router = router_without_a_model(locked=True)
    the_model_drafts(router, "An imaginary bell could sound soft.", locked=True)
    with this_machine(router, route=True), mock.patch.object(
            glass, "emit", side_effect=lambda phase, event, **kw:
            captured.append((phase, event, kw.get("detail", {})))):
        result = router.route(question)
    detail = next(d for phase, event, d in captured
                  if phase == "decision" and event == "keyword_no_match")
    assert detail["outcome"] == "no_match"
    assert detail["asked"] == question
    assert detail["words_read"] == [question]
    rules = [{"intent": intent.intent_id, "tool": intent.tool_name or "",
              "patterns": [{"rule": pattern.pattern, "flags": pattern.flags}
                           for pattern in intent.patterns],
              "leading_forms": intent.leading_forms}
             for intent in router._semantic._keyword_intents]
    assert detail["rules_tried"] == rules
    assert detail["rules_sha256"] == hashlib.sha256(json.dumps(
        rules, sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()
    assert result.text
