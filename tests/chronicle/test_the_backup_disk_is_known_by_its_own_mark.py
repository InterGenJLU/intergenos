# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The backup disk is the disk a person chose, never the folder it is mounted at.

The folder stays when the disk goes, and another disk can be mounted at it.
Judged by the folder alone, the hourly backup filled the system disk and said
"captured", or copied every home onto a disk that was not the person's.
"""

import errno
import importlib.util
import io
import json
import os
import socket
import stat
import threading

from importlib.machinery import SourceFileLoader

import pytest

from chronicle import cas, cli, engine, manifest, paths, protection, sentinel, userdata
from chronicle.config import Config

FILES = {"letter.txt": b"first draft\n", "photo.bin": b"\x00\x01" * 400}


@pytest.fixture
def machine(tmp_path):
    return make_machine(tmp_path, "machine")


def make_machine(tmp_path, name):
    home = tmp_path / name / "home" / "ada"
    home.mkdir(parents=True)
    for file_name, data in FILES.items():
        (home / file_name).write_bytes(data)
    (tmp_path / name / "app.conf").write_text("colour = green\n")
    config = Config()
    config.user_data_paths = [str(home)]
    eng = engine.Engine(local_root=tmp_path / name / "local", config=config)
    eng.scope = [str(tmp_path / name / "app.conf")]
    eng.home = home
    return eng


@pytest.fixture
def disk(tmp_path):
    folder = tmp_path / "backup"
    folder.mkdir()
    return folder


def everything_in(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))


def said_by(eng, *argv):
    out, err = io.StringIO(), io.StringIO()
    args = cli.build_parser().parse_args(argv)
    for name in ("json", "quiet", "verbose"):
        setattr(args, name, getattr(args, name, False))
    backend = cli.Backend(socket_path="/nonexistent/engine.sock")
    backend._engine = eng
    cli.COMMANDS[args.command](backend, args, cli.Reporter(stream=out, err=err))
    return out.getvalue() + err.getvalue()


@pytest.fixture
def mounts(monkeypatch, real_mounts):
    """What is mounted where, as a table a test can change: a folder and the
    filesystem mounted at it. The rules that ask are the shipped ones; where
    the temporary folder of a test run lies does not matter to them."""
    table = {"/": "the system's", "/run": "in memory"}

    def filesystem(folder):
        return table[max((at for at in table if f"{folder}/".startswith(at.rstrip("/") + "/")), key=len)]

    monkeypatch.setattr(paths, "filesystem_identity", filesystem)
    monkeypatch.setattr(os.path, "ismount", lambda folder: str(folder) in table)
    return table


# -- choosing a disk --------------------------------------------------------


def test_a_folder_with_no_disk_mounted_at_it_is_refused(machine, disk, mounts):
    with pytest.raises(engine.EngineError, match="nothing is mounted at"):
        machine.target_adopt(str(disk))
    assert everything_in(disk) == []
    assert machine.status()["target"] is None


def test_a_missing_folder_is_refused_and_never_made(machine, tmp_path, real_mounts):
    with pytest.raises(engine.EngineError, match="does not exist"):
        machine.target_adopt(str(tmp_path / "absent"))
    assert not (tmp_path / "absent").exists()


def test_the_machine_is_asked_what_is_mounted_where(tmp_path, real_mounts):
    assert paths.not_a_mounted_disk("/") == "/ is on the system disk"
    assert paths.not_a_mounted_disk("/proc") is None
    assert paths.not_a_mounted_disk("/proc/self") is None
    of_the_system = next(e.path for e in os.scandir("/") if e.is_dir(follow_symlinks=False)
                         and os.stat(e).st_dev == os.stat("/").st_dev)
    assert paths.not_a_mounted_disk(of_the_system) == f"nothing is mounted at {of_the_system}"
    assert "does not exist" in paths.not_a_mounted_disk(tmp_path / "absent")


def test_the_mark_is_for_root_alone_and_no_answer_tells_it(machine, disk):
    machine.target_adopt(str(disk))
    mark = paths.read_store_id(disk)
    assert mark and stat.S_IMODE(os.stat(disk / paths.STORE_ID_NAME).st_mode) == 0o600
    assert mark not in json.dumps(machine.status())


def test_a_machine_installed_again_takes_its_old_disk_with_its_mark(machine, disk, tmp_path):
    machine.target_adopt(str(disk))
    mark = paths.read_store_id(disk)
    again = make_machine(tmp_path, "again")
    again.target_adopt(str(disk))
    assert paths.read_store_id(disk) == mark
    assert again.status()["target_present"] and machine.status()["target_present"]


# -- the disk is gone, its folder stays -------------------------------------


def test_with_the_disk_gone_nothing_is_written_and_the_person_is_told(machine, disk, pulled):
    machine.target_adopt(str(disk))
    machine.capture(paths.LAYER_USER_DATA)
    before = everything_in(disk)
    pulled.add(str(disk))

    assert sentinel.userdata_trigger(machine)["outcome"] == "queued-absent"
    with pytest.raises(engine.EngineError, match="not attached: nothing is mounted at"):
        machine.capture(paths.LAYER_USER_DATA)
    kept = machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.scope)
    assert [v["version_id"] for v in machine.list_versions(paths.LAYER_CONFIG_STATE)] == [kept["version_id"]]
    assert everything_in(disk) == before

    assert f"NOT attached: nothing is mounted at {disk}" in said_by(machine, "status")
    assert "waiting for the backup target" in said_by(machine, "status")
    said = said_by(machine, "list", "user-data")
    assert "not attached" in said and "No user-data versions yet" not in said
    assert "The backup disk was not checked" in said_by(machine, "verify", "--scrub")

    pulled.clear()
    assert machine.status()["target_present"]
    assert sentinel.userdata_trigger(machine)["outcome"].startswith("captured:")


def test_backups_once_written_into_the_folder_itself_are_named_with_their_size(machine, disk, pulled, monkeypatch):
    """An older engine wrote them there while no disk was mounted at it. They
    fill the machine's own disk, and nothing else leads to them."""
    machine.target_adopt(str(disk))
    pulled.add(str(disk))
    assert "itself holds" not in said_by(machine, "status")
    pulled.clear()
    (machine.home / "film.bin").write_bytes(os.urandom(3 << 20))
    machine.capture(paths.LAYER_USER_DATA)
    assert "itself holds" not in said_by(machine, "status")   # they are on the disk mounted there

    pulled.add(str(disk))
    before = everything_in(disk)
    said = said_by(machine, "status")
    assert f"The folder {disk} itself holds 3.0 MiB of backups" in said
    assert "not on the backup disk" in said and everything_in(disk) == before

    monkeypatch.setattr(engine, "_store_paths", None)   # asked again, it is not counted again
    assert said_by(machine, "status") == said


