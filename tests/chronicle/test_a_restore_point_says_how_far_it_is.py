# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Whoever waits for a restore point can be told how far it is.

A person who upgrades waits for it, and the package manager had nothing to show
them. A caller that asks is sent the number of files saved and the number in all,
ahead of the answer. A caller that does not ask gets the one line it always got,
so the package manager and the engine can be of different releases.
"""

import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest

from chronicle import api, engine, paths, restorepoint
from chronicle.config import Config

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets" / "intergenos-backup"
FILES = 12


@pytest.fixture(autouse=True)
def allowed(monkeypatch):
    """The test's own account asks; nobody is asked for a password."""
    monkeypatch.setattr(api, "_PEER_AUTHORIZER", lambda pid, uid, action: True)
    monkeypatch.setattr(api, "_GROUP_RESOLVER", lambda name: os.getgid())


@pytest.fixture
def machine(tmp_path):
    eng = engine.Engine(local_root=tmp_path / "local", config=Config())
    tree = tmp_path / "package"
    tree.mkdir()
    eng.files = [str(tree / f"{n:03d}") for n in range(FILES)]
    for name in eng.files:
        Path(name).write_text(f"{name}\n")
    eng.footprint = {"verb": "upgrade", "reason": "before the upgrade", "packages": ["example"],
                     "paths": eng.files, "db_path": eng.files[0]}
    return eng


@pytest.fixture
def every_file(monkeypatch):
    """No second has to go by between two lines."""
    monkeypatch.setattr(restorepoint.Waiting, "EVERY", 0.0)


def once_each(numbers):
    """The numbers without what stands still: a line in the middle of a file
    says the number of the one before it again."""
    numbers = list(numbers)
    assert numbers == sorted(numbers), "never a step back"
    return list(dict.fromkeys(numbers))


def lines_for(eng, **request):
    """Every line the engine sends one caller for one request."""
    ours, theirs = socket.socketpair()

    def serve():
        with theirs:
            api._handle_conn(eng, theirs)

    work = threading.Thread(target=serve)
    work.start()
    said = []
    with ours, ours.makefile("rb") as answer:
        with contextlib.suppress(BrokenPipeError):  # turned away in the middle of it
            ours.sendall(json.dumps({"verb": "capture", "args": {
                "layer": "restore-point", "scope": eng.footprint, "sync": True}, **request}).encode() + b"\n")
        with contextlib.suppress(ConnectionResetError):  # behind the answer, for the rest of it
            for line in answer:
                said.append(json.loads(line))
    work.join(60)
    return said


@pytest.fixture
def at_socket():
    """serve(answer): an engine that answers the next request by `answer(conn)`."""
    # A socket's name holds 107 bytes, and tmp_path alone can be longer.
    short = tempfile.mkdtemp()
    where = os.path.join(short, "engine.sock")
    listening = socket.socket(socket.AF_UNIX)
    listening.bind(where)
    listening.listen(1)
    threads = []

    def serve(answer):
        def one():
            try:
                conn, _ = listening.accept()
            except OSError:     # the test ended before it asked
                return
            with conn:
                answer(conn)
        threads.append(threading.Thread(target=one))
        threads[-1].start()
        return where

    yield serve
    listening.shutdown(socket.SHUT_RDWR)
    for thread in threads:
        thread.join(60)
    listening.close()
    shutil.rmtree(short)


# -- the line, for those who ask --------------------------------------------


def test_a_caller_that_asks_is_told_file_by_file_and_then_answered(machine, every_file):
    said = lines_for(machine, progress=True)
    assert said[-1]["ok"] and "progress" not in said[-1]
    assert {line["progress"]["total"] for line in said[:-1]} == {FILES}
    assert once_each(line["progress"]["done"] for line in said[:-1]) == list(range(FILES + 1))


