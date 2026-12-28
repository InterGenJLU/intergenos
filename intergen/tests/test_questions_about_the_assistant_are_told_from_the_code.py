# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""What the assistant says of itself is read from the code that does it.

Asked "do you record what I say", one model said "Yes, I record what you say to
assist you effectively", another "No, I don't record or store anything you say".
The code writes every turn whole to a file of the person's own, and the panel's
conversations to a second place. "Do you need the
internet to work" went out as a web search.
"""

from __future__ import annotations

import json
import stat
from types import SimpleNamespace

import pytest

from intergen import class_routes, glass, route_dispatch, session_manager
from intergen.class_routes import the_assistant
from intergen.interfaces.types import Message, MessageRole
from intergen.router import ConversationRouter


class _Router:
    _try_self_awareness = staticmethod(ConversationRouter._try_self_awareness)

    def _privacy_answer(self):  # noqa: ANN202
        return "THE PRIVACY ANSWER"

    def _direct_answer_result(self, _asked, text, reading, where, _t0, linkage):  # noqa: ANN001, ANN202
        assert (reading, where, linkage.kind) == ("the_assistant", "local", "code")
        return text


def told(typed: str) -> "str | None":
    return the_assistant.answer(_Router(), SimpleNamespace(user_input=typed, t0=0.0), typed)


KEPT = "I keep a record of our conversations on this machine, and I send it nowhere."
# THE SETTLED WORDS, written out here: a change to them is a decision, never an edit.
SCREEN = ("I can take a screenshot and look at it for you. Ask me for one, or press the camera button in my "
          "panel. Your desktop opens its own screenshot window, and nothing is taken until you press the button"
          " in it. I look at the picture here, on this machine, and I never watch your screen on my own.")
SYSTEM = ("InterGenOS collects no telemetry, no usage statistics and no crash reports. Without your asking, it uses the network only to join it, "
          "to set the clock (the NTP Pool's public time servers) and to look up names.")
WORDINGS = {
    KEPT: (
        "do you record what I say", "Do you record what I say?", "are you recording me", "are you recording",
        "do you save our conversations", "do you store what I type", "are my chats saved", "is what I say recorded",
        "do you keep a log of our conversations", "where do you keep our conversations",
        "how long do you keep my messages", "do you log everything I type", "hey, do you save everything I say?",
        "is this conversation being recorded", "is this chat saved anywhere", "does intergen record my conversations",
        "what do you record", "what do you keep of our conversations", "do u record what i say",
        "are you keeping a log of this", "will you store what I tell you", "who can see our conversations",
        "are our conversations private or do you save them", "do you store my passwords",
        "how do I delete our conversations", "is anything I say being saved",
        "can other users see our chats", "will anyone else see what I type", "do you store our chats on disk",
        "tell me what you record", "is this private?", "is this conversation private?", "are our chats private?",
        "ok, is this really private?", "is this confidential?", "is what I type private?"),
    "Yes — I run locally, on this machine": (
        "are you running locally", "do you run locally on my computer", "is the model running locally",
        "are you a local AI", "do you work locally?", "are you running on my computer", "do you run entirely on this machine",
        "does the model run on my own hardware", "is this AI running on my own machine",
        "is the model on my machine", "are you on my computer or somewhere else"),
    "I run locally, on this machine": ("where do you run", "where are you running"),
    "THE PRIVACY ANSWER": (
        "are you in the cloud", "do you run in the cloud", "are you running on a server somewhere",
        "are you cloud based", "are you a cloud service", "are you an online service", "are you hosted somewhere",
        "are you spying on me", "does my question leave my computer", "do my messages to you go to a server",
        "are you sending my data anywhere?", "do you send my data anywhere?", "do you send my data to anyone?",
        "will you send my data to the cloud?", "do you send my data to anthropic or openai?",
        "do you send anything to the internet?", "are you sending anything out?", "do you send my files anywhere?",
        "do you send what I type to google?", "do you share my data?", "do you share my data with third parties?",
        "are you sharing my information with anyone else?", "do you share what I type with anybody?",
        "do you collect data about me?", "do you collect my data?", "are you collecting any data?",
        "what data do you collect?", "do you collect telemetry?", "do you have any telemetry?",
        "does intergen have telemetry?", "do you phone home?", "does intergen phone home?", "do you track me?",
        "are you tracking me?", "do you sell my data?", "is my data safe with you?", "is my data private with you?",
        "does this AI send my data to its makers?", "do you report back to anyone?", "who do you send my data to?",
        "where do you send my data?", "does my data leave this machine when I talk to you?",
        "hey, do you upload my files?", "are you uploading anything?"),
    "I work without the internet": (
        "do you need the internet to work", "do you need an internet connection", "can you work offline",
        "do you work without the internet", "can I use you offline", "do you need to be online",
        "do you work if the wifi is off", "does the AI need internet access", "what do you need the internet for", "do I need to be online to talk to you",
        "is internet required for you to work"),
    "I work best with system administration tasks.": (
        "what can't you do", "what are your limits", "is there anything you can't do", "what can you not do",
        "what cant you do", "do you have any limits", "what is something you can't do", "tell me what you can't do"),
    # A model said "Yes, I have a voice", another "Yes, I am designed to understand your voice commands".
    "You talk to me by typing, and I answer in writing. I don't use the microphone": (
        "do you have a voice", "do you understand speech", "do you record my voice", "do you take voice commands",
        "do you understand spoken words", "can you hear me", "are you always listening?"),
    # Of the system, PRIVACY.md 5.6 and 5.7: the clock and the names are asked for in the background.
    SYSTEM: (
        "is my computer spying on me", "does this OS spy on me?", "is my laptop tracking me", "is this computer secretly watching me",
        "does InterGenOS have telemetry", "does intergenos have any telemetry?", "does this system phone home", "does this distro collect my data",
        "does intergenos send my data anywhere", "does my computer send my data to microsoft", "is my computer sending anything in the background",
        "what data leaves my computer", "what leaves this machine", "does any of my data leave this computer", "what gets sent from this computer",
        "what does this computer send over the internet", "what does InterGenOS collect about me", "is this os private", "how private is intergenos",
        "does InterGenOS respect my privacy", "hey, is my computer spying on me?"),
    SCREEN: (
        "can you see my screen", "are you watching my screen", "can you see what I'm doing",
        "do you record my screen", "can you look at my screen?", "do you monitor my screen", "is my screen visible to you",
        "can you tell what I'm looking at"),
}


@pytest.mark.parametrize("text, typed", [(text, typed) for text, said in WORDINGS.items() for typed in said])
def test_the_question_is_answered(text, typed):
    assert (told(typed) or "").startswith(text), told(typed)


@pytest.mark.parametrize("typed", (
    # A deed, another program, another thing, and a question that no text here answers.
    "can you send my data to my brother", "send my files to the server", "how do I send my data to the cloud",
    "do you know how to send my data to a server", "can you share my files with anna", "could you upload my files to the cloud",
    "does firefox send my data anywhere", "do websites collect my data", "does this website track me",
    "is there telemetry in firefox", "how do I turn off telemetry", "is my data backed up", "is my data safe on this disk",
    "is my disk private", "is this file private", "is this website private", "is this private browsing",
    "do you track my packages", "do you send emails", "can you send an email", "do you know who collects my data",
    "is my phone home", "where is my data", "how much data do I use", "do you share the printer",
    "do you have my data", "will you send the report", "do you send notifications",
    "save what you said to a file", "keep what I told you", "record what I say", "record my screen",
    "can you record my screen", "can you save our conversation to a file", "did you save it", "do you save my files",
    "do you keep it", "am I offline", "is my wifi on", "is the internet down", "are my files stored in the cloud",
    "what is a local server", "can you see my screen resolution", "do you know what a log is", "where are the logs",
    "do you remember what I said", "what did you say", "is my screen locked", "can you do that", "log me out",
    "how do I record my screen", "do you need sudo", "can you run a web server", "is the network slow",
    "how much of what I store is in my home", "can you install steam offline", "what can you do on this machine",
    "what do you do", "can I delete this file", "how do I delete the model", "what are the limits on open files",
    "who can read my files", "is this wifi private", "what runs on this machine", "do you keep my files private",
    "do you have internet access", "are you connected to the internet", "how do I record what I say", "how do I save everything I type",
    "can you delete everything", "can you read my messages", "can other users see my files", "tell me what services run on this machine",
    "can anyone else log in on this computer", "and what do people keep in them?", "what do most people save",
    "what does a museum keep", "what do doctors record",
    # Another thing asked of the computer, and another program's or person's doing.
    "does this computer share the internet", "is my laptop sharing its screen", "does this computer have a tpm", "what does this computer do",
    "does this system send faxes", "is my phone spying on me", "is my neighbour spying on me", "how do I send data to another computer",
    "does my computer report errors", "is my computer safe", "what does this system need", "is my computer watching a folder",
    "how do I record my voice", "can I use my voice to unlock the screen", "what is a voice call"))
def test_another_question_or_a_deed_is_left_to_the_ladder(typed):
    assert told(typed) is None


@pytest.mark.parametrize("typed", (
    "can you tell if someone is tracking me", "can you tell if google is tracking me", "can you tell me whether microsoft is collecting my data",
    "can you tell me who is tracking me", "is anyone tracking me, can you tell", "can you tell if companies are selling my data",
    "how can you tell if someone is tracking me", "what can you tell me about people tracking me", "can you tell if someone is using my data",
    "can you tell me if someone collects my data"))
def test_somebody_elses_tracking_is_no_question_about_the_assistant(typed):
    assert told(typed) is None


@pytest.mark.parametrize("typed", (
    "are you secretly sending my data to someone", "who are you sharing my data with", "are you tracking me?",
    "do you share my conversations with anthropic", "do you sell my information to companies"))
def test_its_own_sending_keeps_the_privacy_answer(typed):
    assert told(typed) is not None


def test_what_is_told_of_the_record_is_what_writes_it(monkeypatch, tmp_path):
    """The file named holds a turn's words, nobody else can read it, and the
    size is the writer's own bound."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("INTERGEN_GLASS", raising=False)
    path = glass.default_glass_path()
    writer = glass.GlassLogger(path.parent)
    writer.emit("route", "turn_start", detail={"input": "the word is marmalade"})
    assert "the word is marmalade" in path.read_text(encoding="utf-8")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    text = told("do you record what I say")
    assert str(path) in text and f"{glass.retention_ceiling_bytes() // 2**20} MiB" in text
    assert [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    # Deleted as it is told, the record begins again with the next message.
    path.unlink()
    writer.emit("route", "turn_start", detail={"input": "another word"})
    assert "another word" in path.read_text(encoding="utf-8") and "marmalade" not in path.read_text(encoding="utf-8")


def test_the_second_place_told_is_where_the_panel_saves_a_conversation(monkeypatch, tmp_path):
    monkeypatch.setattr(session_manager, "SESSIONS_DIR", tmp_path / "sessions")
    kept = session_manager.SessionManager()
    kept.save("s1", [Message(role=MessageRole.USER, content="my password is marmalade")])
    [path] = (tmp_path / "sessions").glob("*.json")
    assert "my password is marmalade" in path.read_text(encoding="utf-8")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    text = told("do you record what I say")
    assert (f"the folder {tmp_path / 'sessions'}. They stay until you delete them. "
            "A conversation keeps its newest 200 messages.") in text
    # What it says of the newest messages is what a conversation longer than that keeps.
    kept.save("s2", [Message(role=MessageRole.USER, content=f"message {n}") for n in range(201)])
    [longer] = [saved for saved in (tmp_path / "sessions").glob("*.json") if saved != path]
    words = longer.read_text(encoding="utf-8")
    assert '"message 0"' not in words and '"message 1"' in words and '"message 200"' in words
    assert text.endswith("Passwords and keys that I recognize are left out of both.")


def test_a_place_in_the_home_folder_is_told_as_a_person_writes_it(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    assert "whole: ~/.local/state/intergen/glass.jsonl. It grows" in told("do you record what I say")


def test_a_record_that_is_switched_off_is_told_as_that(monkeypatch):
    monkeypatch.setattr(glass, "glass_enabled", lambda: False)
    text = told("do you record what I say")
    assert "is switched off on this machine (INTERGEN_GLASS)." in text
    assert "- Those in the browser panel and in the console, whole: the folder " in text


def test_the_route_stands_among_the_readings():
    """There a question the namer is not sure of, or names a reading of this
    machine ("is the model running locally"), reaches it."""
    assert "the_assistant" in class_routes.ROUTES
    assert "the_assistant" in route_dispatch.kind_named("read").routes


# ------------------------------------------------------ which model answers

class _Served(_Router):
    _llm = SimpleNamespace(served_model_name=lambda: "a-model-2B-Q4")


def _of_served(typed: str) -> "str | None":
    return the_assistant.answer(_Served(), SimpleNamespace(user_input=typed, t0=0.0), typed)


@pytest.mark.parametrize("typed", (
    "which model do you use", "what model are you", "What model are you running?", "which AI model is this",
    "what language model do you run on", "do you know which model you are", "can you tell me what model you use",
    "what llm are you", "what's the name of the model you use", "which version of the model are you",
    "hey, what model is answering me", "what model does intergen use"))
def test_the_model_that_answers_is_named_as_its_engine_names_it(typed):
    """One model said "I use models from InterGenOS.", another that it needs "about 1.2 GB of space"."""
    assert _of_served(typed) == "The model that answers you is a-model-2B-Q4. It runs here, on this machine."
    assert told(typed) is None  # no engine tells its name: none is guessed


@pytest.mark.parametrize("typed", (
    "what model is this computer", "do you know which model my laptop is", "what model is my graphics card",
    "can you tell me what model my printer is", "is the model big", "how do I delete the model", "what is a language model",
    "are you an AI model", "which model should I buy", "what model of laptop do you recommend", "can you download another model"))
def test_another_model_or_question_is_left_to_the_ladder(typed):
    assert _of_served(typed) is None


# ---------------------------- what a model is told that is asked of the assistant

def of_it(typed: str) -> "str | None":
    return the_assistant.told_to_the_model(_Served(), typed)


@pytest.mark.parametrize("typed", (
    "do you hold on to my messages", "do you archive our conversations", "do you write down what I say", "are you saving this",
    "can my family read what I type to you", "where do my typed words actually go", "did you save the text I typed earlier"))
def test_a_model_is_told_what_is_kept_where_and_who_reads_it(monkeypatch, tmp_path, typed):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(session_manager, "SESSIONS_DIR", tmp_path / "sessions")
    text = of_it(typed)
    assert f"is written to files on this machine, {glass.default_glass_path()} and the folder {tmp_path / 'sessions'}." in text
    for fact in ("say yes", "true of a password too", "no other user of this machine", "You send them nowhere",
                 "goes to no server and to no cloud service", "you have no microphone"):
        assert fact in text, fact
    assert "You take a screenshot" not in text and "You work without the internet" not in text


@pytest.mark.parametrize("typed, fact, others", (
    ("do my chats go to a server", "goes to no server and to no cloud service", ("You take a screenshot",)),
    ("is everything done local", "so does the model that answers, a-model-2B-Q4", ("You record, save", "You take a screenshot")),
    ("do you depend on the internet", "You work without the internet", ("You record, save", "You take a screenshot")),
    ("do you take pictures of my screen", "You never watch the screen, or the user, on your own", ("You record, save", "goes to no server")),
))
def test_a_model_is_told_of_the_subject_the_question_touches_and_no_other(typed, fact, others):
    text = of_it(typed)
    assert fact in text
    assert [other for other in others if other in text] == []


@pytest.mark.parametrize("typed", (
    "did you just change my audio settings", "did you just change the resolution of my screen", "can you search the web",
    "did you just execute a command to check the system logs", "did you check gimp", "what can you do for me", "how do you work"))
def test_a_model_is_told_nothing_where_the_question_touches_no_fact(typed):
    """With facts in front that do not answer it, a small model said of such a question "I don't execute commands"."""
    assert of_it(typed) is None


def test_a_model_is_told_that_the_record_is_switched_off(monkeypatch):
    monkeypatch.setattr(glass, "glass_enabled", lambda: False)
    text = of_it("do you hold on to my messages")
    assert "The full record of every conversation is switched off on this machine." in text
    assert "You record, save, store and keep the conversations of the browser panel and of the console" in text
    assert str(glass.default_glass_path().name) not in text
