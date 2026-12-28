# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A question about the person's own account is answered from the account database.

THE DEFECT, read on the tree. A question about the person's own account — the
groups they are in, whether they are an administrator, their login shell, their
home directory, their user id — matched no keyword table and no command the
selector builds, so no stage read the machine for it. Through a lane daemon with
its embedding server, "what groups am I in?" took the strong corpus match to the
how-to for account tasks, and the explain gate answered it with commands to type
and read nothing. Without an embedding server the model was asked with its
tools, and a model that runs bare `id` reads the tool's own process, which
inside the assistant's sandbox sees every group of the person's but the main
one as nogroup.

THE RULE these cells hold: such a question (intents.OWN_ACCOUNT_PATTERN) is
claimed by the keyword stage for run_command, which reads the account database
by the person's name — `id <name>` for the groups, wheel and the user id, the
person's line of /etc/passwd for the shell and the home directory — and the
answer names the values that record holds, in the code's words, with no model
asked. The explain gate serves no how-to for it, whatever the corpus scores.
The tool's result says it is the database's record (ACCOUNT_DATABASE_FACT),
never the namespace's line, which would be false of it; bare `id` keeps that
line.

THE CONTROLS beside the cells are green at both ends: a how-to about groups or
shells is still taught, a question about groups or homes in general is not
claimed, and "what's my hostname?" still reads the hostname.

The router is built the way the daemon builds it with no embedding server, on
the tree's own how-to corpus. The model is stubbed at both entry points and
counted, the tool registry's dispatch is stood in and recorded, and a child
process is refused for the turn. The truth the answers are held to is
/etc/passwd and /etc/group read by this test, outside any sandbox, and the
stand-in answers a dispatched read with what that command printed when this
test ran it before the turn.
"""
from __future__ import annotations

import os
import pwd
import re
import shlex
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from intergen import howto, intents, tool_process
from intergen.interfaces.types import HardwareTierLevel, ToolResult
from intergen.llm import LLMRouter
from intergen.router import ConversationRouter
from intergen.semantic import SemanticMatcher
from intergen.tool_registry import ToolRegistry
from intergen.tests.tool_process_fixture import systemd_run_answer
from intergen.tools.run_command import RunCommandTool


#: Every group asked about here is one the machine has; a word that names none is held
#: in test_the_named_group_answer_says_only_what_the_record_holds.
_A_GROUP_THERE_IS = mock.patch("intergen.router._a_group_of_this_machine", return_value=True)


def setUpModule() -> None:
    _A_GROUP_THERE_IS.start()


def tearDownModule() -> None:
    _A_GROUP_THERE_IS.stop()


NAME = pwd.getpwuid(os.getuid()).pw_name
ID_READ = f"id {NAME}"
ENTRY_READ = f"grep ^{NAME.replace('.', '[.]')}: /etc/passwd"
MODEL_ANSWER = "(a model's answer)"

#: The class in the shapes it is asked, each with the read it reaches.
TABLE = (
    ("what groups am I in?", ID_READ), ("Which groups am I in", ID_READ),
    ("what groups do I belong to?", ID_READ), ("which groups do i belong to", ID_READ),
    ("what groups am I a member of?", ID_READ), ("what are my groups?", ID_READ),
    ("list my groups", ID_READ), ("show me my groups", ID_READ), ("my groups?", ID_READ),
    ("am I in the wheel group?", ID_READ), ("am i in the audio group", ID_READ),
    ("am I an admin here?", ID_READ), ("am I an administrator on this machine?", ID_READ),
    ("am i admin", ID_READ), ("do I have admin rights?", ID_READ),
    ("do I have administrator privileges on this computer?", ID_READ),
    ("do I have sudo access?", ID_READ), ("can I use sudo?", ID_READ),
    ("am I a sudoer?", ID_READ), ("am I in the sudoers file?", ID_READ),
    ("is my account an administrator?", ID_READ),
    ("does this login have admin rights?", ID_READ),
    ("does this account have administrator privileges?", ID_READ),
    ("is this login an administrator?", ID_READ),
    ("does my login have admin access?", ID_READ),
    ("is this an admin account?", ID_READ),
    ("what shell do I use?", ENTRY_READ), ("what is my shell?", ENTRY_READ),
    ("what's my login shell", ENTRY_READ), ("which shell am I using?", ENTRY_READ),
    ("what is my default shell", ENTRY_READ),
    ("where is my home?", ENTRY_READ), ("where is my home directory?", ENTRY_READ),
    ("where's my home folder", ENTRY_READ), ("what is my home directory?", ENTRY_READ),
    ("what is my uid?", ID_READ), ("what's my user id?", ID_READ), ("what uid am I?", ID_READ),
    ("who am I?", ID_READ), ("what user am I?", ID_READ), ("what's my login name?", ID_READ),
    ("am I in any group?", ID_READ),
)
#: The three asks of the lane's real firing.
NAMED = ("what groups am I in?", "am I an administrator on this machine?",
         "what shell do I use?")


def _truth() -> dict:
    """The person's record from the two files themselves: their /etc/passwd line,
    and every group whose id is their main group's or whose members name them."""
    entry = next(fields for fields in (line.split(":") for line in
                                       Path("/etc/passwd").read_text().splitlines())
                 if fields[0] == NAME)
    groups = {fields[0] for fields in (line.split(":") for line in
                                       Path("/etc/group").read_text().splitlines())
              if len(fields) >= 4 and (fields[2] == entry[3]
                                       or NAME in fields[3].split(","))}
    return {"uid": entry[2], "gid": entry[3], "home": entry[5], "shell": entry[6],
            "groups": groups}


