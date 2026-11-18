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

WHAT THIS MEASURES. The script's own top level - the code PID 1 runs, outside
every function body - is read line by line: it runs no `set -e`, no `exit`, and
no `exec` but the last one, the switch to the root; the unlock steps run in a
child under `set -e`; the recovery shell is started as a child, never exec'd;
every stop the steps make says what typing exit does; and the root's init is
checked (busybox run-init -n) before switch_root empties the initramfs, with
run-init linked into the image the builder packs. A parser that found no
function or no top level would make these checks vacuous, so it is checked
first.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FDE_INIT = ROOT / "installer" / "init" / "fde-init.sh"
FDE_BUILDER = ROOT / "installer" / "init" / "build-fde-initramfs.sh"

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
    return [m.group(0) for m in re.finditer(rf"^\s*{name}\b[^\n]*", joined, re.MULTILINE)]


def test_the_parser_sees_the_functions_and_the_top_level():
    functions, top = _split(FDE_INIT.read_text())
    for name in ("resolve_crypt_dev", "try_tpm2_unlock", "try_fido2_unlock"):
        assert name in functions, sorted(functions)
    assert top, "no top-level code found"
    assert top[-1][1] == "exec switch_root /newroot /sbin/init", top[-1]


def test_pid_1_runs_no_set_e():
    _, top = _split(FDE_INIT.read_text())
    errexit = [(n, l) for n, l in top if re.match(r"\s*set\s+-[A-Za-z]*e", l)]
    assert errexit == [], (
        f"PID 1 runs `set -e` at {errexit}: any command that fails then ends "
        "PID 1 and the kernel panics")


def test_pid_1_execs_only_the_switch_to_the_root():
    _, top = _split(FDE_INIT.read_text())
    execs = [(n, l.strip()) for n, l in top if re.match(r"\s*exec\b", l)]
    assert [l for _, l in execs] == ["exec switch_root /newroot /sbin/init"], (
        f"PID 1 hands itself to another program at {execs}: when that program "
        "ends, PID 1 ends")


def _unquoted(line):
    """The line with its quoted text taken out: words inside a string are
    printed, not run."""
    return re.sub(r"\"(?:[^\"\\]|\\.)*\"|'[^']*'", "''", line)


def test_pid_1_never_exits():
    _, top = _split(FDE_INIT.read_text())
    exits = [(n, l) for n, l in top
             if re.search(r"(^|[;&|]\s*)exit\b", _unquoted(l).strip())]
    assert exits == [], f"PID 1 exits at {exits}: the kernel panics"


def test_no_shell_replaces_the_process_that_started_it():
    exec_shell = [l for l in FDE_INIT.read_text().splitlines()
                  if re.match(r"\s*exec\s+(/bin/)?(ba|a|da)?sh\b", l)]
    assert exec_shell == [], f"a recovery shell is exec'd: {exec_shell}"


def test_the_steps_run_in_a_child_under_set_e():
    _, top = _split(FDE_INIT.read_text())
    assert "( set -e; unlock_and_mount )" in [l.strip() for _, l in top], (
        "PID 1 does not run the unlock steps as a child under set -e, so a "
        "failing command is either fatal to PID 1 or not noticed at all")


def test_the_recovery_shell_is_a_child_of_pid_1():
    _, top = _split(FDE_INIT.read_text())
    assert "/bin/sh" in [l.strip() for _, l in top], (
        "PID 1 starts no recovery shell of its own")


def test_every_stop_says_what_typing_exit_does():
    text = FDE_INIT.read_text()
    stops = [c for c in _calls(text, "stop_with") if c.strip() != "stop_with() {"]
    assert len(stops) >= 5, stops
    for call in stops:
        assert "type exit" in call or "Typing exit" in call, (
            "a recovery shell is started without saying how the boot goes on "
            f"when it ends: {call}")


def test_the_root_is_checked_before_the_switch_and_run_init_is_packed():
    functions, _ = _split(FDE_INIT.read_text())
    body = "\n".join(functions["mount_root"])
    assert "run-init -n /newroot /sbin/init" in body, (
        "switch_root is reached without a dry run: an init it cannot start "
        "ends PID 1 after the initramfs is emptied")
    applets = re.search(r'^APPLETS="([^"]*)"', FDE_BUILDER.read_text(), re.MULTILINE)
    assert applets and "run-init" in applets.group(1).split(), (
        "the builder does not link run-init into the image /init runs it from")
