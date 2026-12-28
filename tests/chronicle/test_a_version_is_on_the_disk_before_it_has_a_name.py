# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A version gets its name when the disk holds every file of it, by one sync.

Each stored file used to be synced by itself. The restore point before a kernel
update holds 98,000 of them, which took two hours on a hard disk; the package
manager gave up after ten minutes and went on without one. The files are now
written without a sync, and one sync stands between the last of them and the
name. A power cut before it can leave a file with missing or wrong bytes under
its right name: no version names it, and it is written again when it is needed.
"""

import errno
import os

import pytest

from chronicle import cas, engine, manifest, paths
from chronicle.config import Config

ROADS = ["the restore point", "the saved settings", "the copy to a backup disk"]


class Machine:
    """A store of its own and `files` of a package. `road` is what brings
    their bytes into a store; `store` is the store it brings them to."""

    def __init__(self, tmp_path, road):
        self.road = road
        self.tree = tmp_path / "package"
        self.tree.mkdir()
        self.engine = engine.Engine(local_root=tmp_path / "local", config=Config())
        self.root = self.engine.local_root
        if road == "the copy to a backup disk":
            disk = tmp_path / "backup"
            disk.mkdir()
            self.engine.target_adopt(str(disk))
            self.root = self.engine.target_root()
        self.store = cas.ContentStore(self.root)
        self.layer = (paths.LAYER_RESTORE_POINT if road == "the restore point"
                      else paths.LAYER_CONFIG_STATE)

    def write(self, count, text="file"):
        for n in range(count):
            (self.tree / f"{n:03d}").write_text(f"{text} {n}\n")
        return sorted(str(p) for p in self.tree.iterdir())

    def take(self):
        scope = [str(self.tree)]
        if self.layer == paths.LAYER_RESTORE_POINT:
            files = sorted(str(p) for p in self.tree.iterdir())
            scope = {"verb": "upgrade", "reason": "upgrade example", "packages": ["example"],
                     "paths": files, "db_path": files[0]}
        return self.engine.capture(self.layer, scope=scope)["version_id"]

    def versions(self):
        return [m["version_id"] for m in manifest.list_versions(self.root, self.layer)]

    def intact(self, version):
        kept = manifest.find_version(self.root, self.layer, version)
        return manifest.verify_version(self.root, kept, self.store)

    def stored(self, name):
        return self.store.blob_path(cas.sha256_file(self.tree / name))


@pytest.fixture(params=ROADS)
def machine(request, tmp_path):
    return Machine(tmp_path, request.param)


@pytest.fixture
def seen(machine, monkeypatch):
    """What happens to the store in question, in order: a stored file put in
    place, a sync of its disk, a version named."""
    events = []
    root = os.stat(machine.root)
    real_replace, real_link, real_sync = os.replace, os.link, paths.sync_filesystem

    def in_the_store(path):
        above = os.path.dirname(path)
        return any(os.path.samestat(os.stat(up), root)
                   for up in (above, os.path.dirname(above), os.path.dirname(os.path.dirname(above))))

    def is_the_store(fd):
        try:
            return os.path.samestat(os.stat(f"/proc/self/fd/{fd}"), root)
        except FileNotFoundError:   # the one that listed them
            return False

    def replace(src, dst, **kw):
        real_replace(src, dst, **kw)
        if "/cas/" in str(dst) and in_the_store(str(dst)):
            events.append("file")
            if events == ["file"]:
                held.update(fd for fd in os.listdir("/proc/self/fd") if is_the_store(fd))

    def link(src, dst, **kw):
        real_link(src, dst, **kw)
        if in_the_store(str(dst)):
            events.append("name")

    def sync(fd):
        real_sync(fd)
        if os.path.samestat(os.fstat(fd), root):
            events.append("sync")
            synced.append(str(fd))

    held, synced = set(), []
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(os, "link", link)
    monkeypatch.setattr(paths, "sync_filesystem", sync)
    events_and = type("Seen", (), {"events": events, "held": held, "synced": synced})
    return events_and


# -- one sync, behind the last file and before the name ---------------------


def test_one_sync_stands_between_the_last_file_and_the_name(machine, seen):
    machine.write(20)
    version = machine.take()
    assert seen.events == ["file"] * 20 + ["sync", "name"]
    assert machine.intact(version) == (True, [])


def test_the_number_of_syncs_does_not_grow_with_the_files(machine, monkeypatch):
    machine.write(3)
    machine.take()
    real, count = os.fsync, []
    monkeypatch.setattr(os, "fsync", lambda fd: (count.append(fd), real(fd))[1])
    machine.write(3, "few")
    machine.take()
    few = len(count)
    machine.write(60, "many")
    machine.take()
    assert len(count) - few == few


def test_a_write_that_failed_early_is_told_to_the_descriptor_that_syncs(machine, seen):
    """The kernel tells a failed write to descriptors that were open by then,
    so the one that syncs has to be open before the first file is written."""
    machine.write(5)
    machine.take()
    assert seen.synced[0] in seen.held


def test_a_version_that_brings_no_new_file_is_synced_as_well(machine, seen):
    """Its files may be those of a version that was cut off before its sync."""
    machine.write(5)
    machine.take()
    del seen.events[:]
    version = machine.take()
    assert seen.events == ["sync", "name"]
    assert machine.intact(version) == (True, [])


def test_no_version_is_named_when_the_disk_did_not_take_the_files(machine, monkeypatch):
    machine.write(5, "before")
    first = machine.take()
    root, real = os.stat(machine.root), paths.sync_filesystem

    def lost(fd):
        if os.path.samestat(os.fstat(fd), root):
            raise OSError(errno.EIO, os.strerror(errno.EIO))
        real(fd)

    machine.write(5, "after")
    with monkeypatch.context() as patch:
        patch.setattr(paths, "sync_filesystem", lost)
        if machine.road == "the copy to a backup disk":
            machine.take()  # the machine keeps its own copy and says why
            assert "could not be written" in str(machine.engine.status()["backup_failures"])
        else:
            with pytest.raises(OSError, match="Input/output error"):
                machine.take()
    assert machine.versions() == [first]
    assert len(list(machine.store.iter_blobs())) == 5, "its files are taken back"
    assert machine.intact(machine.take()) == (True, [])


def test_a_version_named_without_a_say_is_synced_all_the_same(tmp_path, monkeypatch):
    """The one place that names a version does not rely on its callers."""
    asked = []
    monkeypatch.setattr(paths, "sync_filesystem", lambda fd: asked.append(os.fstat(fd).st_ino))
    paths.ensure_store_skeleton(tmp_path / "store")
    manifest.commit_manifest(tmp_path / "store", manifest.build_manifest(
        paths.LAYER_CONFIG_STATE, 1, 0, "example", []))
    assert asked == [os.stat(tmp_path / "store").st_ino]


def test_a_full_disk_is_not_left_fuller(machine, monkeypatch):
    if machine.road == "the copy to a backup disk":
        pytest.skip("the backup disk's own tests hold this")
    machine.write(5, "before")
    first = machine.take()
    machine.write(5, "after")
    real, left = os.replace, [3]

    def replace(src, dst, **kw):
        if "/cas/" in str(dst):
            left[0] -= 1
            if left[0] < 0:
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        real(src, dst, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", replace)
        with pytest.raises(OSError, match="No space left"):
            machine.take()
    assert machine.versions() == [first]
    assert len(list(machine.store.iter_blobs())) == 5
    assert machine.intact(first) == (True, [])


# -- what a power cut left is written again ---------------------------------


CUT = {"empty": lambda data: b"", "half written": lambda data: data[:len(data) // 2],
       "as long, and wrong": lambda data: b"\0" * len(data)}


@pytest.mark.parametrize("cut", CUT)
def test_a_damaged_file_is_written_again_and_told(machine, cut, caplog):
    machine.write(4, "before")
    machine.take()
    machine.write(4)
    left = machine.stored("002")
    left.parent.mkdir(parents=True, exist_ok=True)
    left.write_bytes(CUT[cut]((machine.tree / "002").read_bytes()))

    version = machine.take()
    assert machine.intact(version) == (True, [])
    assert left.read_bytes() == (machine.tree / "002").read_bytes()
    assert caplog.text.count("1 file(s) in") == 1 and "were written again" in caplog.text


def test_an_older_version_that_names_the_damaged_file_is_whole_again(machine):
    machine.write(4)
    old = machine.take()
    machine.stored("001").write_bytes(b"")
    assert not machine.intact(old)[0]
    machine.take()
    assert machine.intact(old) == (True, [])


def test_a_file_the_disk_can_not_read_any_more_is_written_again(machine, monkeypatch):
    machine.write(4)
    machine.take()
    lost, real = machine.stored("003"), cas.sha256_file
    before = lost.stat().st_ino

    def unreadable(path, *tick):
        if os.path.exists(path) and os.stat(path).st_ino == before:
            raise OSError(errno.EIO, os.strerror(errno.EIO))
        return real(path, *tick)

    monkeypatch.setattr(cas, "sha256_file", unreadable)
    version = machine.take()
    assert machine.intact(version) == (True, []) and lost.stat().st_ino != before


def test_a_failure_that_says_nothing_of_the_file_is_no_reason_to_write_it_again(tmp_path, monkeypatch):
    store = cas.ContentStore(tmp_path)
    sha = store.put_bytes(b"whole")
    before = store.blob_path(sha).stat().st_ino

    def no_descriptor(*_):
        raise OSError(errno.EMFILE, os.strerror(errno.EMFILE))

    monkeypatch.setattr(cas, "sha256_file", no_descriptor)
    with pytest.raises(OSError, match="Too many open files"):
        store.put_bytes(b"whole")
    assert store.blob_path(sha).stat().st_ino == before


def test_a_damaged_file_that_can_not_be_renewed_stays_a_refusal(tmp_path):
    """The copy to a backup disk has the machine's own copy and no other."""
    machine = Machine(tmp_path, "the copy to a backup disk")
    machine.write(3)
    target, machine.engine.state["target"] = machine.engine.state["target"], None
    machine.engine._save_state()
    version = machine.take()
    machine.engine.state["target"] = target
    machine.engine._save_state()
    machine.engine.local_store.blob_path(cas.sha256_file(machine.tree / "001")).write_bytes(b"")

    with pytest.raises(cas.CorruptBlob, match="source blob changed"):
        machine.engine._mirror_to_target(machine.layer, version)
    assert machine.versions() == [] and list(machine.store.iter_blobs()) == []
    assert not machine.engine.verify(machine.layer, version)["ok"]


