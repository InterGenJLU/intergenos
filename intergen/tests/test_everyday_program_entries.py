# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""First-week program and file questions use the curated desktop answer."""

from pathlib import Path
import shutil

import pytest

from intergen.howto import HowtoCorpus
from intergen.tests.test_compound_howto_routing import router


CORPUS = Path(__file__).resolve().parents[1] / "data" / "howto"
QUESTIONS = (
    ("everyday-word-app", "is there an app like word?"),
    ("everyday-open-spreadsheet", "how do I open an excel file?"),
    ("everyday-edit-pdf", "how do I edit a pdf?"),
    ("everyday-set-up-email", "how do I set up my email?"),
    ("everyday-calendar", "where is my calendar?"),
    ("everyday-import-phone-photos", "how do I import photos from my phone?"),
    ("everyday-phone-not-shown", "my phone doesn't show up when I plug it in"),
    ("everyday-eject-usb", "how do I eject a usb stick?"),
    ("everyday-move-to-usb", "how do I move a file to a usb stick?"),
    ("everyday-share-folder", "how do I share a folder with another computer?"),
    ("everyday-scan-document", "how do I scan a document?"),
    ("everyday-clear-history", "how do I clear my browser history?"),
    ("everyday-encrypt-folder", "how do I encrypt a folder?"),
)

def _four_wordings(question):
    stem = question.removeprefix("how do I ").rstrip("?")
    return (f"How can I {stem}?", f"How should I {stem}?",
            f"How do I {stem} on this computer?", f"How do I {stem} here?")


VARIANTS = {
    entry_id: _four_wordings(question)
    for entry_id, question in QUESTIONS if question.startswith("how do I ")
}
VARIANTS.update({
    "everyday-word-app": (
        "Is there a program like Word?", "Do you have an app like Word?",
        "What app is like Word here?", "Which installed app works like Word?"),
    "everyday-calendar": (
        "How can I open the calendar app?", "How should I open the calendar app?",
        "How do I open Calendar on this computer?",
        "How do I open the Calendar app here?"),
    "everyday-phone-not-shown": (
        "My phone doesn't show up when I plug it into USB",
        "Why doesn't my phone show up when I plug it in?",
        "My phone doesn't show up when I plug it in via USB",
        "My phone doesn't show up in Files when plugged in"),
})
assert len(VARIANTS) == 13

TWINS = (
    "how do I lock my screen", "how do I open a root shell",
    "how do I format a usb stick", "is firefox installed",
    "turn off bluetooth", "open thunderbird",
    "how do I empty the trash", "how do I unzip a file",
    "how do I zip a folder", "how do I copy a file",
    "how do I rename a file", "how do I delete a file",
    "how do I list files", "how do I search files",
    "how do I install firefox", "how do I create a file",
    "how do I open the terminal", "how do I set up wifi",
    "how do I check for updates", "how do I view disk space",
    "how do I change screen resolution", "how do I take a screenshot",
    "how do I read a PDF", "how do I create a spreadsheet",
    "how do I connect to a shared folder", "how do I open Firefox",
)


@pytest.mark.parametrize("entry_id, question", QUESTIONS)
def test_question_finds_its_curated_entry(entry_id, question):
    corpus = HowtoCorpus(embedder=None, data_dir=CORPUS)
    entry, _ = corpus.retrieve(question)
    assert entry is not None and entry.id == entry_id, (question, entry)


@pytest.mark.parametrize("entry_id, question", [
    row for row in QUESTIONS if row[0] != "everyday-word-app"
])
def test_router_serves_the_entry_without_a_model(router, entry_id, question):
    expected = next((entry for entry in router._howto._entries
                     if entry.id == entry_id), None)
    assert expected is not None, entry_id
    result = router.route(question)
    assert not result.used_llm, (question, result)
    assert expected.answer in result.text, (question, result)


@pytest.mark.parametrize("entry_id", VARIANTS)
def test_four_unlisted_wordings_retrieve_the_same_entry(entry_id):
    corpus = HowtoCorpus(embedder=None, data_dir=CORPUS)
    expected = next(entry for entry in corpus._entries if entry.id == entry_id)
    assert len(VARIANTS[entry_id]) == 4
    for question in VARIANTS[entry_id]:
        assert question.casefold() not in {t.casefold() for t in expected.triggers}
        found, _ = corpus.retrieve(question)
        assert found is not None and found.id == entry_id, (question, found)


@pytest.mark.parametrize("entry_id, question", [
    (entry_id, question) for entry_id, wordings in VARIANTS.items()
    for question in wordings if entry_id != "everyday-word-app"
])
def test_four_unlisted_wordings_reach_the_router_entry(router, entry_id, question):
    expected = next(entry for entry in router._howto._entries if entry.id == entry_id)
    try:
        result = router.route(question)
    except AssertionError as exc:
        raise AssertionError((question, str(exc))) from exc
    assert not result.used_llm and expected.answer in result.text, (question, result)


@pytest.mark.parametrize("question", TWINS)
def test_prior_keyword_answer_is_unchanged(tmp_path, question):
    assert len(TWINS) == 26
    for path in CORPUS.glob("*.json"):
        if path.name != "everyday-programs.json":
            shutil.copy2(path, tmp_path / path.name)
    before = HowtoCorpus(embedder=None, data_dir=tmp_path)
    after = HowtoCorpus(embedder=None, data_dir=CORPUS)
    old, _ = before.retrieve(question, strong=True)
    new, _ = after.retrieve(question, strong=True)
    assert ((new.id, new.answer) if new else None) == (
        (old.id, old.answer) if old else None), question
