# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A session bus for the suite that can activate nothing.

THE DEFECT THIS CLOSES. A case that connects to the session bus, or starts a
program that does, reaches whatever bus the process running the suite was
handed. On a desktop that is the account's own session bus, whose service
directories hold the installed assistant's activation file, so a call to the
assistant's name is answered by the INSTALLED daemon, or starts it, on the
account's real home. Measured 2026-11-17 by a syscall trace of the suite's
processes, case by case: TestCLI in test_integration.py runs
``intergen.cli status`` and ``tier`` as children, and both children connect to
the bus the run was handed; the two scenario files that start a bus of their
own (test_queue_fault_injection.py, test_turn_budget_and_stop.py) start it on
the default session configuration, whose service directories hold the same
activation file.

THE FLOOR. establish() runs once from the project-root conftest, after the
per-user bases are private and before any product module is imported. It
starts ONE dbus-daemon for the run, on a configuration that names no service
directory and includes no other file, with the run's private HOME and XDG
bases as its environment; asks the bus itself which names it can activate (its
own alone) and which bases its daemon runs on (private ones); and points
DBUS_SESSION_BUS_ADDRESS at it. Every case, and every program a case starts
with the inherited environment, then reaches that bus and no other.

THE ADDRESS IS ALWAYS REPLACED. A client reads $XDG_RUNTIME_DIR/bus, the
account's own bus, when DBUS_SESSION_BUS_ADDRESS is unset, so neither unset nor
the runner's value is ever the fallback. When no private bus can be started
the variable names a socket that does not exist, under the run's private
state, so every connection is refused; UNAVAILABLE carries the reason, and a
case marked reaches_the_session_bus fails with it instead of passing on an
answer from nobody.

THE DISPLAY, THE SAME WAY. A case that loads a toolkit, or starts a program
that does, reaches the display the run was handed, and an UNSET variable is not
enough to keep it off: with WAYLAND_DISPLAY unset the Wayland library takes the
default name, wayland-0 in the runtime directory. Measured 2026-11-17: with
DISPLAY and WAYLAND_DISPLAY both removed, a run connected at collection to the
person's Wayland socket that way, and GTK cases had the person's display. So
the floor removes DISPLAY and WAYLAND_SOCKET and points WAYLAND_DISPLAY at an
absolute path under the run's private state that does not exist: no case, and
no program a case starts with the inherited environment, can reach the
person's display. The cases that build GTK widgets get a display of the run's
own instead, as the bus cases get a bus: a gtk4-broadwayd started for the run
(GDK_BACKEND=broadway, its socket in the runtime directory under a display
number nobody else holds, its HTTP side on the loopback address only), the
shape test_welcomer_after_the_driver_leg.py already gives its child. Measured:
with no display at all, a welcome case that built a card crashed the whole run
with a segmentation fault. Where no broadway daemon can be started, a case
whose module loads GTK fails by name before it is set up (display_refusal).