# -- a stored file that may be whole is not lost -----------------------------
#
# A disk that cannot read a file says so with an error, and the error can pass:
# the file may be whole, and older versions rest on it. It stays where it is
# until its bytes stand beside it, on the disk and read back from there.

WAYS = ["bytes", "a file", "a descriptor"]


def failing(code=errno.EIO):
    return OSError(code, os.strerror(code))


def same(one, other, stat=os.stat):
    """A backup disk is reached by more than one path."""
    return os.path.exists(one) and os.path.samestat(stat(one), stat(other))


def fail_on(patch, lost, wrong=False, by_name=False):
    """The stored file `lost` cannot be read, by_name not even be looked up.
    With `wrong`, what is written in its folder reads back as other bytes."""
    number, real, stat = os.stat(lost).st_ino, cas.sha256_file, os.stat

    def read(path, *tick):
        beside = same(os.path.dirname(path), lost.parent)
        if beside and stat(path).st_ino == number:
            raise failing()
        return "0" * 64 if beside and wrong else real(path, *tick)

    patch.setattr(cas, "sha256_file", read)
    for name in ("stat", "lstat") if by_name else ():
        def look(path, *args, _real=getattr(os, name), **kw):
            if os.path.basename(str(path)) == lost.name and same(os.path.dirname(path), lost.parent):
                raise failing()
            return _real(path, *args, **kw)

        patch.setattr(os, name, look)