def test_a_great_leftover_does_not_keep_the_person_waiting(machine, disk, pulled, monkeypatch):
    machine.target_adopt(str(disk))
    machine.capture(paths.LAYER_USER_DATA)
    pulled.add(str(disk))
    monkeypatch.setattr(engine, "_COUNT_FOR", 0)
    assert f"The folder {disk} itself holds at least " in said_by(machine, "status")


# -- another disk at the same folder ----------------------------------------


@pytest.mark.parametrize("other", ["blank", "another machine's"])
def test_another_disk_at_the_folder_is_never_written_to_or_read(machine, disk, tmp_path, other):
    machine.target_adopt(str(disk))
    version = machine.capture(paths.LAYER_USER_DATA)["version_id"]
    mine = disk.rename(tmp_path / "mine, in a drawer")
    disk.mkdir()
    if other != "blank":
        stranger = make_machine(tmp_path, "stranger")
        stranger.target_adopt(str(disk))
        stranger.capture(paths.LAYER_USER_DATA)
    before = everything_in(disk)

    status = machine.status()
    assert not status["target_present"]
    assert "is not your backup disk" in status["target_absent"]
    assert f"chronicle target adopt {disk}" in status["target_absent"]
    assert sentinel.userdata_trigger(machine)["outcome"] == "queued-absent"
    machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.scope)
    assert machine.list_versions(paths.LAYER_USER_DATA) == []
    for act in (lambda: machine.capture(paths.LAYER_USER_DATA),
                lambda: machine.get_manifest(paths.LAYER_USER_DATA, version),
                lambda: machine.verify(paths.LAYER_USER_DATA, version),
                lambda: machine.restore_plan(paths.LAYER_USER_DATA, version, [str(machine.home)])):
        with pytest.raises(engine.EngineError, match="is not your backup disk"):
            act()
    assert everything_in(disk) == before

    disk.rename(tmp_path / "the other one")
    mine.rename(disk)
    assert machine.status()["target_present"]
    assert [v["version_id"] for v in machine.list_versions(paths.LAYER_USER_DATA)] == [version]


# -- a disk chosen before disks were marked ---------------------------------


def forget_the_mark(eng, disk):
    eng.state["target"].pop("store_id", None)
    eng._save_state()
    (disk / "store-id").unlink(missing_ok=True)


