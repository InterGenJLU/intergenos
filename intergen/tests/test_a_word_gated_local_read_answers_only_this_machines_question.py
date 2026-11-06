# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A word-gated read of this machine answers only a question about this
machine.

THE DEFECT, read on the tree. The tables and templates that answer with a
reading of this machine and no model between them (the direct answers, the
address answer, the command selector's phrase table, and the system-information
templates the state cache answers through) found their question by its words
wherever the words stood. So a question about another place was answered with
this machine's value: "how much disk space do I have on github?" was told this
machine's disk, "what's my hostname on that server?" this machine's name,
"what time is it in Tokyo?" this machine's clock, "is secure boot enabled on
that server?" this machine's firmware.

THE RULE these cells hold (intents.another_place_named): the place is the
phrase that closes the sentence, a preposition and the words after it, read
after the words of when and of courtesy and after a phrase that names no place
("in total"). A requested representation is retained for the value reader.
It names this machine when it is "here", a path, a part
of a machine whatever determines it, a machine with "my", "the" or "our", or
anything after "this"; anything else names another place. A sentence that
names another place builds no read of this machine for that place at any of
those tables and templates: the code answers it, telling the person the place
is not this machine's to read, and the only read is the question asked of this
machine (test_a_declined_foreign_object_is_answered_by_the_code). A sentence
that closes on no place, on a phrase that names none, or on this machine, is
answered as it was.

