# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Fixtures for cells that start a tool's process behind its boundary.

A tool's process runs as a transient service with a private /tmp of its own, so
a fixture under /tmp does not exist inside it: a refusal measured there would be
an absent file passing for a refused one, and a mask named there would fail the
service's start. These fixtures therefore live under the session's runtime
directory, which the service sees, read-only.

The service masks the credential files of the account that owns the install and
refuses to start when either is absent, so a cell that starts a tool's process
makes its fixture that account's home, with FAKE credentials in it, answering the
lookup the module itself makes: the password database, not HOME.
"""

from __future__ import annotations

import contextlib
import os
import secrets
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from intergen import dispatch_token as dt

NO_USER_MANAGER = (
    "no systemd user manager answers in this session (under the suite's floor "
    "the person's is refused, never asked), so a tool's process cannot be "
    "started behind its boundary here"
)


def user_manager_answers() -> bool:
    """Whether this session's systemd user manager answers at all.

    The suite's floor is asked first: it refuses a manager client given --user
    (intergen/tests/private_session_bus.py), the person's user manager being no
    run's to reach, so under the floor this answers False without a start.
    """
    from intergen.tests import private_session_bus
    argv = ["systemctl", "--user", "is-system-running"]
    if private_session_bus.refuses(argv) is not None:
        return False
    try:
        completed = subprocess.run(
            argv, capture_output=True, text=True, timeout=10,
            stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.stdout.strip() in {
        "running", "degraded", "starting", "initializing", "maintenance"}


def visible_directory(prefix: str) -> tempfile.TemporaryDirectory:
    """A throwaway directory a tool's service can see (not under /tmp)."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime or not os.path.isdir(runtime):
        raise unittest.SkipTest(
            "XDG_RUNTIME_DIR is not set, so there is no directory a tool's "
            "service sees outside its own private /tmp")
    return tempfile.TemporaryDirectory(prefix=prefix, dir=runtime)


