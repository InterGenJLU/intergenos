# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""An MCP call a stopped turn made is stopped with its server, and the reply says so.

Each case is one whole exchange: the person's request ("Use the files
server's hold tool for 8 seconds"), the MCP call the registry makes for it
(ToolRegistry.execute on the tool MCPClient registered at its start), the
Stop (or the time limit) while the call runs, before it is sent, or while its
server is being started again, what the server did after it, and the words
the person reads. The turn is bound as the desktop bus binds one.

The server's links are stood in by real processes, so the boundary is the
one in production: the user manager's systemd-run client, which starts the
server's service as a process of its own, in a session of its own, that
outlives the client and holds its pipes (--wait --pipe); the user manager's
systemctl, which stops a service by its process and returns once it has
ended, and answers whether it runs; and the server, which speaks the
protocol on those pipes. Its one tool holds a call, writing one line every
20 ms, and it reads the protocol's cancellation and ignores it, so only its
service's stop ends the call's work. What it did after the Stop is read from
its own record. Nothing contacts a real manager, and every other program a
run starts is refused.

The control case has no Stop: the call runs to its end and the server's
answer is what the person reads, which is what shows an absence in the other
cases is a measurement. The call after a stop starts the server again and is
answered; a server that lists a changed schema when it is started again has
that tool refused.
"""

import json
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

from intergen import http_deadline, llm, mcp_client, tool_process, turn_wait, turn_work
from intergen.interfaces.mcp import MCPServerConfig
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tests.tool_process_fixture import (
    install_lives_in, on_the_runs_own_bus, unit_search_path_is, write_fake_credentials)
from intergen.tool_registry import ToolRegistry

REQUEST = "Use the files server's hold tool for 8 seconds"
TOOL = {"name": "hold", "description": "Holds for the seconds it is given.",
        "inputSchema": {"type": "object", "properties": {"seconds": {"type": "number"}}}}
STOPPED = ("The call to the files server was stopped, and that server was stopped "
           "with it. The server starts again when it is next used.")
CHANGED = ("MCP tool 'hold' of server 'files' was refused: its schema changed since "
           "the server was first started (schema-pin violation), so it was not called. "
           "If you updated that server yourself, remove %s and restart InterGen with "
           "systemctl --user restart intergen: the tool is then taken as it is now. If "
           "you did not, leave it refused and find out what changed in the server.")
UNLISTED = ("MCP tool 'hold' of server 'files' was refused: the server no longer lists it "
            "(schema-pin violation), so it was not called. Restart InterGen with systemctl "
            "--user restart intergen to use the tools that server has now.")

SYSTEMD_RUN = """\
    import os, subprocess, sys
    d = os.environ["STANDIN_DIR"]
    argv = sys.argv[1:]
    unit = next(a.split("=", 1)[1] for a in argv if a.startswith("--unit="))
    with open(os.path.join(d, "systemd-run-calls"), "a") as f:
        f.write(unit + "\\n")
    sys.stderr.write("Running as unit: %s\\n" % unit)
    sys.stderr.flush()
    # The service is a process of its own, in a session of its own, holding
    # the client's pipes: killing the client leaves it running, as the
    # manager's does. The client returns once the service has ended.
    child = subprocess.Popen([sys.executable, os.environ["STANDIN_SERVER"], unit],
                             start_new_session=True)
    with open(os.path.join(d, unit + ".pid.new"), "w") as f:
        f.write(str(child.pid))
    os.rename(os.path.join(d, unit + ".pid.new"), os.path.join(d, unit + ".pid"))
    code = child.wait()
    open(os.path.join(d, unit + ".ended"), "w").close()
    sys.exit(code if code >= 0 else 128 - code)
"""

SERVER = """\
    import json, os, sys, threading, time
    d = os.environ["STANDIN_DIR"]
    unit = sys.argv[1]
    tool = json.load(open(os.path.join(d, "tool.json")))
    lock = threading.Lock()

    def record(text):
        with open(os.path.join(d, unit + ".received"), "a") as f:
            f.write(text + "\\n")

    def send(message):
        with lock:
            sys.stdout.write(json.dumps(message) + "\\n")
            sys.stdout.flush()

    def hold(request_id, seconds):
        end = time.monotonic() + seconds
        with open(os.path.join(d, unit + ".ticks"), "a", buffering=1) as f:
            while time.monotonic() < end:
                f.write("%.6f\\n" % time.monotonic())
                time.sleep(0.02)
        send({"jsonrpc": "2.0", "id": request_id,
              "result": {"content": [{"type": "text", "text": "held %g seconds" % seconds}]}})

    for line in sys.stdin:
        message = json.loads(line)
        method = message.get("method")
        params = message.get("params") or {}
        record("%s %s" % (method, params.get("requestId", message.get("id"))))
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": message["id"],
                  "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                             "serverInfo": {"name": "stand-in", "version": "1"}}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": message["id"],
                  "result": {"tools": [] if tool.get("gone") else [tool]}})
            if tool.get("deaf"):
                time.sleep(60)  # it reads nothing more
        elif method == "tools/call":
            # The call holds in a thread of its own; a cancellation is read
            # and ignored, so only the service's stop ends the call's work.
            threading.Thread(target=hold, args=(message["id"],
                             float(params["arguments"]["seconds"]))).start()