def test_a_disk_chosen_before_the_update_is_bound_by_a_version_it_shares(machine, disk):
    machine.target_adopt(str(disk))
    machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.scope)
    forget_the_mark(machine, disk)

    assert machine.status()["target_present"]
    assert machine.state["target"]["store_id"] == paths.read_store_id(disk)
    machine.capture(paths.LAYER_USER_DATA)


def test_a_disk_chosen_before_the_update_that_shares_nothing_is_asked_for_again(machine, disk, tmp_path):
    machine.target_adopt(str(disk))
    machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.scope)
    forget_the_mark(machine, disk)
    disk.rename(tmp_path / "mine")
    disk.mkdir()
    stranger = make_machine(tmp_path, "stranger")
    (tmp_path / "stranger" / "app.conf").write_text("colour = red\n")
    stranger.target_adopt(str(disk))
    stranger.capture(paths.LAYER_CONFIG_STATE, scope=stranger.scope)
    before = everything_in(disk)

    assert "holds nothing this machine recognises" in machine.status()["target_absent"]
    with pytest.raises(engine.EngineError, match="choose it again"):
        machine.capture(paths.LAYER_USER_DATA)
    assert everything_in(disk) == before


@pytest.fixture
def with_a_folder_on_the_disk(machine, tmp_path, mounts, monkeypatch):
    """A machine as an earlier release left it, whose person had chosen a
    folder on the disk and not the folder the disk is mounted at."""
    folder = tmp_path / "data" / "backup"
    folder.mkdir(parents=True)
    mounts[str(tmp_path / "data")] = "the backup disk's"
    with monkeypatch.context() as earlier:
        earlier.setattr(paths, "not_a_mounted_disk", lambda _folder: None)
        machine.target_adopt(str(folder))
        machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.scope)
        machine.capture(paths.LAYER_USER_DATA)
        forget_the_mark(machine, folder)
    return folder


def test_a_folder_on_the_backup_disk_chosen_before_the_update_goes_on(machine, with_a_folder_on_the_disk):
    folder = with_a_folder_on_the_disk
    said = said_by(machine, "status")
    assert f"{folder} (whole-volume) — attached" in said
    assert "itself holds" not in said, "the good backups are called leftovers"
    machine.capture(paths.LAYER_USER_DATA)
    assert len(machine.list_versions(paths.LAYER_USER_DATA)) == 2
    machine.target_adopt(str(folder))
    assert machine.status()["target_present"]


@pytest.mark.parametrize("beneath", ["the system's", "in memory"])
def test_with_that_disk_away_the_folder_beneath_is_no_disk(
        machine, with_a_folder_on_the_disk, tmp_path, mounts, beneath):
    """What an earlier release wrote there while the disk was away: on the
    system disk, or for a disk the desktop mounts, in memory under /run."""
    folder = with_a_folder_on_the_disk
    del mounts[str(tmp_path / "data")]
    if beneath == "in memory":
        mounts[str(tmp_path)] = mounts["/run"]
    before = everything_in(folder)
    said = said_by(machine, "status")
    assert f"NOT attached: nothing is mounted at {folder}" in said and "itself holds" in said
    for act in (lambda: machine.capture(paths.LAYER_USER_DATA), lambda: machine.target_adopt(str(folder))):
        with pytest.raises(engine.EngineError, match="nothing is mounted at"):
            act()
    assert everything_in(folder) == before


# -- a disk just chosen -----------------------------------------------------


def test_a_disk_just_chosen_is_protection_only_when_it_holds_the_homes(machine, disk):
    """The machine's copy of its own settings, made before, is no backup of
    anybody's files."""
    machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.scope)
    assert protection.classify(machine.status()) == protection.PROTECTED   # with no disk chosen, as decided
    machine.target_adopt(str(disk))
    assert protection.classify(machine.status()) == protection.NO_CAPTURES
    machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.scope)
    assert protection.classify(machine.status()) == protection.NO_CAPTURES
    machine.capture(paths.LAYER_USER_DATA)
    assert protection.classify(machine.status()) == protection.PROTECTED


