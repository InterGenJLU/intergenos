"""The version, the desktop, the graphics driver and the logins: read where
this machine keeps them, and told in a plain sentence by the route this_system."""

from __future__ import annotations

import os
import pwd
from types import SimpleNamespace

import pytest

from intergen import route_dispatch
from intergen.class_routes import this_system
from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import drawn

CARDS = ("06:00.0 VGA compatible controller: Advanced Micro Devices, Inc. [AMD/ATI] Navi 33 [Radeon RX 7600] (rev cf)",
         "0e:00.0 VGA compatible controller: NVIDIA Corporation AD107M [GeForce RTX 4060] (rev a1)")


def _session(name, host=None, when="Tue 2026-06-16 10:25:40 UTC", kind="user", state="active"):  # noqa: ANN001, ANN202
    """A session as the login manager holds it; ``host`` is where a remote one comes from, "" where it does not say."""
    return {"Id": "1", "Name": name, "Timestamp": when, "Remote": "no" if host is None else "yes", "RemoteHost": host or "",
            "Class": kind, "State": state}


@pytest.fixture(autouse=True)
def here(monkeypatch, tmp_path):  # noqa: ANN001, ANN201
    """This system, constructed: ``logins`` is what who prints, ``sessions`` what the login manager holds, ``cards`` the lines of the
    graphics cards."""
    held = SimpleNamespace(logins=["someone  seat0        Jun 16 10:25 (login screen)", "someone  tty2         Jun 16 10:26 (tty2)"],
                           cards=CARDS[:1], packages={"gnome-shell": "49.4", "mesa": "25.3.5"}, root=tmp_path,
                           sessions=[_session("someone"), _session("someone", kind="manager"), _session("other", kind="manager")])
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc/os-release").write_text('NAME="InterGenOS"\nVERSION="R001.4 (Revival)"\nPRETTY_NAME="InterGenOS R001.4 (Revival)"\n')
    for slot, driver in (("0000:06:00.0", "amdgpu"), ("0000:0e:00.0", "nvidia")):
        (tmp_path / "sys/bus/pci/drivers" / driver).mkdir(parents=True)
        (tmp_path / "sys/bus/pci/devices" / slot).mkdir(parents=True)
        (tmp_path / "sys/bus/pci/devices" / slot / "driver").symlink_to(tmp_path / "sys/bus/pci/drivers" / driver)
    (tmp_path / "sys/module/nvidia").mkdir(parents=True)
    (tmp_path / "sys/module/nvidia/version").write_text("580.95.05\n")
    monkeypatch.setattr(this_system, "_ROOT", tmp_path)
    monkeypatch.setattr(this_system, "read_display_adapters", lambda: "\n".join(held.cards))
    monkeypatch.setattr(this_system.sessions, "read", lambda _root: {"status": "ok", "errors": [], "readings": [
        {"path": "run/utmp", "records": held.logins, "time_zone": "UTC"}]})
    monkeypatch.setattr(this_system.sessions, "managed", lambda _root: {
        "status": "unavailable" if held.sessions is None else "ok", "errors": [], "readings": held.sessions or []})
    monkeypatch.setattr(this_system.pwd, "getpwuid", lambda _uid: pwd.struct_passwd(("someone", "x", 1000, 1000, "", "/", "/bin/sh")))
    monkeypatch.setattr(this_system.os, "uname", lambda: SimpleNamespace(release="6.18.51-igos-11"))
    for name, value in (("XDG_CURRENT_DESKTOP", "GNOME"), ("WAYLAND_DISPLAY", "wayland-0"), ("DISPLAY", ":0")):
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("TZ", "UTC")
    this_system.datetime.now().astimezone()
    return held


def _tell(typed, here):  # noqa: ANN001, ANN202
    record = SimpleNamespace(installed=lambda name: {"version": here.packages[name]} if name in here.packages else None)
    router = SimpleNamespace(_pkm_record=record, _direct_answer_result=lambda _typed, text, *_named, **_fields: text)
    return this_system.answer(router, SimpleNamespace(user_input=typed, t0=0.0), typed)


@pytest.mark.parametrize("typed, told", [
    *((typed, "This is InterGenOS R001.4 (Revival), on the Linux kernel 6.18.51-igos-11.") for typed in (
        "which version of InterGenOS is this", "what version am I on", "What operating system is this?", "which kernel am I running",
        "what os am i running", "what's my kernel version?", "which InterGenOS release is installed here",
        "is this InterGenOS R001.4?", "is this intergenos r001.3", "am I running InterGenOS R002?")),
    *((typed, "The desktop here is GNOME 49.4, on Wayland.") for typed in (
        "which desktop am I running", "which desktop environment is this", "am I on wayland or x11", "what display server am i using?",
        "which version of gnome do I have")),
    *((typed, "The AMD Radeon RX 7600 runs with the driver `amdgpu`, which is part of the kernel (6.18.51-igos-11). Programs draw "
              "through Mesa 25.3.5.") for typed in (
        "which graphics driver am I using", "what graphics driver is in use", "which gpu driver do I have",
        "what video driver is loaded right now?")),
    *((typed, "Only your account is logged in: someone, at this machine, since June 16, ") for typed in (
        "who is logged in", "who else is logged in", "is anyone else logged into this machine?", "who is using this computer",
        "which users are logged in right now")),
])
def test_what_this_system_is_is_told(here, typed, told):
    assert _tell(typed, here).startswith(told)


