# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command a stopped turn started is stopped with it, and the reply says so.

Each case is one whole exchange: the person's request ("Run sleep 30"), the
run_command call it makes, the Stop (or the time limit) while the command
runs, while its service is being started, or before it is started, what the
command did after it, and the words the person reads. The call is dispatched
as the registry dispatches a tool (turn_wait.run(tool.execute, ...,
may_complete=True) inside turn_work.under_way), under a turn bound as the
desktop bus binds one.

Two links are stood in by real processes, so the boundary is the one in
production: the user manager's systemd-run client, which starts the command's
service as a process of its own, in a session of its own, that outlives the
client and shares its pipes (--wait --pipe); and the user manager's
systemctl, which tells a service to end by its process, as a stop job that
is not waited for does, and answers whether a service is running. The
service's process stands in for the command: while it runs it writes one line
every 20 ms, so what it did after the Stop is read from its own record.
Nothing contacts a real manager, and every other program is refused.

The control case has no Stop: the command runs to its end and its output is
what the person reads, which is what shows an absence in the other cases is
a measurement.
"""

import os
import signal
import stat
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from pathlib import Path

import pytest

from intergen import http_deadline, llm, tool_process, turn_wait, turn_work
from intergen.tests.tool_process_fixture import (
    install_lives_in, on_the_runs_own_bus, unit_search_path_is, write_fake_credentials)
from intergen.tools.run_command import RunCommandTool

REQUEST = "Run sleep 30"
CALL = {"command": "sleep 30", "timeout": 60}
STOPPED = "The command `%s` was stopped. It may have left partial output, and what it had already asked a service to do may still happen." % CALL["command"]
NOT_BEGUN = "The command `%s` was stopped before it started, so nothing ran." % CALL["command"]

SYSTEMD_RUN = """\
    import os, subprocess, sys
    d = os.environ["STANDIN_DIR"]
    argv = sys.argv[1:]
    unit = next(a.split("=", 1)[1] for a in argv if a.startswith("--unit="))
    with open(os.path.join(d, "systemd-run-calls"), "a") as f:
        f.write(unit + " " + " ".join(argv[argv.index("--") + 1:]) + "\\n")
    sys.stderr.write("Running as unit: %s\\n" % unit)
    sys.stderr.flush()
    # The service is a process of its own, in a session of its own, holding
    # the client's pipes: killing the client leaves it running, as the
    # manager's does. The client returns once the service has ended.
    child = subprocess.Popen([sys.executable, os.environ["STANDIN_UNIT"], unit],
                             start_new_session=True)
    with open(os.path.join(d, unit + ".pid.new"), "w") as f:
        f.write(str(child.pid))
    os.rename(os.path.join(d, unit + ".pid.new"), os.path.join(d, unit + ".pid"))
    code = child.wait()
    open(os.path.join(d, unit + ".ended"), "w").close()
    sys.exit(code if code >= 0 else 128 - code)
"""

UNIT = """\
    import os, sys, time
    d = os.environ["STANDIN_DIR"]
    unit = sys.argv[1]
    end = time.monotonic() + float(os.environ["STANDIN_RUN_SECONDS"])
    with open(os.path.join(d, unit + ".ticks"), "a", buffering=1) as f:
        while time.monotonic() < end:
            f.write("%.6f\\n" % time.monotonic())
            time.sleep(0.02)
    print("slept", flush=True)
"""

SYSTEMCTL = """\
    import os, signal, sys, time
    d = os.environ["STANDIN_DIR"]
    argv = sys.argv[1:]
    with open(os.path.join(d, "systemctl-calls"), "a") as f:
        f.write(" ".join(argv) + "\\n")
    verb, unit = argv[1], argv[-1] if argv[1] == "stop" else argv[2]
    pid_path = os.path.join(d, unit + ".pid")
    ended_path = os.path.join(d, unit + ".ended")
    started = os.path.exists(pid_path)
    if verb == "stop":
        if not started:
            sys.stderr.write("Failed to stop %s: Unit %s not loaded.\\n" % (unit, unit))
            sys.exit(5)
        if not os.path.exists(ended_path):
            try:
                os.killpg(int(open(pid_path).read()), signal.SIGTERM)
            except ProcessLookupError:
                pass
        sys.exit(0)
    if verb == "show":
        running = started and not os.path.exists(ended_path)
        print("LoadState=" + ("loaded" if running else "not-found"))
        print("ActiveState=" + ("active" if running else "inactive"))
        print("Result=success")
        print("ExecMainCode=0")
        print("ExecMainStatus=0")
    sys.exit(0)