def test_the_last_backup_is_the_one_on_the_disk_now_chosen(machine, disk, tmp_path, monkeypatch):
    """Two disks in turn, one of them kept elsewhere."""
    clock = [1_800_000_000]
    monkeypatch.setattr(machine, "_now_fn", lambda: clock[0])
    other = tmp_path / "the other disk"
    other.mkdir()
    machine.target_adopt(str(disk))
    machine.capture(paths.LAYER_USER_DATA)

    clock[0] += 7 * 86400
    machine.target_adopt(str(other))
    assert "Last user-data" not in said_by(machine, "status")
    assert protection.classify(machine.status()) == protection.NO_CAPTURES
    machine.capture(paths.LAYER_USER_DATA)

    for chosen, day in ((disk, 0), (disk, 0), (other, 7)):
        machine.target_adopt(str(chosen))
        assert machine.status()["last_capture"] == {"user-data": 1_800_000_000 + day * 86400}
        assert protection.classify(machine.status()) == protection.PROTECTED


def test_a_disk_with_another_machines_backups_holds_none_of_this_one(machine, disk, tmp_path):
    other = make_machine(tmp_path, "another machine")
    other.target_adopt(str(disk))
    other.capture(paths.LAYER_USER_DATA)
    machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.scope)
    machine.target_adopt(str(disk))
    assert machine.list_versions(paths.LAYER_USER_DATA)
    assert protection.classify(machine.status()) == protection.NO_CAPTURES


# -- a machine installed again ----------------------------------------------


def test_a_machine_installed_again_goes_on_after_the_disks_newest_version(machine, disk, tmp_path):
    machine.target_adopt(str(disk))
    before = [machine.capture(paths.LAYER_USER_DATA)["version_id"] for _ in range(5)]
    again = make_machine(tmp_path, "installed again")
    again.target_adopt(str(disk))
    made = [again.capture(paths.LAYER_USER_DATA)["version_id"] for _ in range(3)]

    listed = [v["version_id"] for v in again.list_versions(paths.LAYER_USER_DATA)]
    assert listed == before + made, "the newest in the list is not the one made last"
    copies = {next((disk / "userdata" / v).rglob("photo.bin")).stat().st_ino for v in made}
    assert len(copies) == 1, "a file that never changed is stored again by every backup"
    settings = again.capture(paths.LAYER_CONFIG_STATE, scope=again.scope)["version_id"]
    assert settings > made[-1], "the count is one for all three layers"


def test_a_size_capped_folder_drops_the_versions_from_before_the_install_first(machine, disk, tmp_path):
    def backup(eng):
        (eng.home / "film.bin").write_bytes(os.urandom(300_000))   # a new film each time: every version has its own bytes
        return eng.capture(paths.LAYER_USER_DATA)["version_id"]

    machine.target_adopt(str(disk), target_class="directory", cap_bytes=2_600_000)
    before = [backup(machine) for _ in range(5)]
    again = make_machine(tmp_path, "installed again")
    again.target_adopt(str(disk), target_class="directory", cap_bytes=2_600_000)
    made = [backup(again) for _ in range(5)]
    left = [v["version_id"] for v in again.list_versions(paths.LAYER_USER_DATA)]
    assert left[-5:] == made and before[0] not in left


# -- the disk goes while the backup runs ------------------------------------


def goes_during(monkeypatch, module, name, disk, pulled, other=None):
    """The disk goes at the first call of module.name. What is mounted there
    then is `other`, or nothing: the folder beneath, on the system disk. The
    disk itself, which a process may still hold open, is returned."""
    away = disk.with_name("the disk, pulled out")
    real = getattr(module, name)

    def pull_then_act(*args, **kwargs):
        if not away.exists():
            disk.rename(away)
            if other is None:
                disk.mkdir()
                pulled.add(str(disk))
            else:
                other.rename(disk)
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, pull_then_act)
    return away


def put_back(disk, away, pulled):
    pulled.clear()
    disk.rename(disk.with_name("what was there meanwhile"))
    away.rename(disk)


@pytest.mark.parametrize("at", ["_capture_file_or_link", "_copy_from_descriptor"])
def test_a_disk_pulled_out_during_a_backup_leaves_nothing_recorded_and_nothing_beneath(
        machine, disk, pulled, monkeypatch, at):
    machine.target_adopt(str(disk))
    away = goes_during(monkeypatch, userdata, at, disk, pulled)

    with pytest.raises(engine.EngineError, match="went away while the backup ran: nothing is mounted at"):
        machine.capture(paths.LAYER_USER_DATA)
    assert everything_in(disk) == []

    monkeypatch.undo()
    monkeypatch.setattr(paths, "not_a_mounted_disk", lambda folder: None)
    put_back(disk, away, pulled)
    assert machine.list_versions(paths.LAYER_USER_DATA) == []
    assert "user-data" not in machine.status()["last_capture"]
    version = machine.capture(paths.LAYER_USER_DATA)["version_id"]
    assert machine.verify(paths.LAYER_USER_DATA, version)["ok"]


