# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The live medium's /init never ends PID 1, and its verity refusals stay refusals.

WHY THIS EXISTS. installer/init/init.sh is the live medium's /init, PID 1.
When PID 1 ends, the kernel panics ("Attempted to kill init!") and nothing
typed at the console can go on with the boot. The script ran under `set -e`,
and its fatal() printed "Type 'exit' to continue (no-op)." and handed PID 1 to
a shell (`exec /bin/sh`). Fired in qemu on a live medium, exit there panicked
the kernel after every fatal line -- a medium not found and each verity
refusal alike -- and a failing command panicked it the same way. A root hash
that does not match the medium did not stop at veritysetup open at all: the
verified device failed to mount, and the line said "cannot mount verified
squashfs".

WHAT THIS MEASURES. The code PID 1's own process runs - the script's top level
outside every ( ) and $( ), and the bodies of the functions it calls there,
followed through the functions they call - is read command by command with
tests/init_pid1_reader.py, the reader this test shares with the unlock init's:
it runs no `set -e`, no `exit`, no other command that can end its script (a
word, an operand or an expansion form outside the reader's allowlist, a return
outside every function, a redirection on a special built-in), and no
`exec` but the last one, the switch to the root;
the boot steps run in a child under `set -e`; the recovery shell is
started as a child, never exec'd; every stop the steps make says what typing
exit does, and the stops read are as many as the script writes; the four verity
refusals (no hash tree, veritysetup open failing, the verified device not
mounting, no root hash) refuse, say the medium is not started, and PID 1 never
runs the steps again after one; each run takes down what an earlier run left
before it verifies, /newroot lazily and first; the moves into the root come
last; and the root's init is checked (busybox run-init -n) before switch_root
empties the initramfs, with the applets the recovery runs linked into the image
the builder packs. A parser that found no function, no top level or no function
PID 1 calls would make these checks vacuous, so it is checked first; and each
shape a reader once missed is fired at the checks as a case, a mutation of the
real script, so a check that stops seeing it fails.
"""

import re
from pathlib import Path

import pytest

from tests.init_pid1_reader import (ERREXIT, commands, masked, pid1_commands,
                                    pid1_ends_without_exit, pid1_runs, split,
                                    stops_that_do_not_say_what_exit_does)

ROOT = Path(__file__).resolve().parents[1]
LIVE_INIT = ROOT / "installer" / "init" / "init.sh"
LIVE_BUILDER = ROOT / "installer" / "init" / "build-initramfs.sh"


def _exits(text):
    return pid1_runs(text, "exit")


def _top():
    return split(LIVE_INIT.read_text())[1]


def _body(name):
    functions, _ = split(LIVE_INIT.read_text())
    assert name in functions, sorted(functions)
    return "\n".join(functions[name])


def test_the_parser_sees_the_functions_and_the_top_level():
    text = LIVE_INIT.read_text()
    functions, top = split(text)
    for name in ("find_live_device", "verify_and_mount_squashfs", "write_scaffold", "boot_live"):
        assert name in functions, sorted(functions)
    assert top, "no top-level code found"
    assert top[-1][1] == "exec switch_root /newroot /sbin/init", top[-1]
    assert "info()" in {where for where, _, _ in pid1_commands(text)}, (
        "the reader does not follow the top level into the functions it calls")


def test_pid_1_runs_no_set_e():
    errexit = [(where, call) for where, call in pid1_runs(LIVE_INIT.read_text(), "set")
               if ERREXIT.match(call)]
    assert errexit == [], (
        f"PID 1 runs `set -e` at {errexit}: any command that fails then ends "
        "PID 1 and the kernel panics")


def test_pid_1_execs_only_the_switch_to_the_root():
    execs = pid1_runs(LIVE_INIT.read_text(), "exec")
    assert [call for _, call in execs] == ["exec switch_root /newroot /sbin/init"], (
        f"PID 1 hands itself to another program at {execs}: when that program "
        "ends, PID 1 ends")


def test_pid_1_never_exits():
    exits = _exits(LIVE_INIT.read_text())
    assert exits == [], f"PID 1 exits at {exits}: the kernel panics"


def test_pid_1_runs_nothing_else_that_ends_its_script():
    found = pid1_ends_without_exit(LIVE_INIT.read_text())
    assert found == [], (
        f"PID 1 runs {found}: each can end busybox sh's script, and so PID 1, "
        "without the word exit, and the kernel panics")


def test_no_shell_replaces_the_process_that_started_it():
    exec_shell = [call for call in commands(LIVE_INIT.read_text(), "exec")
                  if re.match(r"exec\s+(/bin/)?(ba|a|da)?sh\b", call)]
    assert exec_shell == [], f"a recovery shell is exec'd: {exec_shell}"


def test_the_steps_run_in_a_child_under_set_e():
    assert "( set -e; boot_live )" in [l.strip() for _, l in _top()], (
        "PID 1 does not run the boot steps as a child under set -e, so a "
        "failing command is either fatal to PID 1 or not noticed at all")


def test_the_recovery_shell_is_a_child_of_pid_1():
    assert "/bin/sh" in [l.strip() for _, l in _top()], (
        "PID 1 starts no recovery shell of its own")


def test_every_stop_says_what_typing_exit_does():
    found = stops_that_do_not_say_what_exit_does(LIVE_INIT.read_text())
    assert found == [], (
        "a recovery shell is started without saying how the boot goes on "
        f"when it ends: {found}")


def test_the_four_verity_refusals_refuse_and_say_the_medium_is_not_started():
    body = _body("verify_and_mount_squashfs")
    refusals = commands(body, "refuse")
    assert len(refusals) == 4, refusals
    for needle in ("$VERITY_HASHTREE", "veritysetup open", "did not mount", "no igos.verity.roothash="):
        assert sum(needle in c for c in refusals) == 1, (needle, refusals)
    for call in refusals:
        assert "is not started" in call, call
        assert "type exit" not in call and "Typing exit" not in call, (
            f"a verity refusal offers exit as a way on: {call}")
    lines = [l.strip() for l in body.splitlines()]
    for condition in ('if [ ! -f "$VERITY_HASHTREE" ]; then',
                      '"$ROOT_HASH"; then',
                      "if ! mount -t squashfs -o ro /dev/mapper/igos-root /run/squashfs; then"):
        assert lines.count(condition) == 1, condition
        assert lines[lines.index(condition) + 1] == "refuse \\", (
            f"the verity failure after {condition!r} is not a refusal")
    dev_marker = lines.index("if grep -q 'igos\\.dev\\.allow_unverified=1' /proc/cmdline; then")
    after_else = lines.index("else", dev_marker)
    assert lines[after_else + 1] == "refuse \\", (
        "a command line with no root hash and no dev marker is not a refusal")


def _refused_branch(text):
    lines = [l for _, l in split(text)[1]]
    start = next(i for i, l in enumerate(lines) if l.strip() == 'if [ -s "$STATE.refused" ]; then')
    indent = len(lines[start]) - len(lines[start].lstrip())
    end = next(i for i in range(start + 1, len(lines))
               if lines[i].strip() == "fi" and len(lines[i]) - len(lines[i].lstrip()) == indent)
    return [l.strip() for l in lines[start + 1:end]]


def _ways_on_after_a_refusal(text):
    """The refusal branch's lines that leave its loop or run the steps again:
    break, continue (with a count it runs the outer loop's steps) or the steps
    themselves."""
    return [l for l in _refused_branch(text) if re.search(r"\b(break|continue|boot_live)\b", masked(l))]


def test_after_a_refusal_pid_1_never_runs_the_steps_again():
    text = LIVE_INIT.read_text()
    branch = _refused_branch(text)
    assert "while :; do" in branch and "/bin/sh" in branch, branch
    assert _ways_on_after_a_refusal(text) == [], (
        f"the refusal's loop can leave or run the steps again: {branch}")
    assert any("The boot stops here" in l for l in branch), branch


def test_each_run_takes_down_what_an_earlier_run_left_before_it_verifies():
    # /newroot is detached lazily and first: after a stop inside the moves the
    # mounts moved under it hold one another, and a plain umount of any one of
    # them is refused.
    lines = [l.strip() for l in _body("verify_and_mount_squashfs").splitlines()]
    at = {}
    for key, line in (("newroot", "if mountpoint -q /newroot && ! umount -l /newroot; then"),
                      ("loop", "for m in /run/overlay /run/squashfs; do"),
                      ("umount", 'if mountpoint -q "$m" && ! umount "$m"; then'),
                      ("close", "if [ -e /dev/mapper/igos-root ] && ! veritysetup close igos-root; then"),
                      ("open", "if ! veritysetup open \\")):
        assert lines.count(line) == 1, (key, line)
        at[key] = lines.index(line)
    assert at["newroot"] < at["loop"] < at["umount"] < at["close"] < at["open"], at


def test_the_moves_into_the_root_come_last():
    steps = [l.strip() for l in _body("boot_live").splitlines() if l.strip()]
    assert steps[-3:] == ["write_scaffold", "check_root_init", "move_mounts"], steps
    scaffold = [l for l in _body("write_scaffold").splitlines() if not l.lstrip().startswith("#")]
    assert not [l for l in scaffold if "/newroot/proc" in l], (
        "the scaffold reads through /newroot/proc, so it needs the moves before it")


def test_the_build_announcement_is_optional():
    body = _body("verify_and_mount_squashfs")
    line = next(l for l in body.splitlines() if l.strip().startswith("BUILD_ID=$("))
    assert line.rstrip().endswith('|| BUILD_ID=""'), (
        f"a live filesystem with no os-release ends the steps: {line}")


def test_the_root_is_checked_before_the_switch_and_the_recovery_applets_are_packed():
    assert "run-init -n /newroot /sbin/init" in _body("check_root_init"), (
        "switch_root is reached without a dry run: an init it cannot start "
        "ends PID 1 after the initramfs is emptied")
    applets = re.search(r'^APPLETS="([^"]*)"', LIVE_BUILDER.read_text(), re.MULTILINE)
    assert applets, "the builder names no APPLETS"
    for applet in ("run-init", "mountpoint", "rm", "umount"):
        assert applet in applets.group(1).split(), (
            f"the builder does not link {applet} into the image /init runs it from")


CHILD = "    ( set -e; boot_live )\n"
SHAPES = (
    # (the shape, the check that must find it, the line it is written after, the lines written)
    ("an exit in a one-line if at the top level", _exits, CHILD,
     '    if [ "$rc" -eq 99 ]; then exit 1; fi\n'),
    ("continue 2 in the refusal loop", _ways_on_after_a_refusal, "            /bin/sh\n",
     "            continue 2\n"),
    ("a stop after ||", stops_that_do_not_say_what_exit_does, '    step "read the boot mode"\n',
     '    [ -r /proc/cmdline ] || stop_with "No command line."\n'),
    ("a return outside every function", pid1_ends_without_exit, CHILD,
     '    [ "$rc" -eq 0 ] || return 1\n'),
    ("set -u", pid1_ends_without_exit, CHILD, "    set -u\n"),
    ("set -o nounset", pid1_ends_without_exit, CHILD, "    set -o nounset\n"),
    ("eval", pid1_ends_without_exit, CHILD, '    eval "$STEP_HOOK"\n'),
    ("trap", pid1_ends_without_exit, CHILD, "    trap 'exit 1' TERM\n"),
    (". (dot)", pid1_ends_without_exit, CHILD, "    . /run/boot.conf\n"),
    ("source", pid1_ends_without_exit, CHILD, "    source /run/boot.conf\n"),
    ("a redirection on a special built-in", pid1_ends_without_exit, CHILD,
     "    : > /run/no-such-dir/boot.mark\n"),
    ("a ${name:?} expansion in a command's word", pid1_ends_without_exit, CHILD,
     '    : "${failed_step:?no step is named}"\n'),
    ("a ${name?} expansion in a command's word", pid1_ends_without_exit, CHILD,
     '    : "${failed_step?no step is named}"\n'),
    ("a ${name:?} expansion in an assignment", pid1_ends_without_exit, CHILD,
     "    failed_step=${failed_step:?no step is named}\n"),
    ("an arithmetic expansion in an assignment", pid1_ends_without_exit, CHILD,
     "    rc=$((rc / 0))\n"),
    ("an arithmetic expansion in a test", pid1_ends_without_exit, CHILD,
     '    [ "$((rc / 0))" -eq 0 ]\n'),
    ("readonly", pid1_ends_without_exit, CHILD, "    readonly rc\n"),
    ("command eval", pid1_ends_without_exit, CHILD,
     "    [ \"$rc\" -eq 0 ] || command eval 'exit 1'\n"),
    ("command exit", _exits, CHILD, '    [ "$rc" -eq 0 ] || command exit 1\n'),
    ("export of a word that is not a name", pid1_ends_without_exit, CHILD, "    export 1x=2\n"),
    ("local outside every function", pid1_ends_without_exit, CHILD, "    local rc\n"),
    ("unset with an option it does not take", pid1_ends_without_exit, CHILD, "    unset -z rc\n"),
    ("break 0", pid1_ends_without_exit, CHILD, "    break 0\n"),
    ("continue 0", pid1_ends_without_exit, CHILD, "    continue 0\n"),
    ("shift with a word that is not a number", pid1_ends_without_exit, CHILD, "    shift x\n"),
    ("a ${1:=word} expansion, an assignment to a positional parameter", pid1_ends_without_exit, CHILD,
     '    : "${1:=none}"\n'),
    ("a ${name:offset} expansion whose arithmetic fails", pid1_ends_without_exit, CHILD,
     '    : "${rc:1/0}"\n'),
    ("a quoted command word", pid1_ends_without_exit, CHILD, "    \"eval\" 'exit 1'\n"),
    ("an escaped command word", pid1_ends_without_exit, CHILD, "    \\eval 'exit 1'\n"),
    ("an expansion PID 1 does not run in the word of a ${name:-word}", pid1_ends_without_exit, CHILD,
     '    : "${failed_step:-${rc:1/0}}"\n'),
    ("return with a word that is not a number, in a function PID 1 calls", pid1_ends_without_exit,
     "info() {\n", "    return x\n"),
)


@pytest.mark.parametrize("shape, check, after, written", SHAPES, ids=[s[0] for s in SHAPES])
def test_each_shape_a_reader_once_missed_is_found(shape, check, after, written):
    text = LIVE_INIT.read_text()
    assert text.count(after) == 1, f"the case's anchor is not in the script once: {after!r}"
    assert check(text) == [], "the script itself shows the shape"
    assert check(text.replace(after, after + written)), f"{shape} is not found"


NOT_ENDINGS = (
    # (the shape, the lines written after the child line): busybox sh runs on after each, so none is refused
    ("a ${name:?} in single quotes", "    echo '${failed_step:?}'\n"),
    ("a ${name:-word}", '    echo "${failed_step:-none}"\n'),
    ("a ${name:?} in a command substitution", '    echo "$(: ${failed_step:?})"\n'),
    ("an arithmetic expansion in a child", "    ( rc=$((rc / 0)) )\n"),
    ("command -v", "    command -v cryptsetup >/dev/null\n"),
)


@pytest.mark.parametrize("shape, written", NOT_ENDINGS, ids=[s[0] for s in NOT_ENDINGS])
def test_each_shape_busybox_sh_runs_on_after_is_not_refused(shape, written):
    text = LIVE_INIT.read_text()
    assert text.count(CHILD) == 1, f"the child line is not in the script once: {CHILD!r}"
    mutated = text.replace(CHILD, CHILD + written)
    assert pid1_ends_without_exit(mutated) == [], f"{shape} is refused"
    assert _exits(mutated) == [], f"{shape} is read as an exit"
