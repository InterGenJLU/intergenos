"""Program names come from the whole question, never from a nearest neighbour."""

from types import SimpleNamespace

import pytest

from intergen.class_routes import packages


class _Record:
    def installed(self, name):
        if name in ("firefox", "thunderbird", "libreoffice"):
            return {"name": name, "version": "10.3", "release": 2,
                    "install_date": "2025-12-02T12:00:00+00:00"}

    def index_entry(self, name):
        return None


def _answer(text):
    router = SimpleNamespace(_pkm_record=_Record(), _direct_answer_result=lambda q, t, *a, **kw: t)
    return packages.answer(router, SimpleNamespace(user_input=text, t0=0), text)


@pytest.mark.parametrize(("question", "name"), (
    ("what firefox is this", "firefox"),
    ("which libreoffice do i have", "libreoffice"),
    ("what libreoffice is installed", "libreoffice"),
    ("which thunderbird is this", "thunderbird"),
))
def test_named_build(question, name):
    told = _answer(question)
    assert told and name in told.lower() and "10.3-2" in told


@pytest.mark.parametrize("name", ("firefox", "thunderbird", "libreoffice"))
def test_get_in_the_past_asks_for_the_record(name):
    assert "2025-12-02" in _answer(f"when did i get {name}")


@pytest.mark.parametrize("question", (
    "what firefox is this on my phone", "which browser do i have",
    "which libreoffice should i get", "when did i get a message",
    "when did i get home", "when did i get this computer", "when did i get firefox on my server",
    "when did i get a firefox update", "how do i get firefox",
))
def test_the_name_and_the_rest_both_matter(question):
    assert _answer(question) is None
