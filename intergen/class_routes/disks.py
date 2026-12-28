"""The route of this machine's disks: how full and how large they are, whether
something fits, their partitions, their largest files, and what takes the space.

IT IS ASKED AHEAD OF THE DIRECT ANSWER (route_dispatch.Kind.ahead), which has
an answer to three of these and a lesser one: what takes the space, from four
seconds of looking, the largest files of the home folder where the disk was
asked, and the free space where the question is whether something fits. A
question for the free space alone, and one for a folder by its name, stay the
direct answer's.

How full a file system is comes from the kernel, the partitions from lsblk
through the dispatch's own gates, and what lies on a disk from one walk through
its folders (intergen.disk_usage.probe) of WALK_S seconds, which ends at the
person's stop too. What the walk did not reach is said, with the command that
goes through all of it. A network share is never asked: one whose server is
gone would hold the turn for good.

NO ANSWER OPENS WITH YES OR NO: a disk is told as full, nearly full, or by its
share, which answers "is it full?" as well as "is it almost full?".
"""

from __future__ import annotations

from itertools import zip_longest
import json
import math
import os
from pathlib import Path
import re
import shlex
import time

from intergen import disk_usage
from intergen import router as walk
from intergen.class_routes import asked, attached_devices
from intergen.disk_usage import DiskUsageReport, FilesystemTotals, human_size
from intergen.llm import TurnStopped, bound_turn_stop
from intergen.readings import attached, mounts

_ROOT = Path("/")
_ENCRYPTION = asked.frames(
    r"(?:disk|hard disk|drive|hard drive|ssd|storage|root filesystem|root partition|system drive|system disk)",
    r"is (?:my|our|the|this) {thing} encrypted", r"is {machine} encrypted",
    r"is (?:full[- ]|my |the )?{thing} encryption (?:on|enabled|active)",
    r"(?:do i have|does {machine} (?:have|use)) (?:full[- ])?{thing} encryption")


def encryption(typed: str) -> str | None:
    """A narrower answer when the full drive inventory could not be read."""
    if not _ENCRYPTION.fullmatch(asked.in_short(typed)):
        return None
    encrypted = mounts.root_luks(_ROOT)
    if encrypted is None:
        return "I couldn't tell whether the root filesystem uses LUKS, so check the drive layout with `lsblk -f`."
    state = "uses LUKS encryption" if encrypted else "has no LUKS mapping"
    return f"The root filesystem {state}, but I couldn't check the other mounts."


WALK_S = 15.0
_DEEPEST = 64
_NEARLY = 90
_LSBLK = "lsblk -J -b -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,FSROOTS,MODEL"
_LOOK = " Ask me what takes up the space and I will look."

