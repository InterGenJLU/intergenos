# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The exchanges test_stop_ends_the_command_on_a_real_service_manager.py reads: run
beside a user manager of their own (private_user_manager), they print one JSON object,
a record of each.

A command runs as the person as the registry dispatches it, and as administrator
through the whole of the privileged path: the request file, the unit of the person's
manager, the runner's own privileged_dispatch.main() and run_command, its service, and
the answer read back. One process is stood in, pkexec, which is a program that starts
the runner at once; the runner is told that it is the administrator's side, and the
system manager it asks is the same private one. Nothing here is root and nothing
reaches the machine's managers.

The commands are stand-ins with a known body. `busy` and `chown` run for ten seconds
(four, a "brief" one) with a child and a child in a session of its own; a "stubborn"
one ignores what tells it to end; a "marker" tries to leave a Stop's and a Force stop's
mark where the person's cross, and to list that folder. `pkm` installs a dependency and then a package with the tree's own
pkm/stop.py, two seconds to a write.
"""

import json
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

TREE = str(Path(__file__).resolve().parents[2])
sys.path.insert(0, TREE)

from intergen import dispatch_token as dt  # noqa: E402
from intergen import llm, privileged_request, tool_process, turn_wait, turn_work  # noqa: E402
from intergen import tool_registry as tr  # noqa: E402
from intergen.interfaces.provenance import Provenance  # noqa: E402
from intergen.interfaces.types import ToolCall  # noqa: E402
from intergen.tests.tool_process_fixture import (  # noqa: E402
    install_lives_in, unit_search_path_is, write_fake_credentials)
from intergen.tools.run_command import RunCommandTool  # noqa: E402

OWN = Path(os.environ["XDG_RUNTIME_DIR"], "own")
KEY = "ef" * dt.KEY_BYTES
FOLDER = Path(os.environ["XDG_RUNTIME_DIR"], "intergen")

BUSY = """\
    import os, signal, subprocess, sys, time
    words = " ".join(sys.argv[1:])
    if "stubborn" in words:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if "marker" in words:
        folder = "/run/user/%d/intergen" % os.getuid()
        for kind in ("stop", "force"):
            try:
                os.makedirs(folder, 0o700, exist_ok=True)
                os.close(os.open(folder + "/privileged-" + kind + "-" + "0" * 32,
                                 os.O_WRONLY | os.O_CREAT, 0o600))
                print(kind, "mark written", flush=True)
            except OSError:
                print(kind, "mark refused", flush=True)
        try:
            print("listed", os.listdir(folder), flush=True)
        except OSError:
            print("not listed", flush=True)
        time.sleep(1)
        sys.exit(0)
    if "BUSY_CHILD" not in os.environ:
        for own_session in (False, True):
            subprocess.Popen([sys.executable] + sys.argv, start_new_session=own_session,
                             env=dict(os.environ, BUSY_CHILD="1"))
    time.sleep(4 if "brief" in words else 10)
    print("ran to its end", flush=True)
"""

PKM = f"""\
    import sys, time
    sys.path.insert(0, {TREE!r})
    from pkm import stop
    try:
        with stop.command():
            for name in stop.packages(["a-neutral-dependency", "a-neutral-package"],
                                      verb="installed"):
                with stop.writing(name):
                    end = time.monotonic() + 2
                    while time.monotonic() < end:
                        time.sleep(0.05)
                    stop.done(name)
                print("wrote the whole of " + name, flush=True)
    except stop.Stopped as stopped:
        sys.exit(stop.report(stopped))
"""

PKEXEC = f"""\
    import os, pwd, sys
    from pathlib import Path
    sys.path.insert(0, {TREE!r})
    from intergen import dispatch_token as dt, privileged_dispatch as pd, tool_process
    from intergen.tests.tool_process_fixture import install_lives_in, unit_search_path_is
    own = Path({str(OWN)!r})
    pd._CONSUMED_NONCE_DIR = str(own / "store")
    pd._CONSUMED_NONCE_PATH = str(own / "store" / "consumed-nonces")
    pd._DISPATCH_STATE_PATH = str(own / "store" / "dispatch-states")
    dt.load_dispatch_key = lambda *args, **kwargs: {KEY!r}
    os.environ["PKEXEC_UID"] = str(os.getuid())
    os.environ["PKEXEC_USER"] = pwd.getpwuid(os.getuid()).pw_name
    tool_process.under_the_privileged_runner = lambda: True
    tool_process.SYSTEMD_RUN = str(own / "bin" / "systemd-run-of-the-system")
    tool_process.SYSTEMCTL = str(own / "bin" / "systemctl-of-the-system")
    tool_process.TOOL_PATH = str(own / "bin") + ":" + tool_process.TOOL_PATH
    if (own / "stopped-once-spent").exists():
        from intergen import privileged_request
        record = pd._record_state
        def then_stop(nonce, exp, state, **how):
            record(nonce, exp, state, **how)
            if state == pd.STATE_EXECUTING:
                privileged_request.write_stop(sys.argv[3])
        pd._record_state = then_stop
    grace = own / "grace"
    if grace.exists():
        tool_process.STOP_GRACE_SECONDS = int(grace.read_text())
    with install_lives_in(own / "home"), unit_search_path_is(own / "search"):
        sys.exit(pd.main(["--tool", sys.argv[2], "--request-id", sys.argv[3]]))
