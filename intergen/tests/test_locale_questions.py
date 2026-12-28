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
