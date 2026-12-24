"""How full and how large this machine's disks are, whether something fits, the
partitions, the largest files and what takes the space: read when asked, told
in sentences, with what a reading did not reach."""

from __future__ import annotations

import json
import os
import threading
from types import SimpleNamespace

import pytest

from intergen import disk_usage, route_dispatch
from intergen.class_routes import disks
from intergen.disk_usage import DiskUsageReport, FilesystemTotals, UsageEntry
from intergen.interfaces.types import HardwareTierLevel
from intergen.llm import TurnStopped, bind_turn_stop, unbind_turn_stop
from intergen.readings import attached
from intergen.router import HeldByTheDispatchGate, RouteResult
from intergen.safety import SafetyTier, classify_command
from intergen.tests.test_a_reading_that_ran_is_said_as_it_ran import _router
from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import drawn

GIB = 2**30


def _part(name: str, kind: "str | None", *places: "tuple[str, str]", inside: "list[dict] | None" = None, gib: int = 100) -> dict:
    return {"name": name, "size": gib * GIB, "type": "part", "fstype": kind, "model": None,
            "mountpoints": [place for place, _top in places], "fsroots": [top for _place, top in places], "children": inside or []}


LSBLK = {"blockdevices": [
    {"name": "loop0", "size": GIB, "type": "loop", "fstype": "squashfs", "mountpoints": ["/x"], "fsroots": ["/"], "model": None},
    {"name": "zram0", "size": 4 * GIB, "type": "disk", "fstype": "swap", "mountpoints": ["[SWAP]"], "fsroots": [], "model": None},
    {"name": "nvme0n1", "size": 932 * GIB, "type": "disk", "fstype": None, "mountpoints": [], "model": "Force  MP600 ", "children": [
        _part("nvme0n1p1", "vfat", ("/boot/efi", "/"), gib=1),
        _part("nvme0n1p2", "crypto_LUKS", gib=900, inside=[
            {"name": "cryptroot", "size": 900 * GIB, "type": "crypt", "fstype": "ext4",
             "mountpoints": ["/var/tmp", "/", "/home/someone/.cache"], "fsroots": ["/var/tmp", "/", "/home/someone/.cache"]}]),
        _part("nvme0n1p3", "swap", ("[SWAP]", None), gib=8), _part("nvme0n1p4", "ntfs", gib=23)]},
    {"name": "sda", "size": 100 * GIB, "type": "disk", "fstype": None, "mountpoints": [], "model": None},
]}


class _Router:
    """Runs a command as the gated run does, and hands back what a route says."""

    def __init__(self, printed: "str | None" = json.dumps(LSBLK), forbids: bool = False):
        self.printed, self.ran, self._turn_forbids_tools = printed, [], forbids

    def _direct_answer_result(self, _typed, text, *_named, **_fields):  # noqa: ANN001, ANN002, ANN003, ANN202
        return text

    def _run_fixed_command(self, command):  # noqa: ANN001, ANN202
        self.ran.append(command)
        return self.printed


def _tell(typed, router=None):  # noqa: ANN001, ANN202
    return disks.answer(router or _Router(), SimpleNamespace(user_input=typed, t0=0.0), typed)


def _filled(gib: int, percent: int) -> FilesystemTotals:
    """A file system of ``gib`` GiB that is ``percent`` percent full."""
    used = gib * GIB * percent // 100
    return FilesystemTotals(path="", total=gib * GIB, used=used, available=gib * GIB - used)


@pytest.fixture
def held(monkeypatch):
    """The file systems of the machine, by where they are mounted; the home
    folder is /home/someone."""
    held = {"/": _filled(500, 40)}
    monkeypatch.setenv("HOME", "/home/someone")
    monkeypatch.setattr(disks, "_file_systems", lambda: dict(held))
    monkeypatch.setattr(disk_usage, "filesystem_totals", held.get)
    monkeypatch.setattr(disks.mounts, "read", lambda _root: {"readings": [
        {"device": "tmpfs", "mount_point": "/tmp", "filesystem": "tmpfs"}]})
    return held


# ------------------------------------------------------------------ how full

