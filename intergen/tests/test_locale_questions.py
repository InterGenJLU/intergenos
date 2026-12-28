"""Exercise the whole question and the local evidence behind each answer."""

from types import SimpleNamespace

import pytest

from intergen.class_routes import this_system


class _Router:
    def _direct_answer_result(self, _typed, text, *_names, **_fields):
        return text


def _tell(route, question):
    return route.answer(_Router(), SimpleNamespace(user_input=question, t0=0.0), question)


@pytest.mark.parametrize("question", (
    "what language is my system in", "is my system in english", "what's my locale",
    "which language is this pc in", "what is the system locale", "what locale is my computer set to",
    "is my laptop in french", "which language does this machine use",
))
def test_read_the_configured_locale(tmp_path, monkeypatch, question):
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc/locale.conf").write_text("LANG=en_GB.UTF-8\n")
    monkeypatch.setattr(this_system, "_ROOT", tmp_path)
    answer = _tell(this_system, question)
    assert answer and "en_GB" in answer and "fr_FR" not in answer


@pytest.mark.parametrize("question", (
    "how can i change my locale", "is my system in danger", "is firefox in english",
    "what language is my keyboard in", "is my computer in sleep mode", "what's my locale on the server",
))
def test_only_the_language_of_this_system(question):
    assert _tell(this_system, question) is None


@pytest.mark.parametrize("question", (
    "what is language", "what is locale", "what is the language",
    "what is a locale", "what language is this book in", "what is the locale on my phone",
))
def test_general_language_questions_have_no_local_subject(question):
    assert _tell(this_system, question) is None


def _settings(tmp_path, monkeypatch, session, system="en_US.UTF-8"):
    (tmp_path / "proc/self").mkdir(parents=True)
    (tmp_path / "proc/self/environ").write_bytes(session)
    if system:
        (tmp_path / "etc").mkdir()
        (tmp_path / "etc/locale.conf").write_text(f"LANG={system}\n")
    monkeypatch.setattr(this_system, "_ROOT", tmp_path)


@pytest.mark.parametrize("question", (
    "what's my locale", "which locale am i using", "the locale in use",
    "what is the locale in use", "what is my current locale", "what locale is in use",
))
def test_session_and_default_are_told_apart(tmp_path, monkeypatch, question):
    _settings(tmp_path, monkeypatch, b"LANG=de_DE.UTF-8\0LC_TIME=fr_FR\0LC_MESSAGES=it_IT\0OTHER=omit\0")
    answer = _tell(this_system, question)
    assert answer and "LANG=de_DE.UTF-8" in answer and "LC_TIME=fr_FR" in answer
    assert "LC_MESSAGES=it_IT" in answer and "en_US.UTF-8" in answer and "omit" not in answer


def test_system_locale_alone(tmp_path, monkeypatch):
    _settings(tmp_path, monkeypatch, b"LANG=fr_FR\0LC_ALL=C\0")
    answer = _tell(this_system, "what's my system locale")
    assert "en_US" in answer and "fr_FR" not in answer and "LC_ALL" not in answer


def test_matching_session_and_missing_default(tmp_path, monkeypatch):
    _settings(tmp_path, monkeypatch, b"LANG=en_US.UTF-8\0")
    answer = _tell(this_system, "what is my locale")
    assert "LANG=en_US.UTF-8" in answer and answer.count("en_US") == 1
    (tmp_path / "etc/locale.conf").unlink()
    (tmp_path / "proc/self/environ").write_bytes(b"LC_ALL=C.UTF-8\0LC_OTHER=omit\0")
    answer = _tell(this_system, "my locale")
    assert "LC_ALL=C.UTF-8" in answer and "omit" not in answer and "couldn't read" in answer


@pytest.mark.parametrize("session", (b"", b"LANG=/omit\0", b"LANG=fr\0LANG=de\0", b"LC_TIME=omit\n"))
def test_session_unreadable_is_never_replaced_by_default(tmp_path, monkeypatch, session):
    _settings(tmp_path, monkeypatch, session)
    answer = _tell(this_system, "which locale am i using")
    assert "couldn't read" in answer and "en_US" in answer and "omit" not in answer
    monkeypatch.setattr(_Router, "_turn_forbids_tools", True, raising=False)
    assert "ran nothing" in _tell(this_system, "what is my locale")
