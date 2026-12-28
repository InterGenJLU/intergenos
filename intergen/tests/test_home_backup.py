"""Exercise the whole question and the local evidence behind each answer."""

from datetime import datetime, timedelta
import json
from pathlib import Path
import socket
from threading import Thread
from types import SimpleNamespace

import pytest

from intergen.class_routes import this_system


class _Router:
    def _direct_answer_result(self, _typed, text, *_names, **_fields):
        return text


def _tell(route, question):
    return route.answer(_Router(), SimpleNamespace(user_input=question, t0=0.0), question)


@pytest.mark.parametrize("question", (
    "when was my last backup",
    "is my last backup from today",
    "when did chronicle last back up my files",
    "did i back up today",
    "what time was the last backup",
))
def test_backup_questions(monkeypatch, tmp_path, question):
    monkeypatch.setattr(this_system, "_ROOT", tmp_path)
    answer = _tell(this_system, question)
    assert answer and "Chronicle" in answer and "couldn't read" in answer


@pytest.mark.parametrize("question", (
    "how do i make a backup",
    "when was my last firefox backup",
    "back up my files now",
    "when was the last backup on my server",
    "is my last backup complete",
))
def test_other_backup_questions_stay_out(question):
    assert _tell(this_system, question) is None


def _status(monkeypatch, tmp_path, result):
    """Stand in for Chronicle on a private socket and check exactly what it got."""
    monkeypatch.chdir(tmp_path)
    root = Path(".")
    here = root / "run/chronicle/engine.sock"
    here.parent.mkdir(parents=True)
    monkeypatch.setattr(this_system, "_ROOT", root)
    received = []
    with socket.socket(socket.AF_UNIX) as server:
        server.settimeout(0.5)
        server.bind(str(here))
        server.listen(1)

        def serve():
            try:
                connection, _ = server.accept()
            except TimeoutError:
                return
            with connection as peer:
                peer.settimeout(2)
                received.append(json.loads(peer.recv(2048)))
                peer.sendall(result + b"\n")

        thread = Thread(target=serve)
        thread.start()
        try:
            answer = _tell(this_system, "is my last backup from today")
        finally:
            thread.join(3)
        assert received == [{"verb": "status", "args": {}}]
        return answer


def _reply(**fields):
    status = {"target": {"class": "directory"}, "target_present": True,
              "last_capture": {}, "newest_unreadable": {}, **fields}
    return json.dumps({"ok": True, "result": status}).encode()


@pytest.mark.parametrize(("days", "note", "expected"), (
    (0, {}, "today"),
    (1, {"target_present": False, "target_absent": "gone"}, "disconnected"),
    (2, {"backup_failures": {"user-data": {"error": "private"}}}, "failed"),
    (3, {"newest_unreadable": {"user-data": {"unreadable": 2}}}, "incomplete"),
))
def test_home_backup_uses_its_own_local_date(monkeypatch, tmp_path, days, note, expected):
    now = datetime.now().replace(microsecond=0)
    when = now - timedelta(days=days)
    captures = {"user-data": int(when.timestamp()), "config-state": int(now.timestamp())}
    answer = _status(monkeypatch, tmp_path, _reply(last_capture=captures, **note))
    assert expected in answer and when.strftime("%Y-%m-%d") in answer
    assert ("today" in answer) == (days == 0)
    assert "private" not in answer


@pytest.mark.parametrize(("reply", "expected"), (
    (_reply(target=None, target_present=False), "no backup drive"),
    (_reply(last_capture={"restore-point": 1234}), "no home"),
    (_reply(target_present=False, target_absent="gone"), "disconnected"),
    (_reply(target_present=False, target_refused="unusable"), "check"),
    (_reply(last_capture={"user-data": True}), "couldn't read"),
    (_reply(last_capture={"user-data": 10**20}), "couldn't read"),
    (_reply(last_capture={"user-data": "unknown"}), "couldn't read"),
    (_reply(last_capture=None), "couldn't read"),
    (b'{"ok": false}', "couldn't read"),
    (b'{"ok": true, "result": {}}', "couldn't read"),
    (b"partial", "couldn't read"),
))
def test_no_claim_from_other_or_unreadable_backups(monkeypatch, tmp_path, reply, expected):
    assert expected in _status(monkeypatch, tmp_path, reply)


def test_no_contact_when_tools_refused(monkeypatch):
    monkeypatch.setattr(_Router, "_turn_forbids_tools", True, raising=False)
    assert "ran nothing" in _tell(this_system, "when was my last backup")