FULLNESS = ("Is my root partition full?", "Is my drive out of space?", "is my disk almost full?", "Am I running low on storage?",
            "how full is my hard drive", "is my ssd nearly full", "how much of my disk is in use?", "am I out of disk space",
            "what percentage of my disk is used")


@pytest.mark.parametrize("typed", FULLNESS)
@pytest.mark.parametrize("percent, told", [
    (40, "The root filesystem (/) is 40 percent full: 200.0 GiB of 500.0 GiB is in use and 300.0 GiB is free."),
    (89, "The root filesystem (/) is 89 percent full: 445.0 GiB of 500.0 GiB is in use and 55.0 GiB is free."),
    (95, "The root filesystem (/) is not full, but nearly, at 95 percent: 475.0 GiB of 500.0 GiB is in use and 25.0 GiB is free. "
         "Ask me what takes up the space and I will look."),
    (100, "The root filesystem (/) is full: 500.0 GiB of 500.0 GiB is in use and 0 bytes is free. "
          "Ask me what takes up the space and I will look."),
])
def test_how_full_a_disk_is_is_told_in_words(held, typed, percent, told):
    held["/"] = _filled(500, percent)
    assert _tell(typed) == told


def test_the_space_kept_for_the_system_is_counted_as_df_counts_it(held):
    held["/"] = FilesystemTotals(path="/", total=100 * GIB, used=89 * GIB, available=6 * GIB)
    assert _tell("is my disk almost full?").startswith("The root filesystem (/) is not full, but nearly, at 94 percent:")


def test_a_home_folder_on_a_file_system_of_its_own_is_told_beside_the_root(held):
    held["/home"] = _filled(1000, 95)
    of_the_home = "he filesystem at `/home` is not full, but nearly, at 95 percent: 950.0 GiB of 1000.0 GiB is in use and 50.0 GiB is free."
    assert _tell("is my disk almost full?") == (
        "The root filesystem (/) is 40 percent full: 200.0 GiB of 500.0 GiB is in use and 300.0 GiB is free. "
        f"T{of_the_home} Ask me what takes up the space and I will look.")
    assert _tell("is my home partition full").startswith(f"T{of_the_home}")
    assert _tell("is my root partition full").startswith("The root filesystem (/) is 40 percent full") and "/home" not in _tell(
        "is my root partition full")


def test_a_home_folder_without_one_and_a_boot_partition_are_told_as_that(held):
    assert _tell("how full is /home?").startswith("Your home folder is on the root filesystem. The root filesystem (/) is 40 percent")
    held["/boot/efi"] = _filled(1, 50)
    assert _tell("is my boot partition full").startswith("The filesystem at `/boot/efi` is 50 percent full")


@pytest.mark.parametrize("typed", ["am I running out of space anywhere?", "is any of my disks full", "which partition is full?",
                                   "are my drives full"])
def test_anywhere_is_every_file_system_and_the_full_ones_first(held, typed):
    held.update({"/data": _filled(100, 20), "/home": _filled(1000, 60)})
    assert _tell(typed) == ("Nothing here is running out of space: the fullest of the 3 mounted filesystems on this machine is `/home`, at 60 percent.\n"
                            "- `/home`: 60 percent full, 400.0 GiB of 1000.0 GiB free\n- `/`: 40 percent full, 300.0 GiB of 500.0 GiB free\n"
                            "- `/data`: 20 percent full, 80.0 GiB of 100.0 GiB free")
    held.update({"/data": _filled(100, 97)})
    said = _tell(typed)
    assert said.startswith("`/data` is running out of space, of the 3 mounted filesystems on this machine:\n- `/data`: 97 percent full, 3.0 GiB of")
    assert said.endswith("\nAsk me what takes up the space and I will look.")


def test_the_name_of_a_stick_is_drawn_as_a_name(held):
    stick = "/run/media/me/[Reset](https:evil.example)`"
    held[stick] = _filled(100, 97)
    assert stick in drawn(_tell("am I running out of space anywhere?"))


def test_a_full_one_that_the_memory_holds_is_named_and_a_roomy_one_is_not(held, monkeypatch):
    totals = {"/tmp": _filled(8, 10)}
    monkeypatch.setattr(disk_usage, "filesystem_totals", totals.get)
    assert "It is the only mounted filesystem on this machine's disks." in _tell("am I running out of space anywhere?")
    totals["/tmp"] = _filled(8, 99)
    assert _tell("am I running out of space anywhere?").startswith("`/tmp` is running out of space, of the 2 mounted filesystems")


