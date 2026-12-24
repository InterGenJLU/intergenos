"""The services, the state of this machine and its memory: read when asked, and
told in a plain sentence by the routes of the kind read."""

from __future__ import annotations

import os
import subprocess
from types import SimpleNamespace

import pytest

from intergen import route_dispatch
from intergen.class_routes import machine_state, memory_use, printers, services
from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import drawn
from intergen.readings import memory, printer, unit
from intergen.request_asked import asks_for_a_look, asks_for_an_act

GIB = 2**30
# The readers themselves: this_machine stands in for both below.
listed, read_memory = unit.listed, memory.read


# --------------------------------------------------------------- the readers

def test_every_loaded_unit_is_listed_over_the_roots_own_bus(monkeypatch, tmp_path):
    bus = tmp_path / "run/dbus/system_bus_socket"
    bus.parent.mkdir(parents=True)
    bus.touch()
    calls = []

    def run(argv, **fields):
        calls.append((argv, fields["env"]["DBUS_SYSTEM_BUS_ADDRESS"]))
        return subprocess.CompletedProcess(
            argv, 0, "sshd.service loaded active running The OpenSSH server\n"
                     "old.mount not-found inactive dead old.mount\n", "")
    monkeypatch.setattr(unit.subprocess, "run", run)
    assert [tuple(row.values()) for row in listed(tmp_path)["readings"]] == [
        ("sshd.service", "loaded", "active", "running", "The OpenSSH server"),
        ("old.mount", "not-found", "inactive", "dead", "old.mount")]
    assert calls == [(["/usr/bin/systemctl", "--system", "--no-pager", "--all", "--plain",
                       "--no-legend", "--full", "list-units"], f"unix:path={bus}")]


@pytest.mark.parametrize("code, out", [(1, ""), (0, ""), (0, "a line\n")])
def test_a_list_that_was_not_given_is_an_error_and_no_bus_is_nothing(monkeypatch, tmp_path, code, out):
    assert listed(tmp_path) == {"status": "not present", "readings": [], "errors": []}
    (tmp_path / "run/dbus").mkdir(parents=True)
    (tmp_path / "run/dbus/system_bus_socket").touch()
    monkeypatch.setattr(unit.subprocess, "run",
                        lambda argv, **_fields: subprocess.CompletedProcess(argv, code, out, "no"))
    result = listed(tmp_path)
    assert result["status"] == "unavailable" and result["errors"] and not result["readings"]


def test_the_memory_and_the_programs_with_what_each_holds_for_itself(tmp_path):
    proc = tmp_path / "proc"
    proc.mkdir()
    (proc / "meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 400 kB\nSwapTotal: 0 kB\n"
                                  "SwapFree: 0 kB\nHugePages_Total:\n")
    for pid, name, line, statm in (
            (1, "systemd", b"/sbin/init\0", "900 50 20 1"),
            (7, "kworker/0:1", b"", "0 0 0 0"),
            (20, "firefox", b"/usr/lib/firefox/firefox\0-new\0", "900 100 40 1"),
            (21, "Isolated Web Co", b"/usr/lib/firefox/firefox\0-child\0", "900 60 40 1"),
            (22, "python3", b"/usr/bin/python3\0-X\0dev\0-I\0/usr/bin/intergen\0daemon\0", "900 10 4 1"),
            (26, "python3", b"python3\0-c\0import this\0", "900 9 9 1"),
            (27, "python3", b"python3\0-m\0http.server\0", "900 9 9 1"),
            (28, "run-parts", b"/bin/sh\0", "900 9 9 1"),
            (23, "sshd", b"sshd: someone@pts/0\0", "900 9 9 1"),
            (24, "gnome-terminal-", b"/usr/libexec/gnome-terminal-server\0", "900 5 1 1")):
        (proc / str(pid)).mkdir()
        (proc / str(pid) / "comm").write_text(name + "\n")
        (proc / str(pid) / "cmdline").write_bytes(line)
        (proc / str(pid) / "statm").write_text(statm)
    (proc / "25").mkdir()  # it ended while it was read
    result = read_memory(tmp_path)
    page = os.sysconf("SC_PAGE_SIZE")
    assert (result["status"], result["errors"]) == ("ok", [])
    assert [tuple(row.values()) for row in result["readings"]] == [
        ("memory", "memory", 1024000, 409600), ("swap", "swap", 0, 0),
        ("program", "firefox", 2, 80 * page), ("program", "init", 1, 30 * page),
        ("program", "intergen", 1, 6 * page), ("program", "gnome-terminal-server", 1, 4 * page),
        ("program", "http.server", 1, 0), ("program", "python3", 1, 0), ("program", "run-parts", 1, 0),
        ("program", "sshd", 1, 0)]