def test_a_disk_pulled_out_with_its_mount_left_behind_is_said_as_that(adopted, disk, monkeypatch):
    """A disk mounted by hand or by fstab: the mount outlives it and answers
    from memory, or with an input/output error that reads like a broken disk."""
    adopted.capture(paths.LAYER_USER_DATA)
    monkeypatch.setattr(os, "major", lambda _device: 4000)   # a device the machine does not have
    gone = f"the disk mounted at {disk} is no longer connected"
    said = said_by(adopted, "status")
    assert f"NOT attached: {gone}" in said and "itself holds" not in said
    with pytest.raises(engine.EngineError, match=f"not attached: {gone}"):
        adopted.capture(paths.LAYER_USER_DATA)


def test_a_disk_changed_for_another_during_a_backup_leaves_the_other_untouched(
        machine, disk, tmp_path, pulled, monkeypatch):
    machine.target_adopt(str(disk))
    other = tmp_path / "another disk"
    other.mkdir()
    (other / "holiday.jpg").write_bytes(b"somebody's photo")
    goes_during(monkeypatch, userdata, "_copy_from_descriptor", disk, pulled, other)

    with pytest.raises(engine.EngineError, match="went away while the backup ran: .* is not your backup disk"):
        machine.capture(paths.LAYER_USER_DATA)
    assert everything_in(disk) == ["holiday.jpg"]


def test_the_copy_on_the_machine_is_kept_when_the_disk_goes_during_its_own_copy(
        machine, disk, pulled, monkeypatch):
    machine.target_adopt(str(disk))
    real = cas.ContentStore.put_bytes
    away = disk.with_name("the disk, pulled out")

    def pull_then_put(store, data):
        if not away.exists():
            disk.rename(away)
            disk.mkdir()
            pulled.add(str(disk))
        return real(store, data)

    monkeypatch.setattr(cas.ContentStore, "put_bytes", pull_then_put)
    result = machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.scope)
    assert "went away while the backup ran" in result["target_refused"]
    assert machine.verify(paths.LAYER_CONFIG_STATE, result["version_id"])["ok"]
    assert everything_in(disk) == []


def test_a_write_the_disk_never_took_is_no_backup(machine, disk, monkeypatch):
    machine.target_adopt(str(disk))
    with pytest.raises(OSError, match="Bad file descriptor"):
        paths.sync_filesystem(-1)

    def lost(_fd):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(paths, "sync_filesystem", lost)
    with pytest.raises(Exception, match="Input/output error"):
        machine.capture(paths.LAYER_USER_DATA)
    assert machine.list_versions(paths.LAYER_USER_DATA) == []
    kept = sorted(p.name for p in (disk / "userdata").iterdir())
    assert kept == []


# -- a file that could not be saved -----------------------------------------


@pytest.fixture
def adopted(machine, disk):
    machine.target_adopt(str(disk))
    return machine


def deleting_before(monkeypatch, name, *victims):
    """Delete `victims` as the backup reaches the function `name`."""
    real = getattr(userdata, name)

    def delete_then_act(*args, **kwargs):
        for victim in victims:
            if victim.is_dir():
                victim.rmdir()
            else:
                victim.unlink(missing_ok=True)
        return real(*args, **kwargs)

    monkeypatch.setattr(userdata, name, delete_then_act)


def test_a_file_deleted_while_the_backup_runs_is_named_and_is_no_fault(adopted, monkeypatch):
    gone = adopted.home / "letter.txt"
    deleting_before(monkeypatch, "_capture_file_or_link", gone)
    said = said_by(adopted, "capture", "user-data")
    assert f"Not in it: {gone} — deleted while the backup ran" in said
    assert "ERROR" not in said and "could not be saved" not in said
    assert "could not be saved" not in said_by(adopted, "list", "user-data") + said_by(adopted, "status")
    monkeypatch.undo()
    outcome = sentinel.report_unreadable(
        {"unreadable": [{"path": str(gone), "error": "deleted while the backup ran"}]}, "hourly")
    assert outcome == []


def test_a_folder_deleted_while_the_backup_runs_does_not_stop_it(adopted, monkeypatch):
    folder = adopted.home / "a folder"
    folder.mkdir()
    real = userdata._held_source_directory

    def delete_then_hold(dirpath):
        if dirpath == str(folder):
            folder.rmdir()
        return real(dirpath)

    monkeypatch.setattr(userdata, "_held_source_directory", delete_then_hold)
    result = adopted.capture(paths.LAYER_USER_DATA)
    assert result["unreadable"] == [{"path": str(folder), "error": "deleted while the backup ran"}]
    assert adopted.verify(paths.LAYER_USER_DATA, result["version_id"])["ok"]