# ----------------------------------------------------------------- how large

def test_how_large_a_partition_and_a_disk_are(held, monkeypatch):
    drive = {"kind": "drive", "name": "nvme0n1", "model": "Force MP600", "size_bytes": 10**12, "by_usb": False, "removable": False, "card": False}
    rows = [drive]
    monkeypatch.setattr(attached, "read", lambda _root: {"errors": [], "readings": rows})
    root = "The root filesystem (/) holds 500.0 GiB, and 200.0 GiB of it is in use."
    assert _tell("how big is my root partition?") == _tell("what is the size of my root filesystem") == root
    assert _tell("how large is my hard drive?") == f"This machine has one internal disk: Force MP600 (1.0 TB, nvme0n1). {root}"
    rows += [{**drive, "name": "sda"}, {**drive, "name": "sdb", "by_usb": True}]
    assert _tell("what size is my ssd").startswith("This machine has 2 internal disks: Force MP600 (1.0 TB, nvme0n1) and Force MP600 (1.0 TB, sda). ")


# --------------------------------------------------------- whether it fits

@pytest.mark.parametrize("typed, told", [
    ("Do I have enough free space to install a program that needs 10GB?",
     "10 GB fits on the root filesystem (/), where programs are installed: 322.1 GB of 536.9 GB is free."),
    ("hey, is there room for a 10.5 GB game on my disk?", "10.5 GB fits on the root filesystem (/): 322.1 GB of 536.9 GB is free."),
    ("will 299 GiB fit on my drive", "299 GiB fits on the root filesystem (/), but only 1.0 GiB would be left: 300.0 GiB of 500.0 GiB is free."),
    ("can I install a 400 gigabyte game", "400 GB does not fit on the root filesystem (/), where programs are installed: only 322.1 GB of "
     "536.9 GB is free. Ask me what takes up the space and I will look."),
    ("is there space for 1,000 GB on my disk", "1,000 GB does not fit on the root filesystem (/): only 322.1 GB of 536.9 GB is free. Ask me "
     "what takes up the space and I will look."),
    ("is there space for 1,5 GB", "1,5 GB fits on the root filesystem (/): 322.1 GB of 536.9 GB is free."),
    ("do I have space for a 1TB backup file", "1 TB does not fit on the root filesystem (/): only 322.1 GB of 536.9 GB is free. Ask me what takes up "
     "the space and I will look."),
])
def test_whether_something_fits_is_told_and_not_the_free_space_alone(held, typed, told):
    assert _tell(typed) == told


def test_what_fits_is_told_for_the_home_folders_file_system_too_but_for_a_program(held):
    held["/home"] = _filled(1000, 99)
    said = _tell("is there room for 20 GB")
    assert said.startswith("20 GB fits on the root filesystem (/): ") and "20 GB does not fit on the filesystem at `/home`: only 10.7 GB of" in said
    assert "/home" not in _tell("do I have room to install a 20 GB program?")


# ----------------------------------------------------------- the partitions

PARTITIONS = """This machine has 2 disks with 4 partitions.
nvme0n1, Force MP600, 932.0 GiB:
- nvme0n1p1, 1.0 GiB, vfat, mounted at `/boot/efi`
- nvme0n1p2, 900.0 GiB, encrypted, holding `/`
- nvme0n1p3, 8.0 GiB, swap, in use as swap
- nvme0n1p4, 23.0 GiB, ntfs, not mounted
sda, 100.0 GiB: no partitions."""


@pytest.mark.parametrize("typed", ["List my disk partitions.", "how is my disk partitioned?", "what partitions do I have", "how big are my partitions?"])
def test_the_partitions_are_listed_with_where_the_whole_of_each_is_mounted(held, typed):
    router = _Router()
    assert _tell(typed, router) == PARTITIONS
    assert router.ran == ["lsblk -J -b -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,FSROOTS,MODEL"]


