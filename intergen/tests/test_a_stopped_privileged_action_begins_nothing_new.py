# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A privileged action the person stops before it begins runs nothing.

Each case is one whole exchange: the person's request ("Install
a-neutral-package"), the privileged call it makes, the Stop at a named point,
what ran after it, and the words the person reads. The call is dispatched as
the registry dispatches it (ToolRegistry._dispatch_via_pkexec, its request
file, its transient unit and its wait), under a turn bound as the desktop bus
binds one.

Three links are stood in by real processes, so the boundary is the one in
production: the user manager's systemd-run client, which starts the unit as
a process of its own that outlives the client and shares its pipes (--pipe);
pkexec's authentication dialog, held until the test releases it and until then
a process of the person's (its real uid is theirs, so the person's manager can
stop it); and the root runner after the dialog, which runs the real
privileged_dispatch.main() and from then on ignores the person's manager's
signal, as a root process is out of its reach. The user manager's systemctl
is stood in too: it answers the manager's state and stops a unit by its
process. Nothing runs as root, nothing contacts PolicyKit or a real manager,
and the stores and the runtime tree are temporary directories.

The control case has no Stop: the tool runs, which is what shows an absence
in the other cases is a measurement.

A last case stops the action while it runs: the runner runs the real
manage_packages tool (told uid 0, as the runner is root), whose pkm is a
stand-in that holds a TERM with the tree's own pkm/stop.py while it installs
a dependency and then the package; the Stop lands inside the dependency's
write, and the reply names what was installed and what was not.
"""

import json
import os
import pwd
import signal
import stat
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from pathlib import Path
from unittest import mock

import pytest

from intergen import dispatch_token as dt
from intergen import llm, privileged_request as pr, tool_process
from intergen import tool_registry as tr, turn_wait, turn_work
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tests.escalation_posture import escalation_allowed_for_a_stubbed_dispatch
from intergen.tests.tool_process_fixture import unit_search_path_is

TREE = str(Path(__file__).resolve().parents[2])
KEY = "ef" * dt.KEY_BYTES
TOOL = "manage_packages"
REQUEST = "Install a-neutral-package"
CALL = {"action": "install", "package": "a-neutral-package"}
NOTHING_RAN = "The action had not begun, so nothing was run."

SYSTEMD_RUN = """\
    import os, signal, subprocess, sys
    argv = sys.argv[1:]
    unit = next(a.split("=", 1)[1] for a in argv if a.startswith("--unit="))
    command = argv[argv.index("--") + 1:]
    sys.stderr.write("Running as unit: %s.service\\n" % unit)
    sys.stderr.flush()
    # The unit is a process of its own, in a session of its own, holding the
    # client's pipes: killing the client leaves it running, as the manager's does.
    child = subprocess.Popen([sys.executable, os.environ["STANDIN_UNIT"]] + command[2:],
                             start_new_session=True)
    with open(os.path.join(os.environ["STANDIN_DIR"], unit + ".pid"), "w") as f:
        f.write(str(child.pid))
    sys.exit(child.wait())
