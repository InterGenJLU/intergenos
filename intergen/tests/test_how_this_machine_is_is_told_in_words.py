"""The services, the state of this machine and its memory: read when asked, and
told in a plain sentence by the routes of the kind read."""

from __future__ import annotations

import os
import subprocess
from types import SimpleNamespace

import pytest

from intergen import route_dispatch
from intergen.class_routes import disks, machine_state, memory_use, printers, processor_use, services
from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import drawn
from intergen.disk_usage import FilesystemTotals
from intergen.readings import memory, printer, processor, unit
from intergen.request_asked import asks_for_a_look, asks_for_an_act

GIB = 2**30
# The readers themselves: this_machine stands in for both below.
listed, read_memory, read_processor = unit.listed, memory.read, processor.read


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


def test_the_processor_and_the_programs_with_what_each_used_between_two_looks(monkeypatch, tmp_path):
    proc = tmp_path / "proc"

    def look(busy, idle, **used):
        (proc / "stat").write_text(f"cpu  {busy} 0 0 {idle} 0 0 0 0 0 0\ncpu0 1 0 0 1\ncpu1 1 0 0 1\nintr 5\n")
        for number, (name, line, flags, start, spent) in used.items():
            process = proc / number.strip("p")
            process.mkdir(exist_ok=True)
            (process / "comm").write_text(name + "\n")
            (process / "cmdline").write_bytes(line)
            (process / "stat").write_text(f"{process.name} ({name}) S 1 1 1 0 -1 {flags} 0 0 0 0 {spent} 1 0 0 20 0 1 0 {start} 9\n")
    (proc / "pressure").mkdir(parents=True)
    (proc / "pressure/cpu").write_text("some avg10=0.00 avg60=12.50 avg300=0.00 total=1\nfull avg10=0.00 avg60=1.00 avg300=0.00 total=1\n")
    (proc / "pressure/io").write_text("some avg10=0.00 avg60=3.00 avg300=0.00 total=1\n")
    firefox, thread = b"/usr/lib/firefox/firefox\0-new\0", 0x00200040
    look(1000, 5000, p20=("firefox", firefox, 0, 7, 100), p21=("a (b) c", firefox, 0, 7, 50), p9=("kworker/0:1", b"", thread, 1, 10),
         p30=("gone", b"/usr/bin/gone\0", 0, 8, 900))

    def wait(seconds):
        assert seconds == 1.0
        # the number 30 is given anew, to another program
        look(1050, 5150, p20=("firefox", firefox, 0, 7, 120), p21=("a (b) c", firefox, 0, 7, 60), p9=("kworker/0:1", b"", thread, 1, 14),
             p30=("sshd", b"/usr/sbin/sshd\0-D\0", 0, 99, 5))
    monkeypatch.setattr(processor.time, "sleep", wait)
    result = read_processor(tmp_path)
    assert (result["status"], result["errors"]) == ("ok", [])
    assert [tuple(row.values()) for row in result["readings"]] == [
        ("processor", "processor", 2, 0.25), ("program", "firefox", 0.15), ("program", "sshd", 0.03),
        ("program", "the kernel itself", 0.02), ("wait", "processor", 0.125), ("wait", "disk", 0.03)]


