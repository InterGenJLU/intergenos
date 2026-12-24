# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Asked to add to a file, a write the model built keeps what the file holds.

"add the command ls to the file ~/cmds.txt", with a file that held "date": the model called write_file with
"ls" alone, the card said that the content would be replaced, and after the yes "date" was gone. The call now
takes the tool's own append: what the file holds stays, and the card and the answer say what is added. Both
paths of a model's call are held, the router's own stage and the panel's stream, on real files: the call each
hands the registry is carded and then run by the tool itself.
"""

from __future__ import annotations

import asyncio
import os
import signal
import tempfile
from pathlib import Path
from unittest import mock

import pytest

from intergen import add_to_file
from intergen.add_to_file import asked_to_add_to
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import RouteResult, ToolCall, ToolResult
from intergen.tests.test_a_package_call_without_its_package_takes_the_one_named import (  # noqa: F401
    _WS, _Model, _no_wiki_index, stage)
from intergen.tool_registry import describe_call
from intergen.tools.write_file import WriteFileTool
from intergen.web_server import ConnectionContext, WebServer

PATHS = ("router", "panel")


@pytest.fixture()
def cmds():
    """The file every request here names: ~/<its folder>/cmds.txt. On a worker thread, where the panel runs a call,
    the tool can ask whether another program has the file open only while SIGIO is ignored."""
    before = signal.signal(signal.SIGIO, signal.SIG_IGN)
    try:
        with tempfile.TemporaryDirectory(dir=Path.home(), prefix="add-") as folder:
            yield Path(folder) / "cmds.txt"
    finally:
        signal.signal(signal.SIGIO, before)


def _asked(stage_, path, text, cmds, content, **more):
    """(the card of the call that was dispatched, the answer) for ``text``, its FILE the file's name, when
    the model writes ``content`` to it; the call is run on the file."""
    router, registry, _calls = stage_
    name = f"~/{cmds.parent.name}/{cmds.name}"
    text = text.replace("FILE", name)
    call = ToolCall(name="write_file", arguments={"path": name, "content": content, **more}, call_id="c1",
                    source_of_request=Provenance.USER_DIRECT)
    cards = []

    def run(made, **_kwargs):
        cards.append(describe_call(made))
        done = WriteFileTool().execute(dict(made.arguments))
        return ToolResult(call_id=made.call_id, name=made.name, content=done.content, success=done.success)
    registry.execute = mock.Mock(side_effect=run)
    model = router._llm = _Model(call)
    if path == "router":
        router._lock_dispatch = False
        router._turn_typed_text = text
        said = router._try_llm_tools(text).text
    else:
        server = WebServer(router=router, llm=model, tools=registry, governance=None)
        ctx = ConnectionContext(client_id="c1", source_interface="web", ws=_WS(),
                                conversation=router.new_conversation())
        asyncio.run(server._stream_llm_response(
            ctx, "t1", text, RouteResult(text="", source="llm_tools", handled=False)))
        said = "".join(m.get("token", "") for m in ctx.ws.sent if m.get("type") == "stream_token")
    assert len(cards) == 1, (said, cards)
    return cards[0], said


@pytest.mark.parametrize("held", ("date", "date\n"), ids=("no-line-break-at-its-end", "a-line-break"))
@pytest.mark.parametrize("path", PATHS)
def test_the_recorded_request_keeps_the_line_that_stood_there(stage, cmds, path, held):  # noqa: F811
    cmds.write_text(held)
    card, said = _asked(stage, path, "add the command ls to the file FILE", cmds, "ls")
    assert cmds.read_text() == "date\nls"
    assert card.what == f"Append 2 characters to the end of {cmds}, on a new line after what it holds now."
    assert (card.text_heading, card.text) == ("What will be added at its end, 1 line:", "ls")
    assert said == f'Added "ls" to {cmds}, after what it held.'


# request, what the file holds, what the model writes, what the file holds after
ADDED = {
    "several things": ("Please add milk, eggs and bread to my list FILE", "tea\n", "milk\neggs\nbread",
                       "tea\nmilk\neggs\nbread"),
    "a request with a lead": ("ok, could you please just add pwd to FILE?", "date\n", "pwd\n", "date\npwd\n"),
    "a wish": ("I'd like to add pwd to FILE", "date\n", "pwd\n", "date\npwd\n"),
    "append": ("Can you append pwd to FILE", "date\n", "pwd\n", "date\npwd\n"),
    "insert": ("insert the line pwd in FILE", "date\n", "pwd\n", "date\npwd\n"),
    "at the end": ("write pwd at the end of FILE", "date\n", "pwd\n", "date\npwd\n"),
    "the file first": ("open FILE and add pwd to it", "date\n", "pwd\n", "date\npwd\n"),
    "saved after": ("add pwd to my commands and save them to FILE", "date\n", "pwd\n", "date\npwd\n"),
    "no file named": ("add a line for the folder to my commands", "date\n", "pwd\n", "date\npwd\n"),
    "a line like the one there": ("add ls -l to FILE", "ls -a\nls\n", "ls -l\n", "ls -a\nls\nls -l\n"),
    "a line that stands there": ("add ls to FILE", "ls\ndate\n", "ls\n", "ls\ndate\nls\n"),
    "part of what it holds": ("add ls to FILE", "date\nuptime\npwd\n", "date\nuptime\nls\n",
                              "date\nuptime\npwd\nls\n"),
    "typed with other blanks and signs": ("Add Buy   Milk to FILE", "tea\nrice\neggs\n", "tea\nrice\nbuy milk\n",
                                          "tea\nrice\neggs\nbuy milk\n"),
    "written with other blanks and signs": ("add buy milk to FILE", "tea\nrice\neggs\n", "tea\nrice\nBuy  Milk\n",
                                            "tea\nrice\neggs\nBuy  Milk\n"),
    "a line inside another word": ("add a line for the day to FILE", "a\nb\nc\n", "a\nabc day\n",
                                   "a\nb\nc\nabc day\n"),
    "two paragraphs": ("add a note on the backup to FILE", "tea\n", "\nBackup\n\nIt runs at two.\n",
                       "tea\nBackup\n\nIt runs at two.\n"),
    "part of it and nothing new": ("add uptime to FILE", "date\nuptime\npwd\n", "date\nuptime\n",
                                   "date\nuptime\npwd\ndate\nuptime\n"),
    "a script the model began anew": ("add a line that says the day to FILE", "#!/bin/bash\nset -e\ndate\n",
                                      "#!/bin/bash\nset -e\n\necho Monday\n",
                                      "#!/bin/bash\nset -e\ndate\necho Monday\n"),
}


@pytest.mark.parametrize("case", ADDED)
@pytest.mark.parametrize("path", PATHS)
def test_what_it_held_stays_and_what_is_new_is_added(stage, cmds, path, case):  # noqa: F811
    text, held, content, after = ADDED[case]
    cmds.write_text(held)
    card, said = _asked(stage, path, text, cmds, content)
    assert cmds.read_text() == after
    assert card.what.startswith("Append ") and "replac" not in card.what, card.what
    assert after == held + card.text
    assert said.startswith("Added ") and str(cmds) in said, said


# The call goes as the model built it: request, what the file holds, what the model writes.
AS_BUILT = {
    "a write": ("write ls to FILE", "date\n", "ls"),
    "an overwrite": ("overwrite FILE with ls", "date\n", "ls"),
    "a script that adds": ("write a script that adds two numbers and save it to FILE", "date\n", "echo $((1+2))\n"),
    "a script to add": ("write a script to add two numbers, then save it to FILE", "date\n", "echo $((1+2))\n"),
    "added, then a script saved": ("add 1 and 2 in bash and save the script to FILE", "date\n", "echo 3\n"),
    "the whole text, the line in it": ("add pwd after date to FILE", "date\nls\n", "date\npwd\nls\n"),
    "a line changed in place": ("add --verbose to the tar line in FILE", "cd /srv\ntar czf a.tgz b\nls\n",
                                "cd /srv\ntar --verbose czf a.tgz b\nls\n"),
    "every line longer": ("add a column of zeros to FILE", "a,b\nc,d\n", "a,b,0\nc,d,0\n"),
    "nothing in it": ("add ls to FILE", "", "ls"),
    "not there": ("add ls to FILE", None, "ls"),
}


@pytest.mark.parametrize("case", AS_BUILT)
@pytest.mark.parametrize("path", PATHS)
def test_a_write_that_loses_nothing_it_was_asked_to_keep_goes_as_built(stage, cmds, path, case):  # noqa: F811
    text, held, content = AS_BUILT[case]
    if held is not None:
        cmds.write_text(held)
    card, said = _asked(stage, path, text, cmds, content)
    assert cmds.read_text() == content
    assert card.what.startswith("Write ") and said.startswith("Wrote "), (card.what, said)


LEADS = ("and", "then", "also", "now", "so", "just", "next", "ok", "okay", "hey", "hi", "hello", "please", "kindly",
         "go ahead and", "can you", "could you", "would you", "will you", "let's", "lets", "help me", "help me to",
         "I'd like to", "I would like to", "I want to", "I need to", "I want you to", "I'd like you to",
         "OK, could you please just")
STOPS = (". ", "; ", ": ", "! ", "? ", ", ", "\n", " and ", " then ", " AND ")
THE_SCRIPT = "add one and two in bash{}{} the script to ~/cmds.txt"
READ = [(f"{lead} add ls to ~/cmds.txt", True) for lead in LEADS] + [
    (THE_SCRIPT.format(stop, "save"), False) for stop in STOPS] + [
    (THE_SCRIPT.format(" and ", verb), False) for verb in ("write", "save", "create", "put", "overwrite", "replace")] + [
    (f"add ls to my commands and save {what} ~/cmds.txt", True)
    for what in ("it to", "this as", "that under", "them to", "to", "in", "into")] + [
    (f"write ls at the {place} of ~/cmds.txt", True) for place in ("end", "bottom")] + [
    (f"add {marks[0]}cp a b; write the log{marks[1]} to ~/cmds.txt", True) for marks in ('""', "“”", "``")] + [
    ("ADD LS TO ~/CMDS.TXT", True),
    ("add one and two, then save the script to ~/CMDS.TXT.", False),
    # Another file's name is not this one's.
    ("add one and two, then save the script to ~/my-cmds.txt", True),
    ("add one and two, then save the script to ~/cmds.txt.bak", True),
    ("write hello to ~/other.txt and add ls to ~/cmds.txt", True),
    ("write ls to ~/cmds.txt", False),
    ("the add-on is in ~/cmds.txt", False),
    ("", False)]


@pytest.mark.parametrize("asked, adds", READ)
def test_the_request_is_read_from_its_own_words(asked, adds):
    assert asked_to_add_to("~/cmds.txt", asked) is adds


def test_a_create_only_the_model_set_does_not_stop_the_add(stage, cmds):  # noqa: F811
    cmds.write_text("date\n")
    _asked(stage, "router", "add ls to FILE", cmds, "ls", create_only=True)
    assert cmds.read_text() == "date\nls"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_a_file_that_cannot_be_read_is_never_replaced(stage, cmds):  # noqa: F811
    router, _registry, _calls = stage
    cmds.write_text("date\n")
    cmds.chmod(0o200)
    call = ToolCall(name="write_file", arguments={"path": str(cmds), "content": "ls"}, call_id="c1",
                    source_of_request=Provenance.USER_DIRECT)
    made = router.ground_package_call(call, f"add ls to {cmds}")
    assert made.arguments == {"path": str(cmds), "content": "ls", "append": True}
    assert made.source_of_request is Provenance.USER_DIRECT and made.call_id == "c1"


def test_a_long_file_is_not_compared_line_by_line(cmds):
    held = "".join(f"line {n}\n" for n in range(9))
    cmds.write_text(held)
    with mock.patch.object(add_to_file, "_stands", side_effect=AssertionError("asked for each line")):
        made = add_to_file.as_an_addition({"path": str(cmds), "content": "line 1\nthe day\n"}, "add the date to it")
    assert made == {"path": str(cmds), "content": "the day\n", "append": True}


def test_two_appends_stand_on_two_lines(cmds):
    for words in ("buy milk", "buy eggs"):
        done = WriteFileTool().execute({"path": str(cmds), "content": words, "append": True})
        assert done.success, done.content
    assert cmds.read_text() == "buy milk\nbuy eggs"
    assert done.content.startswith(f"Appended 8 characters to {cmds}:")
