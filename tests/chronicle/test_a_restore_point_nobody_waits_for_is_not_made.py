# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A restore point is named "before the upgrade" only when it holds the files
from before it.

The package manager waits for the restore point, and when it gives up it goes on
and replaces the files. The engine used to go on as well and named the version
when it was through: of 1,500 files it held 67 from before the upgrade and 1,433
from after it. It now looks whether its caller is still there. A caller that is
gone ends the restore point: nothing is named and nothing is left. The same goes
for an engine that is stopped in the middle: the next one clears up behind it.
"""

import errno
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from chronicle import api, cas, engine, manifest, paths, restorepoint
from chronicle.config import Config

ASSETS = Path(__file__).resolve().parents[2] / "assets" / "intergenos-backup"
FILES = 30


@pytest.fixture(autouse=True)
def allowed(monkeypatch):
    """The test's own account asks; nobody is asked for a password."""
    monkeypatch.setattr(api, "_PEER_AUTHORIZER", lambda pid, uid, action: True)


@pytest.fixture
def machine(tmp_path):
    eng = engine.Engine(local_root=tmp_path / "local", config=Config())
    tree = tmp_path / "package"
    tree.mkdir()
    eng.files = [str(tree / f"{n:03d}") for n in range(FILES)]
    write(eng.files, "BEFORE")
    return eng


def write(files, text):
    for name in files:
        with open(name + ".new", "w") as f:
            f.write(f"{text} {name}\n")
        os.replace(name + ".new", name)


def footprint(files):
    """What pkm hands over (pkm/pretxn.py, transaction_footprint)."""
    return {"verb": "upgrade", "reason": "before the upgrade", "packages": ["example"],
            "paths": list(files), "db_path": files[0]}


class Caller:
    """The program at the other end of the engine's socket, asking `args`."""

    def __init__(self, eng, **args):
        self.ours, theirs = socket.socketpair()
        self.ours.sendall(json.dumps({"verb": "capture", "args": args}).encode() + b"\n")
        self.work = threading.Thread(target=self._serve, args=(eng, theirs))

    @staticmethod
    def _serve(eng, conn):
        with conn:
            api._handle_conn(eng, conn)

    def leave(self):
        self.ours.close()

    def wait(self):
        self.work.start()
        self.work.join(60)
        assert not self.work.is_alive()

    def answer(self):
        self.wait()
        with self.ours, self.ours.makefile("rb") as lines:
            return [json.loads(line) for line in lines]


def at_file(monkeypatch, number, act, behind=False):
    """`act` as the capture reaches file `number` (behind it, when asked)."""
    real, seen = manifest.capture_entry, []

    def capture_entry(*args, **kwargs):
        seen.append(args[0])
        if len(seen) == number and not behind:
            act()
        entry = real(*args, **kwargs)
        if len(seen) == number and behind:
            act()
        return entry

    monkeypatch.setattr(manifest, "capture_entry", capture_entry)
    return seen


def versions(eng, layer=paths.LAYER_RESTORE_POINT):
    return manifest.list_versions(eng.local_root, layer)


def noted_unfinished(eng):
    return json.loads(paths.state_path(eng.local_root).read_text())["unfinished"]


def holds(eng, version):
    """The first word of every file of a version: BEFORE or AFTER."""
    kept = manifest.find_version(eng.local_root, paths.LAYER_RESTORE_POINT, version)
    return {eng.local_store.read_bytes(e["sha256"]).split()[0].decode() for e in kept["entries"]}


# -- the caller that leaves -------------------------------------------------


@pytest.mark.parametrize("number, behind", [(1, False), (2, False), (15, False), (FILES, False), (FILES, True)])
def test_a_caller_that_leaves_leaves_no_restore_point_and_no_file(machine, monkeypatch, caplog, number, behind):
    caller = Caller(machine, layer="restore-point", scope=footprint(machine.files), sync=True)

    def gives_up_and_goes_on():
        caller.leave()
        write(machine.files, "AFTER")

    with monkeypatch.context() as patch:
        seen = at_file(patch, number, gives_up_and_goes_on, behind)
        caller.wait()
    assert versions(machine) == []
    assert list(machine.local_store.iter_blobs()) == [], "what it brought is taken back"
    assert noted_unfinished(machine) is False, "so nothing is left to look for"
    assert len(seen) == number, "it stops where it is"
    told = [r.getMessage() for r in caplog.records]
    assert told == [f"No restore point was saved: the program that asked for it stopped waiting "
                    f"after {number if behind else number - 1} of {FILES} files. Nothing was recorded."]

    [answer] = Caller(machine, layer="restore-point", scope=footprint(machine.files), sync=True).answer()
    assert holds(machine, answer["result"]["version_id"]) == {"AFTER"}