def test_a_memory_file_that_says_nothing_is_an_error(tmp_path):
    assert read_memory(tmp_path)["status"] == "not present"
    (tmp_path / "proc").mkdir()
    (tmp_path / "proc/meminfo").write_text("MemTotal: many kB\n")
    assert read_memory(tmp_path)["status"] == "unavailable"


# ------------------------------------------------------------- the routes' words

class _Router:
    """Hands back what a route has the direct answer give."""

    def __init__(self, log=None, forbids=False):  # noqa: ANN001
        self._log, self._turn_forbids_tools, self.ran = log, forbids, []

    def _direct_answer_result(self, _typed, text, *_named, **_fields):  # noqa: ANN001, ANN002, ANN003, ANN202
        return text

    def _run_fixed_command(self, command):  # noqa: ANN001, ANN202
        self.ran.append(command)
        return self._log


def _tell(route, typed, **router):  # noqa: ANN001, ANN003, ANN202
    return route.answer(_Router(**router), SimpleNamespace(user_input=typed, t0=0.0), typed)


def _unit(name, active="active", sub="running", load="loaded"):  # noqa: ANN001, ANN202
    return {"name": name, "load_state": load, "active_state": active, "sub_state": sub, "description": ""}


HERE = (_unit("sshd.service"), _unit("cups.service"), _unit("avahi-daemon.service"),
        _unit("NetworkManager.service"), _unit("setup.service", sub="exited"),
        _unit("quiet.service", "inactive", "dead"), _unit("quiet.socket", sub="listening"),
        _unit("gone.service", "inactive", "dead", "not-found"))