@pytest.mark.parametrize("fails", ["the open", "the first read", "the second read"])
def test_a_file_that_cannot_be_read_is_named_and_the_rest_is_saved(adopted, monkeypatch, fails):
    bad = adopted.home / "photo.bin"
    reopened, read = userdata._held.reopened, userdata._read_source
    the_bad_one = []

    def reopen(held, info, flags, text):
        if text == str(bad) and fails == "the open":
            raise PermissionError(13, "Permission denied")
        fd, now = reopened(held, info, flags, text)
        if text == str(bad):
            the_bad_one.append(fd)
        return fd, now

    calls = []

    def read_a_bad_sector(fd):
        if fd in the_bad_one:
            calls.append(fd)
            if len(calls) == {"the first read": 1, "the second read": 2}.get(fails):
                with userdata._reading():
                    raise OSError(5, "Input/output error")
        return read(fd)

    monkeypatch.setattr(userdata._held, "reopened", reopen)
    monkeypatch.setattr(userdata, "_read_source", read_a_bad_sector)
    result = adopted.capture(paths.LAYER_USER_DATA)
    ((named),) = result["unreadable"]
    assert named["path"] == str(bad)
    assert named["error"] == ("PermissionError: Permission denied" if fails == "the open"
                              else "OSError: Input/output error")
    monkeypatch.undo()
    monkeypatch.setattr(paths, "not_a_mounted_disk", lambda folder: None)
    version = adopted.get_manifest(paths.LAYER_USER_DATA, result["version_id"])
    saved = {os.path.basename(e["path"]) for e in version["entries"] if e["type"] == "file"}
    assert saved == {"letter.txt"}
    stored = [p.name for p in (adopted.target_root() / "userdata").rglob("*") if p.is_file()]
    assert stored == ["letter.txt"], "half a file is left in the version's own tree"
    assert "1 path(s) could not be saved" in said_by(adopted, "status")


def test_a_file_written_without_pause_costs_only_itself(adopted):
    """A real writer in a thread of its own, as a download is."""
    film = adopted.home / "film.part"
    film.write_bytes(b"\x00" * 4_000_000)
    first = adopted.capture(paths.LAYER_USER_DATA)
    assert first["unreadable"] == []

    stop = threading.Event()

    def download():
        with open(film, "ab", buffering=0) as f:
            while not stop.is_set():
                f.write(b"x")

    writer = threading.Thread(target=download, daemon=True)
    writer.start()
    try:
        said = said_by(adopted, "capture", "user-data")
    finally:
        stop.set()
        writer.join()
    assert f"{film} — it was being written while the backup ran" in said
    assert "1 path(s) could not be saved" in said_by(adopted, "status")
    newest = adopted.list_versions(paths.LAYER_USER_DATA)[-1]
    assert (newest["files"], newest["unreadable"]) == (2, 1)
    assert adopted.verify(paths.LAYER_USER_DATA, newest["version_id"])["ok"]
    older = adopted.restore_plan(paths.LAYER_USER_DATA, first["version_id"], [str(film)])
    assert [a["path"] for a in older["actions"]] == [str(film)]


def test_a_large_file_being_written_is_given_up_before_it_is_copied_whole(adopted, monkeypatch):
    image = adopted.home / "machine.img"
    image.write_bytes(b"\x00" * (8 * 1024 * 1024))
    read, chunks = userdata._read_source, []

    def read_while_it_is_written(fd):
        chunk = read(fd)
        if os.fstat(fd).st_size == image.stat().st_size:
            chunks.append(len(chunk))
            os.utime(image, ns=(len(chunks), len(chunks)))
        return chunk

    monkeypatch.setattr(userdata, "_read_source", read_while_it_is_written)
    result = adopted.capture(paths.LAYER_USER_DATA)
    assert [u["path"] for u in result["unreadable"]] == [str(image)]
    assert len(chunks) == 3, "three tries, each given up after its first piece"


# -- a socket or a pipe in the home -----------------------------------------


@pytest.fixture
def with_a_socket(adopted, monkeypatch):
    """An agent's socket and a pipe, as every desktop's home holds them."""
    monkeypatch.chdir(adopted.home)
    server = socket.socket(socket.AF_UNIX)
    server.bind("agent.sock")
    os.mkfifo("pipe")
    yield adopted
    server.close()