class _Resp:
    """A completion carrying only what the free-form path reads."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.quality_passed = True
        self.escalated = False
        self.local = True
        self.model = "stub"
        self.tokens_prompt = 0
        self.tokens_completion = 0
        self.semantic_flags = []


class _Case(unittest.TestCase):
    """The router with no embedding server, and one turn."""

    def _router(self, printed: dict | None = None) -> ConversationRouter:
        from intergen.intents import register_all_intents
        reg = ToolRegistry()
        reg.discover_tools()
        self.dispatched: list[tuple[str, dict]] = []

        def _execute(call, *a, **kw):
            arguments = dict(call.arguments or {})
            self.dispatched.append((call.name, arguments))
            command = arguments.get("command", "")
            content = (tool_process.with_account_database_fact(printed[command])
                       if printed and command in printed else "(the stand-in's output)")
            return ToolResult(call_id=call.call_id, name=call.name, content=content,
                              success=True)

        reg.execute = _execute
        matcher = SemanticMatcher(embedder=None)
        register_all_intents(matcher)
        with mock.patch.dict(os.environ, {"INTERGEN_HOWTO_DIR": str(howto._REPO_DIR)}):
            r = ConversationRouter(
                tool_registry=reg, semantic_matcher=matcher, llm=LLMRouter(config=None),
                lock_dispatch=False, hardware_tier=HardwareTierLevel.TIER_2)
        self.assertIsNotNone(r._howto, "control: the router built no how-to corpus")
        self.asked: list[str] = []

        def _chat(messages, **kw):
            self.asked.append("chat")
            return _Resp(MODEL_ANSWER)

        def _stream_with_tools(messages, *, tools=(), **kw):
            self.asked.append("stream_with_tools")
            yield MODEL_ANSWER

        r._llm.chat = _chat
        r._llm.stream_with_tools = _stream_with_tools
        return r

    def _turn(self, r: ConversationRouter, request: str):
        def _popen(args, *a, **kw):
            raise OSError("a child process, refused by this case")

        with mock.patch("subprocess.Popen", _popen):
            return r.route(request)


def _printed(command: str) -> str:
    """What `command` prints when this test runs it, outside any sandbox."""
    return subprocess.run(shlex.split(command), capture_output=True, text=True,
                          check=True, timeout=30).stdout


def _ran(command: str, stdout: str, stderr: str = "", code: int = 0):
    """run_command's result for `command`, its service answering with `stdout`."""
    def launch(_command, *, unit, **_kwargs):
        return ["systemd-run", f"--unit={unit}", "/usr/bin/true"]

    def answer(argv, **_kwargs):
        if "show" in argv:
            return subprocess.CompletedProcess(
                argv, 0, "LoadState=loaded\nActiveState=failed\n"
                f"Result=exit-code\nExecMainCode=1\nExecMainStatus={code}\n", "")
        if "reset-failed" in argv:
            return subprocess.CompletedProcess(argv, 0, "", "")
        return systemd_run_answer(argv, code, stdout, stderr)

    with mock.patch.object(tool_process, "launch_argv", side_effect=launch), \
            mock.patch("intergen.tools.run_command.subprocess.run", side_effect=answer):
        return RunCommandTool().execute({"command": command})


# ── the cells: red before the correction ────────────────────────────────────

class EveryShapeReachesTheAccountRead(_Case):

    def test_the_routing_table(self) -> None:
        for question, read in TABLE:
            with self.subTest(question=question):
                r = self._router()
                result = self._turn(r, question)
                self.assertNotEqual(result.source, "explain")
                self.assertEqual(self.dispatched, [("run_command", {"command": read})])

    def test_every_shape_of_every_arm_has_a_question_in_the_table(self) -> None:
        arms = getattr(intents, "OWN_ACCOUNT_ARMS", None)
        self.assertIsNotNone(arms, "intents names no arms for the class")
        for arm, shapes in arms:
            for shape in shapes:
                with self.subTest(arm=arm, shape=shape):
                    self.assertTrue(any(
                        (intents.own_account_arm(q) or ("",))[0] == arm
                        and re.match(shape, q, re.IGNORECASE) for q, _ in TABLE))


class TheExplainGateServesNoHowToWhateverTheCorpusScores(_Case):

    def test_the_three_named_asks(self) -> None:
        r = self._router()
        entry = next(e for e in r._howto._entries if e.id == "users-groups-password")
        for question in NAMED:
            with self.subTest(question=question):
                with mock.patch.object(r._howto, "retrieve", return_value=(entry, 1.0)):
                    result, _prior = r._try_explain(question)
                self.assertIsNone(result, "%r was served a how-to" % question)