@pytest.mark.parametrize("piece", range(1, 8))
def test_a_caller_that_leaves_inside_a_file_leaves_nothing_of_it(machine, monkeypatch, piece):
    """A small file is read to name it, read to copy it and read back: the
    caller leaves in each of the three, and the file is in the store by then."""
    caller = Caller(machine, layer="restore-point", scope=footprint(machine.files), sync=True)
    real, seen = restorepoint.Waiting.in_a_file, []

    def in_a_file(waiting):
        seen.append(None)
        if len(seen) == piece:
            caller.leave()
        real(waiting)

    monkeypatch.setattr(restorepoint.Waiting, "in_a_file", in_a_file)
    caller.wait()
    assert len(seen) == piece, "it stops where it is"
    assert versions(machine) == []
    assert [p for p in (machine.local_root / "cas").rglob("*") if p.is_file()] == []


def test_a_caller_that_leaves_while_the_disk_takes_the_files_leaves_nothing(machine, monkeypatch):
    caller = Caller(machine, layer="restore-point", scope=footprint(machine.files), sync=True)
    real = paths.sync_filesystem
    with monkeypatch.context() as patch:
        patch.setattr(paths, "sync_filesystem", lambda fd: (caller.leave(), real(fd)))
        caller.wait()
    assert versions(machine) == [] and list(machine.local_store.iter_blobs()) == []


def test_a_caller_that_left_before_its_turn_came_has_no_file_read(machine, monkeypatch):
    """Another backup held the store for longer than the package manager waits."""
    caller = Caller(machine, layer="restore-point", scope=footprint(machine.files), sync=True)
    seen = at_file(monkeypatch, 0, None)
    with machine._state_transaction():
        caller.work.start()
        time.sleep(0.2)
        caller.leave()
    caller.work.join(60)
    assert seen == [] and versions(machine) == []


def test_a_take_back_that_fails_is_told_and_the_next_version_does_it(machine, monkeypatch, caplog):
    """The caller hears why there is no restore point, not what came after."""
    def failing(number):
        def act(*_):
            raise OSError(number, os.strerror(number))
        return act

    caller = Caller(machine, layer="restore-point", scope=footprint(machine.files), sync=True)
    with monkeypatch.context() as patch:
        patch.setattr(paths, "sync_filesystem", failing(errno.ENOSPC))
        patch.setattr(machine, "_discard_unreferenced_blobs", failing(errno.EROFS))
        [answer] = caller.answer()
    assert not answer["ok"] and "No space left" in answer["error"]
    assert "could not all be removed: " in caplog.text and "Read-only" in caplog.text
    assert versions(machine) == [] and noted_unfinished(machine) is True

    machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.files[5:7])
    assert len(list(machine.local_store.iter_blobs())) == 2 and noted_unfinished(machine) is False


def test_what_older_versions_hold_is_not_taken_back(machine, monkeypatch):
    first = machine.capture(paths.LAYER_RESTORE_POINT, scope=footprint(machine.files[:10]))["version_id"]
    caller = Caller(machine, layer="restore-point", scope=footprint(machine.files), sync=True)
    at_file(monkeypatch, 20, caller.leave)
    caller.wait()
    assert [m["version_id"] for m in versions(machine)] == [first]
    assert machine.verify(paths.LAYER_RESTORE_POINT, first)["ok"]
    assert len(list(machine.local_store.iter_blobs())) == 10


def test_a_caller_that_will_send_no_more_still_gets_its_answer(machine):
    caller = Caller(machine, layer="restore-point", scope=footprint(machine.files), sync=True)
    caller.ours.shutdown(socket.SHUT_WR)
    [answer] = caller.answer()
    assert answer["ok"] and holds(machine, answer["result"]["version_id"]) == {"BEFORE"}


