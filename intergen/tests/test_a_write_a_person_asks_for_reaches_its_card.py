# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A write a person asks for in everyday words reaches its approval card.

A request to put a text into a file was told "I'm not able to do that for you"
where the write grammar did not read how the person said it, though the write
tool does it behind its card:

* "add the command ls to the file ~/cmds.txt": "add" is an append.

Each case is a whole exchange through route() on both floors, in the routing
suite's harness: what would run, and nothing the model wrote.
"""
from __future__ import annotations

import random

import pytest

from intergen.tests.routing_suite import harness


@pytest.fixture(scope="module", params=("locked", "native"))
def made(request):  # noqa: ANN001, ANN201
    harness.assert_private_environment()
    walked = harness.Harness(harness.OWN_TREE, request.param, frozenset())
    try:
        yield walked
    finally:
        walked.close()


def _asked(made, typed):  # noqa: ANN001, ANN202
    made._fresh("")
    random.seed(harness.SEED)
    result = made.router.route(typed, decide_only=True)
    made._stop_where_an_ask_was_not_stated()
    return result


def _write(made, typed):  # noqa: ANN001, ANN202
    result = _asked(made, typed)
    assert result.source == "keyword", (typed, result.source, result.text)
    (call,) = result.tool_calls
    assert call.name == "write_file" and made.model_calls["n"] == 0
    return dict(call.arguments)


def _no_write(made, typed):  # noqa: ANN001, ANN202
    result = _asked(made, typed)
    assert not any(call.name == "write_file" for call in result.tool_calls or []), typed
    return result


@pytest.mark.parametrize("typed, path, content", (
    ("add the command ls to the file ~/cmds.txt", "~/cmds.txt", "ls"),
    ("please add the line export EDITOR=nano to the end of ~/.bashrc", "~/.bashrc", "export EDITOR=nano"),
    ("Add 'buy milk' to shopping.txt", "~/shopping.txt", "buy milk"),
    ("add the text go to sleep to /tmp/notes.txt, thanks", "/tmp/notes.txt", "go to sleep"),
    ("add the following line to ~/notes.txt: buy milk", "~/notes.txt", "buy milk"),
))
def test_an_add_of_a_text_is_an_append(made, typed, path, content):  # noqa: ANN001
    assert _write(made, typed) == {"path": path, "content": content, "append": True}


@pytest.mark.parametrize("typed", (
    "add page numbers to ~/report.pdf", "add subtitles to movie.mp4", "add 'milk' to 'shopping'",
    "add the command for listing files to ~/cmds.txt", "add the command which lists files to ~/cmds.txt",
    "add bob to the docker group", "add 75 to 25 then find the percent",
))
def test_an_add_that_gives_no_text_is_no_write(made, typed):  # noqa: ANN001
    _no_write(made, typed)