def test_a_processor_that_was_not_read_is_an_error(monkeypatch, tmp_path):
    monkeypatch.setattr(processor.time, "sleep", lambda _seconds: None)
    assert read_processor(tmp_path)["status"] == "not present"
    (tmp_path / "proc").mkdir()
    for said in ("cpu 1 2 3\n", "cpu 1 0 0 5 0 0 0 0\n", ""):  # too little, and a clock that stands still
        (tmp_path / "proc/stat").write_text(said)
        assert read_processor(tmp_path)["status"] == "unavailable"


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
def this_machine(monkeypatch, tmp_path):  # noqa: ANN001, ANN201
    """This machine's readings, constructed; ``units`` and ``free`` change them."""
    here = SimpleNamespace(units=HERE, free=40, swap=(8, 6), errors=[], busy=0.23, waits=(0.02, 0.0, 0.01), uses=(
        ("firefox", 0.121), ("gnome-shell", 0.052), ("the kernel itself", 0.006), ("python3", 0.0)), by_name={"fcron.service": "disabled",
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
    monkeypatch.setattr(processor, "read", lambda _root: {"status": "ok", "errors": [], "readings": [
        {"kind": "processor", "name": "processor", "count": 16, "share": here.busy},
        *({"kind": "program", "name": name, "share": share} for name, share in here.uses),
        *({"kind": "wait", "name": name, "share": share} for name, share in zip(("processor", "memory", "disk"), here.waits))]})
    here.used, here.advisory = {"/": 50, "/home": 40}, tmp_path / "updates.json"
    here.advisory.write_text('{"count": 0, "checked_at": 1798010069, "packages": []}')
    monkeypatch.setattr(machine_state.walk, "_PKM_ADVISORY", here.advisory)
    monkeypatch.setattr(disks, "_file_systems", lambda: {place: FilesystemTotals(
        path=place, total=100 * GIB, used=used * GIB, available=(100 - used) * GIB) for place, used in here.used.items()})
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
    ("Are my services running?", "4 system services are running on this machine, and none has failed."),
    ("Are all my background services healthy?", "4 system services are running on this machine, and none"),
    ("What services are running on my system?", "4 system services are running on this machine: sshd, cups, avahi-daemon, "
                                               "NetworkManager. None has failed."),
    ("is anything running in the background?", "3 programs are running on this machine. These hold the most memory: firefox"),
    ("please is anything running in the background right now?", "3 programs are running on this machine."),
    ("Is anything else running on this computer?", "3 programs are running on this machine."),
    ("What's running on my system right now?", "3 programs are running on this machine. These hold the most "
                                              "memory: firefox (3.0 GiB), gnome-shell (512 MiB), python3 (1 MiB). "
                                              "4 system services are running on this machine: sshd, cups"),
])
def test_a_service_is_told_by_its_state(typed, told):
    assert _tell(services, typed).startswith(told)


@pytest.mark.parametrize("typed, named", [
    ("is anything running in the background?", False), ("is something running?", False), ("is everything running?", False),
    ("is nothing running?", False), ("is sshd running?", True), ("is anything-sync running?", True), ("check cups running", True),
])
def test_a_word_for_any_thing_is_no_service(typed, named):
    """Where the services cannot be read, no call may ask for one named "anything"."""
    from intergen.intents import register_all_intents
    from intergen.semantic import SemanticMatcher
    matcher = SemanticMatcher(embedder=None)
    register_all_intents(matcher)
    found = matcher._match_keywords(typed)
    assert (getattr(found, "tool_name", None) == "manage_services") is named


@pytest.mark.parametrize("typed", [
    "Is my microphone working?", "is github down?", "is steam up", "check disk", "check this file now",
    "is everything ok?", "is the firewall running", "Is bluetooth on?", "is my server up", "is the kernel running",
    "is my backup running", "why is sshd running?", "is nginx running on web1", "how do I restart cups",
    "is anything running on port 8080", "is anything running late", "is anything wrong", "is anything playing",
    "what's running on port 8080", "What kernel am I running?", "is the service running", "which services failed", "is gone running",
])
def test_what_names_no_service_of_this_machine_goes_on(typed):
    assert _tell(services, typed) is None