"""

UNIT = """\
    import json, os, pwd, signal, sys, time
    d = os.environ["STANDIN_DIR"]
    def mark(name):
        open(os.path.join(d, name), "w").close()
    # pkexec at its authentication dialog: the person's own process until it
    # is answered, stopped by the person's manager's signal.
    mark("at-the-dialog")
    while not os.path.exists(os.path.join(d, "dialog-released")):
        time.sleep(0.01)
    # The runner after the dialog runs as root: the person's manager's signal
    # no longer reaches it.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    mark("runner-started")
    sys.path.insert(0, os.environ["STANDIN_TREE"])
    from intergen import dispatch_token as dt, privileged_dispatch as pd
    from intergen import privileged_request as pr
    from intergen.interfaces.types import SafetyTier, ToolResult

    class Tool:
        command_line_parameters = ()
        def validate_arguments(self, arguments):
            return None
        def classify_safety(self, arguments):
            return SafetyTier.CONFIRM
        def execute(self, arguments):
            with open(os.path.join(d, "executed"), "w") as f:
                f.write(json.dumps(arguments))
            return ToolResult(call_id="", name="manage_packages",
                              content="installed a-neutral-package", success=True)

    class Registry:
        def discover_tools(self):
            # After the request was read and the approval verified, before it
            # is spent: the test's Stop lands here when it names this point.
            mark("request-consumed")
            end = time.monotonic() + 10
            while (not os.path.exists(os.path.join(d, "go"))
                   and time.monotonic() < end):
                time.sleep(0.01)
            return 1
        def get_tool(self, name):
            return TOOL

    if os.environ.get("STANDIN_TOOL") == "manage_packages":
        # The real tool with the stand-in pkm; the runner is root and this
        # stand-in is not, so the tool alone is told uid 0.
        import types
        from intergen.tools import manage_packages as mp
        mp.PKM_VENDOR_PATH = os.environ["STANDIN_PKM"]
        mp.os = types.SimpleNamespace(**{**vars(os), "geteuid": lambda: 0})
        TOOL = mp.ManagePackagesTool()
    else:
        TOOL = Tool()

    store = os.environ["STANDIN_STORE"]
    pd._CONSUMED_NONCE_DIR = store
    pd._CONSUMED_NONCE_PATH = os.path.join(store, "consumed-nonces")
    pd._DISPATCH_STATE_PATH = os.path.join(store, "dispatch-states")
    pd.ToolRegistry = Registry
    pr.RUNTIME_ROOT = os.environ["STANDIN_RUNTIME_ROOT"]
    dt.load_dispatch_key = lambda *args, **kwargs: os.environ["STANDIN_KEY"]
    os.environ["PKEXEC_UID"] = str(os.getuid())
    os.environ["PKEXEC_USER"] = pwd.getpwuid(os.getuid()).pw_name
    try:
        code = pd.main(["--tool", sys.argv[1], "--request-id", sys.argv[2]])
    except SystemExit as exc:
        code = exc.code
    sys.stdout.flush()
    mark("runner-ended")
    sys.exit(code)
"""

PKM = """\
    import os, signal, sys, time
    sys.path.insert(0, os.environ["STANDIN_TREE"])
    from pkm import stop
    d = os.environ["STANDIN_DIR"]
    def mark(name):
        open(os.path.join(d, name), "w").close()
    # pkm install --yes a-neutral-package, holding a TERM as pkm/stop.py does:
    # the dependency is written first, and the test's Stop lands in that write.
    try:
        with stop.command():
            for name in stop.packages(["a-neutral-dependency", "a-neutral-package"],
                                      verb="installed"):
                with stop.writing(name):
                    held = signal.getsignal(signal.SIGTERM)
                    def seen(signum, frame, held=held):
                        mark("pkm-got-term")
                        held(signum, frame)
                    signal.signal(signal.SIGTERM, seen)
                    mark("pkm-writing-" + name)
                    end = time.monotonic() + 10
                    while (not os.path.exists(os.path.join(d, "pkm-go"))
                           and time.monotonic() < end):
                        time.sleep(0.01)
                    stop.done(name)
                print("installed " + name, flush=True)
    except stop.Stopped as stopped:
        sys.exit(stop.report(stopped))