def as_an_older_version(eng, version):
    """The same version as it was recorded before sockets had a type."""
    old = eng.get_manifest(paths.LAYER_USER_DATA, version)
    for entry in old["entries"]:
        if entry["type"] == "special":
            entry.pop("kind")
            entry.update(type="file", size=0, sha256=cas.sha256_bytes(b""))
    root = eng.target_root()
    new = manifest.build_manifest(paths.LAYER_USER_DATA, old["sequence"], old["wall_clock"],
                                  old["reason"], old["entries"])
    os.rename(userdata.userdata_tree(root, version), userdata.userdata_tree(root, new["version_id"]))
    os.unlink(old["_path"])
    return manifest.commit_manifest(root, new)


@pytest.mark.parametrize("made", ["now", "before sockets had a type"])
def test_a_socket_in_the_home_is_no_damage_and_no_failed_restore(with_a_socket, made):
    eng, home = with_a_socket, with_a_socket.home
    version = eng.capture(paths.LAYER_USER_DATA)["version_id"]
    if made == "now":
        said = said_by(eng, "contents", "user-data", version)
        assert "socket" in said and "FIFO" in said
    else:
        version = as_an_older_version(eng, version)
    assert eng.verify(paths.LAYER_USER_DATA, version) == {
        "version_id": version, "ok": True, "problems": []}
    assert eng.scrub()["clean"]
    said = said_by(eng, "verify", "--scrub")
    assert "every stored version verifies" in said
    assert ("2 name(s) in older versions" in said) == (made != "now")

    plan = eng.restore_plan(paths.LAYER_USER_DATA, version, [str(home)])["actions"]
    assert sorted(os.path.basename(a["path"]) for a in plan if a["action"] == "skip") == ["agent.sock", "pipe"]
    results = eng._restore_apply_direct(paths.LAYER_USER_DATA, version, [str(home)], "beside")["results"]
    assert all(r["ok"] for r in results), results
    assert not (home / f"pipe.chronicle-restored-{version}").exists()


def test_a_file_lost_from_the_disk_is_still_damage(adopted):
    version = adopted.capture(paths.LAYER_USER_DATA)["version_id"]
    tree = userdata.userdata_tree(adopted.target_root(), version)
    (tree / str(adopted.home / "letter.txt").lstrip("/")).unlink()
    assert not adopted.verify(paths.LAYER_USER_DATA, version)["ok"]
    assert not adopted.scrub()["clean"]


# -- what an interrupted backup leaves --------------------------------------


def test_what_an_interrupted_backup_left_is_removed_by_the_next(adopted, disk, monkeypatch, caplog):
    kept = adopted.capture(paths.LAYER_USER_DATA)["version_id"]
    store = disk / "userdata"
    left = store / ".staging-2-abc_12de"
    (left / "home").mkdir(parents=True)
    (left / "home" / "half.bin").write_bytes(b"half")
    (store / ".staging-notes").mkdir()
    (store / ".staging-3-file").write_text("not a tree")

    version = adopted.capture(paths.LAYER_USER_DATA)["version_id"]
    assert sorted(p.name for p in store.iterdir()) == [
        ".staging-3-file", ".staging-notes", kept, version]
    assert "could not be removed" in caplog.text and ".staging-3-file" in caplog.text


# -- a full disk, and one that cannot be written ----------------------------


def failing_with(monkeypatch, code):
    """The backup disk answers every new file with `code`; the machine's own
    disk goes on working."""
    def refuse(*_args):
        raise OSError(code, os.strerror(code))

    put = cas.ContentStore.put_bytes
    monkeypatch.setattr(userdata, "_copy_from_descriptor", refuse)
    monkeypatch.setattr(cas.ContentStore, "put_bytes", lambda store, data: (
        refuse() if "/proc/self/fd/" in str(store.root) else put(store, data)))


@pytest.mark.parametrize("code, words, state", [
    (errno.ENOSPC, "is full: this backup does not fit in the", "TARGET_FULL"),
    (errno.EIO, "could not be written: Input/output error", "TARGET_UNWRITABLE"),
    (errno.EROFS, "could not be written: Read-only file system", "TARGET_UNWRITABLE")])