def test_partitions_that_were_not_read_are_none_and_a_prohibition_is_kept(held):
    assert [_tell("list my partitions", _Router(printed)) for printed in (None, "", "{", '{"other": 1}', "lsblk: failed")] == [None] * 5
    router = _Router(forbids=True)
    assert _tell("list my partitions without running any commands", router).startswith("As you asked, I ran nothing, so I have not read your partitions.")
    assert router.ran == []


def test_the_partitions_are_read_through_the_gates_of_the_dispatch(held, monkeypatch):
    router, gated = _router(tier=HardwareTierLevel.TIER_1, locked=True), []
    monkeypatch.setattr(router, "_gate_the_dispatch", lambda call, origin: gated.append(call.arguments["command"])
                        or RouteResult(text="held", source="gate", handled=True))
    with pytest.raises(HeldByTheDispatchGate):
        disks._partitions(router)
    assert gated == [disks._LSBLK] and classify_command(disks._LSBLK) is SafetyTier.AUTO


# ------------------------------------- the largest files, and what takes the space

def _report(root: str, tree: dict, files: tuple = (), **fields) -> DiskUsageReport:  # noqa: ANN003
    """What a walk hands over: each folder with its GiB, "-" where it is not
    complete."""
    sizes = {path: [int(float(str(gib).strip("-")) * GIB), 0, 0] for path, gib in tree.items()}
    return DiskUsageReport(root=root, size_kind="allocated", total=sizes[root][0], tree=sizes,
                           not_complete={path for path, gib in tree.items() if str(gib).endswith("-")},
                           largest_files=[UsageEntry(path=path, size=int(gib * GIB), complete=True) for path, gib in files], **fields)


WHOLE = {"/": 200, "/home": 150, "/home/someone": 149, "/home/someone/Videos": 90, "/home/someone/.local": 41, "/home/someone/.local/share": 40.5,
         "/home/someone/.local/share/boxes": 40, "/home/someone/.local/share/boxes/a": 20, "/home/someone/Empty": 0, "/usr": 40, "/var": 9, "/etc": 0.5,
         "/opt": 0.25, "/srv": 0.125}


def test_what_takes_the_space_is_told_by_the_folder_that_holds_it(held, monkeypatch):
    monkeypatch.setattr(disks, "_walked", lambda: [_report("/", WHOLE)])
    told = ("200.0 GiB of 500.0 GiB is in use on the root filesystem (/). Its largest folders: `/home` 150.0 GiB, `/usr` 40.0 GiB, `/var` 9.0 GiB, "
            "`/etc` 512.0 MiB and `/opt` 256.0 MiB.\nYour home folder holds 149.0 GiB. The largest in it:\n- `~/Videos` 90.0 GiB\n"
            "- `~/.local/share/boxes` 40.0 GiB")
    for typed in ("what is taking up space on my disk?", "what's using all my storage", "where did all my disk space go?", "why is my disk so full",
                  "my disk is full, what's taking up the space?", "what are the largest folders on my drive", "what takes up the space", "what is my disk space being used by?"):
        assert _tell(typed) == told, typed


def test_a_name_that_cannot_be_shown_is_told_with_a_mark_in_its_place(held, monkeypatch):
    files = (("/home/someone/caf\udce9\n.iso", 5),)
    monkeypatch.setattr(disks, "_walked", lambda: [_report("/", WHOLE, files)])
    assert _tell("list the biggest files on my disk").encode() == "The largest files on the root filesystem (/):\n- 5.0 GiB `~/caf??.iso`".encode()
    held["/media/x\udce9"] = _filled(10, 99)
    assert _tell("am I running out of space anywhere?").encode().startswith(b"`/media/x?` is running out of space")


def test_a_home_folder_of_its_own_file_system_is_walked_and_told_as_that(held, monkeypatch):
    held["/home/someone"] = _filled(1000, 15)
    monkeypatch.setattr(disks, "_walked", lambda: [_report("/", {"/": 200, "/usr": 200}),
                                                   _report("/home/someone", {"/home/someone": 150, "/home/someone/Videos": 150})])
    assert disks._left_out([_report("/", {"/": 1}, not_entered_budget=1), _report("/home/some one", {"/home/some one": 1})], "sudo du -xh -d 4 {}"
                           ).endswith("\n```\nsudo du -xh -d 4 / '/home/some one'\n```")
    assert _tell("what is taking up space on my disk?") == (
        "200.0 GiB of 500.0 GiB is in use on the root filesystem (/). Its largest folders: `/usr` 200.0 GiB.\n"
        "Your home folder holds 150.0 GiB, on a filesystem of its own with 850.0 GiB free. The largest in it:\n- `~/Videos` 150.0 GiB")