"""

SYSTEMCTL = """\
    import os, signal, sys
    d = os.environ["STANDIN_DIR"]
    argv = sys.argv[1:]
    with open(os.path.join(d, "systemctl-calls"), "a") as f:
        f.write(" ".join(argv) + "\\n")
    if argv[-1:] == ["is-system-running"]:
        print("running")
        sys.exit(0)
    if "stop" in argv:
        unit = argv[-1].removesuffix(".service")
        try:
            pid = int(open(os.path.join(d, unit + ".pid")).read())
            os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError):
            pass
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
    """The stand-ins, the stores and the runtime tree, all temporary."""
    top = tempfile.TemporaryDirectory(prefix="stoppedpriv-")
    d = os.path.join(top.name, "marks")
    store = os.path.join(top.name, "store")
    runtime = os.path.join(top.name, "run")
    units = os.path.join(top.name, "units")
    uid_dir = os.path.join(runtime, str(os.getuid()))
    for path in (d, store, units):
        os.makedirs(path)
    os.makedirs(uid_dir, mode=0o700)
    bins = os.path.join(top.name, "bin")
    os.makedirs(bins)
    systemd_run = _script(bins, "systemd-run", SYSTEMD_RUN)
    systemctl = _script(bins, "systemctl", SYSTEMCTL)
    unit = _script(bins, "unit", UNIT)
    pkm = _script(bins, "pkm", PKM)
    for name, value in (("STANDIN_DIR", d), ("STANDIN_STORE", store),
                        ("STANDIN_RUNTIME_ROOT", runtime), ("STANDIN_UNIT", unit),
                        ("STANDIN_PKM", pkm),
                        ("STANDIN_TREE", TREE), ("STANDIN_KEY", KEY),
                        ("XDG_RUNTIME_DIR", uid_dir)):
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("PKEXEC_UID", raising=False)
    monkeypatch.setattr(tr, "_SYSTEMD_RUN", systemd_run)
    monkeypatch.setattr(tr, "_SYSTEMCTL", systemctl)
    monkeypatch.setattr(tool_process, "SYSTEMCTL", systemctl)
    monkeypatch.setattr(pr, "RUNTIME_ROOT", runtime)
    # The dispatch is stubbed as the escalation posture asks, by a run that
    # starts this test's own stand-ins and refuses any other program, so no
    # real manager, pkexec or PolicyKit dialog can be reached from here.
    stand_ins = {systemd_run, systemctl}
    real_run = subprocess.run

    def stand_ins_only(argv, *args, **kwargs):
        program = argv[0] if isinstance(argv, (list, tuple)) else argv
        if program not in stand_ins:
            raise AssertionError("this test starts only its stand-ins, not %r" % (argv,))
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(tr.subprocess, "run", mock.Mock(side_effect=stand_ins_only))
    assert tr._SYSTEMD_RUN == systemd_run and tool_process.SYSTEMCTL == systemctl
    with unit_search_path_is(units), escalation_allowed_for_a_stubbed_dispatch():
        yield {"marks": d, "store": store, "uid_dir": uid_dir}
    # A unit a case left behind is stopped by its process, never left running.
    for name in os.listdir(d):
        if name.endswith(".pid"):
            try:
                os.killpg(int(open(os.path.join(d, name)).read()), signal.SIGKILL)
            except (OSError, ValueError):
                pass
    top.cleanup()


def _wait_for(path, seconds=10.0):
    end = time.monotonic() + seconds
    while not os.path.exists(path):
        if time.monotonic() > end:
            return False
        time.sleep(0.01)
    return True


def _exchange(chain, *, stop_at):
    """Dispatch the call under a bound turn; stop it at `stop_at` (None, the
    dialog, or the point after the request was read); return what was seen."""
    marks = chain["marks"]
    token = dt.mint_token(TOOL, CALL, os.getuid(), key=KEY, ttl_seconds=120)
    stop = llm.TurnStop()
    work = turn_work.TurnWork()
    work.configure_waits(stop, turn_work.TurnBudget(work, 300))
    seen = {}

    def owner():
        turn_work.bind(work)
        llm.bind_turn_stop(stop)
        call = ToolCall(name=TOOL, arguments=dict(CALL), call_id="stopped-privileged",
                        source_of_request=list(Provenance)[0])
        try:
            with turn_work.under_way(TOOL, None):
                result = tr.ToolRegistry._dispatch_via_pkexec(call, TOOL, dict(CALL), token)
            seen["words"] = result.content
            seen["success"] = result.success
        except turn_wait.WaitEnded as ended:
            seen["words"] = turn_wait.reply_words(ended, stop.text)
            seen["panel_words"] = work.wait_text or stop.text
        seen["reply_at"] = time.monotonic()

    serving = threading.Thread(target=owner, daemon=True)
    serving.start()
    assert _wait_for(os.path.join(marks, "at-the-dialog")), "the unit never started"
    stop_at_time = None
    if stop_at == "the dialog":
        stop_at_time = time.monotonic()
        stop.cancel("stopped-by-user")
        serving.join(30)
        # The dialog is then answered, as a person might answer it late, and
        # nothing holds a runner that then starts.
        Path(marks, "dialog-released").touch()
        Path(marks, "go").touch()
    else:
        Path(marks, "dialog-released").touch()
        assert _wait_for(os.path.join(marks, "request-consumed")), "the runner never read the request"
        if stop_at == "after the request was read":
            stop_at_time = time.monotonic()
            stop.cancel("stopped-by-user")
            # The runner goes on once the person's side has answered the Stop
            # (or after two seconds, when it never does).
            end = time.monotonic() + 2.0
            while time.monotonic() < end and not any(
                    name.startswith("privileged-stop-")
                    for name in os.listdir(os.path.join(chain["uid_dir"], "intergen"))):
                time.sleep(0.01)
        Path(marks, "go").touch()
        if stop_at == "while pkm installs":
            assert _wait_for(os.path.join(marks, "pkm-writing-a-neutral-dependency")), \
                "pkm never began"
            stop_at_time = time.monotonic()
            stop.cancel("stopped-by-user")
            # The write the Stop came in is finished once the TERM has reached
            # pkm (or after five seconds, when it never does).
            _wait_for(os.path.join(marks, "pkm-got-term"), 5.0)
            Path(marks, "pkm-go").touch()
        serving.join(30)
    assert not serving.is_alive(), "no reply was given"
    _wait_for(os.path.join(marks, "runner-ended"), 3.0)
    time.sleep(0.3)
    seen["executed"] = os.path.exists(os.path.join(marks, "executed"))
    seen["runner_started"] = os.path.exists(os.path.join(marks, "runner-started"))
    seen["requests_left"] = sorted(
        name for name in os.listdir(os.path.join(chain["uid_dir"], "intergen"))
        if name.startswith(pr.REQUEST_PREFIX))
    states_path = os.path.join(chain["store"], "dispatch-states")
    # The runner's own ledger: one "<nonce> <expiry> <state> [detail]" line each.
    seen["states"] = ([line.split(" ")[2] for line in open(states_path).read().splitlines()
                       if len(line.split(" ")) >= 3]
                      if os.path.exists(states_path) else [])
    return seen, stop_at_time


