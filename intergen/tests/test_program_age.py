"""Exercise the whole question and the local evidence behind each answer."""

from types import SimpleNamespace

import pytest

from intergen.class_routes import packages
from intergen.package_questions import RecordUnreadable


class _Record:
    def installed(self, name):
        if name in ("firefox", "vlc"):
            return {"name": name, "version": "140", "release": 2,
                    "install_date": "2025-12-18T12:30:00+00:00"}

    def index_entry(self, name):
        return None


class _Router:
    _pkm_record = _Record()

    def _direct_answer_result(self, _typed, text, *_names, **_fields):
        return text


def _tell(route, question):
    return route.answer(_Router(), SimpleNamespace(user_input=question, t0=0.0), question)


@pytest.mark.parametrize("question", (
    "how old is my firefox", "what day was firefox installed", "when did i install firefox",
    "how old is this firefox installation", "when was firefox put on this computer",
))
def test_age_is_the_day_this_build_was_installed(question):
    answer = _tell(packages, question)
    assert answer and "140-2" in answer and "2025-12-18" in answer


@pytest.mark.parametrize("question", ("is vlc on here", "is vlc on this machine", "is vlc here"))
def test_installed_locally(question):
    answer = _tell(packages, question)
    assert answer and "vlc" in answer.lower() and "installed" in answer


@pytest.mark.parametrize("date", (None, "", "not a date", "2025-02-30", "2999-01-01T01:00:00+00:00"))
def test_bad_install_date_keeps_the_version(monkeypatch, date):
    monkeypatch.setattr(_Record, "installed", lambda self, name: {
        "version": "140", "release": 3, "install_date": date})
    text = _tell(packages, "how old is my firefox")
    assert "140-3" in text and "couldn't read" in text and "pkm info" in text


def test_missing_and_unreadable_record(monkeypatch):
    monkeypatch.setattr(_Record, "installed", lambda self, name: None)
    assert "no installed" in _tell(packages, "how old is my firefox")

    def error(self, name):
        raise RecordUnreadable("unavailable")

    monkeypatch.setattr(_Record, "installed", error)
    assert "couldn't read" in _tell(packages, "is vlc on here")


@pytest.mark.parametrize("question", (
    "when did i install a firefox extension", "how old is firefox as a project",
    "how do i install firefox", "is vlc on my phone", "is vlc on the web",
    "when was firefox installed on my other pc", "when did i install firefox and how do i update it",
))
def test_history_does_not_request_installation(question):
    assert _tell(packages, question) is None

@pytest.mark.parametrize(("question", "verb"), (
    ("when did i remove gimp", "remove"), ("when was gimp removed", "remove"),
    ("when did i last update gimp", "upgrade"), ("when was gimp updated", "upgrade"),
    ("when did i install gimp", "install"), ("when was gimp installed", "install"),
))
def test_package_history_uses_the_last_success_of_the_right_kind(monkeypatch, question, verb):
    def history(self, name):
        assert name == "gimp"
        return [
            {"timestamp": "2026-02-01T12:00:00+00:00", "operation": verb, "success": 0, "package_name": name},
            {"timestamp": "2026-01-20T12:00:00+00:00", "operation": "other", "success": 1, "package_name": name},
            {"timestamp": "2026-01-03T12:00:00+00:00", "operation": verb, "success": 1, "package_name": name},
        ]

    monkeypatch.setattr(_Record, "history", history, raising=False)
    answer = _tell(packages, question)
    assert answer and "2026-01-03" in answer and "gimp" in answer


@pytest.mark.parametrize("question", ("when did i remove vlc", "when did i update vlc", "when was gimp installed"))
def test_missing_history_is_not_a_request_to_act(monkeypatch, question):
    monkeypatch.setattr(_Record, "history", lambda self, name: [], raising=False)
    assert "no successful" in _tell(packages, question)
    monkeypatch.setattr(_Router, "_turn_forbids_tools", True, raising=False)
    assert "ran nothing" in _tell(packages, question)


@pytest.mark.parametrize("question", ("how long have i had vlc", "how long have i had firefox installed here"))
def test_the_alternate_age_frame_keeps_its_program(question):
    answer = _tell(packages, question)
    assert answer and "2025-12-18" in answer and ("vlc" if "vlc" in question else "firefox") in answer