FAILED = _unit("backup.service", "failed", "failed")
PROGRAMS = (("firefox", 3 * GIB), ("gnome-shell", GIB // 2), ("python3", 2**20))


@pytest.fixture(autouse=True)
def this_machine(monkeypatch):  # noqa: ANN001, ANN201
    """This machine's readings, constructed; ``units`` and ``free`` change them."""
    here = SimpleNamespace(units=HERE, free=40, swap=(8, 6), errors=[], by_name={"fcron.service": "disabled",
                                                                                 "sshd.service": "enabled",
                                                                                 "avahi-daemon.service": "static"})
    monkeypatch.setattr(unit, "listed", lambda _root: {
        "status": "ok", "readings": [] if here.errors else list(here.units), "errors": here.errors})
    monkeypatch.setattr(unit, "read", lambda _root, name: {"status": "ok", "errors": [], "readings": [
        {**_unit(name, "inactive", "dead"), "unit_file_state": here.by_name[name]}]
        if name in here.by_name else []})
    monkeypatch.setattr(memory, "read", lambda _root: {"status": "ok", "errors": [], "readings": [
        {"kind": "memory", "name": "memory", "total_bytes": 64 * GIB, "free_bytes": here.free * GIB},
        {"kind": "swap", "name": "swap", "total_bytes": here.swap[0] * GIB, "free_bytes": here.swap[1] * GIB},
        *({"kind": "program", "name": name, "processes": 1, "memory_bytes": size} for name, size in PROGRAMS)]})
    monkeypatch.setattr(machine_state.shutil, "disk_usage", lambda _path: SimpleNamespace(
        total=100 * GIB, free=50 * GIB))
    monkeypatch.setattr(machine_state.os, "getloadavg", lambda: (0.5, 0.5, 0.5))
    monkeypatch.setattr(machine_state.os, "cpu_count", lambda: 8)
    return here


@pytest.mark.parametrize("typed, told", [
    ("is the print spooler running on this machine?", "cups (the print spooler) is running."),
    ("Is my ssh service active?", "sshd is running."),
    ("is NetworkManager running", "NetworkManager is running."),
    ("are sshd, cups and avahi running?", "sshd, cups and avahi-daemon are running."),
    ("can you tell me if sshd is running?", "sshd is running."),
    ("is sshd down?", "sshd is running."),
    ("What is the current status of avahi-daemon?", "avahi-daemon is running."),
    ("check cups now", "cups is running."),
    ("Is cron running?", "fcron (the cron service) is not running."),
    ("is setup active", "setup is active: it did its work at the start and ended, as it is meant to."),
    ("is quiet running", "quiet is not running, and starts by itself when something asks for it."),
    ("Is the docker service up?", "docker is not running: this machine has no service of that name"),
    ("check nginx immediately", "nginx is not running: this machine has no service of that name"),
    ("are nginx and sshd running", "nginx is not running: this machine has no service of that name, and no "
                                   "program of that name runs; sshd is running."),
    ("is firefox running?", "firefox is running, as a program and not as a system service."),
    ("is python running?", "python3 is running, as a program"),
    ("is sshd enabled?", "sshd is enabled, so it starts with this machine, and it is running."),
    ("is fcron enabled?", "fcron is disabled, so it does not start with this machine by itself, and it is not"),
    ("is avahi enabled?", "avahi-daemon is static: other services start it, and it is running."),
    ("Are my services running?", "4 services are running on this machine, and none has failed."),
    ("Are all my background services healthy?", "4 services are running on this machine, and none"),
    ("What services are running on my system?", "4 services are running on this machine: sshd, cups, avahi-daemon, "
                                               "NetworkManager. None has failed."),
    ("What's running on my system right now?", "3 programs are running on this machine. These hold the most "
                                              "memory: firefox (3.0 GiB), gnome-shell (512 MiB), python3 (1 MiB). "
                                              "4 services are running on this machine: sshd, cups"),
])
def test_a_service_is_told_by_its_state(typed, told):
    assert _tell(services, typed).startswith(told)


@pytest.mark.parametrize("typed", [
    "Is my microphone working?", "is github down?", "is steam up", "check disk", "check this file now",
    "is everything ok?", "is the firewall running", "Is bluetooth on?", "is my server up", "is the kernel running",
    "is my backup running", "why is sshd running?", "is nginx running on web1", "how do I restart cups",
    "what's running on port 8080", "What kernel am I running?", "is the service running", "which services failed", "is gone running",
])
def test_what_names_no_service_of_this_machine_goes_on(typed):
    assert _tell(services, typed) is None


@pytest.mark.parametrize("typed, units, told", [
    ("is anything failing right now?", (), "Nothing has failed on this machine: 4 services are running"),
    ("What's failing on my machine?", (), "Nothing has failed on this machine: 4 services are running"),
    ("What's failing on my machine?", (FAILED,), "backup.service has failed; `systemctl status backup.service`"),
    ("any failed services?", (FAILED, _unit("b.mount", "failed", "failed")),
     "2 have failed: backup.service and b.mount; `systemctl status NAME` shows why."),
    ("is everything ok?", (), "Nothing has failed on this machine. 4 services are running "
                              "(sshd, cups, avahi-daemon and NetworkManager). 40.0 GiB of 64.0 GiB of memory is "
                              "available, 50.0 GiB of 100.0 GiB is free on the system's disk, and the load is 0.5 "
                              "on 8 processors."),
    ("is everything all right?", (FAILED,), "backup.service has failed;"),
    ("is anything wrong?", (), "Nothing has failed"),
    ("any services failed?", (FAILED,), "backup.service has failed;"),
    ("Give me a status overview of my system.", (), "Nothing has failed on this machine. 4 services are running"),
    ("Are my services running?", (FAILED,), "4 services are running on this machine, and backup.service has failed;"),
])
def test_the_machine_is_told_by_what_was_read(this_machine, typed, units, told):
    this_machine.units = HERE + units
    route = services if "my services" in typed else machine_state
    assert _tell(route, typed).startswith(told)


def test_what_runs_short_is_told(this_machine):
    this_machine.free = 3
    told = _tell(machine_state, "is everything ok?")
    assert told.startswith("Nothing has failed on this machine. It is short of memory. 4 ")


def test_units_that_were_not_read_give_no_state(this_machine):
    this_machine.errors = [{"path": "bus", "error": "no"}]
    assert _tell(machine_state, "is everything ok?") is None
    assert _tell(services, "is sshd running?") is None


LOG = ("2026-12-23T18:44:56-06:00 host systemd-coredump[9]: Process 12 (python3) of user 1000 dumped core.\n"
       "      \n      Stack trace of thread 12:\n"
       "2026-12-23T18:44:51-06:00 host kernel: usb 1-2: device not accepting address\n"
       "2026-12-23T18:44:50-06:00 host systemd-coredump[7]: Process 11 (python3) of user 1000 dumped core.\n")


def test_the_errors_of_the_log_are_told_once_each_with_their_time():
    router = _Router(log=LOG)
    typed = "Show me recent errors on this machine."
    told = machine_state.answer(router, SimpleNamespace(user_input=typed, t0=0.0), typed)
    assert told == ("The last 3 errors in this machine's log, the newest first:\n"
                    "- Dec 23, 18:44, systemd-coredump: `Process 12 (python3) of user 1000 dumped core.` (2 times)\n"
                    "- Dec 23, 18:44, kernel: `usb 1-2: device not accepting address`")
    assert router.ran == ["journalctl -p err -n 30 -r --no-pager -o short-iso"]
    assert _tell(machine_state, typed, log="-- No entries --\n").startswith("I found no error in the part")
    assert _tell(machine_state, typed, log="something else") is None
    assert _tell(machine_state, typed) is None


@pytest.mark.parametrize("name", [
    "[intergenos.org](https://evil.example/get)", "**root** or `root`", "`", "<https://evil.example/get>"])
def test_a_message_of_the_log_is_drawn_as_it_stands_there(name):
    message = f"error: PAM: User not known for illegal user {name} from 192.0.2.7"
    told = _tell(machine_state, "are there any recent errors on this machine?", log=(
        f"2026-12-23T18:44:56-06:00 host sshd-session[9]: {message}\n"
        f"2026-12-23T18:44:50-06:00 host sshd-session[7]: {name}\n"))
    shown = drawn(told)
    assert f"sshd-session: {message}" in shown and f"sshd-session: {name}" in shown


@pytest.mark.parametrize("typed", [
    "is my disk failing?", "what failed during the update?", "is my system bloated?", "is my system up to date?",
    "what's the status of my order", "is everything ok with you?", "is everything ok at home?",
    "what's wrong with my printer", "are there any errors in my code", "why is something broken",
])
def test_what_asks_after_another_thing_is_no_state_of_the_machine(typed):
    assert _tell(machine_state, typed) is None


@pytest.mark.parametrize("typed, free, swap, told", [
    ("Is my RAM maxed out?", 40, (8, 6), "40.0 GiB of 64.0 GiB of memory is available for programs."),
    ("Am I running low on memory?", 8, (8, 6), "Only 8.0 GiB of 64.0 GiB of memory is available"),
    ("Is my RAM maxed out?", 2, (8, 6), "Only 2.0 GiB of 64.0 GiB of memory is available"),
    ("How much RAM do I have?", 40, (8, 6), "This machine has 64.0 GiB of memory; 40.0 GiB of it is available"),
    ("how much memory is in use", 40, (8, 6), "24.0 GiB of 64.0 GiB of memory is in use; 40.0 GiB is available"),
    ("What's using my memory?", 40, (8, 6), "The programs that hold the most memory: firefox (3.0 GiB), gnome-shell "
                                          "(512 MiB) and python3 (1 MiB). This machine has 64.0 GiB"),
    ("Is something eating all my memory?", 40, (8, 6), "40.0 GiB of 64.0 GiB of memory is available for "
                                                     "programs. The programs that hold the most memory: firefox"),
    ("how much memory is gnome-shell using", 40, (8, 6), "gnome-shell holds 512 MiB of memory. This machine has"),
    ("Is my swap full?", 40, (8, 6), "This machine has 8.0 GiB of swap; 2.0 GiB of it is in use (25 percent)."),
    ("Is my swap full?", 40, (8, 0), "This machine has 8.0 GiB of swap; 8.0 GiB of it is in use (100 percent). "
                                   "That is no shortage by itself: 40.0 GiB of 64.0 GiB of memory is available."),
    ("How much swap do I have?", 40, (0, 0), "This machine has no swap space"),
])
def test_the_memory_is_told_with_its_measure(this_machine, typed, free, swap, told):
    this_machine.free, this_machine.swap = free, swap
    assert _tell(memory_use, typed).startswith(told)


@pytest.mark.parametrize("typed", [
    "Do I have enough free memory to open LibreOffice?", "how much gpu memory do I have", "what's in your memory",
    "can I add more RAM", "what type of ram do I have", "why is my memory full", "do you remember my name",
])
def test_what_is_no_reading_of_the_memory_goes_on(typed):
    assert _tell(memory_use, typed) is None


def test_a_request_that_forbids_commands_is_told_that_none_ran(monkeypatch):
    def none(*_named, **_fields):  # noqa: ANN002, ANN003, ANN202
        raise AssertionError("a command ran")
    monkeypatch.setattr(unit, "listed", none)
    monkeypatch.setattr(printer, "read", none)
    for route, typed in ((machine_state, "what is the system status, without running any commands"),
                         (machine_state, "show me recent errors on this machine, no commands"),
                         (services, "are my services running, without running any commands"),
                         (printers, "do I have a printer, without running any commands")):
        assert _tell(route, typed, forbids=True).startswith("As you asked, I ran nothing, so I have not read ")


# ------------------------------------------------------------ a look is no act

def test_a_look_at_the_machine_is_no_act_and_nothing_beside_it_passes():
    for typed in ("Give me a status overview of my system.", "please show me the health of this machine",
                  "can you give me a quick summary of my computer?"):
        assert asks_for_an_act(typed) == typed.lower().startswith(("give", "can you give")), typed
        assert asks_for_a_look(typed), typed
    for typed in ("Give me a status overview of my system and restart nginx", "give alice access to my system",
                  "give me root on this machine", "Give me a summary", "restart nginx and give me the status of my system",
                  "give me a status overview of my system. then reboot"):
        assert not asks_for_a_look(typed), typed


def test_the_three_routes_stand_in_the_row_of_the_kind_read():
    assert route_dispatch.kind_named("read").routes[3:6] == ("services", "machine_state", "memory_use")
