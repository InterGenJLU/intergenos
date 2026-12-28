"""Only a live, stronger reading of the named subject can displace an ordinary reply."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from intergen import howto
from intergen.class_routes import asked


def _manual(tmp_path, embedder, trigger="how do i back up my folder"):
    (tmp_path / "guide.json").write_text(json.dumps([{
        "id": "local-guide", "answer": "Guide", "triggers": [trigger]}]))
    return howto.HowtoCorpus(data_dir=tmp_path, embedder=embedder)


def _lookup(manual, question):
    from intergen import reading_questions
    return reading_questions.match(manual, question)


_QUERY = "when was my backup last made"


def _embedder(score, guide=0.1):
    def embed(texts):
        def vector(text):
            value = (1.0 if text == _QUERY else guide if text.startswith("how do i") else
                     score if "backup" in text or "back up" in text else 0.0)
            return [value, (1 - value * value) ** 0.5]
        return [vector(t) for t in texts]
    return embed


@pytest.mark.parametrize(("score", "guide", "wins"), (
    (0.90, 0.83, True), (0.81, 0.10, False), (0.83, 0.92, False), (0.95, 0.95, False),
))
def test_same_vector_strong_threshold_and_manual_priority(tmp_path, score, guide, wins):
    manual = _manual(tmp_path, _embedder(score, guide))
    result = _lookup(manual, _QUERY)
    if wins:
        assert result == "home-backup"
    else:
        assert result is None


def test_no_vectors_means_no_reading_even_for_a_listed_phrase(tmp_path):
    assert _lookup(_manual(tmp_path, None), "when did my backup last run") is None


def test_missing_query_vector_never_uses_keyword_or_listed_match(tmp_path):
    def embed(texts):
        if texts == ["when did my backup last run"]:
            return None
        return _embedder(1.0)(texts)
    assert _lookup(_manual(tmp_path, embed), "when did my backup last run") is None


def test_the_book_keeps_all_its_listed_questions(tmp_path):
    assert _lookup(_manual(tmp_path, _embedder(1.0), trigger=_QUERY), _QUERY) is None


def test_one_query_vector_and_one_index_per_manual(tmp_path):
    calls = []
    def embed(texts):
        calls.append(tuple(texts))
        return _embedder(0.93)(texts)

    manual = _manual(tmp_path, embed)
    assert _lookup(manual, _QUERY) == "home-backup"
    first = len(calls)
    assert _lookup(manual, _QUERY) == "home-backup"
    assert len(calls) == first + 1 and calls.count((_QUERY,)) == 2


@pytest.mark.parametrize("text", (
    "how do i check my last backup", "make a backup now", "delete the latest backup",
    "when was my other pc backed up", "is the server's backup recent", "when did bob last back up",
    "when was my backup made and is my drive full", "my backup is broken", "is my backup encrypted",
    "show me how to make a guest account", "remove the guest account", "which users are logged in",
    "what groups is my friend in", "is my phone encrypted", "is the usb drive encrypted",
    "do i need administrator rights to install software", "can alex use sudo",
    "is my microphone muted", "what is the language of my keyboard", "restart this pc",
    "when was my other computer shut down", "how do i restart the system", "why did this machine reboot",
))
def test_similarity_cannot_override_scope(tmp_path, text):
    assert _lookup(_manual(tmp_path, lambda items: [[1.0, 0.0] for _ in items]), text) is None


def test_data_names_only_existing_routes_and_has_no_actions():
    from intergen import reading_questions as rq
    rows = json.loads(rq.DATA.read_text())["readings"]
    assert len(rows) == len(rq.ROUTES) == len({r["id"] for r in rows})
    unmatched = []
    for row in rows:
        assert row["id"] in rq.ROUTES and row["must"] and row["exclude"]
        assert 8 <= len(set(row["triggers"])) == len(row["triggers"]) <= 10
        assert "action" not in row
        for text in row["triggers"]:
            if row["id"] not in rq.candidates(text):
                unmatched.append((row["id"], text))
    assert not unmatched, unmatched


def test_reading_reuses_a_fixed_local_route(tmp_path):
    from intergen import reading_questions as rq
    got = []
    obj = SimpleNamespace(_howto=_manual(tmp_path, _embedder(0.91)),
                          _class_route=lambda route, turn, text: got.append((route, text)) or "from reader")
    turn = SimpleNamespace(original_input=_QUERY)
    assert rq.answer(obj, turn, _QUERY) == "from reader"
    assert got == [("this_system", "when was my last backup")]
    obj._turn_forbids_tools = True
    assert rq.answer(obj, turn, _QUERY) is None and len(got) == 1


@pytest.mark.parametrize(("name", "where"), (
    ("home-backup", "Chronicle"), ("restore-point", "Chronicle"),
    ("microphone", "Sound"), ("internal-microphone", "Sound"), ("external-microphone", "Sound"),
    ("local-users", "Users"), ("other-users", "Users"), ("user-count", "Users"),
    ("guest-account", "Users"), ("my-groups", "id"), ("administrator", "wheel"),
    ("system-language", "Language"), ("session-locale", "locale"), ("menu-language", "Language"),
    ("last-boot", "uptime"), ("last-shutdown", "last -x"), ("root-encryption", "lsblk"),
))
def test_winning_read_without_a_value_still_answers(monkeypatch, name, where):
    from intergen import reading_questions as rq
    monkeypatch.setattr(rq, "match", lambda book, text: name)
    monkeypatch.setattr(rq.disks, "encryption", lambda question: None)
    router = SimpleNamespace(
        _class_route=lambda *args: None,
        _direct_answer_result=lambda q, text, *args, **kwargs: text)
    turn = SimpleNamespace(user_input="a question", t0=0)
    answer = rq.answer(router, turn, turn.user_input)
    assert answer and "couldn't read" in answer and where in answer


def test_declining_a_reading_preserves_the_existing_path(monkeypatch):
    from intergen import reading_questions as rq
    monkeypatch.setattr(rq, "match", lambda book, text: None)
    assert rq.answer(SimpleNamespace(), SimpleNamespace(), "show a diagram") is None