_DISK = r"(?:disks?|drives?|ssds?|nvme|storage|space|room|partitions?|filesystems?|file systems?)"
_PLACES = "on disk drive hard ssd nvme storage space room partition filesystem file system whole entire"
_ONE = _PLACES + " root home boot"
_LARGE = "(?:largest|biggest|large|big|huge|top)"
_USES = "(?:takes?|taking|uses?|using|eats|eating|hogs|hogging|fills|filling|occupies|occupying)"
_USING = "take takes taking use uses using eats eating hogs hogging fills filling occupies occupying up"
# A row: its name, what the request must name, what it must ask of it, and the
# words that may stand beside those that only ask. The first row that holds
# for a request is the one it asks.
_ROWS = tuple((name, re.compile(rf" {place} "), re.compile(says), known) for name, place, says, known in (
    ("files", rf"(?:{_DISK}|computer|machine|laptop|pc|system)",
     rf" {_LARGE} files? (?!systems? )| files? (?:(?:is|are) (?:the )?{_LARGE}|{_USES} (?:up )?(?:the )?most) ",
     f"{_PLACES} {_USING} largest biggest large big huge top most ten find what what's which"),
    ("takes", _DISK,
     rf" (?:what|what's|which|who|something|anything) .*{_USES} .*{_DISK} | {_DISK} .*(?:what|what's|which) .*{_USES} "
     rf"| (?:what|what's) .*{_DISK} .*used (?:up )?by | why .*full | where .*(?:space|room|storage) .*(?:go|gone|went|going) "
     rf"| {_LARGE} (?:folders?|director(?:y|ies)) ",
     f"{_PLACES} {_USING} largest biggest large big huge top most ten find what what's which who why where did gone go went going "
     "something anything folder directory directories so much full almost nearly always getting free used being"),
    ("which", "(?:disks?|drives?|ssds?)",
     r" (?:what|which|how many) (?:hard |physical |internal |external )*(?:disks?|drives?|ssds?) (?:do i have|have i got|does this .* have|are (?:there|in|connected|attached|installed|plugged)) "
     r"| (?:list|show|name)(?: me| us)?(?: all)?(?: of)?(?: my| the)? (?:hard |physical |internal |connected )*(?:disks|drives|ssds) ",
     "disk drive hard ssd physical internal external connected attached installed plugged in into to on list show name me us all of my the what which "
     "how many do i have got are there does this computer machine laptop pc system"),
    ("partitions", "partition(?:s|ed|ing)?", "",
     "partition partitioned partitioning disk drive hard ssd nvme on layout table size big large show what what's which how how's have "
     "exist mounted into split"),
    ("size", _DISK, " how (?:big|large) | what size | size of | capacity ", f"{_ONE} how big large what what's size capacity total"),
    ("full", rf"(?:{_DISK}|anywhere|home|root|boot)",
     " (?:full|low|out of|running out|run out|maxed out|filling up|filled up|used up|used|in use|am i using|do i use) ",
     f"{_ONE} full low out running run maxed filling filled used up use using almost nearly completely totally getting close being "
     "yet still how what which much percent percentage have anywhere one going"),
))
# How a thing is done, what it is at all, an act, and whether an amount is
# enough for something: none of them asks how this machine's disks are.
_NOT_READ = re.compile(r" how (?:do|does|did|can|could|should|would|to) | what's an? | what (?:do|does) (?!i )| free up "
                       r"| amount (?:be )?(?:enough|sufficient|a lot) | (?:used|in use) (?:for|as) "
                       r"| (?:which|what) (?:hard )?(?:disk|drive|ssd|partition|file ?system)s? (?:am i using|do i use|(?:is|are) (?:used|in use)) ")
_ALL_OF_THEM = re.compile(r" (?:anywhere|(?:any|one) (?:of|disk|drive|partition|file ?system)|each|every|which|disks|drives|partitions"
                          r"|filesystems|file systems) ")
_AMOUNT = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?) ?(tib|gib|mib|tb|gb|mb|g|terabytes?|gigabytes?|megabytes?|gigs?|megs?)\b", re.IGNORECASE)
_POWERS = {"T": 4, "G": 3, "M": 2}
# How a request for room opens: any other first word is an act's ("save 10 GB
# of space").
_OPENS = frozenset("do does is are will would can could have enough i we there if whether check tell got amount".split())
_ROOM = ("space", "room", "storage", "fit", "fits", "install", "enough")
_ROOM_WORDS = (f"{_ONE} amount enough sufficient free left available still at least install installed installing download downloading copy "
               "copying save saving store storing put fit fits need needs needing take takes require requires that's which will would "
               "could can program app application game movie video photo picture document backup package software something thing more another extra new "
               "big large size sized onto into in total")


def _clock() -> float:
    """The walk's clock, which ends it where the person stopped the turn."""
    stop = bound_turn_stop()
    if stop is not None and stop.is_set():
        raise TurnStopped()
    return time.monotonic()


def _shown(path: str) -> str:
    """A path as a person types it, as code: a stick names its place itself."""
    home = str(Path.home())
    path = "~" + path[len(home):] if path == home or path.startswith(home + "/") else path
    return asked.quoted(path)


def _called(place: str) -> str:
    return "the root filesystem (/)" if place == "/" else f"the filesystem at {_shown(place)}"


def _file_systems() -> dict[str, FilesystemTotals]:
    """Every file system on a disk of this machine by the place it is mounted
    at, once each: no network share, no disk image and no disc."""
    places: dict[str, str] = {}
    for row in mounts.read("/")["readings"]:
        device, kind = row.get("device", ""), row.get("filesystem", "")
        if (re.match(r"/dev/(?!loop|sr\d|fuse)", device) and kind not in ("iso9660", "udf", "squashfs", "erofs")):
            places.setdefault(device, row["mount_point"])
    totals = {place: disk_usage.filesystem_totals(place) for place in places.values()}
    return {place: held for place, held in totals.items() if held and held.total}


def _place_of(path: str, held: dict[str, FilesystemTotals]) -> str:
    """The file system that holds a path."""
    above = [place for place in held if path == place or path.startswith(place.rstrip("/") + "/")]
    return max(above, key=len, default="/")