THE CELLS: the fourteen word-search arms of the templates, each asked in its
canonical words, crossed with seven tails that put the object elsewhere; every
phrase of the selector's table with three; the direct answers' other members
with the seven; with the state cache warm as the daemon keeps it, and without.
On the other side every ask with no tail and with the tails that keep it here.
Every turn goes through the tree's own router, built as the account database's
unit builds it (test_a_question_about_the_persons_own_account_reads_the_account_database),
a fresh router per cell, the model stubbed and counted.
"""
from __future__ import annotations

import ast
import time
import unittest
from pathlib import Path

from intergen import intents
from intergen import router as router_module
from intergen import state_cache as sc
from intergen.interfaces.types import ToolResult
from intergen.router import ConversationRouter
from intergen.tests.test_a_question_about_the_persons_own_account_reads_the_account_database import (  # noqa: E501
    _Case)

#: The reader, or at a tree without it a reader that finds no place, so each
#: cell below fails on its own.
_named = getattr(intents, "another_place_named", lambda text: None)

#: Tails that put the object somewhere other than this machine.
ELSEWHERE = ("on github", "on that server", "on my home network", "in a shell script",
             "at home", "without a password", "for scripting")
#: Tails that keep the object here.
HERE = ("", "here", "on this machine", "on this computer", "right now")

#: The fourteen word-search arms of the system-information templates, in the
#: words each is asked by.
ARMS = (
    "what's my hostname", "what kernel am I running", "what's my uptime",
    "what time is it", "what's my ip", "what is my architecture",
    "how many cores do I have", "how much disk space do I have",
    "how much memory do I have", "what cpu do I have", "what gpu do I have",
    "what usb devices do I have", "list my block devices", "what os am I running")
#: The direct answers' other members.
DIRECT = (
    "what's today's date", "how long has the system been up",
    "how much free memory do I have", "how much free disk space do I have",
    "what's my battery level", "what's taking up all my disk space",
    "is secure boot enabled", "is my disk encrypted", "is the firewall on",
    "what ports are listening", "is apparmor enabled", "are there updates available",
    "what's the current time")

# These present values remain the same when their intended use is named.
# The other questions in the grid need the model to interpret that qualifier.
PURPOSE_KEEPS_VALUE = (
    "what's today's date", "how much free memory do I have",
    "how much free disk space do I have", "what's my battery level",
    "what's taking up all my disk space", "is my disk encrypted",
    "what's the current time", "what's my hostname", "what's my uptime",
    "what time is it", "what's my ip", "what is my architecture",
    "how many cores do I have", "how much disk space do I have",
    "how much memory do I have", "what cpu do I have", "what gpu do I have",
    "what usb devices do I have", "list my block devices")

#: The determiner rule's cells: a closing phrase and what it names.
ANOTHER_PLACE = (
    "on github", "on that server", "on my home network", "in a shell script", "at home",
    "without a password", "for scripting", "on another machine", "on my server",
    "on my phone", "on my router", "on the server", "in tokyo", "in London", "on aws",
    "on windows", "in a container", "in a vm", "on my other computer",
    "on the remote host", "at work", "of my router", "on google", "on ubuntu",
    "on my work laptop", "on my server's disk", "on that network", "for compiling")
THIS_MACHINE = (
    "here", "on this machine", "on this computer", "on this box", "on this pc",
    "on this laptop", "on this system", "on my machine", "on my computer", "on my disk",
    "on my drive", "on the root filesystem", "on /", "on /home", "in my home folder",
    "in ~/Downloads", "in this machine", "on wifi", "on port 22", "in my timezone",
    "on this machine's disk", "in that folder", "on my laptop", "on the network",
    "in my home")
NO_PLACE = (
    "now", "right now", "today", "at the moment", "please", "for me", "in total",
    "in gb", "in human-readable form", "in short", "exactly", "in days", "for a while")

#: What reads this machine and answers with no model between.
_READS_HERE = ("direct_answer", "ip_answer", "ip_answer_v6", "cache", "keyword")
#: How the code's answer to a question about another place begins.
_ANSWERED_ELSEWHERE = ("This is this machine's answer; I didn't look anywhere else: ",
                       "This is this machine's clock; I read another place's only when the ",
                       "This is this machine's clock; I couldn't resolve ",
                       "I only read this machine, and no reading here answers this.")
#: What each read prints in these cells.
_PRINTS = {
    "hostname": "box", "uname -r": "6.18.0", "uname -m": "x86_64", "nproc": "16", "lscpu": "CPU(s):                               16\n",
    "date '+%-I:%M %p %Z'": "2:50 PM CST",
    "df -h": "Filesystem      Size  Used Avail Use% Mounted on\n/dev/root        999G  779G  220G  78% /",
}


def _asked(shape: str, tail: str) -> str:
    return f"{shape} {tail}?" if tail else f"{shape}?"


def _table_phrases() -> list[str]:
    """Every phrase of the selector's table, read from the tree's own source."""
    tree = ast.parse(Path(router_module.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "_QUERY_MAP" for t in node.targets):
            return [k.value for k in node.value.keys if isinstance(k, ast.Constant)]
    raise AssertionError("no _QUERY_MAP in the selector")


def _warm() -> sc.StateCache:
    """The state cache as the daemon keeps it: its single values polled."""
    cache = sc.StateCache()
    for key, value in (("hostname", "box"), ("kernel", "6.18.0"), ("uptime", "up 3 hours"),
                       ("load_average", "0.10 0.20 0.30 1/500 1")):
        cache._cache[key] = sc.CachedValue(value=value, timestamp=time.monotonic(),
                                           command="the test", stale_after=3600.0)
    return cache


class ThePlaceIsThePhraseThatClosesTheSentence(unittest.TestCase):

    def test_a_phrase_that_names_another_place(self) -> None:
        for phrase in ANOTHER_PLACE:
            with self.subTest(phrase=phrase):
                self.assertEqual(_named(f"how much disk space do I have {phrase}?"),
                                 phrase.lower())

    def test_a_phrase_that_names_this_machine_or_no_place(self) -> None:
        for phrase in THIS_MACHINE + NO_PLACE:
            with self.subTest(phrase=phrase):
                found = _named(f"how much disk space do I have {phrase}?")
                if phrase in ("in gb", "in human-readable form", "in short"):
                    self.assertEqual(found, phrase)
                else:
                    self.assertIsNone(found)

    def test_a_place_before_the_words_that_name_none(self) -> None:
        self.assertEqual(_named("how much space do I have on github in total, please?"),
                         "on github")
        self.assertIsNone(_named("how much space is left on my disk in total?"))

    def test_words_of_a_clause_after_a_preposition_close_no_place(self) -> None:
        for question in ("what time of day is it?", "is the firewall on?",
                         "what's the name of this machine you are on?", "room left on?"):
            with self.subTest(question=question):
                self.assertIsNone(_named(question))


class _Reads(_Case):
    """The account database's router, each read printing a value of its shape."""

    def _router(self, printed: dict | None = None) -> ConversationRouter:
        r = super()._router(printed)

        def _execute(call, *a, **kw):
            arguments = dict(call.arguments or {})
            self.dispatched.append((call.name, arguments))
            return ToolResult(call_id=call.call_id, name=call.name, success=True,
                              content=_PRINTS.get(arguments.get("command", ""), "a value"))

        r._tools.execute = _execute
        return r


