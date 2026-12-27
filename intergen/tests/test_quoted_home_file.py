# SPDX-License-Identifier: GPL-3.0-or-later
"""A quoted home path is one operand, including its internal spaces."""
from itertools import product

import pytest

from intergen.request_frames import read_file_path
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)


@pytest.mark.parametrize("locked", [True, False])
@pytest.mark.parametrize("quote", ['"', "'"])
def test_the_named_file_and_no_other(tmp_path, monkeypatch, locked, quote):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "a   b.txt").write_text("blue")
    (tmp_path / "a b.txt").write_text("red")
    router = router_without_a_model(locked=locked)
    the_model_drafts(router, "I can't see the file.", locked=locked)
    with this_machine(router, route=True):
        answer = router.route(f"read {quote}~/a   b.txt{quote}")
    assert [call.name for call in answer.tool_calls] == ["read_file"], answer.text
    assert answer.tool_calls[0].arguments["path"] == "~/a   b.txt"
    result, = answer.tool_results
    assert result.success and "blue" in result.content and "red" not in result.content


def test_one_quoted_path_only():
    for lead, quote, name, tail in product(
        ("read", "cat", "display", "view", "show me", "print"),
        ("'", '"'), ("a b.txt", "a   b.txt", "sub dir/a file", "café  3", "a b."),
        ("", " please", " for me", "?"),
    ):
        path = "~/" + name
        ask = f"{lead} {quote}{path}{quote}{tail}"
        assert read_file_path(ask) == path
        assert read_file_path(ask + " and /etc/hosts") is None
    for name in (".hidden", "folder/.hidden", "../file", "dir/../file", "*.txt", "a\nb"):
        assert read_file_path(f'read "~/{name}"') is None