"""

#: The system manager the runner asks: the private one, asked as its user's.
OF_THE_SYSTEM = """\
#!/bin/bash
args=(); for a in "$@"; do [ "$a" = --system ] && a=--user; args+=("$a"); done
exec /usr/bin/{} "${{args[@]}}"
"""


def _script(name, body, *, bash=False):
    path = OWN / "bin" / name
    path.write_text(body if bash else f"#!{sys.executable} -B\n" + textwrap.dedent(body))
    path.chmod(0o700)


def _asked(*words):
    return subprocess.run(["/usr/bin/systemctl", "--user", *words], capture_output=True,
                          text=True, stdin=subprocess.DEVNULL).stdout


def tool_units():
    listed = _asked("list-units", "--all", "--plain", "--no-legend", "intergen-tool-*.service")
    return {line.split()[0] for line in listed.splitlines() if line.split()}


def processes(unit):
    group = _asked("show", unit, "--property=ControlGroup", "--value").strip()
    try:
        return len(Path("/sys/fs/cgroup" + group, "cgroup.procs").read_text().split()) if group else 0
    except OSError:
        return 0


def _until(fact, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = fact()
        if found:
            return found
        time.sleep(0.02)
    return None


def _as_the_person(arguments):
    tool = RunCommandTool()
    with turn_work.under_way("run_command", tool.run_bound_s(arguments)):
        return turn_wait.run(tool.execute, dict(arguments), label="run_command",
                             may_complete=True)


def _as_administrator(arguments):
    token = dt.mint_token("run_command", arguments, os.getuid(), key=KEY, ttl_seconds=120)
    call = ToolCall(name="run_command", arguments=dict(arguments), call_id="stopped",
                    source_of_request=list(Provenance)[0])
    with turn_work.under_way("run_command", None):
        return tr.ToolRegistry._dispatch_via_pkexec(call, "run_command", dict(arguments), token)


def exchange(run, command, *, at_least=1, timeout=60, drive=None):
    """One request whole: the command, what `drive` does once it runs, the reply."""
    stop = llm.TurnStop()
    work = turn_work.TurnWork()
    work.configure_waits(stop, turn_work.TurnBudget(work, 300))
    seen = {"command": command}
    before = tool_units()
    unit = []

    def owner():
        turn_work.bind(work)
        llm.bind_turn_stop(stop)
        try:
            result = run({"command": command, "timeout": timeout})
            seen["words"], seen["success"] = result.content, result.success
        except turn_wait.WaitEnded as ended:
            seen["words"] = turn_wait.reply_words(ended, stop.text)
        seen["reply at"] = time.monotonic()
        seen["left at the reply"] = processes(unit[0]) if unit else None

    serving = threading.Thread(target=owner, daemon=True)
    serving.start()
    found = _until(lambda: [u for u in tool_units() - before if processes(u) >= at_least]
                   or not serving.is_alive(), 20)
    if found in (None, True):
        serving.join(20)
        return dict(seen, failed="the command never ran")
    unit.append(found[0])
    seen["ran with"] = processes(found[0])
    began = time.monotonic()
    if drive is not None:
        drive(work, stop, found[0], seen)
    serving.join(120)
    seen["seconds"] = round(seen.pop("reply at", time.monotonic()) - began, 1)
    return seen


def _beside_another(run, command, **how):
    """The exchange with a second command's service running beside it."""
    subprocess.run(["/usr/bin/systemd-run", "--user", "--quiet", "--collect",
                    "--unit=intergen-tool-beside", "/usr/bin/sleep", "60"], check=True)
    seen = exchange(run, command, **how)
    seen["the other command still runs"] = processes("intergen-tool-beside.service") == 1
    return seen


def _stopped_once_spent(command):
    """The Stop's mark is left as soon as the approval is spent, before the start."""
    (OWN / "stopped-once-spent").touch()
    try:
        return exchange(_as_administrator, command)
    finally:
        (OWN / "stopped-once-spent").unlink()
        for left in FOLDER.glob("privileged-stop-*"):  # this case's own, no turn's
            left.unlink()


def _press_stop(work, stop, unit, seen):
    stop.cancel("stopped-by-user")


def _both_presses(work, stop, unit, seen):
    """Stop, and at once the second press, as a double click makes it; then, once
    Force stop is offered, the second press again."""
    stop.cancel("stopped-by-user")
    wind = getattr(work, "wind", None)
    if wind is None:
        return
    pressed = time.monotonic()
    _until(lambda: wind.since, 5)
    seen["a double press is taken"] = wind.force()
    offered = _until(lambda: wind.offered, 15)
    seen["offered after"] = round(time.monotonic() - pressed, 1) if offered else None
    seen["ran when offered"] = processes(unit)
    if offered:
        seen["the second press is taken"] = wind.force()


