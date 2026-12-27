# SPDX-License-Identifier: GPL-3.0-or-later
"""A fresh check can refer to the file the person named on the previous turn."""
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest

from intergen.interfaces.types import ToolResult
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.fixture
def file_folder():
    with TemporaryDirectory() as folder:
        yield Path(folder)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("again", [
    "please check this file now", "check that file again", "Read it again",
    "Could you check this file?", "show me that file", "Please read the same file",
])
def test_file_check_is_a_new_gated_read(file_folder, locked, again):
    path = file_folder / "mounts.txt"
    path.write_text("before")
    router = router_without_a_model(locked=locked)
    ask = "summarize /etc/fstab"
    the_model_drafts(router, "Summary of the first version.", locked=locked)
    summary = ToolResult(call_id="", name="analyze_file", content="before", success=True)
    def read_current(arguments):
        assert arguments["path"] == "/etc/fstab"
        return ToolResult(call_id="", name="read_file", content=path.read_text(), success=True)

    with (patch.object(router._tools.get_tool("read_file"), "execute", side_effect=read_current),
          patch.object(router._tools.get_tool("analyze_file"), "execute",
                       return_value=summary) as analyze, this_machine(router, route=True)):
        first = router.route(ask)
        router._append_history(ask, first.text)
        assert analyze.call_args.args[0]["path"] == "/etc/fstab"
        path.write_text("after")
        second = router.route(again)
    assert [(c.name, c.arguments["path"]) for c in second.tool_calls] == [("read_file", "/etc/fstab")]
    assert second.tool_results[0].success and "after" in second.tool_results[0].content
    assert analyze.call_count == 1


def test_only_one_explicit_source_and_no_extra_request():
    from intergen.router import _previous_file_read

    for verb, subject, path, close in product(
        ("summarize", "explain", "analyze", "describe", "read"),
        ("", "the file ", "this file ", "file "),
        ("/etc/fstab", "/etc/hosts", '"/tmp/x   y"', "/home/user/log"),
        ("", " please", " for me"),
    ):
        text = f"{verb} {subject}{path}{close}"
        assert _previous_file_read(text) == f"read {path}"
        assert not _previous_file_read(text + " and show /etc/os-release")
    for request in ("write /tmp/one", "summarize the last answer",
                    "summarize /tmp/file on another machine", "do not read /tmp/file",
                    "what did you read?", "summarize /tmp/file; reboot"):
        assert not _previous_file_read(request)


@pytest.mark.parametrize("asked", [
    "Tell me about birds", "summarize /tmp/first and /tmp/second",
    "do not read /tmp/report", "remove /tmp/report",
])
def test_an_assistant_path_is_not_a_reference(asked):
    router = router_without_a_model(locked=True)
    router._append_history(asked, "You can read /tmp/another-file.")
    the_model_drafts(router, "Which file?", locked=True)
    with this_machine(router, route=True), patch.object(router._tools, "execute") as dispatched:
        router.route("check this file now")
    dispatched.assert_not_called()
