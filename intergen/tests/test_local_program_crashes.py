# SPDX-License-Identifier: GPL-3.0-or-later
"""Questions about recorded program crashes, with and without a preceding turn."""

from datetime import datetime, timedelta
import json
from types import SimpleNamespace

import pytest

from intergen import request_asked, route_dispatch
from intergen.class_routes import asked
from intergen.tests.routing_suite import harness

COMMAND = "coredumpctl list --json=short --no-pager"
QUESTIONS = (
    "Did anything crash today?", "Has anything crashed recently?", "What crashed?",
    "Which programs crashed today?", "What apps have crashed this week?",
    "Has any program crashed?", "Were there any crashes yesterday?",
    "Show me the recent crashes.", "Any crashes today?", "What has crashed lately?",
    "Which applications have crashed recently?", "What crashed on this computer today?",
    "What programs crashed yesterday?", "How many apps crashed this week?",
    "Did any apps crash recently?", "Why did Firefox crash?", "When did firefox last crash?",
    "Has firefox crashed?", "Did firefox crash yesterday?", "When was the last firefox crash?",
)
NEIGHBOURS = (
    "how do I stop firefox from crashing", "what crashed the market in 1929",
    "my game crashes when I start it", "how do I read a crash report", "did my computer crash",
    "why did it crash?", "why did my laptop crash?", "what happened before the last reboot",
    "did my other computer crash yesterday?", "was there a crash on the highway?",
    "crash firefox", "did the server crash?", "crash course in Python", "delete crash reports",
)


def crash(name, at, sig=11):
    return {"time": int(at.timestamp() * 1_000_000), "exe": "/usr/bin/" + name, "sig": sig}


@pytest.fixture(scope="module")
def walker():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "native", frozenset())
    try:
        yield made.router
    finally:
        made.close()


@pytest.mark.parametrize("text", QUESTIONS)
def test_crash_reading_behind_an_answer_and_alone(walker, monkeypatch, text):
    from intergen.class_routes import crashes
    now = datetime(2026, 1, 7, 9, 30)

    class Clock(datetime):
        @classmethod
        def now(cls):
            return now

    monkeypatch.setattr(crashes, "datetime", Clock)
    data = json.dumps([crash("firefox", now - timedelta(days=1)), crash("firefox", now)])
    calls = []

    def read(command, **kwargs):
        calls.append(command)
        return data if command == COMMAND else None

    monkeypatch.setattr(walker, "_run_fixed_command", read)
    for behind in (False, True):
        walker.reset_conversation_state()
        if behind:
            walker._append_history("What is a directory?", "A folder for files.")
        calls.clear()
        result = walker.route(text, decide_only=True)
        assert result.source == "direct_answer" and "`firefox` on January" in result.text, (result.source, result.text)
        assert calls == [COMMAND]


def test_the_record_is_a_subject_and_a_pronoun_stays_with_the_talk():
    for text in ("did anything crash today?", "has anything crashed recently?", "any crashes?"):
        assert not request_asked.names_nothing_of_its_own(text)
    for text in ("any errors?", "what failed?", "why did it crash?"):
        assert request_asked.names_nothing_of_its_own(text)
    assert "crashes" in next(kind.routes for kind in route_dispatch.KINDS if kind.name == "read")


@pytest.mark.parametrize("text", NEIGHBOURS)
def test_no_program_reading_for_another_subject(text):
    assert asked.local_route(text) != "crashes"


def test_a_program_counts_once_and_only_five_are_shown():
    from intergen.class_routes import crashes

    now = datetime(2026, 1, 7, 9, 30)
    rows = [crash(name, now - timedelta(minutes=i))
            for i, name in enumerate(("a", "b", "a", "c", "d", "e", "f"))]
    router = SimpleNamespace(_run_fixed_command=lambda *a, **k: json.dumps(rows[::-1]))
    text = crashes._tell(crashes._read(router), "", "today", now)
    assert "6 programs" in text and text.count("\n- ") == 5
    assert text.count("`a`") == 1 and "`f`" not in text
    assert [line.split("`")[1] for line in text.splitlines()[1:6]] == list("abcde")
    assert "09:30" in text and "09:28" not in text
    assert "`coredumpctl list`" in text.splitlines()[-1]


def test_period_boundaries_and_the_latest_older_entry():
    from intergen.class_routes import crashes

    now = datetime(2026, 1, 7, 12)
    rows = [(datetime(2026, 1, 7), "today", 11), (datetime(2026, 1, 6), "yesterday", 6),
            (datetime(2026, 1, 5), "monday", 11), (datetime(2026, 1, 4), "sunday", 11),
            (now - timedelta(days=7), "week", 11), (now - timedelta(days=7, seconds=1), "old", 11)]
    for period, names in [("today", ["today"]), ("yesterday", ["yesterday"]),
                          ("this week", ["today", "yesterday", "monday"]),
                          ("recently", ["today", "yesterday", "monday", "sunday", "week"])]:
        text = crashes._tell(rows, "", period, now)
        assert [r.split("`")[1] for r in text.splitlines() if r.startswith("- ")] == names
    text = crashes._tell([rows[0], *rows[2:]], "", "yesterday", now)
    assert "no crash on record yesterday" in text and "`monday`" in text and "`today`" not in text


def test_the_named_program_gets_its_own_latest_signal():
    from intergen.class_routes import crashes

    now = datetime(2026, 1, 7, 12)
    rows = [(now, "firefox-old", 11), (now - timedelta(hours=1), "Firefox", 6),
            (now - timedelta(days=20), "firefox", 11)]
    told = crashes._tell(rows, "firefox", "", now)
    assert "`Firefox`" in told and "11:00" in told and "SIGABRT" in told and "SIGSEGV" not in told
    assert "does not tell me the cause" in told
    assert "no crash for `editor` on record" in crashes._tell(rows, "editor", "", now)


@pytest.mark.parametrize("raw", [None, "", "truncated", "{}", "[{}]", '[{"time": 1, "exe": null, "sig": 11}]'])
def test_unreadable_is_not_an_empty_list(raw):
    from intergen.class_routes import crashes

    assert crashes._read(SimpleNamespace(_run_fixed_command=lambda *a, **k: raw)) is None


def test_an_empty_record_is_distinct_from_a_refusal():
    from intergen.class_routes import crashes

    def read(command, *, failures):
        assert command == COMMAND
        failures.append("[stderr]\nNo coredumps found.\n\n[exit code: 1]")
        return None

    assert crashes._read(SimpleNamespace(_run_fixed_command=read)) == []
    assert crashes._read(SimpleNamespace(_run_fixed_command=lambda *a, **k: "[]")) == []