"""


def _script(directory, name, body):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("#!%s\n" % sys.executable + textwrap.dedent(body))
    os.chmod(path, stat.S_IRWXU)
    return path


@pytest.fixture
def chain(monkeypatch):
    """The stand-ins, the install's home and the unit search path, all
    temporary; a run that starts any program but the stand-ins is refused."""
    top = tempfile.TemporaryDirectory(prefix="stoppedcmd-")
    marks = os.path.join(top.name, "marks")
    home = Path(top.name, "home")
    units = os.path.join(top.name, "units")
    bins = os.path.join(top.name, "bin")
    for path in (marks, home, units, bins):
        os.makedirs(path)
    write_fake_credentials(home)
    systemd_run = _script(bins, "systemd-run", SYSTEMD_RUN)
    # The manager's client is started with a stated environment (the reads of
    # a service's state hand it one), so where it keeps its record is written
    # into it rather than handed to it.
    systemctl = _script(bins, "systemctl",
                        SYSTEMCTL.replace('os.environ["STANDIN_DIR"]', repr(marks)))
    unit = _script(bins, "unit", UNIT)
    monkeypatch.setenv("STANDIN_DIR", marks)
    monkeypatch.setenv("STANDIN_UNIT", unit)
    monkeypatch.setenv("STANDIN_RUN_SECONDS", "8")
    monkeypatch.delenv("PKEXEC_UID", raising=False)
    monkeypatch.setattr(tool_process, "SYSTEMD_RUN", systemd_run)
    monkeypatch.setattr(tool_process, "SYSTEMCTL", systemctl)
    # The manager's sockets the service is denied are this test's own, so the
    # launch names no socket of the person's manager or session bus.
    runtime = Path(top.name, "run")
    monkeypatch.setattr(tool_process, "manager_socket_paths",
                        lambda: (runtime / "bus", runtime / "systemd" / "private"))
    # The command's written environment hands it the run's own session bus in
    # place of the account's, as a cell that runs the launcher's program does.
    real_environment = tool_process.tool_environment
    monkeypatch.setattr(tool_process, "tool_environment",
                        lambda: on_the_runs_own_bus(real_environment()))
    # The execution policy's first load belongs to the turn's owner, before any
    # action starts (as the registry loads it), so it is loaded here, before
    # the stand-ins are the only programs a run may start.
    from intergen.tools.write_file import _never_list_untrusted
    _never_list_untrusted()
    stand_ins = {systemd_run, systemctl}
    real_run = subprocess.run
    hooks = {}

    def stand_ins_only(argv, *args, **kwargs):
        program = argv[0] if isinstance(argv, (list, tuple)) else argv
        if program not in stand_ins:
            raise AssertionError("this test starts only its stand-ins, not %r" % (argv,))
        if program == systemd_run and "before the client" in hooks:
            hooks.pop("before the client")()
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", stand_ins_only)
    with install_lives_in(home), unit_search_path_is(units):
        yield {"marks": marks, "hooks": hooks}
        # A service a case left running is ended by its process, never left,
        # and the worker still waiting on it ends while the stand-ins answer:
        # a late worker never reaches a real manager.
        for name in os.listdir(marks):
            if name.endswith(".pid"):
                try:
                    os.killpg(int(open(os.path.join(marks, name)).read()), signal.SIGKILL)
                except (OSError, ValueError):
                    pass
        assert _wait_for(lambda: turn_wait.worker_counts()["active"] == 0, 15), \
            "a worker was still running when the stand-ins were taken away"
    top.cleanup()


def _lines(path):
    try:
        return open(path).read().splitlines()
    except FileNotFoundError:
        return []


def _wait_for(predicate, seconds):
    end = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() > end:
            return False
        time.sleep(0.01)
    return True


def _exchange(chain, *, ending, at="while the command runs"):
    """Serve the call under a bound turn and end it with `ending` (None for
    no ending) at the point `at` names; return what the person read and what
    the command did."""
    marks = chain["marks"]
    tool = RunCommandTool()
    stop = llm.TurnStop()
    work = turn_work.TurnWork()
    work.configure_waits(stop, turn_work.TurnBudget(work, 300))
    seen = {}
    ended_at = []

    def end_turn():
        ended_at.append(time.monotonic())
        stop.cancel(ending)

    if at == "before the service is started":
        # Inside the action, before its service is asked for: the turn's
        # owner sees the stop at its next poll.
        real_launch = tool_process.launch_argv

        def launch(*args, **kwargs):
            argv = real_launch(*args, **kwargs)
            end_turn()
            assert _wait_for(lambda: http_deadline.current_action().stopped(), 2)
            return argv

        chain["hooks"]["launch"] = launch
    elif at == "while the service is being started":
        # Inside the action, as its client is about to ask the manager for
        # the service: the client goes on once the turn's owner has asked the
        # manager to stop it (or after two seconds, when it never does).
        def before_the_client():
            end_turn()
            _wait_for(lambda: any(" stop " in " %s " % line
                                  for line in _lines(os.path.join(marks, "systemctl-calls"))), 2)

        chain["hooks"]["before the client"] = before_the_client

    def owner():
        turn_work.bind(work)
        llm.bind_turn_stop(stop)
        try:
            with turn_work.under_way("run_command", tool.run_bound_s(CALL)):
                result = turn_wait.run(tool.execute, dict(CALL),
                                       label="run_command", may_complete=True)
            seen["words"] = result.content
            seen["success"] = result.success
        except turn_wait.WaitEnded as ended:
            # As the route and the desktop bus deliver it, and as the panel
            # delivers it (the turn's wait text, else the stop's own words).
            seen["words"] = turn_wait.reply_words(ended, stop.text)
            seen["panel_words"] = work.wait_text or stop.text
        seen["reply_at"] = time.monotonic()
        seen["ended_by_the_reply"] = sorted(
            name for name in os.listdir(marks) if name.endswith(".ended"))

    launch = chain["hooks"].pop("launch", None)
    serving = threading.Thread(target=owner, daemon=True)
    if launch is not None:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(tool_process, "launch_argv", launch)
            serving.start()
            serving.join(30)
    else:
        serving.start()
        if ending is not None and at == "while the command runs":
            assert _wait_for(lambda: any(len(_lines(os.path.join(marks, name))) >= 3
                                         for name in os.listdir(marks)
                                         if name.endswith(".ticks")), 10), \
                "the command never ran"
            end_turn()
        serving.join(30)
    assert not serving.is_alive(), "no reply was given"
    time.sleep(0.5)
    ticks = [float(t) for name in os.listdir(marks) if name.endswith(".ticks")
             for t in _lines(os.path.join(marks, name))]
    units = [line.split(" ")[0] for line in _lines(os.path.join(marks, "systemd-run-calls"))]
    stops = [line for line in _lines(os.path.join(marks, "systemctl-calls"))
             if line.split(" ")[1:2] == ["stop"]]
    record = {"request": REQUEST, "call": CALL, "ending": ending, "at": at,
              "words": seen.get("words"), "panel_words": seen.get("panel_words"),
              "services started": units, "stops asked": stops,
              "ticks after the stop": len([t for t in ticks if ended_at and t > ended_at[0]])}
    return seen, ended_at[0] if ended_at else None, ticks, units, stops, record


def test_the_control_runs_the_command_to_its_end_when_no_stop_comes(chain, monkeypatch):
    monkeypatch.setenv("STANDIN_RUN_SECONDS", "0.3")
    seen, _stop_at, ticks, units, stops, record = _exchange(chain, ending=None)
    assert seen.get("success") is True, record
    assert "slept" in seen["words"], record
    assert len(units) == 1 and ticks and not stops, record


@pytest.mark.parametrize("ending,opening", [
    ("stopped-by-user", "Stopped at your request."),
    ("timeout", "This request reached its time limit."),
], ids=["stop-while-the-command-runs", "time-limit-while-the-command-runs"])
def test_a_command_running_at_the_stop_is_stopped_before_the_reply(chain, ending, opening):
    seen, stop_at, ticks, units, stops, record = _exchange(chain, ending=ending)
    words = seen.get("words") or ""
    figures = {
        "services started": len(units),
        "ticks after the reply": len([t for t in ticks if t > seen["reply_at"]]),
        "service ended by the reply": bool(seen["ended_by_the_reply"]),
        "the manager was asked to stop it": any(units[0] in line for line in stops) if units else False,
        "words open with the ending": words.startswith(opening),
        "words say it was stopped": STOPPED in words,
        "words say it may still complete": "may still complete" in words,
        "panel words say it was stopped": STOPPED in (seen.get("panel_words") or ""),
        "workers left running": turn_wait.worker_counts()["active"],
    }
    assert figures == {
        "services started": 1,
        "ticks after the reply": 0,
        "service ended by the reply": True,
        "the manager was asked to stop it": True,
        "words open with the ending": True,
        "words say it was stopped": True,
        "words say it may still complete": False,
        "panel words say it was stopped": True,
        "workers left running": 0,
    }, record


def test_a_stop_while_the_service_is_being_started_stops_it_once_it_exists(chain):
    seen, stop_at, ticks, units, stops, record = _exchange(
        chain, ending="stopped-by-user", at="while the service is being started")
    words = seen.get("words") or ""
    figures = {
        "ticks after the reply": len([t for t in ticks if t > seen["reply_at"]]),
        "service ended by the reply": bool(seen["ended_by_the_reply"]) or not units,
        "words say it was stopped": STOPPED in words,
        "words say it may still complete": "may still complete" in words,
    }
    assert figures == {
        "ticks after the reply": 0,
        "service ended by the reply": True,
        "words say it was stopped": True,
        "words say it may still complete": False,
    }, record


def test_a_stop_before_the_service_is_started_starts_nothing(chain):
    seen, stop_at, ticks, units, stops, record = _exchange(
        chain, ending="stopped-by-user", at="before the service is started")
    words = seen.get("words") or ""
    figures = {
        "services started": len(units),
        "ticks": len(ticks),
        "words say it was stopped before it started": NOT_BEGUN in words,
        "words say it may still complete": "may still complete" in words,
    }
    assert figures == {
        "services started": 0,
        "ticks": 0,
        "words say it was stopped before it started": True,
        "words say it may still complete": False,
    }, record


def test_a_long_command_is_named_by_its_beginning():
    from intergen.tools import run_command
    assert run_command.as_named("sleep 30") == "`sleep 30`"
    long = "grep -r " + "a" * 200
    assert run_command.as_named(long) == "`" + long[:79] + "\u2026`"
