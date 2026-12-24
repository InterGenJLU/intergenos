# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command the person typed is answered with what it printed, as printed.

The defect, recorded 2026-12-23 on three model sizes: the person typed the
command and asked for its output, and the model, or a template of another
question, said something else. Over `echo do not stop`, which had run, the 2B
said it "was blocked"; asked what `echo "x   y"` prints, the 2B showed one
space, the 9B counted two, the 35B found a tab; and `df -h /home`, typed out,
was answered by the disk question's sentence ("Disk: 77 GB used of 502 GB").

THE TEST THAT FINDS THIS CLASS: the recorded words stand in for the model, and a
request that is the command itself ("run X", "$ X", "what does X print?") is
delivered with what the command printed, every space kept, in a code block. A
question that only needs a command ("what's my hostname?") keeps its sentence, a
long listing stays with the model, and an act keeps the act's own line.
"""
from __future__ import annotations

from unittest import mock

import pytest

from intergen import router as router_module
from intergen.interfaces.types import LLMResponse, Message, MessageRole, ToolResult
from intergen.tests.test_a_failed_act_is_told_from_its_own_result import _failed
from intergen.tests.test_a_tools_success_is_told_from_its_own_result import (
    _no_wiki_index, _stood_in, home)  # noqa: F401
from intergen.tests.test_truth_screens import _router
from intergen.tests.test_what_stands_around_a_command_is_not_part_of_it import RUNS

DF = ("Filesystem      Size  Used Avail Use% Mounted on\n"
      "/dev/nvme0n1p3  502G   77G  400G  15% /home")
NOTES = "milk\neggs\nbread"
# (what the person typed, the command that runs, what it prints, the words recorded over it)
TYPED = [
    ("run echo do not stop", "echo do not stop", "do not stop",
     "The command `echo do not stop` was blocked."),
    ('what does echo "x   y" print?', 'echo "x   y"', "x   y",
     "It prints `x   y` (with a tab between the words)."),
    ('run printf "a   b"', 'printf "a   b"', "a   b", "It printed `a b`."),
    ('run printf "a   b".', 'printf "a   b"', "a   b", "It printed `a b`."),
    ("run df -h /home to see my disk space", "df -h /home", DF,
     "Disk: 77 GB used of 502 GB on /home (400 GB free, 15% used)."),
    ("run cat ~/notes.txt", "cat ~/notes.txt", NOTES, "The file holds a shopping list."),
    # Wordings of our own.
    ("execute uname -r", "uname -r", "6.18.51-igos-11", "You run kernel 6.18."),
    ("$ uname -r", "uname -r", "6.18.51-igos-11", "You run kernel 6.18."),
    ("what does uname -r print", "uname -r", "6.18.51-igos-11", "You run kernel 6.18."),
    ("run ls -l /srv for me please", "ls -l /srv", "total 0", "The folder is empty."),
    ("run echo read it and explain it", "echo read it and explain it", "read it and explain it", "It asks for more."),
    ("run `uname -r`", "uname -r", "6.18.51-igos-11", "You run kernel 6.18."),
    ("please run the command uname -r", "uname -r", "6.18.51-igos-11", "You run kernel 6.18."),
    ("what does the command uname -r print?", "uname -r", "6.18.51-igos-11", "You run kernel 6.18."),
]


def _asked(text: str, printed: str, said: str, before: str = "", prompts: "list | None" = None):
    """(the answer, the commands that ran, how often the model was asked), and
    in ``prompts`` what it was asked."""
    router = _router(locked=True)
    router._conv.history[:] = [Message(role=MessageRole.ASSISTANT, content=before)] if before else []
    calls = _stood_in(router, printed)
    reply = LLMResponse(text=said, model="local", local=True, quality_passed=True)
    router._llm.chat = mock.Mock(return_value=reply)
    router._llm.continue_after_tool_call = mock.Mock(return_value=reply)
    result = router.route(text, review_callback=lambda *_a: "allow_once")
    if prompts is not None:
        prompts.extend(asked.args[0][-1].content for asked in router._llm.chat.call_args_list)
    return (result.text, [c.arguments.get("command") for c in calls],
            router._llm.chat.call_count + router._llm.continue_after_tool_call.call_count)


@pytest.mark.parametrize("text,command,printed,said", TYPED, ids=[t[0] for t in TYPED])
def test_a_typed_command_is_answered_with_what_it_printed(home, text, command, printed, said):
    told, ran, asked = _asked(text, printed, said)
    assert ran == [command], ran
    assert told == f"`{command}` printed:\n\n```\n{printed}\n```", told
    assert asked == 0


@pytest.mark.parametrize("text,before,commands", RUNS, ids=[f"{r[0]}{' (after another)' if r[1] else ''}" for r in RUNS])
def test_every_wording_that_runs_a_command_is_answered_with_what_it_printed(home, text, before, commands):
    """What stands around a command is no part of it, for its answer too: each
    wording the tree runs a command for, with quotes, a colon, or the wish to see
    the result."""
    told, ran, asked = _asked(text, "6.18.51-igos-11", "You run kernel 6.18.", before)
    assert (ran, asked) == (commands, 0), told
    blocks = [f"`{command}` printed:\n\n```\n6.18.51-igos-11\n```" for command in commands]
    assert told == blocks[0] if len(blocks) == 1 else all(block in told for block in blocks), told


@pytest.mark.parametrize("text", [
    "Run that check here and explain its result.", "Can you run that command here and explain its result?",
    "Run that command and explain it to me.", "run it again and interpret its output",
    "Run that check and summarize its output.", "RUN THAT COMMAND AND EXPLAIN ITS RESULT"])
def test_a_wish_to_have_the_result_explained_goes_with_the_command_it_is_about(home, text):
    """The command shown before is run by its own words alone ("run uname -r"),
    which held no wish to have its output explained: the print alone answered it."""
    prompts: list = []
    told, ran, asked = _asked(text, "6.18.51-igos-11", "You run kernel 6.18.", "Use `uname -r`.", prompts)
    assert (told, ran, asked) == ("You run kernel 6.18.", ["uname -r"], 1), told
    assert 'The user asked: "interpret the output of uname -r"' in prompts[0], prompts[0]


def test_the_wish_to_have_it_explained_ends_with_its_turn(home):
    router = _router(locked=True)
    router._conv.history[:] = [Message(role=MessageRole.ASSISTANT, content="Use `uname -r`.")]
    calls = _stood_in(router, "6.18.51-igos-11")
    router._llm.chat = mock.Mock(return_value=LLMResponse(
        text="You run kernel 6.18.", model="local", local=True, quality_passed=True))
    told = [router.route(text).text for text in ("Run that command and explain it to me.", "Run `uname -r`.")]
    assert told == ["You run kernel 6.18.", "`uname -r` printed:\n\n```\n6.18.51-igos-11\n```"]
    assert len(calls) == 2


def test_a_typed_command_beside_another_ask_is_told_the_same(home):
    told, ran, _asked_model = _asked("run echo do not stop, then tell me the time", "do not stop",
                                     "The command `echo do not stop` was blocked.")
    assert ran[0] == "echo do not stop", ran
    # The stand-in answers the second ask with the recorded words; the first is the command's.
    first, _sep, _second = told.partition("**2.**")
    assert "`echo do not stop` printed:\n\n```\ndo not stop\n```" in first and "blocked" not in first, told


def test_a_command_that_printed_nothing_is_said_to_have(home):
    told, ran, asked = _asked("run ls /srv/empty", "(no output)", "It listed the folder.")
    assert (told, ran, asked) == ("`ls /srv/empty` finished and printed nothing.", ["ls /srv/empty"], 0)


def test_the_block_holds_whatever_the_command_printed():
    """What a file holds cannot end the block it is shown in."""
    printed = "```\n[a link](https://example.invalid)\n````"
    assert router_module._told_as_printed("cat a.md", printed) == f"`cat a.md` printed:\n\n`````\n{printed}\n`````"
    assert router_module._told_as_printed("echo `x`", "x") == "`echo 'x'` printed:\n\n```\nx\n```"
    assert router_module._told_as_printed("`uname -r`", "6.18") == "`uname -r` printed:\n\n```\n6.18\n```"


@pytest.mark.parametrize("text,command,asked", [
    ("what does `uname -r` print?", "`uname -r`", True), ("what does uname print?", "uname -r", False),
    ("run uname", "uname -r", False), ("what does the disk hold?", "df -h", False), ("run the disk check", "", False),
    ("Run this for me: uname -r", "uname -r", True), ("summarize the output of uname -r", "uname -r", False),
    ("could you interpret the output of uname -r?", "uname -r", False),
    ("run free -h, then reply with one word", "free -h, then reply with one word", False),
    ("run echo 'a, then b'", "echo 'a, then b'", True), ('run echo "a, then b"', 'echo "a, then b"', True),
])
def test_only_the_command_itself_is_such_a_request(text, command, asked):
    assert router_module._the_command_is_the_request(text, command) is asked


# ── the twins: what keeps the words it had ───────────────────────────────────

@pytest.mark.parametrize("text,printed,told", [
    ("what's my hostname?", "copper", "This machine's hostname is copper."),
    ("how much memory is free", "               total        used        free      shared  buff/cache   available\n"
                                "Mem:    8000000000  3000000000  1000000000   100000000  4000000000  5000000000",
     "You have 5000000000 of memory available"),
], ids=["a reading's sentence", "a template"])
def test_a_question_that_needs_a_command_keeps_its_sentence(home, text, printed, told):
    answer, ran, _asked_model = _asked(text, printed, "the model's words")
    assert ran and "printed:" not in answer, answer
    assert answer.startswith(told), answer


@pytest.mark.parametrize("printed", ["\n".join(f"line {n}" for n in range(41)), "x" * 2001],
                         ids=["more lines", "more characters"])
def test_a_long_output_is_still_told_by_the_model(home, printed):
    told, ran, asked = _asked("run ls -l /etc", printed, "It lists the settings folder.")
    assert (told, ran, asked) == ("It lists the settings folder.", ["ls -l /etc"], 1)


def test_an_act_that_was_typed_keeps_the_acts_line(home):
    told, _ran, asked = _asked("run mkdir -v /srv/one", "mkdir: created directory '/srv/one'", "Done.")
    assert told == ("/usr/bin/mkdir -v /srv/one finished successfully. It printed:\n\n```\n"
                    "mkdir: created directory '/srv/one'\n```"), told
    assert asked == 0


def test_a_typed_command_that_failed_is_not_told_as_printed(home):
    router = _router(locked=True)
    calls = _failed(router, lambda c: ToolResult(
        c.call_id, c.name, "[stderr]\ncat: /srv/no: No such file or directory\n[exit code: 1]",
        success=False), "There is no such file.")
    result = router.route("run cat /srv/no")
    assert [c.arguments["command"] for c in calls] == ["cat /srv/no"]
    assert "printed:" not in result.text, result.text
