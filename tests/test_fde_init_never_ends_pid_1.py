# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The unlock initramfs's /init never ends PID 1.

WHY THIS EXISTS. installer/init/fde-init.sh is the encrypted install's /init,
PID 1. When PID 1 ends, the kernel panics ("Attempted to kill init!") and
nothing typed at the console can go on with the boot. The script ran under
`set -e` and handed PID 1 to a recovery shell at four places (`exec /bin/sh`),
with lines that said "Type 'exit' to retry init" and "cryptsetup open <device>
cryptroot && exit". Fired in qemu, each of those exits panicked the kernel, a
failing command panicked it the same way, and after the passphrase prompts the
line told the person to open the volume by hand while nothing then continued
the boot.

WHAT THIS MEASURES. The code PID 1's own process runs - the script's top level
outside every ( ) and $( ), and the bodies of the functions it calls there,
followed through the functions they call - is read command by command with
tests/init_pid1_reader.py, the reader this test shares with the live init's: it
runs no `set -e`, no `exit`, no other command that can end its script (a
word, an operand or an expansion form outside the reader's allowlist, a return
outside every function, a redirection on a special built-in), and no
`exec` but the last one, the switch to the root;
the unlock steps run in a child under `set -e`; the recovery shell is
started as a child, never exec'd; every stop the steps make says what typing
exit does, and the stops read are as many as the script writes; and the root's
init is checked (busybox run-init -n) before switch_root empties the initramfs,
with run-init linked into the image the builder packs. A parser that found no
function, no top level or no function PID 1 calls would make these checks
vacuous, so it is checked first; and each shape a reader once missed is fired
at the checks as a case, a mutation of the real script, so a check that stops
seeing it fails.
"""

import re
from pathlib import Path

import pytest

from tests.init_pid1_reader import (ERREXIT, commands, pid1_commands, pid1_ends_without_exit,
                                    pid1_runs, split,
                                    stops_that_do_not_say_what_exit_does)

ROOT = Path(__file__).resolve().parents[1]
FDE_INIT = ROOT / "installer" / "init" / "fde-init.sh"
FDE_BUILDER = ROOT / "installer" / "init" / "build-fde-initramfs.sh"


def _exits(text):
    return pid1_runs(text, "exit")


def test_the_parser_sees_the_functions_and_the_top_level():
    text = FDE_INIT.read_text()
    functions, top = split(text)
    for name in ("resolve_crypt_dev", "try_tpm2_unlock", "try_fido2_unlock"):
        assert name in functions, sorted(functions)
    assert top, "no top-level code found"
    assert top[-1][1] == "exec switch_root /newroot /sbin/init", top[-1]
    assert "restore_console()" in {where for where, _, _ in pid1_commands(text)}, (
        "the reader does not follow the top level into the functions it calls")


def test_pid_1_runs_no_set_e():
    errexit = [(where, call) for where, call in pid1_runs(FDE_INIT.read_text(), "set")
               if ERREXIT.match(call)]
    assert errexit == [], (
        f"PID 1 runs `set -e` at {errexit}: any command that fails then ends "
        "PID 1 and the kernel panics")


def test_pid_1_execs_only_the_switch_to_the_root():
    execs = pid1_runs(FDE_INIT.read_text(), "exec")
    assert [call for _, call in execs] == ["exec switch_root /newroot /sbin/init"], (
        f"PID 1 hands itself to another program at {execs}: when that program "
        "ends, PID 1 ends")


def test_pid_1_never_exits():
    exits = _exits(FDE_INIT.read_text())
    assert exits == [], f"PID 1 exits at {exits}: the kernel panics"


def test_pid_1_runs_nothing_else_that_ends_its_script():
    found = pid1_ends_without_exit(FDE_INIT.read_text())
    assert found == [], (
        f"PID 1 runs {found}: each can end busybox sh's script, and so PID 1, "
        "without the word exit, and the kernel panics")


def test_a_return_inside_a_function_pid_1_calls_is_not_refused():
    # A return there ends the function and busybox sh runs the script on after the call.
    text = FDE_INIT.read_text()
    anchor = "restore_console() {\n"
    assert text.count(anchor) == 1, anchor
    mutated = text.replace(anchor, anchor + '    [ -n "$level" ] || return 0\n')
    assert pid1_ends_without_exit(mutated) == []


def test_no_shell_replaces_the_process_that_started_it():
    exec_shell = [call for call in commands(FDE_INIT.read_text(), "exec")
                  if re.match(r"exec\s+(/bin/)?(ba|a|da)?sh\b", call)]
    assert exec_shell == [], f"a recovery shell is exec'd: {exec_shell}"


def test_the_steps_run_in_a_child_under_set_e():
    _, top = split(FDE_INIT.read_text())
    assert "( set -e; unlock_and_mount )" in [l.strip() for _, l in top], (
        "PID 1 does not run the unlock steps as a child under set -e, so a "
        "failing command is either fatal to PID 1 or not noticed at all")


def test_the_recovery_shell_is_a_child_of_pid_1():
    _, top = split(FDE_INIT.read_text())
    assert "/bin/sh" in [l.strip() for _, l in top], (
        "PID 1 starts no recovery shell of its own")


def test_every_stop_says_what_typing_exit_does():
    found = stops_that_do_not_say_what_exit_does(FDE_INIT.read_text())
    assert found == [], (
        "a recovery shell is started without saying how the boot goes on "
        f"when it ends: {found}")


def test_the_root_is_checked_before_the_switch_and_run_init_is_packed():
    functions, _ = split(FDE_INIT.read_text())
    body = "\n".join(functions["mount_root"])
    assert "run-init -n /newroot /sbin/init" in body, (
        "switch_root is reached without a dry run: an init it cannot start "
        "ends PID 1 after the initramfs is emptied")
    applets = re.search(r'^APPLETS="([^"]*)"', FDE_BUILDER.read_text(), re.MULTILINE)
    assert applets and "run-init" in applets.group(1).split(), (
        "the builder does not link run-init into the image /init runs it from")


CHILD = "    ( set -e; unlock_and_mount )\n"
FIND = '    step "find the encrypted volume"\n'
SHAPES = (
    # (the shape, the check that must find it, the line it is written after, the lines written)
    ("an exit in a one-line if at the top level", _exits, CHILD,
     '    if [ "$rc" -eq 99 ]; then exit 1; fi\n'),
    ("an exit in a function PID 1 calls", _exits, "restore_console() {\n",
     "    [ -e /nonexistent ] || exit 1\n"),
    ("a stop in a case arm", stops_that_do_not_say_what_exit_does, FIND,
     '    case "$CRYPT_NAME" in\n        "") stop_with "No name is set." ;;\n    esac\n'),
    ("a stop after ||", stops_that_do_not_say_what_exit_does, FIND,
     '    [ -n "$CRYPT_NAME" ] || stop_with "No name is set."\n'),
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
    ("eval in a function PID 1 calls", pid1_ends_without_exit, "restore_console() {\n",
     '    eval "$STEP_HOOK"\n'),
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
     "restore_console() {\n", "    return x\n"),
)


@pytest.mark.parametrize("shape, check, after, written", SHAPES, ids=[s[0] for s in SHAPES])
def test_each_shape_a_reader_once_missed_is_found(shape, check, after, written):
    text = FDE_INIT.read_text()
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
    text = FDE_INIT.read_text()
    assert text.count(CHILD) == 1, f"the child line is not in the script once: {CHILD!r}"
    mutated = text.replace(CHILD, CHILD + written)
    assert pid1_ends_without_exit(mutated) == [], f"{shape} is refused"
    assert _exits(mutated) == [], f"{shape} is read as an exit"
