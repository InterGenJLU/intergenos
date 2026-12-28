# SPDX-License-Identifier: GPL-3.0-or-later
"""What crosses the restore helper's pipes and reaches the person waiting."""

import io
from types import SimpleNamespace

import pytest

from pkm import pretxn, progress
from pkm.output import Reporter


POINT = "0000000007-ab12cd34ef56"
SAVED = f"chronicle: restore point {POINT} captured for upgrade"


def _capture(tmp_path, body, *, stream=None, verb="upgrade"):
    directory = tmp_path / "handlers"
    directory.mkdir()
    handler = directory / "capture"
    handler.write_text(
        "#!/usr/bin/python3 -I\nimport os, sys, time, json\n"
        "def say(s): print(s, file=sys.stderr, flush=True)\n" + body)
    handler.chmod(0o700)
    db = SimpleNamespace(root=tmp_path, get_installed=lambda name: True,
                         get_files=lambda name: ({"path": f"file-{n}"} for n in range(3000)))
    return pretxn.run_pre_transaction_hook(
        db, verb, ["app"], "before replacement", handler_dir=directory,
        reporter=Reporter(stream=stream) if stream is not None else None)


@pytest.mark.parametrize("verb", ["install", "remove", "upgrade"])
def test_fast_capture_is_one_confirmed_line(tmp_path, capsys, verb):
    result = _capture(tmp_path, f"""
assert json.load(sys.stdin)['verb'] == {verb!r}
say('chronicle: progress 1 2')
say('chronicle: restore point {POINT} captured for {verb}')
""", verb=verb)
    assert result.restore_points == (POINT,)
    out, err = capsys.readouterr()
    assert len(out.splitlines()) == 1
    assert "Restore point saved" in out and POINT in out and not err


@pytest.mark.parametrize("counts", [True, False])
def test_slow_capture_reports_while_the_helper_is_alive(tmp_path, monkeypatch, counts):
    monkeypatch.setattr(progress, "HEARTBEAT_AFTER", 0.05)
    monkeypatch.setattr(progress, "HEARTBEAT_EVERY", 0.05)
    seen = tmp_path / "seen"

    class Screen(io.StringIO):
        def write(self, text):
            if ("60,000 of 200,000 files" if counts else " s") in text:
                seen.touch()
            return super().write(text)

    screen = Screen()
    result = _capture(tmp_path, f"""
sys.stdout.write('a' * 200000)
sys.stdout.flush()
say('b' * 200000)
assert len(json.load(sys.stdin)['paths']) == 3000
if {counts}:
    os.write(2, b'chronicle: progr')
    time.sleep(.01)
    say('ess 60000 200000')
for attempt in range(150):
    if os.path.exists({str(seen)!r}):
        break
    time.sleep(.01)
else:
    sys.exit(1)
say({SAVED!r})
""", stream=screen)
    text = screen.getvalue()
    assert seen.exists() and result.restore_points == (POINT,)
    assert text.index("Saving a restore point") < text.index(" s") < text.index(POINT)
    assert ("60,000 of 200,000 files" in text) == counts
    assert "aaaa" not in text and "bbbb" not in text and "\r" not in text


def test_terminal_refresh_and_raw_trace_are_separate(tmp_path, monkeypatch):
    class Terminal(io.StringIO):
        def isatty(self):
            return True

    events = []
    monkeypatch.setattr(pretxn._trace, "is_verbose", lambda: True)
    monkeypatch.setattr(pretxn._trace, "trace_event",
                        lambda event, **row: events.append((event, row)))
    monkeypatch.setattr(progress, "HEARTBEAT_AFTER", .03)
    monkeypatch.setattr(progress, "HEARTBEAT_EVERY", .03)
    screen = Terminal()
    result = _capture(tmp_path, f"""
json.load(sys.stdin)
print('private diagnostic')
say('chronicle: progress 120000 200000')
time.sleep(.16)
say({SAVED!r})
""", stream=screen)
    assert result.restore_points == (POINT,)
    text = screen.getvalue()
    assert text.count("\n") == 1 and text.count("\r") >= 3
    assert "120,000 of 200,000 files" in text and "private diagnostic" not in text
    assert all(len(line) < 80 for line in text.split("\r"))
    trace = dict(events)
    assert trace["subprocess_end"]["stdout"] == "private diagnostic\n"
    assert SAVED in trace["subprocess_end"]["stderr"]
    assert trace["subprocess_start"]["stdin_bytes"] > 65536


def test_a_working_helper_can_outlast_the_silence_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(pretxn, "PRETXN_TIMEOUT", .4)
    result = _capture(tmp_path, f"""
json.load(sys.stdin)
for n in range(5):
    say(f'chronicle: progress {{n}} 5')
    time.sleep(.13)
say({SAVED!r})
""")
    assert result.restore_points == (POINT,)


def test_timeout_ends_the_group_and_only_real_progress_counts(monkeypatch, tmp_path):
    import time
    monkeypatch.setattr(pretxn, "PRETXN_TIMEOUT", .35)
    late = tmp_path / "still-running"
    result = _capture(tmp_path, f"""
json.load(sys.stdin)
if not os.fork():
    time.sleep(.6)
    open({str(late)!r}, 'w').close()
    os._exit(0)
say({SAVED!r})
for n in range(9):
    say('chronicle: progress 9 1')
    time.sleep(.1)
""")
    time.sleep(.45)
    assert result.failures and not result.restore_points
    assert not late.exists()


@pytest.mark.parametrize("body,reason", [
    ("say('chronicle: restore point NOT captured: No space left on device'); sys.exit(1)",
     "not enough space"),
    ("say('chronicle: restore point NOT captured: Permission denied'); sys.exit(1)",
     "permission"),
    ("say('chronicle: restore point ? captured for upgrade')", "no confirmation"),
    ("say('chronicle: restore point 7-abcd captured for install')", "no confirmation"),
    ("time.sleep(2)", "stopped responding"),
])
def test_one_plain_failure_without_an_invented_cause(tmp_path, monkeypatch, capsys,
                                                    body, reason):
    monkeypatch.setattr(pretxn, "PRETXN_TIMEOUT", .3)
    result = _capture(tmp_path, "json.load(sys.stdin)\n" + body)
    out, err = capsys.readouterr()
    assert not result.restore_points and not out
    message = " ".join(err.split())
    assert message.count("restore point") == 1
    assert reason in message and "upgrade will continue without one" in message
    assert "engine" not in message and "handler" not in message and "exit " not in message


def test_two_helpers_cannot_contradict_a_confirmed_point(tmp_path, capsys):
    handlers = tmp_path / "helpers"
    handlers.mkdir()
    for name, body in (("first", "exit 1"), ("second", f"echo '{SAVED}' >&2")):
        path = handlers / name
        path.write_text("#!/bin/sh\ncat >/dev/null\n" + body + "\n")
        path.chmod(0o700)
    result = pretxn.run_pre_transaction_hook(
        SimpleNamespace(root=tmp_path), "upgrade", [], "test", handler_dir=handlers)
    out, err = capsys.readouterr()
    assert POINT in out and result.failures == ["first"]
    assert "failed" in err and "without" not in err and "NOT captured" not in err