def test_the_control_runs_the_action_when_no_stop_comes(chain):
    seen, _ = _exchange(chain, stop_at=None)
    assert seen.get("success") is True, (REQUEST, seen)
    assert seen["executed"], (REQUEST, seen)


@pytest.mark.parametrize("stop_at", ["the dialog", "after the request was read"],
                         ids=["stop-at-the-authentication-dialog",
                              "stop-after-the-runner-read-the-request"])
def test_a_privileged_action_stopped_before_it_began_runs_nothing(chain, stop_at):
    seen, _stop_at = _exchange(chain, stop_at=stop_at)
    exchange = {"request": REQUEST, "call": CALL, "stop": stop_at,
                "words": seen.get("words"), "panel_words": seen.get("panel_words"),
                "executed": seen["executed"], "runner_started": seen["runner_started"],
                "requests_left": seen["requests_left"], "states": seen["states"]}
    # What went on after the Stop: nothing of the action, and no approval spent.
    assert not seen["executed"], exchange
    assert "consumed" not in seen["states"], exchange
    assert not seen["requests_left"], exchange
    if stop_at == "the dialog":
        # The request was withdrawn: the runner never began.
        assert not seen["runner_started"], exchange
    # The words: how the turn ended and that nothing was run; never that it may
    # still complete.
    for words in (seen.get("words"), seen.get("panel_words")):
        assert words.startswith("Stopped at your request."), exchange
        assert NOTHING_RAN in words, exchange
        assert "may still complete" not in words, exchange


def test_a_stop_while_pkm_installs_stops_it_between_packages_and_names_both_lists(
        chain, monkeypatch):
    monkeypatch.setenv("STANDIN_TOOL", "manage_packages")
    seen, _stop_at = _exchange(chain, stop_at="while pkm installs")
    marks = chain["marks"]
    exchange = {"request": REQUEST, "call": CALL, "stop": "while pkm installs",
                "words": seen.get("words"), "panel_words": seen.get("panel_words"),
                "pkm_marks": sorted(n for n in os.listdir(marks) if n.startswith("pkm-")),
                "states": seen["states"]}
    # What went on after the Stop: pkm was handed it inside the dependency's
    # write, finished that write, and never began the package.
    assert os.path.exists(os.path.join(marks, "pkm-got-term")), exchange
    assert not os.path.exists(os.path.join(marks, "pkm-writing-a-neutral-package")), exchange
    assert seen["states"][-1:] == ["terminal-stopped"], exchange
    # The words: how the turn ended and pkm's own account, the facts only.
    for words in (seen.get("words"), seen.get("panel_words")):
        assert words.startswith("Stopped at your request."), exchange
        assert ("a-neutral-dependency was being written when the stop came, "
                "and was finished.") in words, exchange
        assert "Installed: a-neutral-dependency." in words, exchange
        assert "Not installed: a-neutral-package." in words, exchange
        assert "may still complete" not in words, exchange
        assert NOTHING_RAN not in words, exchange
