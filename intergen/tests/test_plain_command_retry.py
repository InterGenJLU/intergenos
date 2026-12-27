# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A model can see its plain retry without the original line being run."""

from itertools import product
import json
from unittest.mock import patch

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall, ToolResult
from intergen.tests.test_one_more_try_after_a_refused_command import (
    FROM_THE_RUN, on_the_bus, on_the_panel, ran, run)
from intergen.tool_registry import describe_call, refused_as_written
from intergen.tools.run_command import RunCommandTool, SHELL_CONSTRUCT_WORDS


def refusal(line, *typed):
    call = ToolCall("run_command", {"command": line}, source_of_request=Provenance.USER_DIRECT)
    act = describe_call(call)
    assert act.blocked and act.kind == "shell_refused"
    assert act.words == SHELL_CONSTRUCT_WORDS and not act.commands
    result = ToolResult("", call.name, act.refusal, success=False,
                        executed=False, outcome=act.kind, refusal=act.words)
    return refused_as_written(call, result, *typed)


def suggestion(line):
    return "Retry run_command with " + json.dumps({"command": line}, ensure_ascii=False)


@pytest.mark.parametrize("line,plain", [
    ("man lpstat | head -60", "man lpstat"),
    ('find ~ -iname "*lease*" 2>/dev/null | head -20', 'find ~ -iname "*lease*"'),
    ('find / -name "budget*" -type f 2>/dev/null | head -20', 'find / -name "budget*" -type f'),
    ('find / -name budget 2>/dev/null | head -5', 'find / -name budget'),
    ('find ~ -iname "*tax*" -type f 2>/dev/null', 'find ~ -iname "*tax*" -type f'),
    ('find ~ -type f -iname "*recipe*" 2>/dev/null', 'find ~ -type f -iname "*recipe*"'),
    ('grep -ri "recipe" ~ 2>/dev/null | head -20', 'grep -ri "recipe" ~'),
    ('grep -r "recipe" ~ 2>/dev/null | head -20', 'grep -r "recipe" ~'),
    ("find ~ 2>/dev/null -name 'two  words'", "find ~ -name 'two  words'"),
])
def test_only_the_model_is_told_the_plain_command(line, plain):
    assert suggestion(plain) in refusal(line)
    assert refusal(line, "run " + line) == ""
    with patch("subprocess.Popen", side_effect=AssertionError("unexpected child")):
        result = RunCommandTool().execute({"command": line})
    assert not result.executed and not result.success
    assert result.outcome == "shell_refused" and result.refusal == SHELL_CONSTRUCT_WORDS
    assert plain not in result.refusal


@pytest.mark.parametrize("line", [
    "uname -a && cat /etc/os-release | head -2",
    r'find ~ -type f \( -name "*.jpg" -o -name "*.jpeg" \) 2>/dev/null | head',
    'find ~ -name "*.jpg" 2>/dev/', 'find ~ -name "*lease* 2>/dev/null',
    "man lpstat | head -60 | head -2", "man lpstat | head -1 other",
    "man lpstat 12>/dev/null", "man lpstat 2>/dev/nullx",
    "echo '2>/dev/null'", r"echo \2>/dev/null", "echo 'x | head -2'",
    "echo x\\ 2>/dev/null", "man lpstat\n| head -1", " | head -20",
    "man lpstat || man cups | head -5", "man lpstat | sort | head -2",
])
def test_a_compound_incomplete_or_quoted_line_has_no_suggestion(line):
    why = refusal(line)
    assert "no shell" in why and "Retry run_command" not in why


_READINGS = tuple(product(
    ('find ~ -iname "*{}*"', "find . -name '{}'", 'grep -ri "{}" ~', "grep -r '{}' ."),
    ("lease", "budget", "photo", "tax", "recipe", "two  words", "été", "bus", "map", "log"),
    (" 2>/dev/null", " | head -20", " 2>/dev/null | head -5", "|head -7", " 2>/dev/null|head -10"),
))


@pytest.mark.parametrize("pattern,word,end", _READINGS)
def test_one_command_and_a_compound_twin(pattern, word, end):
    plain = pattern.format(word)
    assert suggestion(plain) in refusal(plain + end)
    assert "Retry run_command" not in refusal(plain + " && uname" + end)


@pytest.mark.parametrize("surface", (on_the_bus, on_the_panel))
def test_the_retry_reaches_the_model_and_still_uses_the_same_tools(surface):
    command = 'uname -r'
    with patch("intergen.wiki_retrieval.WikiRetrieval", lambda *a, **k: None):
        turn, reply = surface("my screen flickers sometimes", [run(command + " 2>/dev/null")], [run(command)])
    assert reply == FROM_THE_RUN and ran(turn) == [run(command)]
    first, again = turn.asked
    assert first[0] == again[0] and first[2] == again[2]
    assert suggestion(command) in "\n".join(m.content for m in again[1][len(first[1]):])
