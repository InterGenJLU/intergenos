"""The route of what this system is: its version and its kernel, its desktop,
the driver of its graphics card, and who is logged in. The version stands in
/etc/os-release, the desktop in this session's own environment with its release
by pkm's record, a card's driver at the card's place among the kernel's
devices, and the logins in the record that who reads
(intergen.readings.sessions).
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import pwd
import re

from intergen.class_routes import asked, attached_devices
from intergen.package_questions import RecordUnreadable
from intergen.readings import sessions
from intergen.state_cache import read_display_adapters

_ROOT = Path("/")
_BESIDE = "what which what's who who's am i running using on installed or number name full version called"
_SUBJECTS = (
    ("logins", ("logged in", "logged into", "logged on", "signed in", "signed into",
                *(f"using {whose} {what}" for whose in ("this", "my", "the") for what in ("computer", "machine", "laptop", "pc", "system"))),
     "who who's else what which user person people account anyone anybody someone somebody other session right"),
    ("driver", tuple(f"{what} driver" for what in ("graphics", "graphic", "video", "gpu", "display", "graphics card", "video card")),
     _BESIDE + " in use used loaded card runs"),
    ("desktop", ("desktop", "desktop environment", "display server", "window system", "wayland", "x11", "xorg", "gnome"), _BESIDE),
    ("version", ("version", "release", "operating system", "os", "distro", "distribution", "intergenos", "kernel", "kernel version"),
     _BESIDE + " linux intergenos system"),
)
# "What is GNOME" asks what a thing is, and "what's on my desktop" what lies there.
_WHICH = ("which", "what", "what's", "am i", "is this", "version", "do i have")
_NAMED = {"gnome": ("GNOME", "gnome-shell"), "kde": ("KDE Plasma", "plasma-workspace"), "xfce": ("Xfce", "xfce4-session")}
_AT_THE_MACHINE = re.compile(r"(?:login screen|:\d.*|tty\d+|tmux.*|screen.*|)", re.IGNORECASE)
_LOGIN = re.compile(r"(\S+)\s+\S+\s+([A-Z][a-z]{2} +\d+ \d\d:\d\d)(?:\s+\((.*)\))?\s*")


def _release_of(router, package: str) -> str:  # noqa: ANN001
    """The version of an installed package by pkm's record, or ""."""
    try:
        row = router._pkm_record.installed(package)
    except RecordUnreadable:
        return ""
    return str(row["version"]) if row else ""


def _version(_router) -> str | None:  # noqa: ANN001
    try:
        said = (_ROOT / "etc/os-release").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    name = re.search(r'^PRETTY_NAME="?([^"\n]+)', said, re.MULTILINE)
    return name and f"This is {name[1]}, on the Linux kernel {os.uname().release}."


def _desktop(router) -> str | None:  # noqa: ANN001
    named = os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")[-1]
    if not named:
        return None
    called, package = _NAMED.get(named.lower(), (asked.plain(named), ""))
    release = package and _release_of(router, package)
    drawn = "Wayland" if os.environ.get("WAYLAND_DISPLAY") else "X11" if os.environ.get("DISPLAY") else ""
    return f"The desktop here is {called}{f' {release}' if release else ''}{f', on {drawn}' if drawn else ''}."


def _drivers(router) -> str | None:  # noqa: ANN001
    """The driver each graphics card runs with, and through what programs draw."""
    cards: dict[str, list[str]] = {}
    for line in read_display_adapters().splitlines():
        slot = line.split(" ", 1)[0]
        place = _ROOT / "sys/bus/pci/devices" / (slot if slot.count(":") == 2 else f"0000:{slot}") / "driver"
        cards.setdefault(place.resolve().name if place.is_symlink() else "", []).append(f"the {attached_devices._adapter(line)}")
    if not cards:
        return None
    told = []
    for driver, names in cards.items():
        try:
            of_its_own = (_ROOT / "sys/module" / driver.replace("-", "_") / "version").read_text(encoding="utf-8").strip()
        except OSError:
            of_its_own = ""
        runs = asked.listed(names)
        told.append(f"{runs[0].upper()}{runs[1:]} {'runs' if len(names) == 1 else 'run'} " + (
            "without a driver: the kernel has none loaded for it." if not driver else
            f"with the driver {asked.quoted(driver)}, " + (f"version {of_its_own}." if of_its_own else
                                                          f"which is part of the kernel ({os.uname().release}).")))
    mesa = _release_of(router, "mesa") if set(cards) - {"", "nvidia"} else ""
    return " ".join(told) + (f" Programs draw through Mesa {mesa}." if mesa else "")


def _since(said: str) -> datetime:
    """The time of a login as who prints it, in UTC and without its year: the
    last one that is not to come."""
    now = datetime.now(timezone.utc)
    held = []
    for year in range(now.year, now.year - 5, -1):  # a 29th of February is in one of them
        try:
            held.append(datetime.strptime(f"{year} {said}", "%Y %b %d %H:%M").replace(tzinfo=timezone.utc))
        except ValueError:
            continue
    return next(when for when in held if when <= now).astimezone()


def _logins(_router) -> str | None:  # noqa: ANN001
    """Who is logged in, from where, and since when."""
    read = sessions.read(_ROOT)
    if read["status"] != "ok":
        return None
    since: dict[tuple[str, str], datetime] = {}
    for line in read["readings"][0]["records"]:
        found = _LOGIN.fullmatch(line)
        if found is None:
            return None
        place = "at this machine" if _AT_THE_MACHINE.fullmatch(found[3] or "") else f"from {asked.quoted(found[3])}"
        when = _since(found[2])
        since[found[1], place] = min(when, since.get((found[1], place), when))
    if not since:
        return "The record of the logins on this machine is empty: nobody stands in it as logged in."
    you, names = pwd.getpwuid(os.getuid()).pw_name, list(dict.fromkeys(name for name, _place in since))
    told = [f"{name}{' (you)' if name == you and len(names) > 1 else ''}, {place}, since {when:%B %-d, %H:%M}"
            for (name, place), when in since.items()]
    return (f"{'Nobody but you is' if names == [you] else 'One account is' if len(names) == 1 else f'{len(names)} accounts are'} "
            f"logged in: {'; '.join(told)}.")


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    about, words = asked.subject(typed, _SUBJECTS), asked.said(typed)
    if about is None or (about != "logins" and not asked.holds(words, _WHICH)) or re.search(r" on (?:my|the|our) desktop ", words):
        return None
    told = {"logins": _logins, "driver": _drivers, "desktop": _desktop, "version": _version}[about](router)
    return told and asked.answered(router, turn, told, "this_system")
