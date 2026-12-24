"""How this machine went off the last time, and the errors of that run: read
from the record of the starts and from the journal, and told by the route
earlier_run."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from types import SimpleNamespace

import pytest

from intergen import route_dispatch
from intergen.class_routes import earlier_run
from intergen.readings import starts

# The reader itself: the fixture below stands in for it.
read_starts = starts.read
# A record as utmpdump writes one: a start, a shutdown, two starts, a shutdown
# and a start. The run of December 1 has no shutdown behind it.
RECORD = "".join(f"[{kind}] [00000] [~~  ] [{name}] [~           ] [6.18.51-igos-11     ] [0.0.0.0        ] [{at},000000+00:00]\n" for kind, name, at in (
    (2, "reboot  ", "2026-11-16T14:45:34"), (1, "shutdown", "2026-11-30T19:41:07"), (2, "reboot  ", "2026-12-01T09:10:00"),
    (2, "reboot  ", "2026-12-06T21:13:49"), (1, "shutdown", "2026-12-14T03:56:28"), (2, "reboot  ", "2026-12-16T10:24:39")))


def _record(tmp_path, text):  # noqa: ANN001, ANN202
    """A root whose record of the starts holds ``text``, made by utmpdump."""
    (tmp_path / "var/log").mkdir(parents=True, exist_ok=True)
    made = subprocess.run(["/usr/bin/utmpdump", "-r"], input=text.encode(), capture_output=True, env={"PATH": "/usr/bin", "TZ": "UTC"}, check=True)
    (tmp_path / "var/log/wtmp").write_bytes(made.stdout)
    return tmp_path


@pytest.mark.skipif(not shutil.which("utmpdump") or not shutil.which("last"), reason="util-linux's utmpdump and last make and read the record")
def test_the_starts_and_the_shutdowns_are_read_the_newest_first(tmp_path):
    read = read_starts(_record(tmp_path, RECORD))
    assert (read["status"], read["errors"]) == ("ok", [])
    assert [(row["kind"], row["at"]) for row in read["readings"]] == [
        ("start", "2026-12-16T10:24:39+00:00"), ("shutdown", "2026-12-14T03:56:28+00:00"), ("start", "2026-12-06T21:13:49+00:00"),
        ("start", "2026-12-01T09:10:00+00:00"), ("shutdown", "2026-11-30T19:41:07+00:00"), ("start", "2026-11-16T14:45:34+00:00")]
    assert read_starts(_record(tmp_path, ""))["readings"] == []


def test_a_record_that_is_not_there_and_one_that_was_not_read(monkeypatch, tmp_path):
    assert read_starts(tmp_path) == {"status": "not present", "readings": [], "errors": []}
    (tmp_path / "var/log").mkdir(parents=True)
    (tmp_path / "var/log/wtmp").mkdir()
    assert read_starts(tmp_path)["status"] == "unavailable"
    (tmp_path / "var/log/wtmp").rmdir()
    (tmp_path / "var/log/wtmp").write_bytes(b"")
    monkeypatch.setattr(starts.subprocess, "run", lambda argv, **_fields: subprocess.CompletedProcess(argv, 1, "", "no"))
    assert read_starts(tmp_path)["status"] == "unavailable"


# ------------------------------------------------------------ the route's words

IN_ORDER = [("start", "2026-12-16T10:24:39"), ("shutdown", "2026-12-14T03:56:28"), ("start", "2026-12-06T21:13:49")]
NOT_IN_ORDER = [("start", "2026-12-16T10:24:39"), ("start", "2026-12-06T21:13:49"), ("shutdown", "2026-12-06T19:41:07"),
                ("start", "2026-11-16T14:45:34")]
BOOTS = [{"index": -1, "boot_id": "a", "first_entry": 1796591629000000, "last_entry": 1797220588000000},
         {"index": 0, "boot_id": "b", "first_entry": 1797416679000000, "last_entry": 1798122279000000}]
LOG = ("2026-12-14T03:50:01+00:00 host kernel: Out of memory: Killed process 4242 (blender)\n"
       "2026-12-14T03:49:58+00:00 host systemd-coredump[9]: Process 12 (python3) of user 1000 dumped core.\n")


@pytest.fixture(autouse=True)
def here(monkeypatch):  # noqa: ANN001, ANN201
    """The record and the journal of this machine, constructed."""
    held = SimpleNamespace(rows=IN_ORDER, status="ok", boots=BOOTS, log=LOG, ran=[])
    monkeypatch.setattr(earlier_run.starts, "read", lambda _root: {"status": held.status, "errors": [], "readings": [
        {"kind": kind, "at": f"{at}+00:00"} for kind, at in held.rows]})
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield held
    monkeypatch.undo()
    time.tzset()


def _tell(typed, here, forbids=False):  # noqa: ANN001, ANN202
    def run(command, failures=None):  # noqa: ANN001, ANN202, ARG001
        here.ran.append(command)
        return (json.dumps(here.boots) + "\n" if here.boots is not None else None) if "--list-boots" in command else here.log
    router = SimpleNamespace(_turn_forbids_tools=forbids, _run_fixed_command=run,
                             _direct_answer_result=lambda _typed, text, *_named, **_fields: text)
    return earlier_run.answer(router, SimpleNamespace(user_input=typed, t0=0.0), typed)


SHUT_DOWN = ("The last time this machine went off it was shut down in order, on December 14 at 03:56. It was started again on December 16 "
             "at 10:24 and has run since.")
CUT_OFF = ("The last time this machine went off it was not shut down in order: it crashed, lost its power or was switched off by force. "
           "That run began on December 6 at 21:13, and this one on December 16 at 10:24.")


@pytest.mark.parametrize("typed", [
    "did my computer shut down properly last time", "was the last shutdown clean", "When did my computer last restart?",
    "did my computer restart last night", "was my laptop shut down cleanly the last time?", "when was the last reboot"])
def test_how_the_last_run_ended_is_told_by_the_record(here, typed):
    assert _tell(typed, here) == SHUT_DOWN + " Ask me for the errors of the last run to see what its log holds."
    here.rows = NOT_IN_ORDER
    assert _tell(typed, here) == CUT_OFF + " Ask me for the errors of the last run to see what its log holds."
    assert here.ran == []


@pytest.mark.parametrize("typed", [
    "why did my computer crash", "what went wrong at the last boot", "show me the errors of the last boot", "why did my computer restart",
    "did my computer crash last night", "what crashed last time", "why did my laptop freeze", "what errors were there at the last boot",
    "why did it crash", "why does my computer keep crashing?", "Why did my PC shut off by itself?", "has my computer crashed",
    "what are the errors of the last run", "my computer froze, what happened?"])
def test_why_it_went_off_is_told_with_the_errors_of_that_run(here, typed):
    errors = ("\nThe last 2 errors of that run in this machine's log, the newest first:\n"
              "- Dec 14, 03:50, `kernel`: `Out of memory: Killed process 4242 (blender)`\n"
              "- Dec 14, 03:49, `systemd-coredump`: `Process 12 (python3) of user 1000 dumped core.`\n"
              "Ask me for the recent errors to see those since then.")
    assert _tell(typed, here) == SHUT_DOWN + errors
    assert here.ran == ["journalctl --list-boots -o json -n 2 --no-pager", "journalctl -p err -n 30 -r --no-pager -o short-iso -b -1"]
    here.rows = NOT_IN_ORDER
    assert _tell(typed, here) == CUT_OFF + " Its log ends on December 14 at 03:56." + errors


def test_a_log_that_holds_no_error_or_nothing_of_that_run_is_told_as_that(here):
    typed = "why did my computer crash"
    here.log = "-- No entries --\n"
    assert _tell(typed, here) == SHUT_DOWN + ("\nI found no error of that run in the part of this machine's log that you can read.\n"
                                              "Ask me for the recent errors to see those since then.")
    here.boots, here.ran = BOOTS[1:], []
    assert _tell(typed, here) == SHUT_DOWN + (" This machine's log goes back to December 16 at 10:24 and holds nothing of that run. "
                                              "Ask me for the recent errors to see those since then.")
    assert len(here.ran) == 1
    here.boots = None
    assert _tell(typed, here) == SHUT_DOWN + " Its log was not read."


def test_more_than_one_run_that_was_cut_off_is_counted(here):
    here.rows = [("start", "2026-12-16T10:24:39"), ("start", "2026-12-06T21:13:49"), ("start", "2026-12-05T21:13:49"),
                 ("shutdown", "2026-12-04T19:41:07"), ("start", "2026-11-16T14:45:34")]
    assert "2 of the 3 runs before this one on record ended so." in _tell("why does my computer keep crashing", here)


def test_a_record_that_says_nothing_of_a_run_before(here):
    here.rows = IN_ORDER[:1]
    assert _tell("why did my computer crash", here) == (
        "This machine's record of its starts holds only this one, of December 16 at 10:24: how a run before it ended is not known.")
    for here.rows in ([], IN_ORDER[1:]):  # an empty record, and one that this start does not stand in
        assert _tell("why did my computer crash", here) is None
    here.rows, here.status = IN_ORDER, "unavailable"
    assert _tell("why did my computer crash", here) is None


@pytest.mark.parametrize("typed", [
    "restart my computer", "reboot", "shut down", "please restart the machine", "turn off my laptop", "shut down my computer now",
    "how do I restart my computer", "why did firefox crash", "did the server crash", "why did you crash", "what crashed", "is it safe to reboot",
    "why won't my computer shut down", "when should I restart my computer", "do I need to restart my computer", "will my computer crash",
    "what is a crash", "did my package installation crash", "why did my internet go off", "schedule a reboot", "can I shut down my computer now",
    "why did my screen turn off", "are there any recent errors", "did my computer crash because of the update"])
def test_an_act_and_what_no_record_holds_goes_on(here, typed):
    assert _tell(typed, here) is None


def test_a_request_that_forbids_commands_is_told_that_none_ran(here):
    assert _tell("why did my computer crash, without running any commands", here, forbids=True).startswith("As you asked, I ran nothing")
    assert here.ran == []


def test_the_route_stands_in_the_row_of_the_kind_read():
    assert "earlier_run" in route_dispatch.kind_named("read").routes