def _asked_for(words: str, held: dict[str, FilesystemTotals]) -> list[str]:
    """The file systems a request speaks of: the one it names, or the one of
    the system, and beside it the home folder's where that is another."""
    home = _place_of(str(Path.home()), held)
    if " home " in words:
        return [home]
    if " boot " in words:
        return [place for place in held if place in ("/boot", "/boot/efi", "/efi")] or ["/"]
    return ["/"] if " root " in words or home == "/" else ["/", home]


def _home_on(words: str, places: list[str]) -> list[str]:
    """That the home folder a request names has no file system of its own."""
    return ["your home folder is on the root filesystem."] if " home " in words and places == ["/"] else []


def _percent(totals: FilesystemTotals) -> int:
    """How full a file system is, as df counts it."""
    return math.ceil(100 * totals.used / max(1, totals.used + totals.available))


def _how_full(place: str, totals: FilesystemTotals) -> str:
    percent, called = _percent(totals), _called(place)
    rest = f"{human_size(totals.used)} of {human_size(totals.total)} is in use and {human_size(totals.available)} is free"
    return (f"{called} is full: {rest}." if percent >= 100 else
            f"{called} is not full, but nearly, at {percent} percent: {rest}." if percent >= _NEARLY else
            f"{called} is {percent} percent full: {rest}.")


def _sentences(said: list[str]) -> str:
    return " ".join(one[0].upper() + one[1:] for one in said)


def _full(words: str) -> str | None:
    held = _file_systems()
    if "/" not in held:
        return None
    if not _ALL_OF_THEM.search(words):
        places = _asked_for(words, held)
        short = any(_percent(held[place]) >= _NEARLY for place in places)
        return _sentences([*_home_on(words, places), *(_how_full(place, held[place]) for place in places)]) + (_LOOK if short else "")
    for row in mounts.read("/")["readings"]:  # what the memory holds stops a program too, once it is full
        place = row.get("mount_point")
        if row.get("filesystem") == "tmpfs" and place in ("/tmp", "/run", "/dev/shm"):
            totals = disk_usage.filesystem_totals(place)
            if totals and totals.total and _percent(totals) >= _NEARLY:
                held[place] = totals
    order = sorted(held, key=lambda place: -_percent(held[place]))
    lines = [f"- {_shown(place)}: {_percent(held[place])} percent full, {human_size(held[place].available)} of "
             f"{human_size(held[place].total)} free" for place in order]
    short = [place for place in order if _percent(held[place]) >= _NEARLY]
    if len(order) == 1:
        return _sentences([_how_full("/", held["/"])]) + (_LOOK if short else "") + " It is the only mounted filesystem on this machine's disks."
    if not short:
        return "\n".join([f"Nothing here is running out of space: the fullest of the {len(order)} mounted filesystems on this machine is "
                          f"{_shown(order[0])}, at {_percent(held[order[0]])} percent.", *lines])
    return "\n".join([f"{asked.listed([*map(_shown, short)])} {'is' if len(short) == 1 else 'are'} running out of space, of the {len(order)} "
                      "mounted filesystems on this machine:", *lines, _LOOK.strip()])


def _size(words: str) -> str | None:
    """How large: a partition by its file system, a disk by the disk too."""
    held = _file_systems()
    if "/" not in held:
        return None
    places = _asked_for(words, held)
    told = [*_home_on(words, places), *(f"{_called(place)} holds {human_size(held[place].total)}, and "
                                        f"{human_size(held[place].used)} of it is in use." for place in places)]
    if not re.search(r" (?:root|home|boot|partition|filesystem|file) ", words):
        rows = attached.read("/")
        disks = [attached_devices._drive(row) for row in rows["readings"] if row["kind"] == "drive" and row["size_bytes"]
                 and not (row["by_usb"] or row["removable"] or row["card"])]
        if rows["errors"] or not disks:
            return None
        told.insert(0, f"this machine has {'one internal disk' if len(disks) == 1 else f'{len(disks)} internal disks'}: {asked.listed(disks)}.")
    return _sentences(told)


def _bytes(number: int, unit: str) -> str:
    """A size as the request counts: by thousands (GB) or by 1024 (GiB)."""
    if unit.endswith("iB"):
        return human_size(number)
    name, size = next((row for row in (("TB", 1e12), ("GB", 1e9)) if number >= row[1]), ("MB", 1e6))
    return f"{number / size:.1f} {name}"