@pytest.mark.parametrize("typed, units, told", [
    ("is anything failing right now?", (), "No system service has failed: 4 are running, and nothing else of the system is"),
    ("What's failing on my machine?", (), "No system service has failed: 4 are running, and nothing else of the system is"),
    ("What's failing on my machine?", (FAILED,), "backup.service has failed; `systemctl status backup.service`"),
    ("any failed services?", (FAILED, _unit("b.mount", "failed", "failed")),
     "2 have failed: backup.service and b.mount; `systemctl status NAME` shows why."),
    *((typed, (), "No system service has failed. 4 services are running. Its log was not read for this; ask me for the recent "
                  "errors to see it. No disk is nearly full: 50.0 GiB of 100.0 GiB is free on the system's. 40.0 GiB of 64.0 GiB of "
                  "memory is available, and the load is 0.5 on 8 processors. No updates were waiting at pkm's check of December 23.")
      for typed in ("is everything ok?", "is my computer ok", "is anything wrong with this machine", "is my system healthy?",
                    "does my computer have any problems", "are there any problems with this machine", "how is my computer doing?")),
    ("is everything all right?", (FAILED,), "backup.service has failed;"),
    ("is anything wrong?", (), "No system service has failed"),
    ("any services failed?", (FAILED,), "backup.service has failed;"),
    ("Give me a status overview of my system.", (), "No system service has failed. 4 services are running"),
    ("Are my services running?", (FAILED,), "4 system services are running on this machine, and backup.service has failed;"),
])
def test_the_machine_is_told_by_what_was_read(this_machine, typed, units, told):
    this_machine.units = HERE + units
    route = services if "my services" in typed else machine_state
    assert _tell(route, typed).startswith(told)


def test_what_runs_short_is_told(this_machine):
    this_machine.free = 3
    told = _tell(machine_state, "is everything ok?")
    assert told.startswith("No system service has failed. It is short of memory. 4 ")


def test_the_errors_of_today_a_full_disk_and_the_updates_stand_in_the_one_answer(this_machine):
    typed = "is my computer ok"
    router = _Router(log=LOG)
    this_machine.used = {"/": 50, "/home": 96}
    this_machine.advisory.write_text('{"count": 3, "checked_at": 1798010069, "packages": []}')
    told = machine_state.answer(router, SimpleNamespace(user_input=typed, t0=0.0), typed)
    assert router.ran == ["journalctl -p err -n 500 -r --no-pager -o short-iso --since today"]
    assert ("4 services are running. The part of its log that you can read holds 3 errors from today, 2 of them from `systemd-coredump`; ask me for today's errors to "
            "see them. The filesystem at `/home` is 96 percent full. 40.0 GiB") in told
    assert " 3 updates were waiting at pkm's check of December 23." in told
    this_machine.advisory.write_text('{"count": 0, "checked_at": 1798010069, "packages": [], "skipped_count": 2}')
    assert " No updates were waiting at pkm's check of December 23; it could not compare 2 packages." in _tell(machine_state, typed, log=LOG)
    this_machine.advisory.unlink()  # no check has run: nothing is said of updates
    told = _tell(machine_state, typed, log="-- No entries --\n")
    assert " The part of its log that you can read holds no error from today. " in told and "update" not in told
    assert " The part of its log that you can read holds 1 error from today, from `kernel`; ask me for today's errors to see it." in _tell(
        machine_state, typed, log="2026-12-23T18:44:51-06:00 host kernel: usb 1-2: a message\n")


@pytest.mark.parametrize("typed, since, told", [
    ("were there any errors today", " --since today", "The last 3 errors of today in this machine's log, the newest first:"),
    ("show me today's errors", " --since today", "The last 3 errors of today in"),
    ("did any errors happen since midnight?", " --since today", "The last 3 errors of today in"),
    ("were there any errors yesterday?", " --since yesterday --until today", "The last 3 errors of yesterday in"),
    ("were there any errors since yesterday?", " --since yesterday", "The last 3 errors since yesterday in"),
    ("are there any recent errors", "", "The last 3 errors in this machine's log"),
])
def test_the_errors_of_a_day_are_those_of_that_day(typed, since, told):
    router = _Router(log=LOG)
    assert machine_state.answer(router, SimpleNamespace(user_input=typed, t0=0.0), typed).startswith(told)
    assert router.ran == ["journalctl -p err -n 30 -r --no-pager -o short-iso" + since]
    assert not since or _tell(machine_state, typed, log="-- No entries --\n").startswith(
        "I found no error since yesterday " if "since yesterday" in typed else "I found no error of ")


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
                    "- Dec 23, 18:44, `systemd-coredump`: `Process 12 (python3) of user 1000 dumped core.` (2 times)\n"
                    "- Dec 23, 18:44, `kernel`: `usb 1-2: device not accepting address`")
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
        f"2026-12-23T18:44:50-06:00 host sshd-session[7]: {name}\n"
        "2026-12-23T18:44:50-06:00 host [my bank](evil.example)[8]: a message\n"))
    shown = drawn(told)
    assert f"sshd-session: {message}" in shown and f"sshd-session: {name}" in shown
    assert "[my bank](evil.example): a message" in shown  # what logs a line names itself