def store_again(store, way, tmp_path):
    if way == "bytes":
        return store.put_bytes(b"whole")
    source = tmp_path / "source"
    source.write_bytes(b"whole")
    if way == "a file":
        return store.put_file(source)
    with open(source, "rb") as f:
        return store.put_fd(f.fileno())


def refused(machine, words):
    """No version for this reason. A machine whose backup disk is full keeps
    its own copy and says why."""
    if machine.road == "the copy to a backup disk" and words == "No space left":
        machine.take()
        assert machine.engine.status()["backup_failures"]
    else:
        with pytest.raises((OSError, cas.CorruptBlob), match=words):
            machine.take()


def left_over(store):
    return [p.name for p in store.cas.rglob(".tmp-*")]


@pytest.mark.parametrize("by_name", [False, True], ids=["unreadable", "not even looked up"])
@pytest.mark.parametrize("way", WAYS)
def test_a_file_the_disk_can_not_read_outlives_new_bytes_that_come_back_wrong(
        tmp_path, monkeypatch, way, by_name):
    store = cas.ContentStore(tmp_path / "store")
    lost = store.blob_path(store.put_bytes(b"whole"))
    before = lost.stat().st_ino
    again = cas.ContentStore(tmp_path / "store")
    with monkeypatch.context() as patch:
        fail_on(patch, lost, wrong=True, by_name=by_name)
        with pytest.raises(cas.CorruptBlob, match="read-back"):
            store_again(again, way, tmp_path)
    assert lost.exists() and lost.stat().st_ino == before and lost.read_bytes() == b"whole"
    assert again.brought == [] and again.renewed == [] and left_over(store) == []


@pytest.mark.parametrize("by_name", [False, True], ids=["unreadable", "not even looked up"])
def test_an_older_version_keeps_its_file_when_the_disk_fails_twice(machine, monkeypatch, by_name):
    machine.write(4)
    old = machine.take()
    with monkeypatch.context() as patch:
        fail_on(patch, machine.stored("002"), wrong=True, by_name=by_name)
        refused(machine, "read-back")
    assert machine.intact(old) == (True, []) and machine.versions() == [old]
    assert left_over(machine.store) == []


