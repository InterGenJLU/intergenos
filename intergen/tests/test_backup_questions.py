"""Exercise the whole question and the local evidence behind each answer."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from intergen.class_routes import this_system
from intergen.readings import backup


class _Router:
    def _direct_answer_result(self, _typed, text, *_names, **_fields):
        return text


def _tell(route, question):
    return route.answer(_Router(), SimpleNamespace(user_input=question, t0=0.0), question)


@pytest.mark.parametrize("question", (
    "When was the last time I backed up my files?", "Have I backed up recently?",
    "is my stuff backed up", "do i have a backup", "how old is my last backup",
    "was there a backup last night", "did the backup run", "did my backup run today",
    "when did i last back up my documents", "when did chronicle last run a backup",
    "is there a recent backup", "was there a backup yesterday", "have i made a backup recently",
    "is my data backed up", "did this laptop back up my home folder today",
))
def test_home_history(monkeypatch, question):
    when = datetime.now() - timedelta(days=2)
    monkeypatch.setattr(backup, "_status", lambda root: {
        "target": {"class": "directory"}, "target_present": True, "newest_unreadable": {},
        "last_capture": {"user-data": int(when.timestamp()), "restore-point": 42}})
    answer = _tell(this_system, question)
    assert answer and when.strftime("%Y-%m-%d") in answer and "home backup" in answer
    assert "all your files" not in answer


@pytest.mark.parametrize("question", (
    "when was the last restore point made", "is there a restore point",
    "how old is my last restore point", "when did i last make a restore point",
))
@pytest.mark.parametrize("stamp", (None, 0, 1700000000))
def test_restore_points_are_local_even_without_a_backup_drive(monkeypatch, question, stamp):
    captures = {"user-data": 1234}
    if stamp is not None:
        captures["restore-point"] = stamp
    monkeypatch.setattr(backup, "_status", lambda root: {
        "target": None, "target_present": False, "last_capture": captures, "newest_unreadable": {}})
    answer = _tell(this_system, question)
    expected = "no restore point" if stamp is None else "2023-" if stamp else "couldn't read"
    assert answer and expected in answer and "1970" not in answer


@pytest.mark.parametrize("question", (
    "how do i back up my stuff", "did the backup run on my phone", "was there a firefox backup",
    "is my stuff backed up to the cloud", "was my backup verified", "how old is my backup drive",
    "when did i last back up my mail", "do i have a backup and can you restore it",
))
def test_history_does_not_tell_other_stories(question):
    assert _tell(this_system, question) is None


@pytest.mark.parametrize("machine", ("computer", "system", "desktop", "laptop", "pc", "machine", "notebook", "box"))
def test_a_home_capture_does_not_establish_whole_machine_protection(machine):
    assert _tell(this_system, f"is my {machine} backed up") is None