@pytest.mark.parametrize("typed", [
    "is my disk failing?", "what failed during the update?", "is my system bloated?", "is my system up to date?",
    "what's the status of my order", "is everything ok with you?", "is everything ok at home?",
    "what's wrong with my printer", "are there any errors in my code", "why is something broken", "are there any problems with it",
    "do you have any problems", "any issues with this file", "are there any problems with my order",
])
def test_what_asks_after_another_thing_is_no_state_of_the_machine(typed):
    assert _tell(machine_state, typed) is None


@pytest.mark.parametrize("typed, free, swap, told", [
    ("Is my RAM maxed out?", 40, (8, 6), "40.0 GiB of 64.0 GiB of memory is available for programs."),
    ("Am I running low on memory?", 8, (8, 6), "Only 8.0 GiB of 64.0 GiB of memory is available"),
    ("Is my RAM maxed out?", 2, (8, 6), "Only 2.0 GiB of 64.0 GiB of memory is available"),
    ("How much RAM do I have?", 40, (8, 6), "This machine has 64.0 GiB of memory; 40.0 GiB of it is available"),
    ("how much memory is in use", 40, (8, 6), "24.0 GiB of 64.0 GiB of memory is in use; 40.0 GiB is available"),
    ("What's using my memory?", 40, (8, 6), "The programs that hold the most memory: firefox (3.0 GiB, 5 percent), "
                                          "gnome-shell (512 MiB, 1 percent) and python3 (1 MiB, under 1 percent). This "
                                          "machine has 64.0 GiB"),
    ("which process uses the most memory", 40, (8, 6), "The programs that hold the most memory: firefox (3.0 GiB, 5 "),
    ("what's eating my ram", 40, (8, 6), "The programs that hold the most memory: firefox (3.0 GiB, 5 percent), "),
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
    "free up some memory", "can you free up some ram",
])
def test_what_is_no_reading_of_the_memory_goes_on(typed):
    assert _tell(memory_use, typed) is None


MOST = "The programs that use the processor most: firefox (12 percent), gnome-shell (5 percent) and the kernel itself (1 percent)."
BUSY = "23 percent busy, measured over one second."


@pytest.mark.parametrize("typed, told", [
    *((typed, f"{MOST} firefox alone keeps 2 of its 16 threads busy. The processor as a whole is {BUSY}") for typed in (
        "what is using my cpu", "What's using my CPU?", "which program uses the most processor", "what is using so much cpu",
        "which app is using the most cpu right now", "what's hogging the processor", "what is eating up all my cpu",
        "Why is my CPU usage so high?", "top processes by cpu")),
    *((typed, f"The processor is {BUSY} {MOST} firefox alone") for typed in (
        "how busy is my processor", "is my cpu maxed out?", "what is my cpu usage", "Is something hogging my CPU?",
        "how high is the cpu load?", "is my processor overloaded")),
    ("how much cpu is firefox using", f"firefox uses 12 percent of the processor, which is {BUSY}"),
    ("how much cpu does python3 use?", f"python3 uses under 1 percent of the processor, which is {BUSY}"),
    *((typed, f"The processor is {BUSY} {MOST} firefox alone keeps 2 of its 16 threads busy. The programs that hold the most memory: "
              "firefox (3.0 GiB, 5 percent), gnome-shell (512 MiB, 1 percent) and python3 (1 MiB, under 1 percent). 40.0 GiB of "
              "64.0 GiB of memory is available.") for typed in (
        "show me the top processes", "what are the heaviest programs right now?",
        "what is using the most resources on my computer", "which apps are eating my system resources")),
    *((typed, "In the last minute, programs had to wait for the processor 2 percent of the time, for memory under 1 percent and for a "
              "disk 1 percent. None of these is short now. If it is slow only at times, ask me again while it is slow. 40.0 GiB "
              f"of 64.0 GiB of memory is available. The processor is {BUSY} {MOST}") for typed in (
        "why is my computer so slow", "what is slowing my computer down", "Why is my laptop running slow today?",
        "why is everything so slow", "what's making my PC sluggish?", "is my computer slow")),
])
def test_what_uses_the_processor_is_told_with_its_share(typed, told):
    assert _tell(processor_use, typed).startswith(told)


