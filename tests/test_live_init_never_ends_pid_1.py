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

WHAT THIS MEASURES. The script's own top level - the code PID 1 runs, outside
every function body - is read line by line: it runs no `set -e`, no `exit`, and
no `exec` but the last one, the switch to the root; the boot steps run in a
child under `set -e`; the recovery shell is started as a child, never exec'd;
every stop the steps make says what typing exit does; the four verity refusals
(no hash tree, veritysetup open failing, the verified device not mounting, no
root hash) refuse, say the medium is not started, and PID 1 never runs the
steps again after one; each run takes down what an earlier run left before it
verifies, /newroot lazily and first; the moves into the root come last; and
the root's init is checked (busybox run-init -n) before switch_root empties the
initramfs, with the applets the recovery runs linked into the image the builder
packs. A parser that found no function or no top level would make these checks
vacuous, so it is checked first.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIVE_INIT = ROOT / "installer" / "init" / "init.sh"
LIVE_BUILDER = ROOT / "installer" / "init" / "build-initramfs.sh"

# The line reader of tests/test_fde_init_never_ends_pid_1.py, the same code but
# for _calls, which here also reads a call made in a case arm ("*) stop_with"):
# pytest runs this tree with --import-mode=importlib, so one test file cannot
# import another by name.
FUNC_OPEN = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\(\) \{$")
FUNC_ONE_LINE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\(\) \{.*\}$")


def _split(text):
    """(functions, top) of a shell script written with column-0 function
    definitions: functions maps a name to its body lines; top is the list of
    (line number, line) outside every body, comments and blanks left out."""
    functions, top, current = {}, [], None
    for number, line in enumerate(text.splitlines(), 1):
        if current is not None:
            if line == "}":
                current = None
            else:
                functions[current].append(line)
            continue
        m = FUNC_OPEN.match(line)
        if m:
            current = m.group(1)
            functions[current] = []
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or FUNC_ONE_LINE.match(line):
            continue
        top.append((number, line))
    assert current is None, f"the body of {current}() never closes"
    return functions, top


def _calls(text, name):
    """The full text of every call of the function name, continuation lines
    joined."""
    joined = re.sub(r"\\\n\s*", " ", text)
    return [m.group(0) for m in re.finditer(
        rf"^[^\S\n]*(?:[^\n#()]*\)[^\S\n]*)?{name}\b[^\n]*", joined, re.MULTILINE)]


def _unquoted(line):
    """The line with its quoted text taken out: words inside a string are
    printed, not run."""
    return re.sub(r"\"(?:[^\"\\]|\\.)*\"|'[^']*'", "''", line)


def _top():
    return _split(LIVE_INIT.read_text())[1]


def _body(name):
    functions, _ = _split(LIVE_INIT.read_text())
    assert name in functions, sorted(functions)
    return "\n".join(functions[name])


def test_the_parser_sees_the_functions_and_the_top_level():
    functions, top = _split(LIVE_INIT.read_text())
    for name in ("find_live_device", "verify_and_mount_squashfs", "write_scaffold", "boot_live"):
        assert name in functions, sorted(functions)
    assert top, "no top-level code found"
    assert top[-1][1] == "exec switch_root /newroot /sbin/init", top[-1]


def test_pid_1_runs_no_set_e():
    errexit = [(n, l) for n, l in _top() if re.match(r"\s*set\s+-[A-Za-z]*e", l)]
    assert errexit == [], (
        f"PID 1 runs `set -e` at {errexit}: any command that fails then ends "
        "PID 1 and the kernel panics")


def test_pid_1_execs_only_the_switch_to_the_root():
    execs = [(n, l.strip()) for n, l in _top() if re.match(r"\s*exec\b", l)]
    assert [l for _, l in execs] == ["exec switch_root /newroot /sbin/init"], (
        f"PID 1 hands itself to another program at {execs}: when that program "
        "ends, PID 1 ends")


def test_pid_1_never_exits():
    exits = [(n, l) for n, l in _top()
             if re.search(r"(^|[;&|]\s*)exit\b", _unquoted(l).strip())]
    assert exits == [], f"PID 1 exits at {exits}: the kernel panics"


def test_no_shell_replaces_the_process_that_started_it():
    exec_shell = [l for l in LIVE_INIT.read_text().splitlines()
                  if re.match(r"\s*exec\s+(/bin/)?(ba|a|da)?sh\b", l)]
    assert exec_shell == [], f"a recovery shell is exec'd: {exec_shell}"


def test_the_steps_run_in_a_child_under_set_e():
    assert "( set -e; boot_live )" in [l.strip() for _, l in _top()], (
        "PID 1 does not run the boot steps as a child under set -e, so a "
        "failing command is either fatal to PID 1 or not noticed at all")


def test_the_recovery_shell_is_a_child_of_pid_1():
    assert "/bin/sh" in [l.strip() for _, l in _top()], (
        "PID 1 starts no recovery shell of its own")


def test_every_stop_says_what_typing_exit_does():
    stops = [c for c in _calls(LIVE_INIT.read_text(), "stop_with") if c.strip() != "stop_with() {"]
    text = LIVE_INIT.read_text()
    assert stops and len(stops) == len(re.findall(r"\bstop_with \\$", text, re.MULTILINE)), stops
    for call in stops:
        assert "type exit" in call or "Typing exit" in call, (
            "a recovery shell is started without saying how the boot goes on "
            f"when it ends: {call}")


def test_the_four_verity_refusals_refuse_and_say_the_medium_is_not_started():
    body = _body("verify_and_mount_squashfs")
    refusals = [c for c in _calls(body, "refuse")]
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


def _refused_branch():
    lines = [l for _, l in _top()]
    start = next(i for i, l in enumerate(lines) if l.strip() == 'if [ -s "$STATE.refused" ]; then')
    indent = len(lines[start]) - len(lines[start].lstrip())
    end = next(i for i in range(start + 1, len(lines))
               if lines[i].strip() == "fi" and len(lines[i]) - len(lines[i].lstrip()) == indent)
    return [l.strip() for l in lines[start + 1:end]]


def test_after_a_refusal_pid_1_never_runs_the_steps_again():
    branch = _refused_branch()
    assert "while :; do" in branch and "/bin/sh" in branch, branch
    assert not [l for l in branch if re.search(r"\b(break|boot_live)\b", _unquoted(l))], (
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