def test_each_card_is_told_with_its_own_driver(here):
    here.cards = CARDS
    assert _tell("which graphics drivers am I using", here) == (
        "The AMD Radeon RX 7600 runs with the driver `amdgpu`, which is part of the kernel (6.18.51-igos-11). The NVIDIA GeForce RTX 4060 "
        "runs with the driver `nvidia`, version 580.95.05. Programs draw through Mesa 25.3.5.")
    here.cards = CARDS[1:]  # the maker's own driver brings its own libraries
    assert "Mesa" not in _tell("which graphics driver am I using", here)
    (here.root / "sys/bus/pci/devices/0000:0e:00.0/driver").unlink()
    assert _tell("which graphics driver am I using", here) == (
        "The NVIDIA GeForce RTX 4060 runs without a driver: the kernel has none loaded for it.")


def test_others_who_are_logged_in_are_named_with_where_they_come_from(here):
    here.logins = [here.logins[0], "other    pts/0        Jun  4 12:02 ([x](evil.example))", "other    pts/1        Jun  4 12:01 (:0)"]
    told = _tell("who is logged in", here)
    assert told.startswith("2 accounts are logged in: someone (you), at this machine, since June 16, ")
    assert "; other, from [x](evil.example), since June 4, " in drawn(told) and "; other, at this machine, since" in told
    here.logins, here.sessions = [], []
    assert _tell("who is logged in", here) == "Nobody is logged in to this machine, by its login manager and its record of the logins."
    with pytest.MonkeyPatch.context() as unread:
        unread.setattr(this_system.sessions, "read", lambda _root: {"status": "unavailable", "errors": [], "readings": []})
        assert _tell("who is logged in", here) == "Nobody is logged in to this machine, by its login manager."
    here.logins, here.sessions = [], None
    assert _tell("who is logged in", here) == (
        "Nobody stands in this machine's record of the logins. The login manager gave no answer, so a connection without a terminal, "
        "as a file copy makes one, may be missing here.")
    here.logins = ["a line of another shape"]
    assert _tell("who is logged in", here) is None


@pytest.mark.parametrize("typed", ["who is logged in", "is anyone else logged into this machine?", "who is using this computer"])
def test_a_connection_without_a_terminal_is_told(here, typed):
    """A command, a file copy or a forwarded port over ssh stands in no record that who reads."""
    here.sessions.append(_session("someone", "192.0.2.7", "Thu 2026-06-18 07:05:41 UTC"))
    told = _tell(typed, here)
    assert told.startswith("Only your account is logged in: someone, at this machine, since June 16, ")
    assert "; someone, from `192.0.2.7`, since June 18, " in told
    here.sessions.append(_session("other", "[x](evil.example)", "Thu 2026-06-18 08:05:41 UTC"))
    told = _tell(typed, here)
    assert told.startswith("2 accounts are logged in: someone (you), at this machine, since June 16, ")
    assert "; other, from [x](evil.example), since June 18, " in drawn(told)
    here.sessions = [_session("other", "", "Thu 2026-06-18 08:05:41 UTC")]
    here.logins = []
    assert _tell(typed, here).startswith("One account is logged in: other, from another machine, since June 18, ")


@pytest.mark.parametrize("held", [
    dict(kind="greeter"), dict(kind="lock-screen"), dict(kind="background"), dict(kind="manager-early"), dict(state="closing")])
def test_what_is_no_persons_login_is_not_told_as_one(here, held):
    here.sessions.append(_session("other", **held))
    assert _tell("who is logged in", here).startswith("Only your account is logged in: ")


def test_without_the_login_manager_no_word_says_that_these_are_all(here):
    here.sessions = None
    told = _tell("who else is logged in", here)
    assert told.startswith("Your account is logged in: someone, at this machine, since June 16, ")
    assert told.endswith(" The login manager gave no answer, so a connection without a terminal, as a file copy makes one, may be "
                         "missing here.")


def test_the_day_of_a_login_is_the_last_one_that_is_not_to_come(monkeypatch):
    now = this_system.datetime(2027, 1, 2, 12, tzinfo=this_system.timezone.utc)
    monkeypatch.setattr(this_system, "datetime", type("Clock", (this_system.datetime,), {"now": classmethod(lambda _cls, _zone=None: now)}))
    assert this_system._since("Dec 16 10:25").astimezone(now.tzinfo).isoformat() == "2026-12-16T10:25:00+00:00"
    assert this_system._since("Jan  2 11:59").astimezone(now.tzinfo).isoformat() == "2027-01-02T11:59:00+00:00"


def test_what_was_not_read_is_not_told(here, monkeypatch):
    monkeypatch.delenv("XDG_CURRENT_DESKTOP")
    (here.root / "etc/os-release").unlink()
    here.cards = ()
    for typed in ("which desktop am I running", "what version am I on", "which graphics driver am I using"):
        assert _tell(typed, here) is None


@pytest.mark.parametrize("typed", [
    "is this the latest version", "what version of firefox do I have", "which version is safe", "is my graphics driver up to date",
    "is my graphics driver safe", "do I need a graphics driver", "how do I update my graphics driver", "what is wayland", "what is gnome",
    "install the nvidia driver", "who logged in yesterday", "is anyone spying on my computer", "who is using my wifi", "am I logged in as root",
    "which desktop should I use", "what version are you", "what's on my desktop", "which operating system is best", "is there a newer kernel",
    "is gnome better than kde", "is my kernel hardened", "show me my desktop", "who is logged in to my email", "is my desktop encrypted",
    "what is InterGenOS R001.5", "what is new in InterGenOS R001.5", "when does InterGenOS R002 come out", "should I install InterGenOS R001.5",
])
def test_what_is_no_reading_of_this_system_goes_on(here, typed):
    assert _tell(typed, here) is None


def test_the_route_stands_in_the_row_of_the_kind_read():
    assert "this_system" in route_dispatch.kind_named("read").routes
    assert os.path.basename(this_system.__file__) == "this_system.py"
