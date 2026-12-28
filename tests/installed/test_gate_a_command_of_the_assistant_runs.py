# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A command the assistant runs by itself starts, and its output is the machine's.

WHAT COMPOSITION PROPERTY THIS CATCHES. Every command of the assistant's starts as
a service of the person's own service manager, behind binds the assistant writes for
that start. Whether the manager accepts them depends on the installed system: on the
folders this release's packages close, on the manager's version, on what lies at the
places named. When it refuses one, no command runs at all, and the assistant answers
from memory instead of looking: asked for the errors in the log it names a command,
asked whether anything crashed it says no. A release whose packages closed /root to
other accounts did exactly that, with every test of the source tree green.

THE GATE RUNS THE SHIPPED TOOL, on the real account, against the real manager, with a
command whose right answer this test knows. It opens no window and changes nothing.
"""

from __future__ import annotations

import os


def test_a_command_the_assistant_runs_gives_the_machines_own_answer(installed_intergen_dir):
    from intergen.tools.run_command import RunCommandTool

    result = RunCommandTool().execute({"command": "uname -r", "timeout": 30})
    assert result.success, (
        "The assistant could not run 'uname -r'. No command of its own starts on this "
        "system, so whatever it is asked about this machine it answers without looking. "
        "The service manager's words are in the journal under intergen-tool-*.service. "
        f"What the tool said: {result.content!r}")
    assert os.uname().release in result.content, (
        f"'uname -r' ran and gave {result.content!r}, not {os.uname().release!r}.")
