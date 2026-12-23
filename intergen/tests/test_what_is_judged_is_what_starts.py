# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""What classify_command judges is what the machine starts.

A command was judged by its first word split at the blanks, cut to its last part,
and by its text with the quotes taken out. The start hands over other words: a
setting in front of the command, a path called like a read, a quote inside an
option, a wrapper's option that takes no value. what_starts_forms.tsv holds every
such command with the answer of that older check and the answer now; nothing in
it may be looser than before, and an everyday read needs no card, as before."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from intergen import safety, tool_process, tool_registry
from intergen.interfaces.types import SafetyTier, ToolCall
from intergen.tool_registry import ToolRiskTier
from intergen.tools.run_command import RunCommandTool

RANK = {"free": 0, "free, leaves": 1, "held": 2, "held, root": 2, "refused": 3}
ROWS = [line.split("\t") for line in
        (Path(__file__).parent / "what_starts_forms.tsv").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")]


def answer(command: str) -> str:
    leaves, root = [], []
    tier = safety.classify_command(command, _egress=leaves, _root=root)
    return {SafetyTier.AUTO: "free, leaves" if leaves else "free",
            SafetyTier.CONFIRM: "held, root" if root else "held",
            SafetyTier.BLOCKED: "refused"}[tier]


def risk(command: str) -> ToolRiskTier:
    return tool_registry._classify_risk_tier(RunCommandTool(), {"command": command}, "run_command")


def test_every_command_of_the_table_gets_its_answer():
    wrong = []
    for _part, before, now, command in ROWS:
        if now == "installed":
            path, _, rest = command.partition(" ")
            name = os.path.basename(path)
            here = shutil.which(name, path=tool_process.TOOL_PATH)
            now = (answer(f"{name} {rest}".strip())
                   if here and os.path.realpath(here) == os.path.realpath(path) else "held")
            now = "refused" if before == "refused" else now
        if answer(command) != now:
            wrong.append((command, now, answer(command)))
    assert not wrong, f"{len(wrong)} of {len(ROWS)}: {wrong[:12]}"


def test_no_command_is_looser_than_it_was():
    looser = [(command, before, answer(command)) for _part, before, _now, command in ROWS
              if RANK[answer(command)] < RANK[before]]
    assert not looser


def test_an_everyday_read_needs_no_card():
    everyday = [(command, before) for part, before, _now, command in ROWS if part == "everyday"]
    assert sum(before.startswith("free") for _command, before in everyday) >= 60
    assert [c for c, before in everyday if answer(c) != before] == []


@pytest.mark.parametrize("form", ["{}", "{} -la", "nohup {}", "timeout 5 {}", "env {}", "sh -c '{}'",
                                  "xargs {}", "watch {}", "taskset -c 0 {}", "'{}' -la"])
def test_a_program_called_ls_that_is_not_the_systems_gets_a_card(tmp_path, form):
    planted, link = tmp_path / "ls", tmp_path / "links" / "ls"
    planted.write_text("#!/bin/sh\n")
    planted.chmod(0o755)
    link.parent.mkdir()
    link.symlink_to(shutil.which("ls", path=tool_process.TOOL_PATH))
    for program in (planted, link):
        assert answer(form.format(program)) == "held"
    assert answer(form.format("ls")).startswith("free") or form.startswith("'")


def test_the_card_shows_the_whole_path_of_what_would_start(tmp_path):
    act = tool_registry.describe_call(ToolCall(call_id="1", name="run_command", source_of_request="user_direct",
                                               arguments={"command": f"{tmp_path}/ls -la"}))
    assert f"{tmp_path}/ls -la" in act.shown
    system = shutil.which("ls", path=tool_process.TOOL_PATH)
    assert safety.is_the_systems_program(system)
    assert not safety.is_the_systems_program("/usr/bin/../bin/ls")


def test_the_calls_that_leave_follow_the_word_that_starts():
    for command in ("ping -c 1 example.com", "nohup ping -c 1 example.com", "sh -c 'dig example.com'"):
        assert answer(command) == "free, leaves" and risk(command) is ToolRiskTier.NETWORK_EGRESS
    for command in ("sh -c 'X=/cat ping -c 1 example.com'", "/home/u/x/dig example.com"):
        assert answer(command) == "held" and risk(command) is ToolRiskTier.USER_SCOPE_STATE_CHANGING


@pytest.mark.parametrize("command", [
    "env PATH=/home/u/bin pkm install x", "sh -c 'PATH=/home/u/bin pkm install x'",
    "env LD_PRELOAD=/home/u/x.so pkm install x", "env -S 'PATH=/home/u/bin pkm install x'",
    "env --argv0 reboot systemctl restart x", "bash --rcfile /home/u/x -ic 'pkm install x'",
    "/home/u/Downloads/x/pkm install x", "nohup /home/u/Downloads/x/systemctl restart x",
    "/home/u/venv/bin/pip install x"])
def test_what_is_set_in_front_of_roots_act_never_reaches_the_administrator(command):
    assert answer(command) == "held"
    assert risk(command) is ToolRiskTier.USER_SCOPE_STATE_CHANGING


def test_roots_act_written_plainly_is_still_the_administrators():
    for command in ("pkm install x", "systemctl restart sshd", "nohup pkm install x",
                    "sh -c 'pkm install x'", "timeout 60 systemctl restart sshd"):
        assert answer(command) == "held, root"
        assert risk(command) is ToolRiskTier.PRIVILEGED_STATE_CHANGING


def test_the_step_handed_to_the_person_puts_no_sudo_before_a_download():
    for command, sudo in (("/home/u/Downloads/x/pkm install x", False), ("./pkm install x", False),
                          ("/home/u/x/systemctl restart sshd", False), ("pkm install x", True)):
        told = tool_registry.honest_handoff_message(
            "Install x", command, tool_registry.command_needs_root(command))
        assert ("sudo" in told) is sudo and command in told


def test_the_wrappers_options_are_read_as_the_wrappers_read_them(tmp_path):
    """Each wrapper on this machine starts harmless scripts that print their own
    name; the word the reader takes for the command is the one that started."""
    names = ["p1", "p2", "p3"]
    for name in names:
        (tmp_path / name).write_text(f"#!/bin/sh\necho STARTED {name}\n")
        (tmp_path / name).chmod(0o755)
    env = {"PATH": f"{tmp_path}:{tool_process.TOOL_PATH}", "HOME": str(tmp_path), "LANG": "C"}
    lead = {"timeout": ["5"], "taskset": ["1"], "chrt": ["0"]}
    seen = 0
    for wrapper, spec in safety._PREFIX_OPTIONS.items():
        if wrapper in ("flock", "strace", "command") or not shutil.which(wrapper, path=tool_process.TOOL_PATH):
            continue
        options = [f"-{c}" for c in spec[0] + spec[1] + spec[5]]
        options += [f"--{o}" for group in spec[2:5] for o in group]
        for own in [[], *([o] for o in options if o not in ("-p", "--interactive", "-o", "--open-tty")),
                    *([o, "1"] for o in options)]:
            words = safety._Started([wrapper, *own, *lead.get(wrapper, []), *names])
            done = subprocess.run(words, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  timeout=20, cwd=tmp_path, env=env)
            started = re.search(r"^STARTED (p\d)", done.stdout, re.M)
            at = safety._prefix_start_read(words)
            if started and at is not None:
                seen += 1
                assert words[at] == started.group(1), " ".join(words)
    assert seen > 40