@pytest.mark.parametrize("wish", [{}, {"progress": False}, {"progress": "yes"}])
def test_a_caller_that_does_not_ask_gets_its_one_line(machine, every_file, wish):
    [answer] = lines_for(machine, **wish)
    assert answer["ok"] and set(answer) == {"ok", "result"}


def test_no_request_can_bring_a_caller_of_its_own(machine):
    """`waiting` is the engine's word for the other end of the socket."""
    answer = api.dispatch(machine, {"verb": "capture", "args": {
        "layer": "restore-point", "scope": machine.footprint, "waiting": "anything"}})
    assert answer["ok"], answer


def test_never_more_than_two_lines_in_a_second_and_never_a_step_back():
    now, told = [100.0], []
    waiting = restorepoint.Waiting(lambda: True, lambda done, total: told.append((now[0], done, total)),
                                   clock=lambda: now[0])
    for done in range(5001):
        waiting.at(done, 5000)
        now[0] += 0.0013
    assert told[-1][1] == 5000, "the last one is said as soon as it is so"
    for _ in range(4000):   # the copy to a backup disk
        waiting.sign_of_life()
        now[0] += 0.0013
    times = [at for at, _, _ in told]
    assert all(third - first >= 1.0 for first, third in zip(times, times[2:]))
    assert max(b - a for a, b in zip(times, times[1:])) < 1.1, "and never longer without a sign"
    counts = [done for _, done, _ in told]
    assert counts == sorted(counts) and counts[-1] == 5000 and 0 < counts[0] < 5000


def test_a_restore_point_that_takes_no_second_says_nothing_on_the_way(machine):
    assert len(lines_for(machine, progress=True)) == 1


def test_one_large_file_is_no_silence(machine, every_file):
    Path(machine.files[5]).write_bytes(b"x" * (5 << 20))
    told = [line["progress"]["done"] for line in lines_for(machine, progress=True)[:-1]]
    assert told.count(5) > 10 and once_each(told) == list(range(FILES + 1))


def test_the_copy_to_a_backup_disk_is_no_silence(machine, every_file, tmp_path):
    (tmp_path / "backup").mkdir()
    machine.target_adopt(str(tmp_path / "backup"))
    told = [line["progress"]["done"] for line in lines_for(machine, progress=True)[:-1]]
    assert told.count(FILES) > FILES and once_each(told) == list(range(FILES + 1))


def test_a_caller_that_reads_nothing_holds_nothing_up():
    """Its lines are left out once they do not fit, and none is cut in half."""
    ours, theirs = socket.socketpair()
    theirs.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1)
    theirs.settimeout(5)
    teller = api._teller(theirs)
    for done in range(2000):
        teller(done, 2000)      # nobody reads: this has to come back
    theirs.close()
    with ours, ours.makefile("rb") as answer:
        said = [json.loads(line)["progress"]["done"] for line in answer]
    assert said == list(range(len(said))) and 0 < len(said) < 2000


# -- the list of a large upgrade --------------------------------------------


@pytest.mark.parametrize("uid, taken", [(0, True), (1000, False)])
def test_a_long_list_is_taken_from_the_administrator_alone(machine, monkeypatch, uid, taken):
    """The names of the kernel package's files alone are 7.9 million
    characters, and an upgrade hands over those of all its packages at once.
    Anybody else is held to a size, before it is known what they may do."""
    monkeypatch.setattr(api, "peer_credentials", lambda conn: (os.getpid(), uid))
    machine.footprint["reason"] = "x" * (24 << 20)
    [answer] = lines_for(machine)
    assert answer["ok"] is taken, answer.get("error")
    assert len(machine.list_versions(paths.LAYER_RESTORE_POINT)) == taken


# -- old and new, side by side ----------------------------------------------


def test_the_client_hears_the_lines_and_returns_the_answer(machine, every_file, at_socket):
    where = at_socket(lambda conn: api._handle_conn(machine, conn))
    told = []
    answer = api.Client(where).call("capture", told=lambda done, total: told.append((done, total)),
                                    layer="restore-point", scope=machine.footprint)
    assert answer["ok"] and once_each(told) == [(done, FILES) for done in range(FILES + 1)]
    at_socket(lambda conn: api._handle_conn(machine, conn))
    answer = api.Client(where).call("capture", layer="restore-point", scope=machine.footprint)
    assert answer["ok"], "one that does not listen does not ask"