def test_a_walk_that_did_not_reach_everything_says_what_it_saw_and_how_to_see_the_rest(held, monkeypatch):
    part = {"/": "50-", "/home": "30-", "/home/someone": "30-", "/home/someone/Videos": "30-", "/usr": 20}
    files = tuple((f"/home/someone/{n}.iso", n) for n in range(1, 16))
    monkeypatch.setattr(disks, "_walked", lambda: [_report("/", part, files, not_entered_budget=7)])
    said = _tell("what is taking up space on my disk?")
    assert "`/home` at least 30.0 GiB and `/usr` 20.0 GiB." in said and "Your home folder holds at least 30.0 GiB" in said
    assert ("I looked for 15 seconds and did not get into every folder: what I saw holds 50.0 GiB of the 200.0 GiB in use. In a terminal this "
            "goes through all of it:\n```\nsudo du -xh -d 4 / | sort -h | tail -n 40\n```") in said
    said = _tell("List the largest files on my disk")
    assert said.startswith("The largest files on the root filesystem (/):\n- 15.0 GiB `~/15.iso`\n- 14.0 GiB `~/14.iso`\n")
    assert said.count("\n- ") == 10 and "in use, so a larger file may be missing here. In a terminal this goes through all of it:\n```\nsudo find / -xdev -type f -size +1G -exec ls -sh {} +\n" in said
    assert _tell("what are the 3 biggest files on this computer").count("\n- ") == 3


def test_folders_closed_to_this_account_are_told_where_they_hold_much(held, monkeypatch):
    reports = [_report("/", {"/": 100, "/usr": 100}, unreadable=["/root"])]
    monkeypatch.setattr(disks, "_walked", lambda: reports)
    said = _tell("what is taking up space on my disk?")
    assert "What I saw holds 100.0 GiB of the 200.0 GiB in use; most of the rest lies in folders that your account may not read. In a terminal" in said
    reports[0] = _report("/", {"/": 190, "/usr": 190}, unreadable=["/root"])
    assert _tell("what is taking up space on my disk?").endswith("\nFolders that your account may not read are left out.")
    reports[0] = _report("/", {"/": 190, "/usr": 190}, (("/usr/one.iso", 9),), unreadable=["/root"])
    assert _tell("list the largest files on my disk").endswith(
        "\nFolders that your account may not read are left out, so a larger file may be missing here.")


def test_the_walk_goes_through_the_root_and_a_home_folder_elsewhere_within_its_time(monkeypatch, tmp_path):
    walks = []
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(disk_usage, "probe", lambda root, **bounds: walks.append((root, bounds["budget_s"], bounds["tree"])) or root)
    apart = [False]
    real = os.stat
    monkeypatch.setattr(disks.os, "stat", lambda path, **named: SimpleNamespace(
        st_dev=int(apart[0] and path == str(tmp_path))) if path in ("/", str(tmp_path)) else real(path, **named))
    assert disks._walked() == ["/"] and walks == [("/", 15.0, True)]
    walks.clear()
    apart[0] = True
    assert disks._walked() == ["/", str(tmp_path)] and [root for root, _budget, _tree in walks] == ["/", str(tmp_path)]
    assert walks[0][1] == 7.5 and 14 < walks[1][1] <= 15


def test_the_probe_hands_over_every_folder_and_which_are_not_complete(tmp_path):
    (tmp_path / "a/b/c").mkdir(parents=True)
    (tmp_path / "a/b/c/file").write_bytes(b"x" * 8192)
    report = disk_usage.probe(str(tmp_path), tree=True, size_kind="apparent")
    assert {path[len(str(tmp_path)):]: held[0] for path, held in report.tree.items()} == {"": 8192, "/a": 8192, "/a/b": 8192, "/a/b/c": 8192}
    assert report.not_complete == set() and disk_usage.probe(str(tmp_path)).tree == {}
    report = disk_usage.probe(str(tmp_path), tree=True, depth_limit=1)
    assert report.not_complete == {str(tmp_path), f"{tmp_path}/a", f"{tmp_path}/a/b"}