def _fits(typed: str) -> str | None:
    """Whether something of a size that the request gives has room here."""
    amounts = _AMOUNT.findall(typed)
    words = asked.said(_AMOUNT.sub(" amount ", typed))
    if (len(amounts) != 1 or " how " in words or _NOT_READ.search(words) or not asked.holds(words, _ROOM)
            or asked.bare(words).split()[0] not in _OPENS or not asked.asks_only(words, (_ROOM_WORDS,))):
        return None
    (number, unit), held = amounts[0], _file_systems()
    if "/" not in held:
        return None
    base = 1024 if unit.lower() in ("tib", "gib", "mib") else 1000
    unit = unit[0].upper() + ("iB" if base == 1024 else "B")
    need = float(re.sub(r",(?=\d{3}$)", "", number).replace(",", ".")) * base ** _POWERS[unit[0]]
    installed = re.search(r" (?:install\w*|programs?|apps?|applications?|software|packages?) ", words)
    told = []
    for place in ["/"] if installed and " home " not in words else _asked_for(words, held):
        free, total = held[place].available, held[place].total
        where = _called(place) + (", where programs are installed" if installed and place == "/" else "")
        rest = f"{_bytes(free, unit)} of {_bytes(total, unit)} is free"
        told.append(f"{number} {unit} does not fit on {where}: only {rest}." if free < need else
                    f"{number} {unit} fits on {where}, but only {_bytes(int(free - need), unit)} would be left: {rest}."
                    if free - need < 0.05 * total else f"{number} {unit} fits on {where}: {rest}.")
    return " ".join(told) + (_LOOK if any(" does not fit " in one for one in told) else "")


def _partitions(router: walk.ConversationRouter) -> str | None:
    out = router._run_fixed_command(_LSBLK) or ""
    try:
        disks = json.loads(out[out.index("{"):out.rindex("}") + 1])["blockdevices"]
    except (ValueError, KeyError, TypeError):
        return None

    def below(node: dict) -> list[dict]:
        return [one for child in node.get("children") or [] for one in (child, *below(child))]

    def places(node: dict) -> list[str]:
        """Where the whole of its file system is mounted. A folder of it that
        is bound to another place is no second one, and the sandbox the
        command runs in binds some of its own."""
        at = [(place, top) for place, top in zip_longest(node.get("mountpoints") or [], node.get("fsroots") or []) if place]
        return [place for place, top in at if top == "/"] or [place for place, _top in at]

    def said(part: dict) -> str:
        kind, inside = part.get("fstype") or "", [place for node in below(part) for place in places(node)]
        where = places(part)
        use = ("in use as swap" if where == ["[SWAP]"] else f"mounted at {asked.listed([*map(_shown, where)])}" if where else
               f"holding {asked.listed([*map(_shown, inside)])}" if inside else "not mounted")
        return ", ".join(filter(None, (f"- {part['name']}", human_size(int(part["size"])),
                                       "encrypted" if kind == "crypto_LUKS" else kind, use)))

    disks = [disk for disk in disks if disk.get("type") == "disk" and int(disk.get("size") or 0)
             and not re.match(r"zram|loop|ram", disk["name"])]
    if not disks:
        return None
    parts = [[node for node in below(disk) if node.get("type") == "part"] for disk in disks]
    count, whole = sum(map(len, parts)), len(disks)
    told = [f"This machine has {whole} disk{'s' * (whole != 1)} with {count or 'no'} partition{'s' * (count != 1)}."]
    for disk, held in zip(disks, parts):
        named = ", ".join(filter(None, (disk["name"], asked.plain(" ".join((disk.get("model") or "").split())), human_size(int(disk["size"])))))
        told += [f"{named}:", *map(said, held)] if held else [f"{named}: no partitions."]
    return "\n".join(told)


def _walked() -> list[DiskUsageReport]:
    """The root filesystem gone through, and then the home folder where another
    one holds it, within WALK_S together."""
    home, since = str(Path.home()), _clock()
    apart = os.stat(home).st_dev != os.stat("/").st_dev
    bounds = {"depth_limit": _DEEPEST, "max_entries": 20, "clock": _clock, "tree": True}
    reports = [disk_usage.probe("/", budget_s=WALK_S / 2 if apart else WALK_S, **bounds)]
    if apart:
        reports.append(disk_usage.probe(home, budget_s=max(1.0, WALK_S - (_clock() - since)), **bounds))
    return reports