@pytest.mark.parametrize("layer, scoped", [("config-state", True), ("restore-point", True), ("restore-point", False)])
def test_what_no_upgrade_waits_for_is_made_to_its_end(machine, monkeypatch, layer, scoped):
    """The window was closed behind "Back up now": the backup still comes."""
    if not scoped:
        monkeypatch.setattr("chronicle.restorepoint.PKM_DB_PATH", machine.files[0])
    caller = Caller(machine, layer=layer, scope=machine.files if scoped else None, sync=True)
    at_file(monkeypatch, 1, caller.leave)
    caller.wait()
    [made] = versions(machine, layer)
    assert machine.verify(layer, made["version_id"])["ok"]


def test_a_restore_point_that_was_named_in_time_is_kept(machine, monkeypatch, tmp_path):
    """Its files were all read while the caller waited; the copy to the backup
    disk is made from the machine's own copy, whatever the upgrade does."""
    disk = tmp_path / "backup"
    disk.mkdir()
    machine.target_adopt(str(disk))
    caller = Caller(machine, layer="restore-point", scope=footprint(machine.files), sync=True)
    real = cas.ContentStore.put_file

    def put_file(store, path):
        if caller.ours.fileno() >= 0:
            caller.leave()
            write(machine.files, "AFTER")
        return real(store, path)

    monkeypatch.setattr(cas.ContentStore, "put_file", put_file)
    caller.wait()
    [made] = versions(machine)
    assert holds(machine, made["version_id"]) == {"BEFORE"}
    assert [m["version_id"] for m in manifest.list_versions(
        machine.target_root(), paths.LAYER_RESTORE_POINT)] == [made["version_id"]]


# -- the engine that is stopped in the middle -------------------------------


class Program:
    """The shipped engine as a process of its own, over a scratch store."""

    def __init__(self, tmp_path):
        # A socket's name holds 107 bytes, and tmp_path alone can be longer.
        self.short = Path(tempfile.mkdtemp())
        self.root, self.socket = tmp_path / "local", self.short / "run" / "engine.sock"
        (tmp_path / "settings").mkdir()
        self.start_line = [
            sys.executable, "-c",
            "import os, runpy, sys\n"
            f"sys.path.insert(0, {str(ASSETS)!r})\n"
            "from chronicle import api, configstate\n"
            "api._PEER_AUTHORIZER = lambda pid, uid, action: True\n"
            "api._GROUP_RESOLVER = lambda name: os.getgid()\n"
            f"configstate.DEFAULT_CONFIG_PATHS = ({str(tmp_path / 'settings')!r},)\n"
            "del sys.argv[0]\n"
            "runpy.run_path(sys.argv[0], run_name='__main__')\n",
            str(ASSETS / "chronicled"), "--local-root", str(self.root), "--socket", str(self.socket),
            "--config", str(tmp_path / "none.conf")]
        self.start()

    def start(self):
        self.process = subprocess.Popen(self.start_line, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, start_new_session=True)
        self.until(lambda: self.reached())

    def reached(self):
        with socket.socket(socket.AF_UNIX) as probe:
            return probe.connect_ex(str(self.socket)) == 0

    def until(self, there):
        end = time.monotonic() + 60
        while not there():
            assert time.monotonic() < end, "waited a minute for nothing"
            assert self.process.poll() is None, self.process.stdout.read()
            time.sleep(0.005)

    def stop(self, how):
        self.process.send_signal(how)
        said, _ = self.process.communicate(timeout=60)
        return said

    def in_the_store(self):
        """Every file of a version, finished or not, by its place."""
        return sorted(str(p.relative_to(self.root)) for part in ("cas", "versions")
                      for p in (self.root / part).rglob("*") if p.is_file())


@pytest.fixture
def program(tmp_path):
    made = Program(tmp_path)
    yield made
    if made.process.poll() is None:
        made.stop(signal.SIGKILL)
    shutil.rmtree(made.short)


