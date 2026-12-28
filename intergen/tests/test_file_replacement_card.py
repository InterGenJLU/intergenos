# SPDX-License-Identifier: GPL-3.0-or-later
"""The file named for replacement must be visible at review."""
from pathlib import Path
import shlex

import pytest

from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tool_registry import card_action_description


@pytest.mark.parametrize("prefix,replacing", [
    ("mv -T --update=all --", True),
    ("cp -T -P --remove-destination --", True),
    ("mv -T --update=none-fail --", False),
    ("cp -T -P --update=none-fail --", False),
    ("cp --", False),
    ("mv --", False),
])
def test_the_card_names_the_destination_for_a_replacement(prefix, replacing):
    paths = ["/home/person/Downloads/draft.txt", "/home/person/My Documents/final draft.txt"]
    argv = [*prefix.split(), *paths]
    call = ToolCall(name="run_command", arguments={"command": shlex.join(argv)},
                    source_of_request=Provenance.USER_DIRECT)
    action, shown = card_action_description(call)
    program, *args = shlex.split(shown)
    assert Path(program).is_absolute() and Path(program).name == argv[0]
    assert args == argv[1:]
    if replacing:
        assert f"replace {paths[1]!r}" in action
    else:
        assert "will replace" not in action