def test_a_disk_that_takes_no_backup_is_said_until_one_succeeds(
        adopted, disk, monkeypatch, code, words, state):
    before = adopted.capture(paths.LAYER_USER_DATA)["version_id"]
    (adopted.home / "new.txt").write_text("new")
    with monkeypatch.context() as patch:
        failing_with(patch, code)
        with pytest.raises(engine.EngineError) as told:
            adopted.capture(paths.LAYER_USER_DATA)
    assert f"the backup disk at {disk} {words}" in str(told.value)
    assert "the backups already there are kept" in str(told.value)
    assert [v["version_id"] for v in adopted.list_versions(paths.LAYER_USER_DATA)] == [before]
    assert protection.classify(adopted.status()) == getattr(protection, state)
    assert str(adopted.home) not in json.dumps(adopted.status())
    assert "The newest user-data backup is NOT on the disk" in said_by(adopted, "status")

    adopted.capture(paths.LAYER_USER_DATA)
    assert protection.classify(adopted.status()) == protection.PROTECTED
    assert "NOT on the disk" not in said_by(adopted, "status")


def test_a_full_backup_disk_does_not_take_the_machines_own_copy_with_it(adopted, monkeypatch):
    footprint = {"verb": "install", "reason": "install example", "packages": ["example"],
                 "files": adopted.scope, "paths": adopted.scope}
    with monkeypatch.context() as patch:
        failing_with(patch, errno.ENOSPC)
        settings = adopted.capture(paths.LAYER_CONFIG_STATE, scope=adopted.scope)
        undo = adopted.capture(paths.LAYER_RESTORE_POINT, scope=footprint)
    for layer, made in ((paths.LAYER_CONFIG_STATE, settings), (paths.LAYER_RESTORE_POINT, undo)):
        assert "is full" in made["target_refused"]
        assert adopted.verify(layer, made["version_id"])["ok"]
        assert layer in adopted.status()["backup_failures"]
    adopted.capture(paths.LAYER_CONFIG_STATE, scope=adopted.scope)
    assert set(adopted.status()["backup_failures"]) == {paths.LAYER_RESTORE_POINT}


def test_the_hourly_task_says_it_in_one_line(adopted, monkeypatch, capsys):
    loader = SourceFileLoader("chronicled_for_a_full_disk", str(paths_of_the_tool() / "chronicled"))
    program = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(program)
    monkeypatch.setattr(program._engine, "Engine", lambda **_kw: adopted)
    failing_with(monkeypatch, errno.ENOSPC)
    monkeypatch.setattr(adopted.config, "exceeds_threshold", lambda *_a: False)
    assert program.main(["--task", "capture-userdata"]) == 1
    said = capsys.readouterr()
    assert said.out == ""
    assert said.err.startswith("ERROR: the backup disk at ") and said.err.count("\n") == 1


def paths_of_the_tool():
    return paths.Path(paths.__file__).resolve().parents[1]


# -- one backup waits while the disk is away --------------------------------


def test_a_week_without_the_disk_leaves_one_backup_waiting_and_makes_one(
        adopted, disk, pulled, monkeypatch):
    clock = [1_800_000_000]
    monkeypatch.setattr(adopted, "_now_fn", lambda: clock[0])
    pulled.add(str(disk))
    for _hour in range(168):
        clock[0] += 3600
        assert sentinel.userdata_trigger(adopted, now_min=600)["outcome"] == "queued-absent"
    assert adopted.queue.count() == 1
    assert "1 user-data capture is waiting" in said_by(adopted, "status")

    pulled.clear()
    drained, remaining, _missed = sentinel.drain_offpeak(adopted, now_min=0)
    assert (drained, remaining) == (1, 0)
    assert len(adopted.list_versions(paths.LAYER_USER_DATA)) == 1


def test_the_backups_an_older_engine_left_waiting_are_made_once(adopted):
    for hour in range(5):
        adopted.queue.enqueue({"layer": paths.LAYER_USER_DATA, "scope": None, "reason": "hourly user-data",
                               "trigger_time": 1_800_000_000 + 3600 * hour, "estimate": 0})
    adopted.capture(paths.LAYER_CONFIG_STATE, scope=adopted.scope, sync=False)
    assert adopted.queue.count() == 6
    _drained, remaining, _missed = sentinel.drain_offpeak(adopted, now_min=0)
    assert remaining == 0
    assert len(adopted.list_versions(paths.LAYER_USER_DATA)) == 1
    assert len(adopted.list_versions(paths.LAYER_CONFIG_STATE)) == 1


def test_the_hourly_backup_with_the_disk_back_leaves_nothing_waiting(adopted, disk, pulled):
    pulled.add(str(disk))
    sentinel.userdata_trigger(adopted, now_min=600)
    pulled.clear()
    assert sentinel.userdata_trigger(adopted, now_min=600)["outcome"].startswith("captured:")
    assert adopted.queue.count() == 0