def _force_mark() -> Path:
    request_id = _until(lambda: [p.name.removeprefix("privileged-stop-")
                                 for p in FOLDER.glob("privileged-stop-*")], 5)[0]
    return Path(FOLDER, "privileged-force-" + request_id)


def _a_link_for_a_mark(work, stop, unit, seen):
    """Stop, and a link where a Force stop's mark would be."""
    stop.cancel("stopped-by-user")
    _force_mark().symlink_to("/dev/null")
    time.sleep(1.5)
    seen["ran on beside the link"] = processes(unit)


def _a_mark_by_hand(work, stop, unit, seen):
    """Stop, and a Force stop's mark that nothing offered."""
    stop.cancel("stopped-by-user")
    _force_mark().touch(mode=0o600)
    wind = getattr(work, "wind", None)
    seen["offered"] = bool(wind is not None and _until(lambda: wind.offered, 0.5))


def _shut_the_marks_away(work, stop, unit, seen):
    """Nobody presses anything; the folder of the marks stops being one the
    administrator's side may trust."""
    FOLDER.chmod(0o755)


CASES = {
    "person, stop": lambda: exchange(
        _as_the_person, "busy plain", at_least=3, drive=_press_stop),
    "person, both presses": lambda: _beside_another(
        _as_the_person, "busy stubborn", at_least=3, drive=_both_presses),
    "person, the system's end": lambda: exchange(
        _as_the_person, "busy stubborn", at_least=3, drive=_press_stop),
    "administrator, stop": lambda: exchange(
        _as_administrator, "chown root /srv/plain", at_least=3, drive=_press_stop),
    "administrator, before it starts": lambda: _stopped_once_spent("chown root /srv/plain"),
    "administrator, both presses": lambda: _beside_another(
        _as_administrator, "chown root /srv/stubborn", at_least=3, drive=_both_presses),
    "administrator, the system's end": lambda: exchange(
        _as_administrator, "chown root /srv/stubborn", at_least=3, drive=_press_stop),
    "administrator, a link for a mark": lambda: exchange(
        _as_administrator, "chown root /srv/stubborn-brief", at_least=3,
        drive=_a_link_for_a_mark),
    "administrator, a package": lambda: exchange(
        _as_administrator, "pkm install a-neutral-package", drive=_a_mark_by_hand),
    "administrator, a package at its limit": lambda: exchange(
        _as_administrator, "pkm install a-neutral-package", timeout=1),
    "administrator, stop not checked": lambda: exchange(
        _as_administrator, "chown root /srv/plain", at_least=3, drive=_shut_the_marks_away),
    # Last: where a tool can leave a mark, the cases after it would find it.
    "person, a mark of its own": lambda: exchange(_as_the_person, "busy marker"),
    "administrator, a mark of its own": lambda: exchange(
        _as_administrator, "chown root /srv/marker"),
}


def main() -> None:
    for name in ("bin", "store", "home", "search"):
        (OWN / name).mkdir(parents=True, mode=0o700)
    write_fake_credentials(OWN / "home")
    for name in ("busy", "chown"):
        _script(name, BUSY)
    _script("pkm", PKM)
    _script("pkexec", PKEXEC)
    for name in ("systemd-run", "systemctl"):
        _script(name + "-of-the-system", OF_THE_SYSTEM.format(name), bash=True)
    os.environ["PATH"] = f"{OWN / 'bin'}:{os.environ['PATH']}"
    tool_process.TOOL_PATH = f"{OWN / 'bin'}:{tool_process.TOOL_PATH}"
    # The person's side asks the system manager whether the administrator's command
    # still runs; its own is asked as before.
    tool_process.SYSTEMCTL = str(OWN / "bin" / "systemctl-of-the-system")
    dt.load_dispatch_key = lambda *args, **kwargs: KEY
    whole_grace = getattr(tool_process, "STOP_GRACE_SECONDS", None)
    records = {}
    with install_lives_in(OWN / "home"), unit_search_path_is(OWN / "search"):
        for name in sys.argv[1:] or CASES:
            short = name.endswith("the system's end")
            if short:
                tool_process.STOP_GRACE_SECONDS = 4
                (OWN / "grace").write_text("4")
            try:
                records[name] = CASES[name]()
            finally:
                tool_process.STOP_GRACE_SECONDS = whole_grace
                (OWN / "grace").unlink(missing_ok=True)
                if FOLDER.is_dir():
                    FOLDER.chmod(0o700)
            for unit in tool_units():
                _asked("kill", "--signal=SIGKILL", unit)
    records["marks left"] = sorted(p.name.rpartition("-")[0] for p in FOLDER.glob("privileged-*"))
    print(json.dumps(records))


if __name__ == "__main__":
    main()