class TheAnswerNamesWhatTheDatabaseHolds(_Case):

    def setUp(self) -> None:
        self.truth = _truth()
        self.printed = {read: _printed(read) for read in (ID_READ, ENTRY_READ)}

    def _answer(self, question: str) -> str:
        r = self._router(self.printed)
        result = self._turn(r, question)
        self.assertEqual(self.asked, [], "the model was asked")
        return result.text or ""

    def test_the_groups(self) -> None:
        text = self._answer("what groups am I in?")
        groups = self.truth["groups"]
        self.assertIn(f"lists you in {len(groups)} group", text)
        for group in groups:
            self.assertRegex(text, rf"(?<![\w-]){re.escape(group)}(?![\w-])")

    def test_whether_the_person_is_an_administrator(self) -> None:
        for question in ("does this login have admin rights?", "am I an administrator on this machine?"):
            with self.subTest(question=question):
                self._check_admin(question)

    def _check_admin(self, question: str) -> None:
        text = self._answer(question)
        self.assertTrue(text.startswith("Yes." if "wheel" in self.truth["groups"] else "No."),
                        text)

    def test_the_shell_the_home_and_the_user_id(self) -> None:
        self.assertEqual(self._answer("what shell do I use?"),
                         f"Your login shell is {self.truth['shell']}.")
        self.assertEqual(self._answer("where is my home directory?"),
                         f"Your home directory is {self.truth['home']}.")
        self.assertIn(f"Your user id is {self.truth['uid']}", self._answer("what is my uid?"))


class TheToolsResultSaysItIsTheDatabasesRecord(unittest.TestCase):

    def test_a_read_by_name_carries_the_database_line_not_the_namespace_line(self) -> None:
        fact = getattr(tool_process, "ACCOUNT_DATABASE_FACT", None)
        self.assertIsNotNone(fact, "tool_process names no line for a database read")
        for command, stdout in (
                ("id person", "uid=1000(person) gid=1000(person) groups=1000(person),97(wheel)\n"),
                ("id -Gn person", "person wheel\n"),
                ("grep ^person: /etc/passwd", "person:x:1000:1000::/home/person:/bin/bash\n"),
                ("grep nogroup /etc/group", "nogroup:x:65534:\n")):
            with self.subTest(command=command):
                content = _ran(command, stdout).content
                self.assertTrue(content.endswith(fact), content)
                self.assertNotIn(tool_process.NAMESPACE_FACT, content)


class TheAnswerWordsReadTheRecord(unittest.TestCase):

    def test_an_account_outside_wheel_and_a_named_group(self) -> None:
        record = tool_process.with_account_database_fact(
            "uid=1001(guest) gid=1001(guest) groups=1001(guest),11(audio)")
        synth = ConversationRouter._template_synthesis
        self.assertTrue((synth("am i admin", record, "run_command") or "").startswith("No."))
        self.assertEqual(synth("am i in the audio group", record, "run_command"),
                         "Yes, you are in the audio group.")
        self.assertEqual(synth("am i in the video group", record, "run_command"),
                         "The account database does not list you in a group named video.")
        self.assertEqual(synth("what groups am i in", record, "run_command"),
                         "The account database lists you in 2 groups: guest, your main "
                         "group, and audio.")


# ── the controls: green at both ends ────────────────────────────────────────

class WhatIsNotTheClassStaysOutOfIt(_Case):

    def test_a_how_to_is_still_taught(self) -> None:
        # The taught text is the how-to for the question, read on the fixture
        # embedder (none): a real embedder ranks the corpus by its own scores.
        for question, taught, not_taught in (
                ("how do I add a user to a group?", "usermod -aG", "chsh"),
                ("how do I change my shell?", "chsh -s", "chmod +x")):
            with self.subTest(question=question):
                r = self._router()
                result = self._turn(r, question)
                self.assertEqual(result.source, "explain")
                self.assertEqual(self.dispatched, [])
                self.assertIn(taught, result.text or "")
                self.assertNotIn(not_taught, result.text or "")

    def test_a_question_in_general_reads_no_account(self) -> None:
        for question in ("what is a shell?", "what groups are there on this system?",
                         "what is my home address?"):
            with self.subTest(question=question):
                r = self._router()
                self._turn(r, question)
                self.assertNotIn(("run_command", {"command": ID_READ}), self.dispatched)
                self.assertNotIn(("run_command", {"command": ENTRY_READ}), self.dispatched)

    def test_whats_my_hostname_still_reads_the_hostname(self) -> None:
        r = self._router()
        self._turn(r, "what's my hostname?")
        self.assertEqual(self.dispatched, [("run_command", {"command": "hostname"})])

    def test_bare_id_keeps_the_namespace_line(self) -> None:
        content = _ran("id -Gn", "person nogroup\n").content
        self.assertTrue(content.endswith(tool_process.NAMESPACE_FACT), content)


if __name__ == "__main__":
    unittest.main()
