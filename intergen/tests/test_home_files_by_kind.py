# SPDX-License-Identifier: GPL-3.0-or-later
"""Home file searches read once, keep the location and show the newest ten."""
import os
import shlex
from itertools import product

import pytest

from intergen.tests.test_a_question_about_the_persons_files_is_answered_from_them import (
    _Router, _tell)
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, the_model_drafts


KINDS = (("pdf files", "PDF"), ("pictures", "JPG"), ("songs", "ogg"),
         ("videos", "mkv"), ("big files", "bin"))


@pytest.fixture
def tree(tmp_path, monkeypatch):
    home = tmp_path / "home folder"
    monkeypatch.setenv("HOME", str(home))
    for collection, suffix in KINDS:
        for number in range(12):
            path = home / "My stuff" / f"{number:02}.{suffix}"
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("wb") as output:
                if collection == "big files":
                    output.truncate(1024**3 + 1)
            os.utime(path, (100000 + number, 100000 + number))
        (home / f".hidden.{suffix}").touch()
    (home / ".local").mkdir()
    (home / ".local/missing.pdf").touch()
    return home


def check(text, suffix):
    assert text and "12 " in text and "10" in text and "newest" in text.lower(), text
    assert "hidden." not in text and "missing.pdf" not in text
    assert f"01.{suffix}" not in text
    positions = [text.index(f"~/My stuff/{i:02}.{suffix}") for i in range(11, 1, -1)]
    assert positions == sorted(positions), text
    if suffix == "bin":
        assert "1 GiB" in text


def test_plain_wordings_and_scoped_twins(tree):
    failures = []
    for opening, find, (kind, suffix), ending in product(
            ("", "Please ", "Can you ", "Could you "),
            ("find", "locate", "look for", "find all"),
            KINDS, ("", " please", "?")):
        request = f"{opening}{find} my {kind}{ending}"
        reader = _Router()
        answer = _tell(request, reader)
        if not answer or len(reader.ran) != 1 or "newest" not in answer.lower():
            failures.append((request, answer))
        else:
            check(answer, suffix)
            assert len(reader.ran) == 1 and shlex.split(reader.ran[0])[:3] == ["find", "-H", str(tree)]
        other = _Router()
        assert _tell(f"{opening}{find} my {kind} on my phone{ending}", other) is None
        assert not other.ran
    assert not failures, (len(failures), failures[:3])


@pytest.mark.parametrize("locked", [True, False])
def test_the_plain_question_reaches_the_reader_and_a_repeat_reads_again(tree, locked, monkeypatch):
    questions = [
        ("find my pdf files", "PDF"), ("show me my PDFs", "PDF"),
        ("Where are my PDF files?", "PDF"), ("can you locate my pictures?", "JPG"),
        ("find my pictures", "JPG"), ("list my photographs", "JPG"),
        ("find my songs", "ogg"), ("please find all my music files", "ogg"),
        ("find my videos", "mkv"), ("Show me my movies", "mkv"),
        ("find my big files", "bin"), ("look for my large files", "bin"),
    ]
    router = router_without_a_model(locked=locked)
    reader = _Router()
    monkeypatch.setattr(router, "_run_fixed_command", reader._run_fixed_command)
    errors = []
    for request, suffix in questions:
        the_model_drafts(router, "No reading.", locked=locked)
        before = len(reader.ran)
        result = router.route(request)
        if len(reader.ran) != before + 1 or f"11.{suffix}" not in result.text:
            errors.append((request, result.source, result.text[:75], reader.ran[before:]))
        else:
            check(result.text, suffix)
        assert not router._conv.pending_action_offer
    assert not errors, (len(errors), errors)
    result = router.route("find my pdf files")
    router._append_history("find my pdf files", result.text)
    (tree / "today.pdf").touch()
    again = router.route("check again")
    assert "13 " in again.text and "today.pdf" in again.text, again.text


@pytest.mark.parametrize("other", [
    "find my pdf editor", "find my home folder", "find my song lyrics online",
    "find my pictures on my phone", "how do I find my big files?",
    "find my videos and delete them", "find my text file", "find my zip code",
    "write me a script to find my PDF files", "find my work files on the server",
])
def test_no_kind_search_for_a_different_subject(tree, other):
    r = _Router()
    _tell(other, r)
    assert not any(cmd.startswith("find ") for cmd in r.ran)


def test_the_command_and_its_output_are_kept_separate(tree):
    from intergen.tools.run_command import RunCommandTool
    from intergen.interfaces.types import SafetyTier

    reader = _Router()
    (tree / "cost [stderr]\n2025.pdf").touch()
    reply = _tell("find my PDFs", reader)
    assert "13 " in reply and "cost [stderr]?2025.pdf" in reply
    assert len(reader.ran) == 1
    assert RunCommandTool().classify_safety({"command": reader.ran[0]}) == SafetyTier.AUTO
    reader._turn_forbids_tools = True
    assert "ran nothing" in _tell("find my PDFs", reader)
    assert len(reader.ran) == 1


def test_incomplete_reading_is_never_reported_as_the_total(tree, monkeypatch):
    reader = _Router()
    for raw in (None, "not a reading", "123.4567 unfinished\n... (truncated at 65536 bytes)"):
        monkeypatch.setattr(reader, "_run_fixed_command", lambda *a, **kw: raw)
        answer = _tell("find my pdf files", reader)
        assert answer and "couldn't" in answer and "found no" not in answer, answer


def test_empty_answer_and_hidden_names(tree):
    for path in (tree / "My stuff").glob("*.PDF"):
        path.rename(path.with_suffix(".other"))
    assert "no PDF files" in _tell("find my PDFs")


@pytest.mark.parametrize("locked", [True, False])
def test_collection_goes_through_the_command_registry(tree, locked, monkeypatch):
    from intergen.interfaces.types import ToolResult
    from intergen.tools.run_command import RunCommandTool

    reader = _Router()
    router = router_without_a_model(locked=locked)

    def run(tool, arguments):
        command = arguments["command"]
        assert shlex.split(command)[:3] == ["find", "-H", str(tree)]
        return ToolResult(call_id="", name="run_command", success=True,
                          content=reader._run_fixed_command(command))

    monkeypatch.setattr(RunCommandTool, "execute", run)
    the_model_drafts(router, "No reading.", locked=locked)
    result = router.route("find my pdf files")
    assert len(reader.ran) == 1, result.text
    check(result.text, "PDF")
