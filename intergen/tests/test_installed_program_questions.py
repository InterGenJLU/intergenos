"""Exercise the whole question and the local evidence behind each answer."""

from types import SimpleNamespace

import pytest

from intergen import package_questions
from intergen.class_routes import packages


class _Record:
    def installed(self, name):
        version = {"firefox": "140.2", "thunderbird": "140.1", "vlc": "3.0"}.get(name)
        if version:
            return {"name": name, "version": version, "release": 2}
        return None

    def index_entry(self, name):
        return None


class _Router:
    _pkm_record = _Record()

    def _direct_answer_result(self, _typed, text, *_names, **_fields):
        return text


def _tell(route, question):
    return route.answer(_Router(), SimpleNamespace(user_input=question, t0=0.0), question)


@pytest.mark.parametrize("question", (
    "which firefox do i have",
    "which version of firefox do i have",
    "what firefox version is installed",
    "which firefox is installed",
    "what version of firefox is on this computer",
))
def test_firefox_questions(question):
    answer = _tell(packages, question)
    assert answer and "firefox" in answer.lower() and "140.2" in answer


@pytest.mark.parametrize("question", (
    "how do i update firefox",
    "which firefox should i install",
    "which firefox do i have on my phone",
    "what is the newest firefox version",
    "which firefox extensions do i have",
))
def test_other_firefox_questions_stay_out(question):
    assert _tell(packages, question) is None


@pytest.mark.parametrize("question", (
    "check the version of the mail program",
    "what version of my mail app do i have",
    "what version of the email client is installed",
    "which version of thunderbird do i have",
    "what is the mail program version",
))
def test_mail_questions(question):
    answer = _tell(packages, question)
    assert answer and "thunderbird" in answer.lower() and "140.1" in answer


@pytest.mark.parametrize("question", (
    "how do i set up the mail program",
    "what version of the mail server is installed",
    "what mail program should i use",
    "check for updates to my mail program",
    "check the version of the mail program on my phone",
))
def test_other_mail_questions_stay_out(question):
    assert _tell(packages, question) is None


@pytest.mark.parametrize("question", (
    "is vlc installed on this box",
    "is vlc installed on my box",
    "do i have vlc on this box",
    "check if vlc is installed on this box",
    "is vlc already installed on the box",
))
def test_box_questions(question):
    answer = _tell(packages, question)
    assert answer and "vlc" in answer.lower() and "is installed" in answer


@pytest.mark.parametrize("question", (
    "how do i install vlc on this box",
    "is vlc installed on another box",
    "install vlc on this box",
    "is vlc installed on my phone",
    "is vlc installed on this box and up to date",
))
def test_other_box_questions_stay_out(question):
    assert _tell(packages, question) is None


@pytest.mark.parametrize(("question", "package"), (
    ("which firefox do i have", "firefox"),
    ("check the version of the mail program", "thunderbird"),
    ("is vlc installed on this box", "vlc"),
))
def test_absent_and_unreadable_are_different(monkeypatch, question, package):
    def unreadable(self, name):
        raise package_questions.RecordUnreadable("unreadable")

    monkeypatch.setattr(_Record, "installed", lambda self, name: None)
    absent = _tell(packages, question)
    assert package in absent.lower() and "no installed" in absent
    monkeypatch.setattr(_Record, "installed", unreadable)
    unavailable = _tell(packages, question)
    assert "couldn't read" in unavailable and "pkm info " + package in unavailable
    monkeypatch.setattr(_Router, "_turn_forbids_tools", True, raising=False)
    assert "ran nothing" in _tell(packages, question)


def test_report_the_payload_build_when_present(monkeypatch):
    monkeypatch.setattr(_Record, "installed", lambda self, name: {
        "name": name, "version": "1.0", "payload_version": "140esr"})
    assert "140esr" in _tell(packages, "which firefox do i have")