def _left_out(reports: list[DiskUsageReport], command: str, missing: str = "") -> str:
    """What the walk did not see: where its time ended, or where a folder is
    closed to this account, and how much that is where it is much. Empty
    where it saw it all."""
    command = command.format(" ".join(shlex.quote(report.root) for report in reports))
    in_use = sum(used for _total, used in {(held.total, held.used) for held in (
        disk_usage.filesystem_totals(report.root) for report in reports) if held})  # one filesystem once
    seen = sum(report.total for report in reports)
    if any(report.not_entered_budget for report in reports):
        return (f"I looked for {WALK_S:.0f} seconds and did not get into every folder: what I saw holds {human_size(seen)} of the "
                f"{human_size(in_use)} in use{missing}. In a terminal this goes through all of it:\n```\n{command}\n```")
    if any(report.unreadable for report in reports) and seen < 0.9 * in_use:
        return (f"What I saw holds {human_size(seen)} of the {human_size(in_use)} in use; most of the rest lies in folders that your "
                f"account may not read{missing}. In a terminal this goes through all of it:\n```\n{command}\n```")
    return f"Folders that your account may not read are left out{missing}." if any(report.unreadable for report in reports) else ""


def _files(words: str) -> str | None:
    reports, many = _walked(), next((int(number) for number in re.findall(r" (\d+) ", words)), 10)
    found = sorted((one for report in reports for one in report.largest_files), key=lambda one: -one.size)[:min(20, max(1, many))]
    if not found:
        return None
    where = asked.listed([_called(report.root) if report.root == "/" else "your home folder" for report in reports])
    return "\n".join(filter(None, (
        f"The largest files on {where}:", *(f"- {human_size(one.size)} {_shown(one.path)}" for one in found),
        _left_out(reports, "sudo find {} -xdev -type f -size +1G -exec ls -sh {{}} +", ", so a larger file may be missing here"))))


def _held(report: DiskUsageReport, folder: str) -> str:
    """What a folder holds, as far as the walk saw it."""
    return f"{'at least ' if folder in report.not_complete else ''}{human_size(report.tree[folder][0])}"


def _under(report: DiskUsageReport, folder: str, most: int, followed: bool = False) -> list[str]:
    """The largest folders of a folder, each with its size; ``followed``: by
    the folder further down that holds nine tenths of it, where one does."""
    heaviest: dict[str, tuple[int, str]] = {}
    under = []
    for path, (size, *_counts) in report.tree.items():
        above = path.rpartition("/")[0] or "/"
        if above == folder and size and path != folder:
            under.append((size, path))
        if followed and size > heaviest.get(above, (0, ""))[0]:
            heaviest[above] = (size, path)
    told = []
    for size, path in sorted(under, reverse=True)[:most]:
        while followed and heaviest.get(path, (0, ""))[0] >= 0.9 * size:
            path = heaviest[path][1]
        told.append(f"{_shown(path)} {_held(report, path)}")
    return told


def _takes() -> str | None:
    reports, home, told = _walked(), str(Path.home()), []
    for report in reports:
        held = disk_usage.filesystem_totals(report.root)
        if held is None:
            return None
        if report.root == "/":
            top = _under(report, "/", 5)
            told.append(f"{human_size(held.used)} of {human_size(held.total)} is in use on {_called('/')}."
                        + (f" Its largest folders: {asked.listed(top)}." if top else ""))
        if home in report.tree:
            told += [f"Your home folder holds {_held(report, home)}"
                     + (f", on a filesystem of its own with {human_size(held.available)} free" if report.root != "/" else "")
                     + (". The largest in it:" if (inside := _under(report, home, 8, followed=True)) else "."),
                     *(f"- {one}" for one in inside)]
    told.append(_left_out(reports, "sudo du -xh -d 4 {} | sort -h | tail -n 40"))
    return "\n".join(filter(None, told))


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    told, words = _fits(typed), asked.said(typed)
    if told is None:
        # The free space alone is the direct answer's, and right as it stands.
        if _NOT_READ.search(words) or walk._DA_DISK_RE.search(typed) or asked.bare(words).startswith(" partition "):
            return None
        named = re.sub(r" \d+(?= )", "", words)
        about = next((name for name, place, says, known in _ROWS
                      if place.search(words) and says.search(named) and asked.asks_only(named, (known,))), None)
        if about in ("which", "partitions"):
            told = asked.ran_nothing(router, "your partitions") or _partitions(router)
        elif about == "takes":
            told = _takes()
        elif about is not None:
            told = {"files": _files, "size": _size, "full": _full}[about](words)
    return told and asked.answered(router, turn, told, "disks")