@pytest.mark.parametrize("how", [signal.SIGTERM, signal.SIGKILL])
def test_an_engine_stopped_in_the_middle_leaves_nothing_and_takes_the_next(program, tmp_path, how):
    """Its own update restarts it (SIGTERM); a crash or a power cut ends it."""
    tree = tmp_path / "package"
    tree.mkdir()
    files = [str(tree / f"{n:05d}") for n in range(6000)]
    write(files, "BEFORE")
    with socket.socket(socket.AF_UNIX) as caller:
        caller.connect(str(program.socket))
        caller.sendall(json.dumps({"verb": "capture", "args": {
            "layer": "restore-point", "scope": footprint(files), "sync": True}}).encode() + b"\n")
        program.until(lambda: len(program.in_the_store()) >= 200)
        program.stop(how)
        assert caller.recv(100) == b"", "no answer said that it was saved"
    left = program.in_the_store()
    assert len(left) >= 200 and not [name for name in left if name.endswith(".json")]

    program.start()
    program.until(lambda: program.in_the_store() == [])
    answer = api.Client(program.socket).call("capture", layer="restore-point", scope=footprint(files[:50]))
    assert answer["ok"], answer
    checked = api.Client(program.socket).call("verify", layer="restore-point",
                                              version_id=answer["result"]["version_id"])
    assert checked["result"]["ok"] and len(program.in_the_store()) == 51
    assert "A version was cut off before it was finished" in program.stop(signal.SIGTERM)


def left_behind(eng):
    """What a cut leaves: files no version names, one of them half made, and a
    list of files that never got its name."""
    orphan = eng.local_store.put_bytes(b"of no version")
    (eng.local_store.blob_path(orphan).parent / ".tmp-abc_12de").write_bytes(b"of no ver")
    half = paths.versions_dir(eng.local_root, paths.LAYER_RESTORE_POINT) / ".tmp-list"
    half.write_text('{"entries": [')
    return [eng.local_store.blob_path(orphan), eng.local_store.blob_path(orphan).parent / ".tmp-abc_12de", half]


@pytest.mark.parametrize("noted", [True, None])
def test_the_next_version_clears_up_behind_one_that_was_cut_off(machine, noted):
    """`noted` None: the engine before this release kept no note of it."""
    kept = machine.capture(paths.LAYER_RESTORE_POINT, scope=footprint(machine.files[:3]))["version_id"]
    left = left_behind(machine)
    state = json.loads(paths.state_path(machine.local_root).read_text())
    assert state.pop("unfinished") is False
    if noted:
        state["unfinished"] = noted
    paths.state_path(machine.local_root).write_text(json.dumps(state))

    machine.capture(paths.LAYER_CONFIG_STATE, scope=machine.files[5:7])
    assert not [path for path in left if path.exists()]
    assert machine.verify(paths.LAYER_RESTORE_POINT, kept)["ok"] and machine.scrub()["clean"]
    assert noted_unfinished(machine) is False


def test_an_engine_that_cleared_up_as_it_started_has_nothing_left_to_look_for(machine):
    left = left_behind(machine)
    machine.remove_unfinished()
    assert not [path for path in left if path.exists()] and noted_unfinished(machine) is False


def test_nothing_is_looked_for_behind_a_version_that_was_finished(machine, monkeypatch):
    machine.capture(paths.LAYER_RESTORE_POINT, scope=footprint(machine.files))
    monkeypatch.setattr(machine, "_gc", lambda *_: pytest.fail("the whole store is read for nothing"))
    machine.capture(paths.LAYER_RESTORE_POINT, scope=footprint(machine.files))


def test_what_can_not_be_told_from_an_older_version_is_left_and_told(machine, caplog):
    """A damaged list of files may name them, so nothing is removed."""
    made = machine.capture(paths.LAYER_RESTORE_POINT, scope=footprint(machine.files[:3]))["version_id"]
    listed = paths.versions_dir(machine.local_root, paths.LAYER_RESTORE_POINT) / f"{made}.json"
    listed.write_text("{")
    left = left_behind(machine)[0]
    machine.state["unfinished"] = True
    machine._save_state()
    second = machine.capture(paths.LAYER_RESTORE_POINT, scope=footprint(machine.files[3:6]))["version_id"]
    assert left.exists() and machine.verify(paths.LAYER_RESTORE_POINT, second)["ok"]
    assert "could not be removed" in caplog.text