@pytest.mark.parametrize("step", ["fsync", "replace"])
def test_a_disk_that_does_not_take_the_new_bytes_leaves_the_old_file(machine, monkeypatch, step):
    machine.write(4)
    old = machine.take()
    lost, real = machine.stored("001"), getattr(os, step)
    before, asked = lost.stat().st_ino, []

    def refuse(first, *rest, **kw):
        path = str(rest[0]) if rest else os.readlink(f"/proc/self/fd/{first}")
        if same(os.path.dirname(path), lost.parent):
            asked.append(path)
            raise failing(errno.ENOSPC)
        return real(first, *rest, **kw)

    with monkeypatch.context() as patch:
        fail_on(patch, lost)
        patch.setattr(os, step, refuse)
        refused(machine, "No space left")
    assert len(asked) == 1 and lost.stat().st_ino == before
    assert machine.intact(old) == (True, []) and machine.versions() == [old]
    assert left_over(machine.store) == []


def test_whoever_leaves_during_the_read_back_leaves_the_old_file(tmp_path):
    store = cas.ContentStore(tmp_path)
    lost = store.blob_path(store.put_bytes(b"whole"))
    lost.write_bytes(b"other")
    before, pieces = lost.stat().st_ino, []

    def gone():
        pieces.append(1)
        if len(pieces) == 2:        # the damaged file, then the new one beside it
            raise InterruptedError("the caller left")

    with pytest.raises(InterruptedError):
        cas.ContentStore(tmp_path, gone).put_bytes(b"whole")
    assert lost.stat().st_ino == before and lost.read_bytes() == b"other"
    assert left_over(store) == []


@pytest.mark.parametrize("way", WAYS)
def test_the_new_bytes_are_on_the_disk_and_read_back_before_they_take_the_place(
        tmp_path, monkeypatch, way):
    store = cas.ContentStore(tmp_path / "store")
    sha = store.put_bytes(b"whole")
    lost = store.blob_path(sha)
    lost.write_bytes(b"other")
    steps, real = [], {name: getattr(os, name) for name in ("fsync", "posix_fadvise", "replace")}
    read = cas.sha256_file

    def step(name, path):
        steps.append((name, os.path.basename(path)))
        assert lost.read_bytes() == b"other"

    def fsync(fd):
        step("on the disk", os.readlink(f"/proc/self/fd/{fd}"))
        return real["fsync"](fd)

    def forget(fd, *what):
        assert what == (0, 0, os.POSIX_FADV_DONTNEED)
        step("out of the memory", os.readlink(f"/proc/self/fd/{fd}"))
        return real["posix_fadvise"](fd, *what)

    def read_back(path, *tick):
        if os.fspath(path) != str(lost):
            step("read back", path)
        return read(path, *tick)

    def replace(src, dst):
        step("in its place", src)
        return real["replace"](src, dst)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "posix_fadvise", forget)
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(cas, "sha256_file", read_back)
    again = cas.ContentStore(tmp_path / "store")
    assert store_again(again, way, tmp_path) == sha
    assert [name for name, _ in steps] == ["on the disk", "out of the memory", "read back", "in its place"]
    assert len({path for _, path in steps}) == 1 and steps[0][1].startswith(".tmp-")
    assert lost.read_bytes() == b"whole" and again.renewed == [sha] and again.brought == []


def test_only_a_file_that_is_replaced_costs_a_sync_of_its_own(machine, monkeypatch):
    machine.write(12)
    machine.take()
    machine.write(24)
    machine.stored("003").write_bytes(b"")
    synced, real = [], os.fsync

    def fsync(fd):
        path = os.readlink(f"/proc/self/fd/{fd}")
        if "/cas/" in path:
            synced.append(path)
        return real(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    assert machine.intact(machine.take()) == (True, []) and len(synced) == 1


def test_a_version_that_fails_later_leaves_the_file_it_renewed(machine, monkeypatch):
    machine.write(4)
    old = machine.take()
    machine.stored("001").write_bytes(b"")
    (machine.tree / "004").write_text("one more\n")
    real = manifest.commit_manifest

    def no_name(root, *args, **kw):
        if same(root, machine.root):
            raise failing(errno.ENOSPC)
        return real(root, *args, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(manifest, "commit_manifest", no_name)
        refused(machine, "No space left")
    assert machine.intact(old) == (True, []) and machine.versions() == [old]
    assert len(list(machine.store.iter_blobs())) == 4


@pytest.mark.parametrize("way", WAYS)
def test_a_new_file_that_comes_back_wrong_does_not_stay(tmp_path, monkeypatch, way):
    store = cas.ContentStore(tmp_path / "store")
    with monkeypatch.context() as patch:
        patch.setattr(cas, "sha256_file", lambda *_: "0" * 64)
        with pytest.raises(cas.CorruptBlob, match="read-back"):
            store_again(store, way, tmp_path)
    assert list(store.iter_blobs()) == [] and left_over(store) == []