def test_the_persons_stop_ends_the_walk(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    stop = threading.Event()
    token = bind_turn_stop(stop)
    try:
        assert disks._clock() > 0
        stop.set()
        with pytest.raises(TurnStopped):
            _tell("what is taking up space on my disk?")
    finally:
        unbind_turn_stop(token)


# ------------------------------------------------------------ what goes on

@pytest.mark.parametrize("typed", [
    # the free space alone, and a folder by its name, are the direct answer's
    "Is my disk full?", "how full is my disk?", "how much disk space is left?", "how much free disk space do I have?", "check how much free space I have",
    "How much room do I have left in my home folder?", "Is my downloads folder taking up all my space?", "How much space am I using in my home directory?",
    "what are the largest files in my home folder", "largest folders in ~/Downloads", "run df -h /home to see my disk space",
    # another machine, a thing that is no disk, and a part of the machine that is read elsewhere
    "on my nas, how much space do I have?", "locally what is using the space on my NAS", "is my memory full", "is my trash full", "what is using my computer",
    "what is using the most memory", "how much space is steam taking up", "is my swap partition full", "how big is my screen",
    # which disk, where a disk is, what one is for, and how the table of its partitions is made
    "which disk am I using?", "what drive do I use", "which partition is in use", "where did my disk go", "what partition is used for boot",
    "what partition scheme do I have", "10,000,000 MB of space, is it there",
    # a property that is not read
    "is my disk encrypted?", "is my root partition safe", "why is my disk so slow", "is my disk almost dead", "is my partition mounted read-only",
    # how a thing is done, what it is, and an act
    "how do I partition my disk", "how do I find the largest files on my disk", "what is a partition?", "what does a full disk do", "partition my disk",
    "can you partition my drive", "delete my home partition", "make my root partition bigger", "clean up my disk",
    # an amount that asks something else
    "free up 10GB of space", "save 10GB of space", "is there a 10GB file on my disk", "is 10GB enough for a game", "how many movies fit in 10 GB",
    "how much space does a 10GB game need", "do I have enough memory for a 10GB model", "do I have room for 10GB and 20GB",
    "Do I have enough disk space to install a new app?",
    # half of a request
    "is my disk full and what's the weather", "list my partitions and delete the last one",
])
def test_what_is_not_read_here_goes_on(held, monkeypatch, typed):
    monkeypatch.setattr(disks, "_walked", lambda: pytest.fail("a walk"))
    router = _Router()
    assert _tell(typed, router) is None and router.ran == []


def test_a_machine_whose_root_is_not_read_goes_on(held):
    held.clear()
    assert [_tell(typed) for typed in ("is my disk almost full?", "how big is my root partition?", "is there room for 10 GB?")] == [None] * 3


def test_the_file_systems_are_those_on_disks_once_each_and_no_share(monkeypatch):
    rows = [("/dev/mapper/root", "/", "ext4"), ("/dev/sda1", "/data", "ext4"), ("/dev/sda1", "/srv/data", "ext4"), ("server:/x", "/mnt/share", "nfs4"),
            ("/dev/loop0", "/snap", "squashfs"), ("/dev/sr0", "/media/disc", "iso9660"), ("tmpfs", "/tmp", "tmpfs"), ("/dev/fuse", "/x", "fuse"),
            ("/dev/sdb1", "/gone", "vfat")]
    asked = []
    monkeypatch.setattr(disks.mounts, "read", lambda _root: {"readings": [
        *({"device": device, "mount_point": place, "filesystem": kind} for device, place, kind in rows), {"status": "x"}]})
    monkeypatch.setattr(disk_usage, "filesystem_totals", lambda place: asked.append(place) or (None if place == "/gone" else _filled(10, 10)))
    assert list(disks._file_systems()) == ["/", "/data"]
    assert asked == ["/", "/data", "/gone"]


def test_the_route_is_one_of_the_kind_read_and_is_asked_ahead():
    read = route_dispatch.kind_named("read")
    assert "disks" in read.routes and read.ahead == ("disks",)