def test_what_a_slow_machine_waits_for_is_named(this_machine):
    for waits, told in (((0.4, 0.0, 0.1), "What slows it down most is the processor: programs want more of it than there is."),
                        ((0.1, 0.3, 0.2), "What slows it down most is memory: too little of it is free."),
                        ((0.0, 0.0, 0.31), "for a disk 31 percent. What slows it down most is a disk: programs read and write more"),
                        ((), "40.0 GiB of 64.0 GiB of memory is available. The processor is 23 percent busy")):
        this_machine.waits = waits
        assert told in _tell(processor_use, "why is my computer so slow")
    this_machine.waits, this_machine.busy = (0.08, 0.0, 0.0), 0.99  # no long wait yet, and no time left
    assert "What slows it down most is the processor: programs want more of it" in _tell(processor_use, "why is my computer so slow")


def test_a_quiet_processor_is_told_as_quiet(this_machine):
    this_machine.busy, this_machine.uses = 0.004, (("firefox", 0.002),)
    assert _tell(processor_use, "what is using my cpu") == (
        "No program that I can see uses as much as 1 percent of the processor. The processor as a whole is under 1 percent busy, "
        "measured over one second.")


def test_what_no_program_that_was_seen_accounts_for_is_told_as_such(this_machine):
    hidden = ("What used {} percent of it cannot be seen from here: programs of another account or of the system, ones that ended while I "
              "looked, or work for the machine's devices.")
    this_machine.busy, this_machine.uses = 1.0, (("python3", 0.001),)
    assert _tell(processor_use, "what is using my cpu") == (
        f"No program that I can see uses as much as 1 percent of the processor. {hidden.format(100)} The processor as a whole is 100 "
        "percent busy, measured over one second.")
    this_machine.uses = (("firefox", 0.2), ("python3", 0.1))
    for typed in ("what is using my cpu", "how busy is my processor", "why is my computer so slow"):
        assert ("The programs that use the processor most: firefox (20 percent) and python3 (10 percent). firefox alone keeps 3 of its 16 "
                f"threads busy. {hidden.format(70)}") in _tell(processor_use, typed)


@pytest.mark.parametrize("typed", [
    "what cpu do I have", "how many processors do I have", "is my cpu good enough for gaming", "how hot is my cpu", "how fast is my cpu",
    "is my processor 64 bit", "why is firefox so slow", "why is my internet so slow", "why is it so slow", "why is my wifi slow",
    "what is a cpu", "what does a processor do", "how do I lower my cpu usage", "is my cpu supported", "what's the best cpu", "what uses the "
    "most battery", "what process do I follow to renew my passport", "which apps are installed", "is my gpu maxed out", "kill the top process",
])
def test_what_is_no_reading_of_the_processor_goes_on(typed):
    assert _tell(processor_use, typed) is None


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


def test_the_four_routes_stand_in_the_row_of_the_kind_read():
    assert route_dispatch.kind_named("read").routes[3:7] == ("services", "machine_state", "memory_use", "processor_use")
