# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question of general knowledge gets an answer, not a word on what is missing.

Two answers named a gap where the model knew the matter. On the smallest size
"how do permissions work in linux?" was told that nothing documents it. On all
sizes a wiki page that shares a word with the question went to the model, and
the person read "The provided passage doesn't define what a kernel is", with no
passage on the screen. How a thing works now goes to the model, and an answer
that tells of its page is asked for once more without that page. For this system
itself nothing changes: what its documentation lacks is said.
"""
import asyncio
import unittest
from unittest import mock

import pytest

from intergen.interfaces.types import Message, MessageRole
from intergen.router import ConversationRouter, _asks_what_a_word_means
from intergen.tests.test_the_tool_route_reads_the_text_as_typed import _Reply, _Turns, _WS
from intergen.tests.test_wiki_citation_provenance import _FakeRetrieval
from intergen.web_server import ConnectionContext, WebServer
from intergen.wiki_retrieval import WikiHit

PAGE = ("Unified Memory. The NVIDIA CUDA runtime places one memory pool in reach of the processor and the "
        "graphics card. The nvidia-uvm kernel module handles the memory through the kernel's own support.")
SOURCE = "Source: [NVIDIA](file:///usr/share/doc/intergenos/wiki/hardware/nvidia.html)"
OF_THE_PAGE = ("The provided passage doesn't explain how memory works in general. It only covers the "
               "nvidia-uvm kernel module.")
ANSWER = ("The kernel gives each program its own view of memory and maps it to the real memory in small "
          "pages. Memory that no program needs holds recently read files, so they open faster.")
QUESTION = "how does linux handle memory?"

GENERAL = ("how does ip address work on linux?", "how do permissions work in linux?",
           "how does the linux file system work?", "how does the clipboard work in linux?",
           "How does Linux work?", "how does systemd work?", "how does secure boot work?",
           "how does my computer work?", "how does a desktop environment work?")
OF_OUR_SYSTEM = ("how does pkm work?", "How does InterGenOS check its updates?", "how do updates in InterGenOS work?")


@pytest.mark.parametrize("question", GENERAL)
def test_how_a_thing_works_is_no_missing_document(question):
    assert ConversationRouter._system_documentation_pointer(question) is None


@pytest.mark.parametrize("question", OF_OUR_SYSTEM)
def test_of_this_system_the_pointer_stays(question):
    assert ConversationRouter._system_documentation_pointer(question) is not None


@pytest.mark.parametrize("question", ("what is a partition?", "What is a swap partition?", "what's a file system?"))
def test_what_a_word_means_is_no_reading_of_this_machine(question):
    for locked in (True, False):
        turns = _Turns(locked=locked)
        with mock.patch.object(ConversationRouter, "_wiki_grounding", lambda *_a: (None, None, None)):
            told = turns.route(question)
        assert told.source in ("llm_freeform", "llm_tools") and not turns.calls, (locked, told.source, told.text)


@pytest.mark.parametrize("question", (
    "what is a partition?", "what's a hard drive?", "What is an SSD?", "what is a process", "what's a swap file?"))
def test_a_word_asked_for_is_told_from_a_reading(question):
    assert _asks_what_a_word_means(question)


@pytest.mark.parametrize("question", (
    "how much space is on my partition?", "is my disk full?", "how full is the hard drive?",
    "what is a good partition size for games?", "what's an app like word?"))
def test_every_other_question_is_no_word_asked_for(question):
    assert not _asks_what_a_word_means(question)


def test_what_a_package_is_comes_from_the_manual():
    asked = _Asked(locked=True)
    for question in ("what is a package?", "What is a software package?"):
        assert asked.turns.route(question).text.startswith("A package is one piece of software")
    assert not asked.asked


def _is_the_page(messages):
    return any("You have a VERIFIED passage" in (m.content or "") for m in messages)


class _Asked:
    """A router whose wiki search finds PAGE, and a model that tells of the page
    whenever it is handed one, and answers (``second``) where it is not."""

    def __init__(self, *, locked, first=OF_THE_PAGE, second=ANSWER):
        self.turns = _Turns(locked=locked)
        self.router, self.asked = self.turns.router, []
        self.router._wiki_retrieval = _FakeRetrieval(WikiHit(
            rel_html="hardware/nvidia.html", title="NVIDIA", passage=PAGE, score=0.9, citation=SOURCE))
        self.router._grounding_context = lambda user_input, for_tools=False: None

        def said(messages):
            self.asked.append(_is_the_page(messages))
            return first if self.asked[-1] else second
        self.router._llm.chat = lambda messages, **_kw: _Reply(said(messages))
        self.router._llm.stream = lambda messages, **_kw: iter([said(messages)])
        self.router._llm.stream_with_tools = lambda messages, tools=(), **_kw: iter([said(messages)])

    def route(self, question=QUESTION):
        return self.turns.route(question).text


class AnAnswerThatTellsOfItsPageIsAskedForAgain(unittest.TestCase):
    def test_on_both_floors_the_person_gets_the_answer(self):
        for locked in (True, False):
            with self.subTest(locked=locked):
                asked = _Asked(locked=locked)
                self.assertEqual(asked.route(), ANSWER)
                self.assertEqual(asked.asked, [True, False])

    def test_an_answer_from_the_page_is_left_alone_and_cited(self):
        from_it = ("The nvidia-uvm kernel module handles the memory: one memory pool stands in reach of the "
                   "processor and the graphics card.")
        for locked in (True, False):
            with self.subTest(locked=locked):
                asked = _Asked(locked=locked, first=from_it)
                self.assertEqual(asked.route(), from_it + "\n\n" + SOURCE)
                self.assertEqual(asked.asked, [True])

    def test_the_first_answer_stands_where_the_second_is_no_better(self):
        for second in ("The provided passage says nothing on it.", "", "I can't help with that."):
            with self.subTest(second=second):
                asked = _Asked(locked=True, second=second)
                self.assertIn("The provided passage doesn't explain", asked.route())
                self.assertEqual(asked.asked[:2], [True, False])

    def test_a_failed_second_request_leaves_the_first_answer(self):
        asked = _Asked(locked=True)
        chat = asked.router._llm.chat

        def once(messages, **kw):
            if not _is_the_page(messages):
                raise OSError("the engine went away")
            return chat(messages, **kw)
        asked.router._llm.chat = once
        self.assertIn("The provided passage doesn't explain", asked.route())

    def test_the_panel_keeps_the_same_answer(self):
        asked = _Asked(locked=False)
        router = asked.router
        conversation = router.new_conversation()
        server = WebServer(router=router, llm=router._llm, tools=router._tools, governance=None)
        ws = _WS()
        ctx = ConnectionContext(client_id="c1", source_interface="web", ws=ws, conversation=conversation)
        with mock.patch("subprocess.Popen", side_effect=OSError("no child process here")):
            decided = router.route(QUESTION, decide_only=True, conversation=conversation)
            self.assertFalse(decided.handled)
            asyncio.run(server._stream_llm_response(ctx, "t1", QUESTION, decided))
        kept = [m.get("full_response") for m in ws.sent if m.get("type") == "stream_end"]
        self.assertEqual(kept, [ANSWER])


def _messages(question, page=True):
    block = [Message(role=MessageRole.USER, content="You have a VERIFIED passage from the InterGenOS wiki below. "
                     "Answer the user's question.\n\n" + PAGE)] if page else []
    return block + [Message(role=MessageRole.USER, content=question)]


@pytest.mark.parametrize("draft", [
    OF_THE_PAGE, "The provided wiki passage does not explain how snapshots work on Linux.",
    "Here are the key points from the provided passage:", "The passage only covers printers.",
    "That is not mentioned in the given documentation excerpt."])
def test_words_on_the_page_are_seen(draft):
    assert ConversationRouter._tells_of_the_page(draft, _messages(QUESTION))


@pytest.mark.parametrize("draft,question,page", [
    (ANSWER, QUESTION, True),
    ("The passage of time is measured by the kernel's clock.", QUESTION, True),
    ("A mountain passage leads there.", QUESTION, True),
    (OF_THE_PAGE, QUESTION, False),
    (OF_THE_PAGE, "how does pkm handle memory?", True),
    (OF_THE_PAGE, "what does this passage say about memory: it is finite", True),
    ("The provided text is a poem.", "explain this text: roses are red", True)])
def test_everything_else_is_left_alone(draft, question, page):
    assert not ConversationRouter._tells_of_the_page(draft, _messages(question, page))