def test_a_new_client_and_an_engine_that_does_not_know_the_wish(at_socket):
    def older(conn):
        request = json.loads(conn.makefile("rb").readline())
        assert request["verb"] == "capture" and "progress" not in request["args"]
        conn.sendall(b'{"ok": true, "result": {"version_id": "0000000001-abcdefabcdef"}}\n')

    answer = api.Client(at_socket(older)).call("capture", told=pytest.fail, layer="restore-point")
    assert answer["result"]["version_id"] == "0000000001-abcdefabcdef"


def test_an_engine_that_goes_away_in_between_is_no_answer(at_socket):
    def dying(conn):
        conn.makefile("rb").readline()
        conn.sendall(b'{"progress": {"done": 1, "total": 2}}\n{"progr')

    told = []
    with pytest.raises(ValueError):
        api.Client(at_socket(dying)).call("capture", told=lambda **line: told.append(line), layer="restore-point")
    assert told == [{"done": 1, "total": 2}]


# -- the helper the package manager runs ------------------------------------


def helper(tmp_path, socket_path, store):
    """The shipped helper, with the socket and the store of this test. It finds
    the engine's code of this tree and never the installed one's."""
    made = tmp_path / "chronicle-restore-point"
    made.write_text(
        f"#!{sys.executable} -B\n"
        "import runpy, sys\n"
        f"sys.path.insert(0, {str(ASSETS)!r})\n"
        "from chronicle import paths, restorepoint\n"
        f"paths.SOCKET_PATH, paths.LOCAL_ROOT = {str(socket_path)!r}, {str(store)!r}\n"
        "restorepoint.Waiting.EVERY = 0.0\n"
        f"runpy.run_path({str(ASSETS / 'chronicle-pretxn-handler')!r}, run_name='__main__')\n")
    made.chmod(0o755)
    return made


@pytest.mark.parametrize("engine_runs", [True, False])
def test_the_helper_writes_each_line_on_its_error_output(machine, every_file, at_socket, tmp_path, engine_runs):
    where = (at_socket(lambda conn: api._handle_conn(machine, conn)) if engine_runs
             else tmp_path / "nobody.sock")
    done = subprocess.run([helper(tmp_path, where, tmp_path / "local")], input=json.dumps(machine.footprint),
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    [made] = machine.list_versions(paths.LAYER_RESTORE_POINT)
    *told, last = done.stderr.splitlines()
    assert last == f"chronicle: restore point {made['version_id']} captured for upgrade"
    assert list(dict.fromkeys(told)) == [f"chronicle: progress {n} {FILES}" for n in range(FILES + 1)]
    assert done.stdout == ""


def test_the_package_manager_of_today_still_reads_the_name(machine, every_file, at_socket, tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from pkm import pretxn
    from pkm.database import PackageDB

    handlers = tmp_path / "handlers"
    handlers.mkdir()
    helper(tmp_path, at_socket(lambda conn: api._handle_conn(machine, conn)),
           tmp_path / "local").rename(handlers / "chronicle-restore-point")
    root = tmp_path / "root"
    (root / "usr/bin").mkdir(parents=True)
    (root / "usr/bin/widget").write_text("installed before\n")
    with PackageDB(root / "var/lib/igos/pkm.db", root=str(root)) as db:
        db.add_files(db.add_installed("widget", "1.0", release=3), ["usr/bin/widget"])
        result = pretxn.run_pre_transaction_hook(db, "upgrade", ["widget"], "upgrade widget", handler_dir=handlers)
    [made] = machine.list_versions(paths.LAYER_RESTORE_POINT)
    assert result.restore_points == (made["version_id"],) and not result.failures