class AQuestionAboutAnotherPlaceIsAnsweredByTheCode(_Reads):
    """No model is asked: the code tells the person the place is not this
    machine's to read, and reads nothing but the question asked of this
    machine, which every arm here is claimed by a table for."""

    def _cell(self, question: str, *, warm: bool):
        r = self._router()
        if warm:
            r._state_cache = _warm()
        return self._turn(r, question)

    def _reads_here(self, shape: str) -> set:
        """What the question reads asked of this machine, with no cache."""
        self._cell(_asked(shape, ""), warm=False)
        return {arguments.get("command", name) for name, arguments in self.dispatched}

    def _grid(self, shapes: tuple) -> None:
        for shape in shapes:
            here = self._reads_here(shape)
            for warm in (False, True):
                for tail in ELSEWHERE:
                    question = _asked(shape, tail)
                    with self.subTest(question=question, warm=warm):
                        result = self._cell(question, warm=warm)
                        if (tail in ("without a password", "for scripting")
                                and shape not in PURPOSE_KEEPS_VALUE):
                            self.assertTrue(self.asked, result.text)
                            self.assertEqual(self.dispatched, [])
                            continue
                        self.assertEqual(self.asked, [])
                        self.assertTrue(result.text.startswith(_ANSWERED_ELSEWHERE),
                                        result.text)
                        self.assertLessEqual(
                            {arguments.get("command", name)
                             for name, arguments in self.dispatched}, here)

    def test_the_templates_arms(self) -> None:
        self._grid(ARMS)

    def test_the_direct_answers(self) -> None:
        self._grid(DIRECT)

    def test_the_time_in_a_named_city(self) -> None:
        result = self._cell("what time is it in Tokyo?", warm=True)
        self.assertEqual(self.dispatched, [
            ("run_command", {"command": "env TZ=Asia/Tokyo date +%-I:%M%n%p%n%Z"})])
        self.assertEqual(result.source, "direct_answer")
        self.assertEqual(self.asked, [])


class TheSelectorBuildsNoReadForAnotherPlace(unittest.TestCase):

    def test_every_phrase_of_its_table(self) -> None:
        select = ConversationRouter._natural_language_to_command
        phrases = _table_phrases()
        self.assertGreaterEqual(len(phrases), 100, "control: the table was not read")
        for phrase in phrases:
            here = select(f"{phrase}?")
            for tail in ("on github", "on that server", "at home"):
                with self.subTest(phrase=phrase, tail=tail):
                    self.assertIsNone(select(f"{phrase} {tail}?"))
            for tail in ("on this machine", "here"):
                with self.subTest(phrase=phrase, tail=tail):
                    self.assertEqual(select(f"{phrase} {tail}?"), here)


class TheTemplatesAnswerOnlyThisMachine(unittest.TestCase):

    def test_a_value_is_not_the_answer_for_another_place(self) -> None:
        synth = ConversationRouter._template_synthesis
        for question, output in (("what's my hostname", "box"),
                                 ("what kernel am I running", "6.18.0"),
                                 ("what's my uptime", "up 3 hours"),
                                 ("how many cores do I have", "16")):
            with self.subTest(question=question):
                self.assertIsNotNone(synth(f"{question}?", output, "run_command"),
                                     "control: no template answers it here")
                self.assertIsNotNone(synth(f"{question} on this machine?", output,
                                           "run_command"))
                for tail in ELSEWHERE:
                    self.assertIsNone(synth(f"{question} {tail}?", output, "run_command"))


class AQuestionAboutThisMachineIsReadAsBefore(_Reads):

    #: Each arm the code answers, and the read it answers from.
    READ = (("what's my hostname", "hostname"), ("what kernel am I running", "uname -r"),
            ("what time is it", "date '+%-I:%M %p %Z'"), ("what is my architecture", "uname -m"),
            ("how many cores do I have", "lscpu"), ("how much disk space do I have", "df -h"))

    def test_each_arm_with_the_tails_that_keep_it_here(self) -> None:
        for shape, read in self.READ:
            for tail in HERE[:4]:
                question = _asked(shape, tail)
                with self.subTest(question=question):
                    r = self._router()
                    result = self._turn(r, question)
                    self.assertEqual(self.dispatched, [("run_command", {"command": read})])
                    self.assertIn(str(result.source), _READS_HERE)
                    self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
