"""Exercise the whole question and the local evidence behind each answer."""

from types import SimpleNamespace

import pytest

from intergen.class_routes import this_system


class _Router:
    def _direct_answer_result(self, _typed, text, *_names, **_fields):
        return text


def _tell(route, question):
    return route.answer(_Router(), SimpleNamespace(user_input=question, t0=0.0), question)


def _locale(root, monkeypatch, system, session):
    (root / "etc").mkdir()
    (root / "etc/locale.conf").write_text(system)
    (root / "proc/self").mkdir(parents=True)
    (root / "proc/self/environ").write_bytes(session)
    catalog = root / "usr/share/iso-codes/json"
    catalog.mkdir(parents=True)
    (catalog / "iso_639-2.json").write_text(
        '{"639-2": [{"alpha_2": "en", "name": "English"}, {"alpha_2": "fr", "name": "French"}]}')
    monkeypatch.setattr(this_system, "_ROOT", root)


@pytest.mark.parametrize("question", (
    "what is my system language",
    "what language are my menus set to",
    "which language is this computer using",
    "what is my current language",
    "what language is my system set to",
))
def test_language_questions(monkeypatch, tmp_path, question):
    _locale(tmp_path, monkeypatch, 'LANG="en_US.UTF-8"\n', b"LANG=en_US.UTF-8\0")
    answer = _tell(this_system, question)
    assert answer and "English" in answer and "en_US" in answer


@pytest.mark.parametrize("question", (
    "how do i change my system language",
    "what language is firefox in",
    "what language is this file",
    "change my language to spanish",
    "what is my keyboard layout",
))
def test_other_language_questions_stay_out(question):
    assert _tell(this_system, question) is None


@pytest.mark.parametrize(("system", "session", "query", "expected"), (
    ("LANG=en_US.UTF-8\nLC_MESSAGES=fr_CA.UTF-8", b"LANG=en_GB", "my system language", "French"),
    ("LANG=en_US.UTF-8", b"LANG=en_US\0LC_MESSAGES=fr_CA", "my menu language", "French"),
    ("LANG=fr_CA", b"LC_ALL=en_US\0LC_MESSAGES=fr_CA", "my menu language", "English"),
    ("LANG=en_US", b"LANG=en_US\0LANGUAGE=fr:en", "my menu language", "French"),
    ("LANG=en_US", b"LANG=C\0LANGUAGE=fr", "my menu language", "C"),
    ("LANG=de_DE.UTF-8", b"", "my system language", "de_DE"),
    ("LANG=en_US", b"", "my menu language", "couldn't read"),
    ("LANG='unterminated", b"", "my system language", "couldn't read"),
    ("LANG=/untrusted", b"", "my system language", "couldn't read"),
    ("LANG=en_US", b"LANG=en\0LANG=fr", "my menu language", "couldn't read"),
))
def test_language_source_and_precedence(tmp_path, monkeypatch, system, session, query, expected):
    _locale(tmp_path, monkeypatch, system, session)
    answer = _tell(this_system, "what is " + query)
    assert expected in answer and "untrusted" not in answer
    if "couldn't read" in answer or "menu" in query:
        assert "Region & Language" in answer


def test_locale_code_survives_a_missing_catalog(tmp_path, monkeypatch):
    _locale(tmp_path, monkeypatch, "LANG=fr_FR", b"")
    (tmp_path / "usr/share/iso-codes/json/iso_639-2.json").unlink()
    assert "fr_FR" in _tell(this_system, "what is my system language")
    monkeypatch.setattr(_Router, "_turn_forbids_tools", True, raising=False)
    assert "ran nothing" in _tell(this_system, "what is my system language")
