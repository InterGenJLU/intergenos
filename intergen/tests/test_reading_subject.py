# SPDX-License-Identifier: GPL-3.0-or-later
"""A short follow-up and the same explicit request go through the same gates."""

import pytest

from intergen.tests.test_what_it_means_is_what_our_answer_named import here, talk  # noqa: F401


@pytest.mark.parametrize("first, reply, explicit", [
    ("are there any updates?", "install them", "install the updates"),
    ("how long has this computer been on", "restart it", "restart my computer"),
    ("what's in the trash", "empty it", "empty the trash"),
    ("is ssh running", "turn it off", "stop ssh"),
    ("what is bluetooth", "is it on?", "is bluetooth on?"),
    ("how old is this computer", "what processor does it have?", "what processor does this computer have?"),
    ("how do I change my wallpaper", "can you do it for me?", "can you change my wallpaper for me?"),
    ("what's my username", "and the name of this computer?", "what is the name of this computer?"),
    ("", "is my disk almost full", "how much disk space do I have?"),
])
def test_same_route_and_calls(talk, first, reply, explicit):
    before = (first,) if first else ()
    expected, calls = talk.say(*before, explicit)
    result, actual = talk.say(*before, reply)
    assert talk.router._turn_typed_text == reply
    assert talk.router._conv.history[-2].content == reply
    assert (result.source, result.text, actual) == (expected.source, expected.text, calls)
    assert result.source not in {"llm_freeform", "llm_tools", "affirmative_no_offer"}


def test_the_folder_limits_the_measurement(talk, monkeypatch):
    measured = []
    def sizes(scope, **kw):
        measured.append((kw["directory"], kw["files"]))
        return "The largest file is holiday.zip."
    monkeypatch.setattr("intergen.disk_usage.answer", sizes)
    result, calls = talk.say("what's in my downloads", "which one is the biggest?")
    assert measured == [("~/Downloads", True)] and not calls
    assert "holiday.zip" in result.text


def test_the_location_is_looked_up_again(talk, monkeypatch):
    from pathlib import Path
    seen = []
    def read(command, **kw):
        seen.append(command)
        return str(Path.home() / "Downloads/invoice-1042.pdf")
    monkeypatch.setattr(talk.router, "_run_fixed_command", read)
    result, calls = talk.say("do I have any pdf files", "where is it?")
    assert result.source == "direct_answer" and "~/Downloads/invoice-1042.pdf" in result.text
    assert any(line.startswith("find -H ") and "*.pdf" in line for line in seen)


def test_selecting_one_of_the_listed_files(talk, monkeypatch):
    from pathlib import Path
    (Path.home() / "Documents").mkdir(exist_ok=True)
    monkeypatch.setattr(talk.router, "_run_fixed_command", lambda *a, **kw: "notes.txt\nother.txt")
    seen = []
    real = talk.router._classify_query_type
    def classify(text):
        seen.append(text)
        return real(text)
    monkeypatch.setattr(talk.router, "_classify_query_type", classify)
    _, calls = talk.say("what's in my documents folder", "open the notes one")
    assert "open the file notes.txt in my documents folder" in seen
    assert not calls


def test_two_services_do_not_supply_one_target(talk):
    result, calls = talk.say("are ssh and cups running?", "turn it off")
    assert "Which" in result.text and "?" in result.text and not calls


@pytest.mark.parametrize("reply", [
    "install vlc", "don't install them", "write a note saying install them", "how do I install them?",
    "install them without using any tools", "install them and restart", "do you install them?",
])
def test_other_requests_keep_their_words(talk, reply):
    _, calls = talk.say("are there any updates?", reply)
    assert ("manage_packages", {"action": "update"}) not in calls
    assert talk.router._turn_typed_text == reply


@pytest.mark.parametrize("reply", [
    "install them offline", "please install them, but keep everything local",
    "install them without the internet", "turn it off without tools", "turn it off and restart it",
    "don't turn it off", "is it safe to turn it off?", "explain how to turn it off",
])
def test_the_whole_reply_must_ask_for_the_change(talk, reply):
    first = "are any updates available?" if "install" in reply else "is ssh running"
    _, calls = talk.say(first, reply)
    assert not [args for _, args in calls if args.get("action") in {"stop", "update", "install"}]


def test_only_the_immediately_preceding_exchange_counts(talk):
    from unittest.mock import patch

    router = talk.router
    talk.say("how long has this computer been on")
    router._append_history("a separate exchange", "not carried forward")
    previous = router._conv.history[:-2]
    with patch.object(router, "_the_talk", return_value=previous):
        router.route("restart it", decide_only=True)
    assert router._turn_typed_text == "restart it"
    assert router._conv.pending_referent_gap is not None


def test_no_service_is_named_by_an_answers_words(talk):
    router = talk.router
    router.reset_conversation_state()
    router._append_history("what time is it", "The ssh service is running.")
    talk.calls.clear()
    router.route("turn it off", decide_only=True)
    assert not talk.calls


@pytest.mark.parametrize("question", [
    "and the name of this computer?", "please and the name of this computer?",
    "the name of my laptop?", "and the name of my PC please", "the name of the system?",
])
def test_a_name_is_read(talk, question):
    result, calls = talk.say("what's my username", question)
    assert calls == [("run_command", {"command": "hostname"})], result.text


@pytest.mark.parametrize("first", [
    "are there any updates?", "are there updates?", "are there updates available?",
    "do I have any updates?", "are there pending updates?", "do we have updates?",
    "what updates are available?", "which updates are pending?", "list updates",
    "show me pending updates", "do I have software updates?", "are there any system updates?",
])
def test_an_update_reading_supplies_the_subject(first):
    from intergen.interfaces.types import Message, MessageRole
    from intergen.reading_subject import resolve

    pair = [Message(MessageRole.USER, first), Message(MessageRole.ASSISTANT, "Last update check today.")]
    assert resolve("please install them", pair, ()).action == "install the updates"


def test_the_selected_file_is_unambiguous_and_stays_in_the_named_folder():
    from intergen.interfaces.types import Message, MessageRole
    from intergen.reading_subject import resolve

    ask = Message(MessageRole.USER, "what is in my Documents?")
    two = Message(MessageRole.ASSISTANT, "The folder `~/Documents` holds 2 files and no folders:\n- `notes.txt`\n- `notes.md`")
    assert resolve("open the notes one", [ask, two], ()).question
    for text in ("Try notes.txt", two.content.replace("Documents", "Downloads"),
                 two.content.replace("notes.md", "../other"), two.content + "\n- `extra.txt`"):
        reply = Message(MessageRole.ASSISTANT, text)
        assert not resolve("open the notes one", [ask, reply], ()).request