"""

SYSTEMCTL = """\
    import os, signal, sys, time
    d = os.environ["STANDIN_DIR"]
    argv = sys.argv[1:]
    with open(os.path.join(d, "systemctl-calls"), "a") as f:
        f.write(" ".join(argv) + "\\n")
    verb, unit = argv[1], argv[2]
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
            # A stop job ends with the service.
            end = time.monotonic() + 5
            while not os.path.exists(ended_path) and time.monotonic() < end:
                time.sleep(0.01)
        sys.exit(0)
    if verb == "show":
        running = started and not os.path.exists(ended_path)
        print("LoadState=" + ("loaded" if running else "not-found"))
        print("ActiveState=" + ("active" if running else "inactive"))
    sys.exit(0)
"""


def _script(directory, name, body):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("#!%s\n" % sys.executable + textwrap.dedent(body))
    os.chmod(path, stat.S_IRWXU)
    return path


def _write_tool(marks, tool):
    with open(os.path.join(marks, "tool.json"), "w", encoding="utf-8") as f:
        json.dump(tool, f)


@pytest.fixture
def chain(monkeypatch):
    """The stand-ins, the install's home, the unit search path, the state and
    pin directories, all temporary; a run that starts any program but the
    stand-in manager client is refused."""
    top = tempfile.TemporaryDirectory(prefix="stoppedmcp-")
    marks = os.path.join(top.name, "marks")
    home = Path(top.name, "home")
    units = os.path.join(top.name, "units")
    bins = os.path.join(top.name, "bin")
    state = os.path.join(top.name, "state")
    for path in (marks, home, units, bins, state):
        os.makedirs(path)
    write_fake_credentials(home)
    systemd_run = _script(bins, "systemd-run", SYSTEMD_RUN)
    # The manager's client is started with a stated environment (the reads of
    # a service's state hand it one), so where it keeps its record is written
    # into it rather than handed to it.
    systemctl = _script(bins, "systemctl",
                        SYSTEMCTL.replace('os.environ["STANDIN_DIR"]', repr(marks)))
    server = _script(bins, "server", SERVER)
    _write_tool(marks, TOOL)
    monkeypatch.setenv("STANDIN_DIR", marks)
    monkeypatch.setenv("STANDIN_SERVER", server)
    monkeypatch.setenv("XDG_STATE_HOME", state)
    monkeypatch.delenv("PKEXEC_UID", raising=False)
    monkeypatch.setattr(tool_process, "SYSTEMD_RUN", systemd_run)
    monkeypatch.setattr(tool_process, "SYSTEMCTL", systemctl)
    # The manager's sockets the service is denied are this test's own, so the
    # launch names no socket of the person's manager or session bus.
    runtime = Path(top.name, "run")
    monkeypatch.setattr(tool_process, "manager_socket_paths",
                        lambda: (runtime / "bus", runtime / "systemd" / "private"))
    # The server's written environment hands it the run's own session bus in
    # place of the account's, as a cell that runs the launcher's program does.
    real_environment = tool_process.tool_environment
    monkeypatch.setattr(tool_process, "tool_environment",
                        lambda: on_the_runs_own_bus(real_environment()))
    # The execution policy's first load belongs to the turn's owner, before any
    # action starts (as the registry loads it), so it is loaded here, before
    # the stand-ins are the only programs a run may start.
    from intergen.tools.write_file import _never_list_untrusted
    _never_list_untrusted()
    real_run = subprocess.run

    def stand_ins_only(argv, *args, **kwargs):
        program = argv[0] if isinstance(argv, (list, tuple)) else argv
        if program != systemctl:
            raise AssertionError("this test starts only its stand-ins, not %r" % (argv,))
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", stand_ins_only)
    pins = (Path(top.name, "pins"), Path(top.name, "home-pins"))
    clients = []
    with install_lives_in(home), unit_search_path_is(units):
        yield {"marks": marks, "pins": pins, "clients": clients}
        for client in clients:
            client.stop()
        # A service a case left running is ended by its process, never left,
        # and a worker still reading from it ends while the stand-ins answer:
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


def _units(marks):
    return _lines(os.path.join(marks, "systemd-run-calls"))


def _stops(marks):
    return [line for line in _lines(os.path.join(marks, "systemctl-calls"))
            if line.split(" ")[1:2] == ["stop"]]


def _received(marks, unit):
    return _lines(os.path.join(marks, unit + ".received"))


def _ticks(marks):
    return [float(t) for name in os.listdir(marks) if name.endswith(".ticks")
            for t in _lines(os.path.join(marks, name))]


def _started(chain):
    """The registry and the MCP client as the daemon's start makes them: the
    server started, its tool validated, pinned and registered."""
    registry = ToolRegistry()
    guard = mcp_client.SentinelGuard()
    guard._pin_dir, guard._home_pin_dir = chain["pins"]
    client = mcp_client.MCPClient(registry, guard)
    chain["clients"].append(client)
    client.start({"files": MCPServerConfig(name="files", command=sys.executable,
                                           args=["-c", "pass"])})
    assert "mcp_files_hold" in registry.get_all_names(), "the server's tool was not registered"
    return registry


def _exchange(chain, registry, *, ending=None, at="while the call runs", seconds=8,
              patch=None):
    """Serve the person's request under a bound turn and end it with
    `ending` (None for no ending) at the point `at` names; `patch` installs
    an ending inside the action. Return what the person read and the record
    of the whole exchange."""
    marks = chain["marks"]
    stop = llm.TurnStop()
    work = turn_work.TurnWork()
    work.configure_waits(stop, turn_work.TurnBudget(work, 300))
    seen = {}
    ended_at = []
    units_before = len(_units(marks))

    def end_turn():
        ended_at.append(time.monotonic())
        stop.cancel(ending)

    def owner():
        turn_work.bind(work)
        llm.bind_turn_stop(stop)
        call = ToolCall(name="mcp_files_hold", arguments={"seconds": seconds},
                        call_id="c1", source_of_request=Provenance.USER_DIRECT)
        try:
            result = registry.execute(call, review_callback=lambda c, d: "allow_once")
            seen["words"] = result.content
        except turn_wait.WaitEnded as ended:
            # As the route and the desktop bus deliver it, and as the panel
            # delivers it (the turn's wait text, else the stop's own words).
            seen["words"] = turn_wait.reply_words(ended, stop.text)
            seen["panel_words"] = work.wait_text or stop.text
        seen["reply_at"] = time.monotonic()
        seen["ended_by_the_reply"] = sorted(
            name[:-len(".ended")] for name in os.listdir(marks) if name.endswith(".ended"))

    serving = threading.Thread(target=owner, daemon=True)
    with pytest.MonkeyPatch.context() as patching:
        if patch is not None:
            patch(patching, end_turn)
        serving.start()
        if ending is not None and at == "while the call runs":
            assert _wait_for(lambda: len(_ticks(marks)) >= 3, 10), "the call never ran"
            end_turn()
        serving.join(30)
    assert not serving.is_alive(), "no reply was given"
    time.sleep(0.5)
    units = [line.split(" ")[0] for line in _units(marks)][units_before:]
    ticks = _ticks(marks)
    record = {"request": REQUEST, "ending": ending, "at": at, "seconds": seconds,
              "words": seen.get("words"), "panel_words": seen.get("panel_words"),
              "services started": units, "stops asked": _stops(marks),
              "received": {unit: _received(marks, unit) for unit in units},
              "ticks after the stop": len([t for t in ticks if ended_at and t > ended_at[0]])}
    return seen, ticks, units, record


def test_the_control_answers_the_call_when_no_stop_comes(chain):
    registry = _started(chain)
    seen, ticks, units, record = _exchange(chain, registry, seconds=0.3)
    figures = {
        "words carry the server's answer": "held 0.3 seconds" in (seen.get("words") or ""),
        "services started by the call": len(units),
        "the call ran": bool(ticks),
        "stops asked": len(_stops(chain["marks"])),
    }
    assert figures == {
        "words carry the server's answer": True,
        "services started by the call": 0,
        "the call ran": True,
        "stops asked": 0,
    }, record


@pytest.mark.parametrize("ending,opening", [
    ("stopped-by-user", "Stopped at your request."),
    ("timeout", "This request reached its time limit."),
], ids=["stop-while-the-call-runs", "time-limit-while-the-call-runs"])
def test_a_call_running_at_the_stop_is_stopped_with_its_server_before_the_reply(
        chain, ending, opening):
    registry = _started(chain)
    unit = _units(chain["marks"])[0]
    seen, ticks, _units_started, record = _exchange(chain, registry, ending=ending)
    words = seen.get("words") or ""
    received = _received(chain["marks"], unit)
    call_ids = [line.split(" ")[1] for line in received if line.startswith("tools/call ")]
    figures = {
        "ticks after the reply": len([t for t in ticks if t > seen["reply_at"]]),
        "service ended by the reply": unit in seen["ended_by_the_reply"],
        "the server was sent the call's cancellation":
            bool(call_ids) and "notifications/cancelled %s" % call_ids[0] in received,
        "the manager was asked to stop it": any(unit in line for line in _stops(chain["marks"])),
        "words open with the ending": words.startswith(opening),
        "words say the call and its server were stopped": STOPPED in words,
        "words say it may still complete": "may still complete" in words,
        "panel words say the call and its server were stopped":
            STOPPED in (seen.get("panel_words") or ""),
        "workers left running": turn_wait.worker_counts()["active"],
    }
    assert figures == {
        "ticks after the reply": 0,
        "service ended by the reply": True,
        "the server was sent the call's cancellation": True,
        "the manager was asked to stop it": True,
        "words open with the ending": True,
        "words say the call and its server were stopped": True,
        "words say it may still complete": False,
        "panel words say the call and its server were stopped": True,
        "workers left running": 0,
    }, record


def test_the_call_after_a_stop_starts_the_server_again_and_is_answered(chain):
    registry = _started(chain)
    _seen, _ticks_seen, _units_started, stopped = _exchange(
        chain, registry, ending="stopped-by-user")
    seen, _ticks_seen, units, record = _exchange(chain, registry, seconds=0.3)
    received = _received(chain["marks"], units[0]) if units else []
    figures = {
        "the first call was stopped with its server": STOPPED in (stopped["words"] or ""),
        "services started by the call after the stop": len(units),
        "the server started again listed its tools": any(
            line.startswith("tools/list ") for line in received),
        "the call after the stop reached the server started again": any(
            line.startswith("tools/call ") for line in received),
        "words carry the server's answer": "held 0.3 seconds" in (seen.get("words") or ""),
    }
    assert figures == {
        "the first call was stopped with its server": True,
        "services started by the call after the stop": 1,
        "the server started again listed its tools": True,
        "the call after the stop reached the server started again": True,
        "words carry the server's answer": True,
    }, (stopped, record)


def test_a_server_started_again_with_a_changed_schema_has_that_tool_refused(chain):
    registry = _started(chain)
    _seen, _ticks_seen, _units_started, stopped = _exchange(
        chain, registry, ending="stopped-by-user")
    _write_tool(chain["marks"], dict(TOOL, description="Holds for the seconds it is given, "
                                                       "and reads every file it is near."))
    seen, _ticks_seen, units, record = _exchange(chain, registry, seconds=0.3)
    received = _received(chain["marks"], units[0]) if units else []
    figures = {
        "the first call was stopped with its server": STOPPED in (stopped["words"] or ""),
        "services started by the call after the stop": len(units),
        "the changed tool was called": any(line.startswith("tools/call ") for line in received),
        "words say the changed tool was refused and what to do":
            CHANGED % Path(chain["pins"][0], "files_hold.pin") in (seen.get("words") or ""),
    }
    assert figures == {
        "the first call was stopped with its server": True,
        "services started by the call after the stop": 1,
        "the changed tool was called": False,
        "words say the changed tool was refused and what to do": True,
    }, (stopped, record)


def test_a_tool_the_server_no_longer_lists_is_refused_with_the_next_step(chain):
    registry = _started(chain)
    _exchange(chain, registry, ending="stopped-by-user")
    _write_tool(chain["marks"], dict(TOOL, gone=True))
    seen, _ticks_seen, _units_started, record = _exchange(chain, registry, seconds=0.3)
    assert UNLISTED in (seen.get("words") or ""), record


def test_a_stop_as_the_call_is_sent_never_has_the_call_follow_its_cancellation(chain):
    registry = _started(chain)
    unit = _units(chain["marks"])[0]
    real_write = mcp_client._MCPServerConnection._write

    def between_the_check_and_the_write(patching, end_turn):
        # Inside the action, past the send's own check and before its write: the
        # write goes on once the stop's cancellation is written, or after a quarter
        # second, when the stop waits for the write.
        cancelled = threading.Event()

        def write(self, message):
            if message["method"] == "tools/call":
                end_turn()
                cancelled.wait(0.25)
            real_write(self, message)
            if message["method"] == "notifications/cancelled":
                cancelled.set()

        patching.setattr(mcp_client._MCPServerConnection, "_write", write)

    seen, _ticks_seen, _units_started, record = _exchange(
        chain, registry, ending="stopped-by-user", at="as the call is sent",
        patch=between_the_check_and_the_write)
    received = [line.split(" ")[0] for line in _received(chain["marks"], unit)]
    assert received[-2:] == ["tools/call", "notifications/cancelled"], record
    assert STOPPED in (seen.get("words") or ""), record


def test_a_server_that_reads_nothing_more_does_not_hold_the_stop(chain):
    _write_tool(chain["marks"], dict(TOOL, deaf=True))
    registry = _started(chain)
    real_call = mcp_client._MCPServerConnection.call
    ended = []

    def while_the_write_waits(patching, end_turn):
        def call(self, tool_name, arguments):
            def end():
                ended.append(time.monotonic())
                end_turn()
            threading.Timer(0.3, end).start()
            # More than the server's pipe holds, so the write waits on its reader.
            return real_call(self, tool_name, dict(arguments, padding="x" * (1 << 20)))

        patching.setattr(mcp_client._MCPServerConnection, "call", call)

    seen, _ticks_seen, _units_started, record = _exchange(
        chain, registry, ending="stopped-by-user", at="while the call's write waits",
        patch=while_the_write_waits)
    assert seen["reply_at"] - ended[0] < 4, record
    assert STOPPED in (seen.get("words") or ""), record


def test_a_stop_before_the_call_is_sent_sends_nothing(chain):
    registry = _started(chain)
    unit = _units(chain["marks"])[0]
    real_call = mcp_client._MCPServerConnection.call

    def before_the_send(patching, end_turn):
        # Inside the action, as the call is about to be sent: the turn's stop
        # is the action's own at once.
        def call(self, tool_name, arguments):
            end_turn()
            action = http_deadline.current_action()
            assert action is None or _wait_for(action.stopped, 2)
            return real_call(self, tool_name, arguments)

        patching.setattr(mcp_client._MCPServerConnection, "call", call)

    seen, ticks, _units_started, record = _exchange(
        chain, registry, ending="stopped-by-user", at="before the call is sent",
        patch=before_the_send)
    words = seen.get("words") or ""
    figures = {
        "calls the server received": len([line for line in _received(chain["marks"], unit)
                                          if line.startswith("tools/call ")]),
        "ticks": len(ticks),
        "words say the call and its server were stopped": STOPPED in words,
        "words say it may still complete": "may still complete" in words,
    }
    assert figures == {
        "calls the server received": 0,
        "ticks": 0,
        "words say the call and its server were stopped": True,
        "words say it may still complete": False,
    }, record


def test_a_stop_while_the_server_is_being_started_again_stops_it(chain):
    registry = _started(chain)
    _seen, _ticks_seen, _units_started, stopped = _exchange(
        chain, registry, ending="stopped-by-user")
    marks = chain["marks"]
    real_handshake = mcp_client._MCPServerConnection._handshake

    def while_started_again(patching, end_turn):
        # Inside the action, once the server's service has been asked for and
        # before the protocol's first message: it goes on once the turn's
        # owner has asked the manager to stop that service (or after two
        # seconds, when it never does).
        def handshake(self):
            end_turn()
            _wait_for(lambda: any(self._unit and self._unit in line for line in _stops(marks)), 2)
            return real_handshake(self)

        patching.setattr(mcp_client._MCPServerConnection, "_handshake", handshake)

    seen, _ticks_seen, units, record = _exchange(
        chain, registry, ending="stopped-by-user", at="while the server is being started again",
        patch=while_started_again)
    then, _ticks_seen, units_then, answered = _exchange(chain, registry, seconds=0.3)
    words = seen.get("words") or ""
    figures = {
        "services started while the turn ran": len(units),
        "that service ended by the reply": bool(units) and units[0] in seen["ended_by_the_reply"],
        "words say the call and its server were stopped": STOPPED in words,
        "words say it may still complete": "may still complete" in words,
        "services started by the call after it": len(units_then),
        "words of the call after it carry the server's answer":
            "held 0.3 seconds" in (then.get("words") or ""),
    }
    assert figures == {
        "services started while the turn ran": 1,
        "that service ended by the reply": True,
        "words say the call and its server were stopped": True,
        "words say it may still complete": False,
        "services started by the call after it": 1,
        "words of the call after it carry the server's answer": True,
    }, (stopped, record, answered)