A START THAT NAMES THE PERSON'S SESSION IS REFUSED BY NAME. Some programs are
started with the account's bus written out rather than inherited: the product
hands busctl --address=unix:path=/run/user/<uid>/bus, and hands the programs
its command runner starts an environment naming that bus (measured: a case's
busctl child connected to the account's bus that way). And a real start
through systemd-run --user reaches the person's session however it is
started: with --wait the user manager is asked over the session bus, and it
runs the program with the account's own home and bus. No address the run
hands on can redirect either, so the floor refuses such a start in the run's
own process before it is made, in words (start_refusal): a case stands in for
systemd-run (tool_process_fixture) instead, and one that cannot is failed by
name rather than reaching the person's session or failing on the manager's
absence on the private bus.

THE PERSON'S USER MANAGER, AND A PATH BUILT FROM THE UID. The manager's own
clients (systemctl, systemd-run and the rest given --user) find it by the
runtime directory, $XDG_RUNTIME_DIR/systemd/private, whatever bus address the
run hands on; and a program can build /run/user/<uid>/bus from the uid alone.
Measured 2026-11-17 by a syscall trace of a run whose display variables and
bus address named nothing of the person's: the suite's own probe
(tool_process_fixture.user_manager_answers) reached the person's manager with
systemctl --user is-system-running, and the product's command runner reached
the person's bus with busctl --address=unix:path=/run/user/<uid>/bus. So the
floor refuses, by name, a start of a manager client given --user (directly or
after env's assignments; a program a case wrote under the run's own temporary
tree to stand in for one is the case's, not the installed client), a start
whose arguments or handed bus address name
the account's session bus or user manager, and a connection this process makes
to either by its path (connect_refusal). What a child started through a shell
script does is not read here; the run's trace is the measure of that.

THE SYSTEM BUS, THE SAME WAY. A client finds the machine's system bus at
/run/dbus/system_bus_socket when DBUS_SYSTEM_BUS_ADDRESS is unset, and there
the machine's own manager answers. Measured 2026-11-17 by a logging
pass-through of the system bus: 57 cases ask it questions through systemctl and
nmcli (the service tool's LoadState and is-active reads, list-units, the
welcomer's is-enabled, pkm's NeedDaemonReload), every one a read. So the floor
starts a second bus of the same configuration for DBUS_SYSTEM_BUS_ADDRESS, which
can activate nothing either, and on it a stand-in for the system manager
(system_manager_double.py), which answers those reads as systemd does for the
units it lists and refuses every method that would change state. The machine's
system bus by its path joins the paths refused in this process and proved at
entry, and a start handed the machine's system bus, or one naming its socket,
is refused by name. When no second bus can be started the variable names a
socket that does not exist; when the stand-in cannot start, the run's system
bus answers nothing, as a machine with no manager; the header says which.

THE INSTALLED TIER. tests/installed measures the installed system on the
account's own bus and is collected only with INTERGENOS_INSTALLED_GATES=1
(tests/installed/conftest.py). In that run the floor stands aside, and the
run's header says so.

PrivateSessionBus is the same bus for a case that needs one of its own, and
config_file() is the configuration a case hands dbus-run-session.
"""

from __future__ import annotations

import atexit
import os
from pathlib import Path
import re
import selectors
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time

import pytest

from intergen.tests import state_isolation

# The bus's own name. ListActivatableNames always lists it: the bus itself is
# always there to answer.
BUS_NAME = "org.freedesktop.DBus"
BUS_PATH = "/org/freedesktop/DBus"
GATE_ENV = "INTERGENOS_INSTALLED_GATES"
MARKER = "reaches_the_session_bus"
_START_TIMEOUT_S = 10.0
# The deepest runtime directory the run's own sockets fit in (a unix socket's
# path is limited to 107 bytes; the display's is broadway<N>.socket inside it).
_RUNTIME_DEPTH = 80

_CONFIG = """<!DOCTYPE busconfig PUBLIC
 "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<!-- A session bus that can activate nothing: no service directory, no
     include. A call to a name nobody owns fails as unknown and starts
     nothing. Written by intergen/tests/private_session_bus.py and .sh alike. -->
<busconfig>
  <type>session</type>
  <listen>unix:dir={directory}</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""

# Every element through which a bus configuration can name a service to
# activate, directly or by reading another file.
_ACTIVATING = re.compile(
    r"<(standard_session_servicedirs|standard_system_servicedirs|servicedir"
    r"|servicehelper|includedir|include)\b")


class PrivateBusUnavailable(Exception):
    """No private bus could be started on this machine; the reason, in words."""


class PrivateBusRefused(pytest.fail.Exception):
    """A bus a case would reach is not one that activates nothing.

    Deliberately not an Exception, as state_isolation's refusal is not: a
    product's broad error handler must not turn it into an ordinary result.
    It is pytest's own failure outcome, so pytest reports it by name wherever
    it is raised: measured 2026-11-17, raised as a bare BaseException in a
    unittest class's setUpClass it named the first case of the class only,
    and pytest reported every later case with an AssertionError of its own
    (its fixture cache keeps a failure outcome and re-raises it per case).
    """


def config_text(directory: str | os.PathLike) -> str:
    """The configuration of a bus that listens in ``directory``."""
    return _CONFIG.format(directory=os.fspath(directory))


def config_activates(text: str) -> bool:
    """True when a bus configuration names anything a bus could activate."""
    return _ACTIVATING.search(text) is not None


def _socket_directory(prefix: str = "igos-bus-") -> str:
    """A new private directory with room for a bus's socket in it.

    A unix socket's path is limited to 107 bytes, and a run's temporary
    directory can be deep enough to leave too little: measured, a bus started
    under a runner's scratch tree refused with "Socket name too long". Below
    such a directory, /tmp, the stock session configuration's own place for
    the socket, is used instead. mkdtemp makes it readable by its owner alone.
    """
    parent = tempfile.gettempdir()
    if len(parent) > 48:
        parent = "/tmp"
    return tempfile.mkdtemp(prefix=prefix, dir=parent)


def config_file(directory: str | os.PathLike | None = None) -> Path:
    """The configuration, written into ``directory`` (by default a new private
    one, removed when the run ends) and listening there, for dbus-run-session
    --config-file."""
    if directory is None:
        directory = _socket_directory()
        atexit.register(shutil.rmtree, directory, ignore_errors=True)
    path = Path(directory) / "session.conf"
    path.write_text(config_text(directory))
    return path


def _bus_socket(address: str | None) -> str | None:
    """The socket an address names: a path, or '@name' for an abstract one."""
    for entry in (address or "").split(";"):
        kind, _, rest = entry.partition(":")
        if kind != "unix":
            continue
        keys = dict(item.partition("=")[::2] for item in rest.split(","))
        if keys.get("path"):
            return os.path.realpath(keys["path"])
        if keys.get("abstract"):
            return "@" + keys["abstract"]
    return None


def account_bus_socket() -> str:
    """The account's own session bus, where a client looks when no address is set."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return os.path.realpath(os.path.join(runtime, "bus"))


def _bus_call(address: str, method: str, *args: str) -> str:
    if shutil.which("dbus-send") is None:
        raise PrivateBusUnavailable(
            "dbus-send is not installed, so no bus can be asked what it can activate")
    done = subprocess.run(
        ["dbus-send", f"--bus={address}", "--print-reply", f"--dest={BUS_NAME}",
         BUS_PATH, f"{BUS_NAME}.{method}", *args],
        capture_output=True, text=True, timeout=_START_TIMEOUT_S)
    if done.returncode != 0:
        raise PrivateBusRefused(
            f"the bus at {address} did not answer {method}: {done.stderr.strip()}")
    return done.stdout


def name_owner_pid(address: str, name: str) -> int | None:
    """The process that owns ``name`` on the bus at ``address``, or None while
    nobody does; the bus itself answers."""
    if shutil.which("dbus-send") is None:
        raise PrivateBusUnavailable(
            "dbus-send is not installed, so no bus can be asked who owns a name")
    done = subprocess.run(
        ["dbus-send", f"--bus={address}", "--print-reply", f"--dest={BUS_NAME}",
         BUS_PATH, f"{BUS_NAME}.GetConnectionUnixProcessID", f"string:{name}"],
        capture_output=True, text=True, timeout=_START_TIMEOUT_S)
    if done.returncode != 0:
        if "NameHasNoOwner" in done.stderr:
            return None
        raise PrivateBusRefused(
            f"the bus at {address} did not say who owns {name}: {done.stderr.strip()}")
    return int(re.findall(r"uint32 (\d+)", done.stdout)[0])


def activatable_names(address: str) -> list[str]:
    """The names the bus at ``address`` can activate, as the bus itself lists them."""
    return re.findall(r'string "([^"]+)"', _bus_call(address, "ListActivatableNames"))


def daemon_environment(address: str) -> dict[str, str]:
    """The environment the bus daemon at ``address`` runs with: the one it would
    hand a service it activated."""
    pid = int(re.findall(r"uint32 (\d+)", _bus_call(
        address, "GetConnectionUnixProcessID", f"string:{BUS_NAME}"))[0])
    raw = Path(f"/proc/{pid}/environ").read_bytes()
    return dict(entry.partition("=")[::2] for entry in
                raw.decode(errors="replace").split("\0") if "=" in entry)


def refusal(address: str | None) -> str | None:
    """Why the bus at ``address`` is not one a case may reach, or None.

    It may be reached when it can activate no name and its daemon runs on
    private bases. The bus itself is asked both, never its configuration
    file: what counts is what the running daemon read.
    """
    if not address:
        return "no session bus address is set"
    socket = _bus_socket(address)
    if socket is not None and socket == account_bus_socket():
        return f"{address} is the account's own session bus"
    names = [name for name in activatable_names(address) if name != BUS_NAME]
    if names:
        return f"the bus at {address} can activate {', '.join(sorted(names))}"
    environment = daemon_environment(address)
    for variable, _ in state_isolation.PER_USER_BASES:
        if not state_isolation.base_is_private(environment.get(variable)):
            return (f"the bus at {address} runs its daemon with {variable}="
                    f"{environment.get(variable)!r}, which is not private state")
    return None


class PrivateSessionBus:
    """A dbus-daemon of its own on the configuration above, listening in a
    private directory, checked by the bus itself before it is handed out."""

    def __init__(self, env: dict[str, str] | None = None) -> None:
        if shutil.which("dbus-daemon") is None:
            raise PrivateBusUnavailable(
                "dbus-daemon is not installed, so no private session bus can be started")
        self._dir = _socket_directory()
        self.config = config_file(self._dir)
        # The daemon's own messages go to a file, never to a pipe nobody
        # reads: a bus that lives for a whole run must not block on a full one.
        self.log = Path(self._dir) / "bus.log"
        with open(self.log, "w") as log:
            self._proc = subprocess.Popen(
                ["dbus-daemon", f"--config-file={self.config}", "--nofork",
                 "--print-address=1"],
                stdout=subprocess.PIPE, stderr=log, text=True, env=env)
        selector = selectors.DefaultSelector()
        selector.register(self._proc.stdout, selectors.EVENT_READ)
        ready = selector.select(timeout=_START_TIMEOUT_S)
        selector.close()
        self.address = self._proc.stdout.readline().strip() if ready else ""
        if not self.address:
            said = self.log.read_text().strip()
            self.close()
            raise PrivateBusUnavailable(
                f"the private session bus did not start within "
                f"{_START_TIMEOUT_S:g} s: {said or 'it printed no address'}")
        self.pid = self._proc.pid
        try:
            why = refusal(self.address)
        except BaseException:
            self.close()
            raise
        if why is not None:
            self.close()
            raise PrivateBusRefused(why)

    def close(self) -> None:
        if self._proc.poll() is None:
            self._proc.terminate()
            self._proc.wait(timeout=_START_TIMEOUT_S)
        if self._proc.stdout is not None:
            self._proc.stdout.close()
        shutil.rmtree(self._dir, ignore_errors=True)

    def __enter__(self) -> "PrivateSessionBus":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


class SystemManagerStandIn:
    """The system manager's stand-in (system_manager_double.py), started on the
    bus at ``address`` and handed out once it owns the manager's name there."""

    PROGRAM = Path(__file__).resolve().with_name("system_manager_double.py")

    def __init__(self, address: str, directory: str) -> None:
        self.log = Path(directory) / "system-manager-stand-in.log"
        with open(self.log, "w") as log:
            self._proc = subprocess.Popen([sys.executable, "-I", str(self.PROGRAM), address],
                                          stdout=subprocess.PIPE, stderr=log, text=True)
        selector = selectors.DefaultSelector()
        selector.register(self._proc.stdout, selectors.EVENT_READ)
        ready = selector.select(timeout=_START_TIMEOUT_S)
        selector.close()
        line = self._proc.stdout.readline().strip() if ready else ""
        if not line.startswith("READY "):
            said = self.log.read_text().strip().splitlines()
            self.close()
            raise PrivateBusUnavailable(
                f"the system manager's stand-in did not start within {_START_TIMEOUT_S:g} s: "
                f"{said[-1] if said else 'it printed nothing'}")
        self.name = line.removeprefix("READY ")

    def close(self) -> None:
        if self._proc.poll() is None:
            self._proc.terminate()
            self._proc.wait(timeout=_START_TIMEOUT_S)
        if self._proc.stdout is not None:
            self._proc.stdout.close()


def _account_bus_sockets() -> set[str]:
    return {account_bus_socket(), f"/run/user/{os.getuid()}/bus"}


def account_manager_socket() -> str:
    """The account's own user manager, where its clients look by the runtime directory."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return os.path.realpath(os.path.join(runtime, "systemd", "private"))


def _account_manager_sockets() -> set[str]:
    return {account_manager_socket(), f"/run/user/{os.getuid()}/systemd/private"}


# The machine's system bus, where a client looks when no address is set.
MACHINE_SYSTEM_BUS = "/run/dbus/system_bus_socket"


def _machine_system_bus_sockets() -> set[str]:
    return {os.path.realpath(MACHINE_SYSTEM_BUS), MACHINE_SYSTEM_BUS,
            "/var/run/dbus/system_bus_socket"}


def person_runtime_directory() -> str:
    """The person's runtime directory, where every client finds their session
    bus, user manager and display by names it knows."""
    return os.path.realpath(f"/run/user/{os.getuid()}")


# An X server's socket, a file or the same name in the abstract namespace. The
# run's own display is a broadway one in its runtime directory, never an X server.
_X_SOCKET = re.compile(r"/tmp/\.X11-unix/X\d+")


def _a_persons_display(path: str) -> bool:
    """True for an X server's socket or a Wayland display in the person's runtime directory."""
    if _X_SOCKET.fullmatch(path):
        return True
    return (os.path.dirname(path) == person_runtime_directory()
            and os.path.basename(path).startswith("wayland-"))


def runtime_directory_refusal(value: str | None) -> str | None:
    """Why ``value`` is no private runtime directory for a run, or None: unset
    (a client then takes the person's), the person's own or inside it, or not
    a directory of this account's alone. Pure apart from reading the directory."""
    person = person_runtime_directory()
    if not value or not os.path.isabs(value):
        return f"XDG_RUNTIME_DIR is {value!r}, so a client takes the person's {person}"
    real = os.path.realpath(value)
    if real == person or real.startswith(person + os.sep):
        return f"XDG_RUNTIME_DIR={value} is the person's runtime directory or inside it"
    try:
        info = os.stat(real)
    except OSError as exc:
        return f"XDG_RUNTIME_DIR={value} cannot be read ({exc.strerror})"
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        return (f"XDG_RUNTIME_DIR={value} is not a directory of this account's alone "
                f"(mode {stat.S_IMODE(info.st_mode):o}, owner {info.st_uid})")
    return None


# The user manager's clients: given --user, each connects to the person's
# manager by the runtime directory, whatever bus address it is handed.
MANAGER_CLIENTS = ("systemd-run", "systemctl", "systemd-analyze", "systemd-mount",
                   "systemd-umount")
_ENV_TAKES_A_VALUE = ("-u", "--unset", "-C", "--chdir")


def _names_the_socket(text: str, sockets: set[str]) -> str | None:
    for socket in sockets:
        if re.search(re.escape(socket) + r"(?=$|[,;\s'\"])", text):
            return socket
    return None


def _value(env, name: str) -> str | None:
    if env is None:
        return None
    return next((os.fsdecode(value) for key, value in env.items()
                 if os.fsdecode(key) == name), None)


def _is_a_stand_in(program: str, env=None) -> bool:
    """Whether ``program`` is one a case wrote under the run's own temporary
    tree to stand in for a manager client (measured: a case's held program
    named systemctl), not the installed client, which reaches the person's
    manager. Resolved as the start resolves it: an absolute path as given, a
    bare name on the PATH the start hands on."""
    path = program if os.path.isabs(program) else shutil.which(
        program, path=_value(env, "PATH") or os.environ.get("PATH"))
    if not path:
        return False
    real = os.path.realpath(path)
    roots = {os.path.realpath(tempfile.gettempdir())}
    if getattr(state_isolation, "ROOT", None):
        roots.add(os.path.realpath(state_isolation.ROOT))
    return any(real.startswith(root + os.sep) for root in roots)


def _program_at(words: list[str]) -> int:
    """Where the program starts in ``words``: after env's options and
    assignments when the command starts through env, else at the first word."""
    if os.path.basename(words[0]) != "env":
        return 0
    i = 1
    while i < len(words):
        word = words[i]
        if word in _ENV_TAKES_A_VALUE:
            i += 2
        elif word.startswith("-") or ("=" in word and not word.startswith("/")):
            i += 1
        else:
            break
    return i


_WHERE = (" (intergen/tests/private_session_bus.py); a case stands in for the "
          "program (intergen/tests/tool_process_fixture.py) instead")


def start_refusal(argv, env=None) -> str | None:
    """Why starting ``argv`` with ``env`` would reach the person's session, or
    None: a real start through the user manager, a call to the manager by one
    of its clients given --user, an argument naming the account's session bus
    or user manager, or an environment handing the child either or the
    runner's bus. Pure apart from reading the environment, so a case can
    assert the rule directly."""
    if isinstance(argv, (str, bytes, os.PathLike)):
        try:
            words = shlex.split(os.fsdecode(argv))
        except ValueError:
            words = [os.fsdecode(argv)]
    else:
        words = [os.fsdecode(word) for word in argv]
    if not words:
        return None
    shown = f"{shlex.join(words[:8])}{' ...' if len(words) > 8 else ''}"
    at = _program_at(words)
    if at < len(words):
        program = os.path.basename(words[at])
        rest = words[at + 1:]
        options = rest[:rest.index("--")] if "--" in rest else rest
        stand_in = _is_a_stand_in(words[at], env)
        if program == "systemd-run" and "--user" in options and not stand_in:
            return (f"{shown} is a real start through the person's user manager: the "
                    f"manager is asked over the account's session bus and runs the "
                    f"program with the account's own home and bus, and this run hands "
                    f"its cases neither" + _WHERE)
        if program in MANAGER_CLIENTS and "--user" in options and not stand_in:
            return (f"{shown} reaches the person's user manager, which its clients "
                    f"find by the runtime directory ({account_manager_socket()}) "
                    f"whatever bus address this run hands on" + _WHERE)
    for word in words:
        socket = _names_the_socket(word, _account_bus_sockets())
        if socket is not None:
            return (f"{shown} names the account's own session bus, {socket}, which "
                    f"this run does not hand its cases" + _WHERE)
        socket = _names_the_socket(word, _account_manager_sockets())
        if socket is not None:
            return (f"{shown} names the person's user manager, {socket}, which "
                    f"this run does not hand its cases" + _WHERE)
        socket = _names_the_socket(word, _machine_system_bus_sockets())
        if socket is not None:
            return (f"{shown} names the machine's system bus, {socket}, which "
                    f"this run does not hand its cases" + _WHERE)
    if env is not None:
        address = _value(env, "DBUS_SESSION_BUS_ADDRESS")
        socket = _bus_socket(address)
        if socket is not None and (
                socket in _account_bus_sockets() | _account_manager_sockets() or (
                    RUNNER_ADDRESS and socket == _bus_socket(RUNNER_ADDRESS))):
            return (f"{shown} is handed DBUS_SESSION_BUS_ADDRESS={address}, the "
                    f"account's own session bus, the person's user manager or the "
                    f"runner's bus" + _WHERE)
        address = _value(env, "DBUS_SYSTEM_BUS_ADDRESS")
        socket = _bus_socket(address)
        if socket is not None and (
                socket in _machine_system_bus_sockets() or (
                    RUNNER_SYSTEM_ADDRESS and socket == _bus_socket(RUNNER_SYSTEM_ADDRESS)
                    and socket != _bus_socket(SYSTEM_ADDRESS))):
            return (f"{shown} is handed DBUS_SYSTEM_BUS_ADDRESS={address}, the "
                    f"machine's system bus or the runner's" + _WHERE)
    return None


def refuses(argv, env=None) -> str | None:
    """Why this run's floor refuses starting ``argv``, or None: start_refusal's
    reason once the floor is established, and None when it stands aside or was
    not established, where it refuses nothing. A probe asks here first, so a
    question for the person's session is answered without a start."""
    if STOOD_ASIDE or not _ESTABLISHED:
        return None
    return start_refusal(argv, os.environ if env is None else env)


def connect_refusal(address) -> str | None:
    """Why this process connecting to ``address`` would reach the person's
    session or the machine's system bus, or None: the account's session bus, the
    person's user manager or display, or the machine's system bus, by its path,
    which a program can build from the uid whatever address the run hands on.
    Pure apart from resolving the path, so a case can assert the rule directly."""
    if isinstance(address, (bytes, bytearray)):
        address = os.fsdecode(bytes(address))
    if not isinstance(address, str) or not address:
        return None
    if address.startswith("\0"):
        if not _X_SOCKET.fullmatch(address[1:]):
            return None
        what, own = "the person's display", "GTK draws on the run's own display"
    else:
        path = os.path.realpath(address)
        if path in _account_bus_sockets():
            what, own = "the account's own session bus", "the case's own bus is in DBUS_SESSION_BUS_ADDRESS"
        elif path in _account_manager_sockets():
            what, own = "the person's user manager", "the case's own bus is in DBUS_SESSION_BUS_ADDRESS"
        elif path in _machine_system_bus_sockets():
            what, own = "the machine's system bus", "the case's own system bus is in DBUS_SYSTEM_BUS_ADDRESS"
        elif _a_persons_display(path):
            what, own = "the person's display", "GTK draws on the run's own display"
        else:
            return None
    return (f"a connection to {address!r} reaches {what} by its path, which this run "
            f"does not hand its cases (intergen/tests/private_session_bus.py); {own}")


def well_known_paths() -> list[tuple[str, str]]:
    """The paths every client knows the person's session by, each proved refused at entry."""
    person = f"/run/user/{os.getuid()}"
    return [("the session bus", f"{person}/bus"),
            ("the user manager", f"{person}/systemd/private"),
            ("the person's Wayland display", f"{person}/wayland-0"),
            ("the person's X display", "/tmp/.X11-unix/X0"),
            ("the person's X display (its abstract name)", "\0/tmp/.X11-unix/X0"),
            ("the machine's system bus", MACHINE_SYSTEM_BUS)]


def prove_refused_by_path() -> list[str]:
    """Connect to each well-known path from this process and show it refused
    before any connection is made: the rule names it, and a hook this process
    holds raises on the audit event, so the connect never starts. A line each;
    PrivateBusRefused names a path that is not refused."""
    lines = []
    for what, path in well_known_paths():
        if connect_refusal(path) is None:
            raise PrivateBusRefused(f"entry proof failed: the floor's rule does not refuse {what} at {path!r}")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            try:
                probe.connect(path)
            except (KeyboardInterrupt, SystemExit):
                raise
            except OSError as exc:
                raise PrivateBusRefused(f"entry proof failed: {what} at {path!r} was not refused before "
                                        f"the connection was made ({exc.strerror})") from None
            except BaseException as exc:  # a hook's refusal on the audit event: no connection was made
                lines.append(f"entry proof, {what} by its path: {path!r} refused before any "
                             f"connection ({type(exc).__name__})")
            else:
                raise PrivateBusRefused(f"entry proof failed: {what} at {path!r} was connected")
    return lines


def _refuse_what_reaches_the_persons_session(event: str, args) -> None:
    if event == "subprocess.Popen":
        why = start_refusal(args[1], args[3])
    elif event in ("os.posix_spawn", "os.exec"):
        why = start_refusal(args[1], args[2])
    elif event == "socket.connect":
        why = connect_refusal(args[1])
    else:
        return
    if why is not None:
        raise PrivateBusRefused(why)


# The run's floor, once established.
DISPLAY_VARIABLES = ("DISPLAY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "GDK_BACKEND",
                     "BROADWAY_DISPLAY")
_BROADWAY_PORT_BASE = 18000      # each display's HTTP side, on the loopback address only


class PrivateDisplay:
    """A gtk4-broadwayd of the run's own: a display GTK draws on that is no
    person's, its socket in the runtime directory under a display number no
    other server holds there."""

    def __init__(self) -> None:
        if shutil.which("gtk4-broadwayd") is None:
            raise PrivateBusUnavailable(
                "gtk4-broadwayd is not installed, so no private display can be started")
        runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        self._proc = None
        self._dir = _socket_directory()
        log = Path(self._dir) / "broadwayd.log"
        for number in range(40, 100):
            socket = Path(runtime) / f"broadway{number + 1}.socket"
            if socket.exists():
                continue
            with open(log, "w") as out:
                proc = subprocess.Popen(
                    ["gtk4-broadwayd", "--address", "127.0.0.1", "--port",
                     str(_BROADWAY_PORT_BASE + number), f":{number}"],
                    stdout=out, stderr=out, env={**os.environ, "XDG_RUNTIME_DIR": runtime})
            end = time.monotonic() + _START_TIMEOUT_S
            while proc.poll() is None and not socket.exists() and time.monotonic() < end:
                time.sleep(0.02)
            if proc.poll() is None and socket.exists():
                self._proc, self.number, self.socket, self.log = proc, number, socket, log
                return
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=_START_TIMEOUT_S)
        shutil.rmtree(self._dir, ignore_errors=True)
        raise PrivateBusUnavailable("no display number from :40 to :99 was free for gtk4-broadwayd")

    def close(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            self._proc.wait(timeout=_START_TIMEOUT_S)
        try:
            self.socket.unlink()
        except (AttributeError, FileNotFoundError):
            pass
        shutil.rmtree(self._dir, ignore_errors=True)


ENTRY_PROOF: list[str] = []         # what the floor proved at entry, a line each
RUNNER_RUNTIME: str | None = None   # the runtime directory the runner handed, when refused
DISPLAY: PrivateDisplay | None = None   # the run's own display, once started
DISPLAY_UNAVAILABLE: str | None = None  # why the run has none
NO_DISPLAY: str | None = None       # the path WAYLAND_DISPLAY names, which does not exist
RUNNER_DISPLAY: dict = {}           # the display variables the runner handed the run
ADDRESS: str | None = None          # the run's private bus
UNAVAILABLE: str | None = None      # why the run has none
STOOD_ASIDE: str | None = None      # why the floor does not apply to this run
RUNNER_ADDRESS: str | None = None   # the address the runner handed the run
SYSTEM_ADDRESS: str | None = None   # the run's private system bus
SYSTEM_UNAVAILABLE: str | None = None   # why the run has none
SYSTEM_MANAGER_UNAVAILABLE: str | None = None   # why its stand-in for the manager is not answering
RUNNER_SYSTEM_ADDRESS: str | None = None   # the system bus address the runner handed the run
_FLOOR: PrivateSessionBus | None = None
_SYSTEM_FLOOR: PrivateSessionBus | None = None
_SYSTEM_MANAGER: SystemManagerStandIn | None = None
_ESTABLISHED = False


def establish() -> None:
    """Give the run its private bus; see the module docstring. Idempotent: the
    project-root conftest and the assistant test directory's both call it."""
    global ADDRESS, UNAVAILABLE, STOOD_ASIDE, RUNNER_ADDRESS, NO_DISPLAY, DISPLAY
    global DISPLAY_UNAVAILABLE, _FLOOR, _ESTABLISHED, RUNNER_RUNTIME
    global SYSTEM_ADDRESS, SYSTEM_UNAVAILABLE, SYSTEM_MANAGER_UNAVAILABLE, RUNNER_SYSTEM_ADDRESS
    global _SYSTEM_FLOOR, _SYSTEM_MANAGER
    if _ESTABLISHED:
        return
    _ESTABLISHED = True
    RUNNER_ADDRESS = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    RUNNER_SYSTEM_ADDRESS = os.environ.get("DBUS_SYSTEM_BUS_ADDRESS")
    RUNNER_DISPLAY.update({variable: os.environ[variable] for variable in DISPLAY_VARIABLES
                           if variable in os.environ})
    if os.environ.get(GATE_ENV) == "1":
        STOOD_ASIDE = (f"{GATE_ENV}=1: the installed tier measures the installed "
                       f"system on the account's own bus and display")
        return
    state_isolation.assert_private_state("the private session bus")
    sys.addaudithook(_refuse_what_reaches_the_persons_session)
    # The runtime directory, where every client finds the person's session by
    # name: the runner's when it is private, else one of the run's own; then
    # each well-known path, refused in this process before a connection.
    handed = os.environ.get("XDG_RUNTIME_DIR")
    why = runtime_directory_refusal(handed)
    if why is None and len(os.path.realpath(handed)) > _RUNTIME_DEPTH:
        # Measured: the display's socket did not fit, and its start waited out
        # every display number in turn, minutes before the first case.
        why = (f"XDG_RUNTIME_DIR={handed} is private but too deep for the run's own sockets "
               f"(a unix socket's path is limited to 107 bytes)")
    if why is None:
        ENTRY_PROOF.append(f"entry proof, the runtime directory by its variable: XDG_RUNTIME_DIR={handed} "
                           f"is this account's alone, not the person's {person_runtime_directory()}")
    else:
        RUNNER_RUNTIME = handed
        own = _socket_directory("igos-runtime-")
        atexit.register(shutil.rmtree, own, ignore_errors=True)
        os.environ["XDG_RUNTIME_DIR"] = own
        ENTRY_PROOF.append(f"entry proof, the runtime directory by its variable: the runner's was "
                           f"refused ({why}); the run's own is {own}, this account's alone")
    ENTRY_PROOF.extend(prove_refused_by_path())
    for variable in DISPLAY_VARIABLES:
        os.environ.pop(variable, None)
    NO_DISPLAY = str(Path(state_isolation.ROOT) / "no-display-was-handed-on")
    os.environ["WAYLAND_DISPLAY"] = NO_DISPLAY
    # A bus started by activation hands its child these too; a client asking
    # for the starter bus would otherwise still reach the runner's.
    for variable in ("DBUS_STARTER_ADDRESS", "DBUS_STARTER_BUS_TYPE"):
        os.environ.pop(variable, None)
    # A bus daemon asks for its account's groups as it starts, and for a caller's
    # as one connects. Through nss-systemd that goes to systemd-userdbd, whose
    # reply took 5 to 6 seconds now and then on a desktop at a load of 1
    # (measured 2026-12-24), so now and then a run found no bus. The accounts of
    # /etc/passwd and /etc/group are read as before.
    os.environ["SYSTEMD_BYPASS_USERDB"] = "1"
    try:
        _FLOOR = PrivateSessionBus()
    except PrivateBusUnavailable as exc:
        UNAVAILABLE = str(exc)
        refused = Path(state_isolation.ROOT) / "no-private-session-bus-was-started"
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={refused}"
    else:
        atexit.register(_FLOOR.close)
        ADDRESS = os.environ["DBUS_SESSION_BUS_ADDRESS"] = _FLOOR.address
    # The system bus: a second bus of the same configuration, and on it the
    # system manager's stand-in, started once the session address is the run's.
    try:
        _SYSTEM_FLOOR = PrivateSessionBus()
    except PrivateBusUnavailable as exc:
        SYSTEM_UNAVAILABLE = str(exc)
        refused = Path(state_isolation.ROOT) / "no-private-system-bus-was-started"
        os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = f"unix:path={refused}"
    else:
        atexit.register(_SYSTEM_FLOOR.close)
        SYSTEM_ADDRESS = os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = _SYSTEM_FLOOR.address
        try:
            _SYSTEM_MANAGER = SystemManagerStandIn(SYSTEM_ADDRESS, _SYSTEM_FLOOR._dir)
        except (PrivateBusUnavailable, OSError) as exc:
            SYSTEM_MANAGER_UNAVAILABLE = str(exc)
        else:
            # Registered after the bus's own close, so it is closed first.
            atexit.register(_SYSTEM_MANAGER.close)
    ENTRY_PROOF.append(
        f"entry proof, the system bus by its variable: DBUS_SYSTEM_BUS_ADDRESS="
        f"{os.environ['DBUS_SYSTEM_BUS_ADDRESS']} "
        + (f"names a socket that does not exist ({SYSTEM_UNAVAILABLE})" if SYSTEM_UNAVAILABLE
           else "is the suite's own")
        + f", not the machine's {MACHINE_SYSTEM_BUS} (the runner handed "
        f"{RUNNER_SYSTEM_ADDRESS or 'none'})")
    # The display's daemon starts after the bus address is the run's own, so it
    # is handed nothing of the runner's.
    try:
        DISPLAY = PrivateDisplay()
    except PrivateBusUnavailable as exc:
        DISPLAY_UNAVAILABLE = str(exc)
    else:
        atexit.register(DISPLAY.close)
        os.environ.update({"GDK_BACKEND": "broadway", "BROADWAY_DISPLAY": f":{DISPLAY.number}",
                           "GSK_RENDERER": "cairo"})
    # Registered last, so it runs first at exit, before the run's buses close.
    atexit.register(_hold_the_exit)


def _hold_the_exit() -> None:
    """Keep the run's exit whole while it closes its own buses.

    A GDBus connection made with GLib's default exit-on-close raises SIGTERM in
    its process when its bus goes away, from the thread whose main loop
    dispatches its closed signal. The run closes both of its buses at exit, so
    such a connection, held by a module or a case, ended the process there and
    every exit handler after it was skipped: measured 2026-11-17, a collection
    of the other roots ended by SIGTERM at exit with the run's session bus
    daemon left running and its private state left in place. SIGTERM is
    ignored for the rest of the exit; the exit is bounded by each close's own
    timeout.
    """
    signal.signal(signal.SIGTERM, signal.SIG_IGN)


def header() -> str:
    """The run's session bus and display, as handed to its cases, in one line:
    the run's own log says what environment it handed on."""
    if STOOD_ASIDE:
        return f"session bus and display: the runner's, unchanged ({STOOD_ASIDE})"
    if not _ESTABLISHED:
        return "session bus: not established (the project-root conftest did not run)"
    handed = ", ".join(f"{k}={v}" for k, v in sorted(RUNNER_DISPLAY.items())) or "none"
    own = (f"GTK draws on the run's own broadway display :{DISPLAY.number} "
           f"({DISPLAY.socket})" if DISPLAY is not None else
           f"no display for GTK, whose cases fail by name ({DISPLAY_UNAVAILABLE})")
    display = (f"display: not the person's (DISPLAY and WAYLAND_SOCKET removed, "
               f"WAYLAND_DISPLAY={NO_DISPLAY}, which does not exist; {own}; the "
               f"runner handed on {handed})")
    if SYSTEM_UNAVAILABLE:
        system = f"system bus: NONE, every connection is refused ({SYSTEM_UNAVAILABLE})"
    elif SYSTEM_MANAGER_UNAVAILABLE:
        system = (f"system bus: the suite's own at {SYSTEM_ADDRESS}, which can activate "
                  f"nothing, with no manager answering on it ({SYSTEM_MANAGER_UNAVAILABLE})")
    else:
        system = (f"system bus: the suite's own at {SYSTEM_ADDRESS}, which can activate "
                  f"nothing, its manager the stand-in in system_manager_double.py (the "
                  f"machine's {MACHINE_SYSTEM_BUS} was not used)")
    if UNAVAILABLE:
        return (f"session bus: NONE, every connection is refused; cases marked "
                f"{MARKER} fail ({UNAVAILABLE}); {system}; {display}")
    return (f"session bus: the suite's own at {ADDRESS}, which can activate "
            f"nothing (the runner's was not used); {system}; {display}")


def entry_proof_lines() -> list[str]:
    """The floor's proof at entry, a line each, for the head of the run's log."""
    if STOOD_ASIDE:
        return [f"entry proof: none, the floor stands aside ({STOOD_ASIDE})"]
    if not _ESTABLISHED:
        return ["entry proof: none, the floor was not established (the project-root conftest did not run)"]
    return list(ENTRY_PROOF)


def display_refusal(nodeid: str, module) -> str | None:
    """Why a case may not be set up for want of a display, or None: its module
    loads GTK and the run has no display of its own to give it, where building
    a widget crashes the whole run."""
    if STOOD_ASIDE or not _ESTABLISHED or DISPLAY is not None:
        return None
    if not any(name in vars(module) for name in ("Gtk", "Adw", "Gdk")):
        return None
    return (f"{nodeid} builds GTK widgets, and the run has no display of its own to "
            f"give it ({DISPLAY_UNAVAILABLE}); the person's display is never handed "
            f"on (intergen/tests/private_session_bus.py)")


def check_case(nodeid: str, marked: bool) -> None:
    """Refuse a case that would reach the runner's or the account's bus, and
    fail a marked case by name when the run has no private bus."""
    if STOOD_ASIDE or not _ESTABLISHED:
        return
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    socket = _bus_socket(address)
    if address is None or socket == account_bus_socket() or (
            RUNNER_ADDRESS and socket == _bus_socket(RUNNER_ADDRESS)):
        raise PrivateBusRefused(
            f"{nodeid}: DBUS_SESSION_BUS_ADDRESS is {address!r}, which reaches the "
            f"bus the run was handed or the account's own. Give the case a bus of "
            f"its own (intergen/tests/private_session_bus.py); never put the "
            f"runner's back.")
    system = os.environ.get("DBUS_SYSTEM_BUS_ADDRESS")
    socket = _bus_socket(system)
    if system is None or socket in _machine_system_bus_sockets() or (
            RUNNER_SYSTEM_ADDRESS and socket == _bus_socket(RUNNER_SYSTEM_ADDRESS)
            and socket != _bus_socket(SYSTEM_ADDRESS)):
        raise PrivateBusRefused(
            f"{nodeid}: DBUS_SYSTEM_BUS_ADDRESS is {system!r}, which reaches the "
            f"machine's system bus or the runner's. The run's own is in the "
            f"variable (intergen/tests/private_session_bus.py); never put either back.")
    if marked and UNAVAILABLE:
        import pytest
        pytest.fail(f"{nodeid} reaches the session bus, and the suite could not "
                    f"give the run one that activates nothing: {UNAVAILABLE}",
                    pytrace=False)