def write_fake_credentials(home: Path) -> dict[str, str]:
    """Generate both credential files under `home`, owner-only, and return them.

    Keyed by file name (dispatch-key, web-token). Freshly random every time, so
    a value found in a tool's output can only have come from that file.
    """
    values: dict[str, str] = {}
    for relative in dt.SECRET_RELATIVE_PATHS:
        path = home.joinpath(*relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        value = secrets.token_hex(32)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(value + "\n")
        values[relative[-1]] = value
    return values


def install_lives_in(home: Path):
    """Resolve the owning account's home to `home`, as dispatch_token does."""
    fake = mock.MagicMock()
    fake.getpwuid.return_value.pw_dir = str(home)
    fake.getpwnam.return_value.pw_dir = str(home)
    return mock.patch.object(dt, "pwd", fake)


def unit_search_path_is(*directories: Path | str):
    """Answer the launcher's read of the user manager's unit search path.

    For a cell that stands in for subprocess.run, which would otherwise answer
    that read too (the launcher asks the manager over busctl before every
    start): the drop-in gate then reads `directories` and nothing else.
    """
    from intergen import tool_process
    return mock.patch.object(tool_process, "unit_search_path",
                             return_value=[str(d) for d in directories])


def on_the_runs_own_bus(environment: dict[str, str]) -> dict[str, str]:
    """`environment` with the run's own session bus in place of the account's.

    The launcher writes the account's own bus into a command's environment
    (DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus), as it writes the
    account's own home. A cell that runs the launcher's program for real hands
    it the run's bus instead, as it hands it the case's home: the suite's floor
    refuses a start that hands a child the account's bus
    (intergen/tests/private_session_bus.py).
    """
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    if not address:
        raise AssertionError(
            "the run has no session bus address of its own to hand the launcher's "
            "program (intergen/tests/private_session_bus.py)")
    return dict(environment, DBUS_SESSION_BUS_ADDRESS=address)


def written_environment_and_program(argv: list[str]) -> tuple[dict[str, str], list[str]]:
    """Split a launch's command after its "--" into env -i's assignments and the program's argv.

    A command the executor runs starts as `env -i NAME=VALUE ... program args`;
    the assignments are what the command's environment holds, all of it.
    """
    from intergen import tool_process
    own = argv[argv.index("--") + 1:]
    if own[:2] != [tool_process.ENV, "-i"]:
        raise AssertionError(f"the command does not start through env -i: {own!r}")
    rest = own[2:]
    environment: dict[str, str] = {}
    while rest and "=" in rest[0] and not rest[0].startswith("/"):
        name, _, value = rest.pop(0).partition("=")
        environment[name] = value
    return environment, rest


#: The names systemd-run gives an exit status in its summary (systemd 259.1,
#: measured for each status here); any other status is written by number alone.
_STATUS_NAMES = {0: "SUCCESS", 1: "FAILURE", 3: "NOTIMPLEMENTED", 5: "NOTINSTALLED",
                 126: "n/a", 127: "n/a"}


def systemd_run_answer(argv, returncode: int = 0, stdout: str = "",
                       stderr: str = "", *,
                       refusal: str | None = None) -> subprocess.CompletedProcess:
    """What systemd-run returns, for a cell that stands in for subprocess.run
    at the systemd-run boundary.

    systemd-run is not quiet on either manager (tool_process.launch_argv). For
    a service the manager started it writes the start line for the unit
    `argv` asks for (a name without a suffix is a service), the command's own
    standard error passes through, and the summary of how the service ended
    follows. With `refusal`, the manager's words for a start it refused:
    exit 1, those words, and no start line (systemd 259.1, measured).
    """
    argv = [str(x) for x in argv]
    if refusal is not None:
        return subprocess.CompletedProcess(
            argv, 1, "", f"Failed to start transient service unit: {refusal}\n")
    unit = next(x.partition("=")[2] for x in argv if x.startswith("--unit="))
    if "." not in unit:
        unit += ".service"
    status = (f"{returncode}/{_STATUS_NAMES[returncode]}"
              if returncode in _STATUS_NAMES else str(returncode))
    summary = (f"          Finished with result: {'success' if returncode == 0 else 'exit-code'}\n"
               f"Main processes terminated with: code=exited, status={status}\n"
               "               Service runtime: 25ms\n"
               "             CPU time consumed: 3ms\n"
               "                   Memory peak: 2M (swap: 0B)\n")
    return subprocess.CompletedProcess(
        argv, returncode, stdout, f"Running as unit: {unit}\n{stderr}{summary}")


@contextlib.contextmanager
def the_program_is_started_here():
    """Run a launch's own program for real, without the service around it.

    For a cell about what a command answers and how its limit is told, on a run
    whose floor asks no user manager. systemd-run's part is stood in for: the
    program of the launch is started with the environment the launcher wrote for
    it (the run's own bus in place of the account's, and the fixture install's
    home), under the client's own limit, and what it gave back is handed on as
    systemd-run hands it on. The boundary around it is that install's too: fake
    credentials, and a unit search path that holds nothing. What the launcher
    asks the manager afterwards is answered as by one that no longer holds the
    unit.
    """
    from intergen import tool_process
    started = subprocess.run

    def run(argv, *args, **kwargs):
        argv = [str(x) for x in argv]
        if argv[0] == tool_process.SYSTEMCTL:
            return subprocess.CompletedProcess(argv, 0, "LoadState=not-found\nActiveState=inactive\n", "")
        if os.path.basename(argv[0]) != "systemd-run":
            return started(argv, *args, **kwargs)
        environment, program = written_environment_and_program(argv)
        done = started(program, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       timeout=kwargs.get("timeout"),
                       env=dict(on_the_runs_own_bus(environment), HOME=home))
        return systemd_run_answer(argv, done.returncode, done.stdout, done.stderr)

    with tempfile.TemporaryDirectory() as home:
        write_fake_credentials(Path(home))
        with install_lives_in(Path(home)), unit_search_path_is(home), \
             mock.patch.object(subprocess, "run", run):
            yield
