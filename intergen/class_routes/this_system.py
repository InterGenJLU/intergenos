"""The route of what this system is: its version and its kernel, its desktop,
the driver of its graphics card, and who is logged in. The version stands in
/etc/os-release, the desktop in this session's own environment with its release
by pkm's record, a card's driver at the card's place among the kernel's
devices, and the logins with the login manager and in the record that who reads
(intergen.readings.sessions).
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import pwd
import re

from intergen import router as walk
from intergen.class_routes import asked, attached_devices
from intergen.package_questions import RecordUnreadable
from intergen.readings import backup, language, sessions
from intergen.state_cache import read_display_adapters

_ROOT = Path("/")

_COMPUTER = asked.frames(
    r"(?:laptop|computer|pc|notebook|machine|desktop pc|desktop computer)",
    r"(?:what|which) (?:(?:kind|type|make|model|brand|make and model) of )?{thing} (?:is this|do i have|am i (?:using|on))",
    r"(?:what|which) (?:make|model|brand|type|make and model) is (?:my|this|the) {thing}",
    r"(?:what's|what is|tell me) (?:the )?(?:make|model|brand|manufacturer|make and model) of (?:my|this|the) {thing}",
    r"(?:what's |what is )?(?:my|this) {thing}(?:'s)? (?:make|model|brand|manufacturer|make and model)",
    r"who (?:made|built|manufactured) (?:my|this|the) {thing}",
    r"(?:identify|describe) (?:my|this) {thing}")

# SMBIOS enclosure types. Do not infer a laptop from the question alone.
_CHASSIS = {"3": "desktop", "4": "desktop", "6": "mini tower", "7": "tower",
            "8": "portable computer", "9": "laptop", "10": "laptop", "11": "handheld",
            "13": "all-in-one computer", "14": "laptop", "23": "rack-mounted computer",
            "30": "tablet", "31": "convertible laptop", "32": "detachable tablet", "35": "mini PC"}
_VIRTUAL = re.compile(r"\b(?:virtual machine|vmware|virtualbox|qemu|kvm|parallels|bhyve|xen|bochs)\b", re.I)
_EMPTY = {"", "none", "unknown", "notspecified", "notapplicable", "notavailable", "na", "defaultstring",
          "tobefilledbyoem", "oem", "systemmanufacturer", "systemproductname", "systemversion", "default"}


def _dmi(field: str) -> str:
    try:
        value = (_ROOT / "sys/class/dmi/id" / field).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return ""
    return "" if re.sub(r"[^a-z0-9]", "", value.lower()) in _EMPTY else value


def _computer(router) -> str | None:  # noqa: ANN001
    vendor = _dmi("sys_vendor")
    version, product = _dmi("product_version"), _dmi("product_name")
    # Lenovo puts the model's name in product_version and a type number in
    # product_name. Elsewhere product_version is a revision or a placeholder.
    model = version if version and vendor.casefold() == "lenovo" else product or version
    kind = _CHASSIS.get(_dmi("chassis_type"))
    cpu = router._run_fixed_command("lscpu") or ""
    if (_VIRTUAL.search(" ".join((vendor, product, version)))
            or re.search(r"^Hypervisor vendor:\s*\S", cpu, re.M)):
        kind = "virtual machine"
    lines = []
    if kind:
        lines.append(f"This is a{'n' if kind.startswith('a') else ''} {kind}.")
    if vendor:
        lines.append(f"Manufacturer: {asked.quoted(vendor)}.")
    if model and model.casefold() != vendor.casefold():
        lines.append(f"Model: {asked.quoted(model)}.")
    if not lines:
        return None
    memory = router._run_fixed_command("free -h") or ""
    for noun, output in (("cpu", cpu), ("memory", memory)):
        detail = walk._system_reading_sentence(noun, output)
        if detail:
            lines.append(asked.plain(detail))
    return " ".join(lines)


_LANGUAGE = asked.frames(
    r"(?:language|locale)",
    r"(?:(?:what(?:'s| is)|which is) )?(?:the |my )?(?:current |session )?locale in use",
    r"(?:what|which) locale is (?:currently )?in use",
    r"(?:my|my current|my session|the current|the session) locale",
    r"(?:what(?:'s| is)|which is) (?:my |(?:my |the |this )?(?:system|current|menu|display) ){thing}",
    r"(?:which|what) {thing} (?:is {machine} (?:in|using|set to)|does {machine} use|am i using)",
    r"(?:which|what) language are (?:the|my) menus (?:in|set to)",
    r"is {machine} (?:set to|in) (?:english|french|spanish|german|chinese|japanese|italian|portuguese|korean|russian)")


_LOCALE_KEYS = frozenset(
    b"LANG LC_ALL LC_CTYPE LC_NUMERIC LC_TIME LC_COLLATE LC_MONETARY LC_MESSAGES "
    b"LC_PAPER LC_NAME LC_ADDRESS LC_TELEPHONE LC_MEASUREMENT LC_IDENTIFICATION".split())
_LOCALE_CODE = re.compile(rb"(?:[a-z]{2,3}(?:_[A-Z]{2})?|C|POSIX)(?:\.[a-zA-Z0-9-]+)?(?:@[a-zA-Z0-9-]+)?")


def _personal_locale() -> str:
    """Only report locale settings inherited by this process, never unrelated entries."""
    default = language.display(_ROOT, session=False)
    values = {}
    try:
        source = (_ROOT / "proc/self/environ").resolve()
        if not source.is_relative_to(_ROOT.resolve()):
            raise ValueError("environment outside root")
        for item in source.read_bytes().split(b"\0"):
            key, sep, value = item.partition(b"=")
            if key not in _LOCALE_KEYS:
                continue
            if not sep or key in values or (value and not _LOCALE_CODE.fullmatch(value)):
                raise ValueError("ambiguous locale setting")
            values[key] = value
    except (OSError, ValueError, RuntimeError):
        values = {}
    fields = [f"{key.decode('ascii')}={value.decode('ascii')}" for key, value in sorted(values.items()) if value]
    if not fields:
        system = f" (the system default is {asked.plain(default)})" if default else ""
        return f"I couldn't read the session locale{system}, so run `locale` in a terminal to check it."
    text = "This session reports " + ", ".join(fields)
    if not default:
        return text + ", but I couldn't read the system default in `/etc/locale.conf`."
    codes = [value.decode("ascii") for value in values.values() if value]
    if any(default != code and not default.endswith(f"({code})") for code in codes):
        text += f", and the system default is {asked.plain(default)}"
    return text + "."


def _language(router, words: str) -> str:  # noqa: ANN001
    session = bool(re.search(r"\b(?:menus?|display|current)\b", words))
    stopped = asked.ran_nothing(router, "the language setting")
    if stopped:
        return stopped
    if re.search(r"\b(?:my|current|session) locale$|\blocale (?:am i using|(?:is (?:currently )?)?in use)$",
                 words.removesuffix(" please")):
        return _personal_locale()
    setting = language.display(_ROOT, session=session)
    where = "Settings → System → Region & Language"
    if not setting:
        return f"I couldn't read the language setting, so check {where}."
    if session:
        return f"This session requests {asked.plain(setting)} for messages, and you can check the menu language in {where}."
    return f"The system language is set to {asked.plain(setting)}."


_WHEN = (
    r"(?:when|what time) was {thing}(?: made| taken| created| run)?",
    r"how (?:old is|long ago was) {thing}(?: made| taken| created)?",
    r"(?:when did (?:i|we|chronicle|{machine}) last|when was the last time (?:i|we|chronicle)) "
    r"(?:make|made|take|took|create|created|run|ran) {thing}",
    r"(?:was there|did (?:i|we|chronicle) (?:make|take|run)) {thing} (?:today|yesterday|last night|recently)",
    r"(?:is|was) {thing} (?:from )?(?:today|yesterday|last night)",
    *asked.HAVE,
)
_RECENT = r"(?:today|yesterday|last night|recently|lately)"
_HOME = r"(?:(?:my|our|the) )?(?:files|stuff|data|documents|home folder)"
_COPY = r"(?:(?:my|our|the|a|an|any) )?(?:(?:last|latest|most recent|recent) )?(?:chronicle )?"
_RESTORE = asked.frames(_COPY + "restore point", *_WHEN)
_BACKUP = asked.frames(
    _COPY + rf"(?:home )?back[- ]?up(?: of {_HOME})?", *_WHEN,
    rf"(?:when|how long ago) did (?:i|we|chronicle|{{machine}}) (?:last )?back up(?: {_HOME})?",
    rf"when was the last time (?:i|we|chronicle|{{machine}}) backed up(?: {_HOME})?",
    rf"have (?:i|we) (?:backed up(?: {_HOME})?|made {{thing}})(?: {_RECENT})?",
    rf"(?:is|are|was|were|has|have) {_HOME} (?:last |been )?backed up(?: {_RECENT})?",
    rf"(?:was|has) {{machine}} (?:been )?backed up {_RECENT}",
    rf"when (?:was|were) (?:{_HOME}|{{machine}}) (?:last )?backed up",
    rf"did (?:i|we|chronicle|{{machine}}) back up(?: {_HOME})?(?: {_RECENT})?",
    rf"did {{thing}} run(?: {_RECENT})?")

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
# Without the login manager's answer no word may say that the logins told are all.
_MAY_BE_MISSING = (" The login manager gave no answer, so a connection without a terminal, as a file copy makes one, may be missing "
                   "here.")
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


def _logins(router, *, current: bool = False) -> str | None:  # noqa: ANN001
    """Who is logged in, from where, and since when. The login manager holds
    every login, and the record that who reads only those with a terminal: a
    command, a file copy or a forwarded port over ssh stands in none."""
    stopped = asked.ran_nothing(router, "who is logged in")
    if stopped:
        return stopped
    read, managed = sessions.read(_ROOT), sessions.managed(_ROOT)
    if read["status"] != "ok" and managed["status"] != "ok":
        if not current:  # The history reader has its own word for a missing snapshot.
            return None
        return ("I couldn't read the login manager or the login record, so I can't tell who is signed in. "
                "Run `loginctl list-sessions` in a terminal to check the current sessions.")
    whole = managed["status"] == "ok"
    since: dict[tuple[str, str], datetime] = {}
    for row in managed["readings"]:
        if not row["Class"].startswith("user") or row["State"] == "closing":
            continue  # the login screen's own, a service's, or one that has ended
        place = ("at this machine" if row["Remote"] != "yes" else
                 f"from {asked.quoted(row['RemoteHost'])}" if row["RemoteHost"] else "from another machine")
        try:
            when = datetime.strptime(row["Timestamp"], "%a %Y-%m-%d %H:%M:%S UTC").replace(tzinfo=timezone.utc).astimezone()
        except ValueError:
            return None
        since[row["Name"], place] = min(when, since.get((row["Name"], place), when))
    for line in read["readings"][0]["records"] if read["status"] == "ok" else ():
        found = _LOGIN.fullmatch(line)
        if found is None:
            return None
        place = "at this machine" if _AT_THE_MACHINE.fullmatch(found[3] or "") else f"from {asked.quoted(found[3])}"
        when = _since(found[2])
        since[found[1], place] = min(when, since.get((found[1], place), when))
    if not since:
        and_the_record = " and its record of the logins" if read["status"] == "ok" else ""
        return (f"Nobody is logged in to this machine, by its login manager{and_the_record}." if whole else
                "Nobody stands in this machine's record of the logins." + _MAY_BE_MISSING)
    you, names = pwd.getpwuid(os.getuid()).pw_name, list(dict.fromkeys(name for name, _place in since))
    told = [f"{name}{' (you)' if name == you and len(names) > 1 else ''}, {place}, since {when:%B %-d, %H:%M}"
            for (name, place), when in since.items()]
    who = (f"{len(names)} accounts are" if len(names) > 1 else "One account is" if names != [you] else
           "Only your account is" if whole else "Your account is")
    return f"{who} logged in: {'; '.join(told)}." + ("" if whole else _MAY_BE_MISSING)


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    short = asked.in_short(typed)
    if _COMPUTER.fullmatch(short):
        told = asked.ran_nothing(router, "the make of this computer") or _computer(router)
        return told and asked.answered(router, turn, told, "this_system")
    if _LANGUAGE.fullmatch(short):
        return asked.answered(router, turn, _language(router, short), "this_system")
    restore = _RESTORE.fullmatch(short)
    if restore or _BACKUP.fullmatch(short):
        subject = "your last restore point" if restore else "your last backup"
        told = asked.ran_nothing(router, subject) or backup.last_capture(_ROOT, restore_point=bool(restore))
        return asked.answered(router, turn, told, "this_system")
    words = asked.said(typed)
    # "Is this InterGenOS R001.5?": a release's number stands beside its name.
    release = asked.holds(words, ("is this", "am i")) and re.search(r" (r\d{3})(?: (\d+))? ", words)
    about = asked.subject(typed, _SUBJECTS, named=tuple(filter(None, release.groups())) if release else ())
    if about is None or (about != "logins" and not asked.holds(words, _WHICH)) or re.search(r" on (?:my|the|our) desktop ", words):
        return None
    if about == "logins":
        told = _logins(router, current=True)
    else:
        told = {"driver": _drivers, "desktop": _desktop, "version": _version}[about](router)
    return told and asked.answered(router, turn, told, "this_system")
