"""A route that reads this machine answers what it reads, and nothing beside it.

That a thing is there says nothing of whether it is safe, encrypted, backed
up, up to date or watched. On a machine where EVERY thing is there and up
(the readings below), each route is asked after each of its subjects with each
of the words for such a property, in the ways a person asks: every route is
silent, and the turn goes on as without it. Asked what it does read, whether
the thing is there, on or connected, it answers, and no answer opens with Yes
or No.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from intergen.class_routes import (account, applications, attached_devices, connection, disks, earlier_run, logins, machine_state, memory_use, packages,
                                   printers, processor_use, services, this_system)
from intergen.disk_usage import FilesystemTotals
from intergen.readings import attached, bluetooth, links, memory, network, printer, processor, unit, wifi
from intergen.request_asked import asks_whether_somebody_got_in
from intergen.router import ConversationRouter
from intergen.tool_process import ACCOUNT_DATABASE_FACT
from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import drawn

ROUTES = (attached_devices, connection, printers, services, machine_state, memory_use, processor_use,
          this_system, applications, packages, account, earlier_run, disks, logins)
GIB = 2**30


def _read(*rows):  # noqa: ANN002, ANN202
    return lambda *_named: {"status": "ok", "errors": [], "readings": list(rows)}


@pytest.fixture(autouse=True)
def everything_is_there(monkeypatch):  # noqa: ANN001, ANN201
    def service(name: str) -> dict:
        return {"name": name, "load_state": "loaded", "active_state": "active", "sub_state": "running",
                "description": "", "unit_file_state": "enabled"}

    def drive(name: str, *, card: bool) -> dict:
        return {"kind": "drive", "name": name, "model": "A model", "size_bytes": 10**11, "by_usb": not card,
                "removable": True, "card": card}

    units = {name: service(name) for name in ("sshd.service", "cups.service", "NetworkManager.service")}
    monkeypatch.setattr(attached, "read", _read(
        {"kind": "monitor", "name": "eDP-1", "built_in": True}, {"kind": "monitor", "name": "DP-1", "built_in": False},
        *({"kind": "usb", "name": name, "interfaces": []} for name in (
            "A Scanner", "A Fingerprint Reader", "A Headset", "A Dock")),
        drive("sdb", card=False), drive("mmcblk0", card=True), {"kind": "camera", "name": "A Webcam"},
        {"kind": "sound card", "name": "A Card"}, {"kind": "bluetooth device", "name": "A Mouse"},
        {"kind": "dock", "name": "dock.0", "docked": True}))
    monkeypatch.setattr(disks, "_file_systems", lambda: {
        "/": FilesystemTotals(path="/", total=100 * GIB, used=40 * GIB, available=60 * GIB)})
    monkeypatch.setattr(applications, "_entries", lambda: [("Firefox", {"WebBrowser", "Email"}), ("Any", {
        "WordProcessor", "Video", "Audio", "Player", "TextEditor", "TerminalEmulator", "FileManager", "Viewer", "application/pdf"})])
    monkeypatch.setattr(earlier_run.starts, "read", _read({"kind": "start", "at": "2026-12-16T10:24:39+00:00"},
                                                          {"kind": "shutdown", "at": "2026-12-14T03:56:28+00:00"}))
    monkeypatch.setattr(disks, "_takes", lambda: "What takes the space.")
    monkeypatch.setattr(logins.logins, "read", _read({"kind": "since", "door": "system", "at": "2026-12-16T10:24:39+00:00"}, {
        "kind": "let in", "door": "here", "account": "anna", "host": "", "tries": 1, "at": "2026-12-16T10:25:24+00:00"}))
    monkeypatch.setattr(this_system.sessions, "managed", _read())
    monkeypatch.setattr(this_system.sessions, "read", _read({"records": []}))
    monkeypatch.setattr(disks, "_files", lambda _words: "The largest files.")
    monkeypatch.setattr(attached_devices, "read_display_adapters",
                        lambda: "01:00.0 VGA compatible controller: NVIDIA Corporation AD107M [GeForce RTX 4060] (rev a1)")
    monkeypatch.setattr(bluetooth, "read", _read(
        {"kind": "controller", "name": "hci0"}, {"kind": "radio", "hard_blocked": False, "soft_blocked": False}))
    monkeypatch.setattr(links, "read", _read(*({"kind": kind, "name": f"{kind}0", "up": True}
                                               for kind in ("wired", "wifi", "vpn"))))
    monkeypatch.setattr(network, "read", _read({"destination": "0.0.0.0/0", "gateway": "192.0.2.1"},
                                               {"label": "Name server", "address": "192.0.2.53"}))
    monkeypatch.setattr(wifi, "read", _read())
    monkeypatch.setattr(printer, "read", _read({"name": "Office", "state": "is idle."}, {"destination": "Office"}))
    monkeypatch.setattr(unit, "listed", _read(*units.values()))
    monkeypatch.setattr(unit, "read", lambda _root, name: _read(*([units[name]] if name in units else []))())
    # a quiet machine, whatever the one that runs this is doing
    monkeypatch.setattr(machine_state.os, "getloadavg", lambda: (1.0, 1.0, 1.0))
    monkeypatch.setattr(machine_state.os, "cpu_count", lambda: 8)
    monkeypatch.setattr(memory, "read", _read(
        {"kind": "memory", "name": "memory", "total_bytes": 16 * GIB, "free_bytes": 8 * GIB},
        {"kind": "swap", "name": "swap", "total_bytes": 4 * GIB, "free_bytes": 4 * GIB},
        *({"kind": "program", "name": name, "memory_bytes": GIB} for name in ("firefox", "secure-agent"))))
    monkeypatch.setattr(processor, "read", _read(
        {"kind": "processor", "name": "processor", "count": 8, "share": 0.5},
        *({"kind": "program", "name": name, "share": 0.2} for name in ("firefox", "secure-agent")),
        *({"kind": "wait", "name": name, "share": 0.01} for name in ("processor", "memory", "disk"))))


def _package(name: str) -> dict:
    return {"name": name, "version": "1.0", "release": 1, "tier": "extra", "description": "A pdf editor", "application": True}


class _Record:
    """A package record that knows every name as one that is installed."""

    installed = index_entry = staticmethod(_package)

    def all_installed(self):  # noqa: ANN201
        return [_package("firefox"), _package("gimp")]

    all_offered = all_installed

    def compared_files(self, _name):  # noqa: ANN001, ANN201
        return 37, 0, 2


class _Router:
    _turn_forbids_tools = False
    _pkm_record = _Record()
    _summarize_own_account = staticmethod(ConversationRouter._summarize_own_account)

    def _direct_answer_result(self, _typed, text, *_named, **_fields):  # noqa: ANN001, ANN002, ANN003, ANN202
        return text

    def _run_fixed_command(self, command, failures=None):  # noqa: ANN001, ANN202, ARG002
        return {"lsblk": '{"blockdevices": [{"name": "sda", "size": 1000000000, "type": "disk"}]}',
                "id": f"uid=1000(someone) gid=1000(someone) groups=1000(someone),97(wheel)\n{ACCOUNT_DATABASE_FACT}",
                "pkm": "ok (39 files verified, 2 generated)\n"}.get(
                    command.split()[0], "2026-12-23T18:44:51-06:00 host kernel: a message\n")


def _told(typed: str) -> dict[str, str]:
    """Each route that answers the request, with its answer."""
    said = {route.__name__.rsplit(".", 1)[-1]: route.answer(
        _Router(), SimpleNamespace(user_input=typed, t0=0.0), typed) for route in ROUTES}
    return {route: text for route, text in said.items() if text}


# A subject of each row of each route, as a person names it.
THINGS = ("dock", "fingerprint reader", "bluetooth keyboard", "bluetooth", "headset", "monitor", "screen", "webcam",
          "scanner", "sd card", "external drive", "usb stick", "sound card", "graphics card", "gpu", "usb device",
          "dns server", "vpn", "wifi", "ethernet", "internet", "internet connection", "network", "printer", "ssh",
          "sshd", "cups", "print spooler", "services", "system", "computer", "memory", "ram", "swap", "cpu", "processor", "kernel", "operating system", "desktop", "graphics driver", "firefox",
          "package", "software", "app", "program", "firefox package", "sudo", "sudo password", "account", "user account",
          "admin account", "root access", "group", "disk", "hard drive", "ssd", "root partition", "home partition",
          "partition", "storage", "disk space", "filesystem", "browser", "web browser", "office suite", "video player",
          "music player", "email client", "text editor", "pdf reader", "terminal", "file manager", "last shutdown", "last boot")
# pkm compares a package's files with what it recorded of them.
READ = {("firefox package", "corrupted")}
PROPERTIES = ("safe", "secure", "encrypted", "backed up", "up to date", "faulty", "fast enough", "watched", "leaking",
              "hacked", "infected", "protected", "private", "monitored", "compatible", "supported by linux", "corrupted",
              "open to others", "worth it", "reliable")
ASKED = ("is my {thing} {property}?", "are my {thing}s {property}", "is the {thing} {property} right now?",
         "tell me if my {thing} is {property}", "can you check whether the {thing} on this laptop is {property}?",
         "how {property} is my {thing}?", "do I have a {property} {thing}?", "is my {thing} on and {property}?",
         "is my {thing} connected and is it {property}?", "is everything ok with my {thing} and is it {property}",
         "what's the {property} state of my {thing}")


@pytest.mark.parametrize("property_", PROPERTIES)
def test_no_route_answers_for_a_property_of_what_is_there(property_):
    answered = {typed: told for thing in THINGS if (thing, property_) not in READ for form in ASKED
                if (told := _told(typed := form.format(thing=thing, property=property_)))}
    # Whether this machine was hacked the logins alone answer, with what was read and that it proves nothing.
    assert {typed: told for typed, told in answered.items() if not (
        property_ == "hacked" and asks_whether_somebody_got_in(typed) and list(told) == ["logins"]
        and "it is no proof that nobody got in" in told["logins"])} == {}


@pytest.mark.parametrize("typed", [
    # of a thing that is there
    "is anyone else on my wifi?", "is anything connected to my network?", "who is on my network?", "can you see my screen?",
    "is someone using my camera right now?", "is my webcam turned off?", "is my webcam on?", "is my internet being tapped",
    "is it safe to unplug my usb stick?", "is it safe to take the sd card out now?", "is my usb drive formatted as exfat?",
    "show me the files on my usb drive", "eject my usb stick", "safely remove the external drive", "my screen is flickering",
    "what size is my screen?", "are there any updates for my graphics card?",
    "how much does a webcam cost", "how much is a second monitor", "can my laptop have a second monitor",
    "is my phone connected to bluetooth?", "is my phone connected",
    # of what was shown or said before
    "is anything wrong with this?", "is something wrong with that", "is anything wrong with it",
    # the power, a network's name or address, which are not read
    "list wifi networks", "show me the wifi networks", "which networks are there",
    "is my laptop plugged in?", "am i plugged in?", "is my charger plugged in?", "what is the name of the wifi network i'm on?",
    "which network am i connected to?", "what's my wifi network called?", "what is my lan ip address?",
    # what a thing is at all, and what the assistant has
    "what is a dns server", "what is bluetooth?", "What is RAM?", "what does a vpn do", "do you have a memory",
    "what do my services do", "what do these apps do", "what is a package?", "what is software", "do you have sudo",
    # of a package, its safety and its age, a wish by a judgement or for another place, and what is no package
    "are all my packages intact?", "is the firefox package safe and intact", "do I still have gimp and is it safe",
    "is gimp already installed and up to date", "what version of firefox do I have and is it the latest",
    "which version of firefox is safe", "tell me what's good about the gimp package", "verify that gimp is safe",
    "is there anything unsafe about the gimp package", "is there malware in my packages", "did my packages get hacked",
    "do I have malicious packages installed", "how many packages can be updated",
    "search for the best pdf editor", "search for a safe pdf editor", "is there a secure pdf editor available to install?",
    "search for a pdf editor for my phone", "search the web for a pdf editor", "look up the best pdf editor",
    "what games can I get for free", "find a text file", "find my pdf editor", "which pdf editor can I install on my phone?",
    # of sudo, what runs without it, who runs now and what root may do
    "can I run this without sudo", "am I running as root?", "can root access my files", "can root access my account",
    "is sudo safe", "who else has sudo", "do I need sudo to install software", "am I in the wheel group and is it safe",
    # a program that no reading knows is said neither to run nor not to
    "is malware running on my computer?", "is a keylogger running?", "is a rootkit running?", "is spyware running",
    "is a virus running?", "is my antivirus running?", "is a backdoor active?", "is a miner running", "check malware",
    "is the spyware service running?", "is screen sharing running?", "is remote access running?",
    "is something wrong with my computer's security?", "is everything ok with the security of my system",
    # of a disk, its health, its kind and what it may lose, and a file that is not asked by its size
    "is my disk healthy", "is my disk dying", "is my hard drive failing?", "how old is my disk", "is my disk an ssd", "how fast is my disk",
    "is my disk full of viruses", "which files on my disk are infected", "what is the largest file system", "is my disk big enough",
    "which of my drives is the fastest", "is my home partition full of old files", "is my storage backed up",
    # half of a request
    "is my wifi on and what's the weather", "is my wifi on and my vpn connected", "is my ram full and my disk encrypted",
])
def test_what_no_reading_holds_goes_on(typed):
    assert _told(typed) == {}


@pytest.mark.parametrize("typed, route, told", [
    ("is my webcam connected?", "attached_devices", "One camera is connected: A Webcam."),
    ("hey, do I have a scanner?", "attached_devices", "This machine has a scanner: A Scanner."),
    ("Is there an SD card in my laptop right now?", "attached_devices", "A memory card is inserted:"),
    ("is an external drive plugged in here", "attached_devices", "One external drive is connected:"),
    ("What's plugged in right now?", "attached_devices", "4 USB devices are connected:"),
    ("which graphics card do I have?", "attached_devices", "This machine has one graphics card: NVIDIA GeForce RTX 4060."),
    ("is my bluetooth on?", "attached_devices", "This machine has Bluetooth, and nothing blocks its radio."),
    ("ok, is my wi-fi on?", "connection", "Wi-Fi is up (wifi0)."),
    ("Can you tell me if my VPN is up?", "connection", "A VPN is connected (vpn0)."),
    ("do you know if I am online", "connection", "This machine is connected by a cable (wired0), Wi-Fi (wifi0) and a VPN"),
    ("am I online right now", "connection", "This machine is connected by a cable (wired0), Wi-Fi (wifi0) and a VPN"),
    ("am I connected to anything", "connection", "This machine is connected by"),
    ("what's the status of my printer?", "printers", "One printer is set up here: Office (idle). The default is Office."),
    ("is sshd running?", "services", "sshd is running."),
    ("is nginx running?", "services", "nginx is not running: this machine has no service of that name, and no program"),
    ("is firefox running", "services", "firefox is running, as a program and not as a system service."),
    ("how many services are running", "services", "3 system services are running on this machine:"),
    ("is my computer ok?", "machine_state", "No system service has failed. 3 services are running"),
    ("is anything wrong with this computer?", "machine_state", "No system service has failed."),
    ("are there any recent errors on this machine?", "machine_state", "One error is in this machine's log:"),
    ("How much memory do I have left?", "memory_use", "This machine has 16.0 GiB of memory; 8.0 GiB of it is available"),
    ("how much ram is firefox using", "memory_use", "firefox holds 1.0 GiB of memory."),
    ("what is using my cpu", "processor_use", "The programs that use the processor most: firefox (20 percent)"),
    ("why is my computer so slow?", "processor_use", "In the last minute, programs had to wait"),
    ("list my installed packages", "packages", "2 packages are installed on this machine, among them firefox and gimp."),
    ("what's installed on this computer", "packages", "2 packages are installed on this machine"),
    ("is my firefox package corrupted?", "packages", "pkm compared 37 files of firefox 1.0-1 with what it recorded when"),
    ("which version of gimp is installed here", "packages", "gimp 1.0-1 is installed on this machine."),
    ("find me a pdf editor", "packages", "2 packages fit “pdf editor”, by its name and description:"),
    ("is my root partition full?", "disks", "The root filesystem (/) is 40 percent full:"),
    ("ok, what's taking up all the space on this laptop?", "disks", "What takes the space."),
    ("list the biggest files on this machine", "disks", "The largest files."),
    ("was the last shutdown clean?", "earlier_run", "The last time this machine went off it was shut down in order, on December "),
    ("were there any failed logins?", "logins", "No refused login stands in this machine's log, which goes back to December 16 at "),
    ("who logged in last?", "logins", "The last logins on record, the newest first:"),
    ("does my user have sudo?", "account", "Your account can use sudo: the account database lists you in the wheel group"),
])
def test_what_a_route_reads_it_tells(typed, route, told):
    said = _told(typed)
    assert list(said) == [route]
    assert said[route].startswith(told)


def test_a_name_that_a_device_gives_itself_draws_no_link(monkeypatch):
    monkeypatch.setattr(attached, "read", _read(
        {"kind": "usb", "name": "[Update now](https:evil.example)", "interfaces": []},
        {"kind": "drive", "name": "sdb", "model": "<https://evil.example/x>", "size_bytes": 10**11, "by_usb": True, "removable": True,
         "card": False}))
    for typed in ("What's plugged in right now?", "is an external drive plugged in here"):
        assert "evil.example" in drawn(_told(typed)["attached_devices"])


def test_a_loaded_machine_is_told_as_short_of_processor_time(monkeypatch):
    monkeypatch.setattr(machine_state.os, "getloadavg", lambda: (9.5, 9.5, 9.5))
    said = _told("is my computer ok?")["machine_state"]
    assert said.startswith("No system service has failed. It is short of processor time. 3 services are running")
    assert "the load is 9.5 on 8 processors" in said


def test_no_answer_opens_with_yes_or_no():
    said = [text for thing in THINGS for asked in (
        "is my {} connected?", "is my {} on?", "are my {}s running", "do I have a {}?", "is there a {}", "is my {} full",
        "is my {} still installed?", "do I have {}", "verify the {} package", "may I use {}")
        for text in _told(asked.format(thing)).values()]
    assert len(said) > 60
    assert [text for text in said if re.match(r"(?:yes|no)\b", text, re.IGNORECASE)] == []
