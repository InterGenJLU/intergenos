#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The CUDA engine's benchmark hold puts back what it found.

packages/compute/llama-cpp-cuda/docs/CUDA-ENGINE.md tells the person to hold
the assistant down while they benchmark (``systemctl --user mask --now``) and
to put it back afterwards. The application's OFF is that same mask, with the
unit's enablement left in place, so a restore that always unmasked and started
the unit turned an assistant the person had switched off back on, now and at
every later login, and started one that was not running at all.

The hold now reads ``is-enabled`` and ``is-active`` before it masks. It lifts
its mask unless it read the unit masked (an OFF stays off) or read nothing (a
restore run without the readings leaves the hold in place), and it starts the
unit only when it read it active. A runtime mask (``masked-runtime``) is not an
OFF: the restore lifts the hold's own mask and the runtime one stays.

The document's own fenced block is run under bash with PATH set to a directory
that holds only two stand-ins: ``systemctl`` and ``nvidia-smi``. The
``systemctl`` stand-in keeps one unit's state for the verbs the block uses, as
systemd does: a mask leaves the enablement in place and an unmask brings it
back, an unmask lifts the persistent mask and leaves a runtime one,
``is-enabled`` reads masked over masked-runtime over either, and a masked unit
refuses a start. Any other verb, option or unit exits 99, so a new command in the block
fails here until the stand-in models it. The ``nvidia-smi`` stand-in records
the unit's state when the block reads the GPU, inside the hold. The stand-in's
unit-file answers are compared with systemd's own install logic, run offline
in the global scope of a scratch root; its runtime verbs are modelled.
"""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DOC = REPO_ROOT / "packages/compute/llama-cpp-cuda/docs/CUDA-ENGINE.md"
UNIT_FILE = REPO_ROOT / "intergen/data/intergen.service"
MASK = "systemctl --user mask --now intergen.service"
BENCHMARKS = "# ... run both benchmarks ..."
SYSTEMCTL = "/usr/bin/systemctl"
DEFAULT_TARGET = "/usr/lib/systemd/user/default.target"

_SYSTEMCTL_STANDIN = r'''
import json
import os
import sys

STATE = os.environ["HOLD_STANDIN_STATE"]
UNIT = "intergen.service"


def main(argv):
    with open(STATE) as fh:
        s = json.load(fh)
    s["calls"].append(argv)
    args = list(argv)
    rc = run(s, args)
    with open(STATE, "w") as fh:
        json.dump(s, fh)
    return rc


def unmodelled(argv):
    print("systemctl stand-in: not modelled: " + " ".join(argv), file=sys.stderr)
    return 99


def run(s, args):
    argv = list(args)
    if args[:1] != ["--user"]:
        return unmodelled(argv)
    args = args[1:]
    now = "--now" in args
    if now:
        args.remove("--now")
    if len(args) != 2 or args[1] != UNIT or args[0].startswith("-"):
        return unmodelled(argv)
    verb = args[0]
    if now and verb != "mask":
        return unmodelled(argv)
    if verb == "is-enabled":
        if s["masked"]:
            word = "masked"
        elif s["runtime_masked"]:
            word = "masked-runtime"
        else:
            word = "enabled" if s["enabled"] else "disabled"
        print(word)
        return 0 if word == "enabled" else 1
    if verb == "is-active":
        print("active" if s["active"] else "inactive")
        return 0 if s["active"] else 3
    if verb == "mask":
        s["masked"] = True
        if now:
            s["active"] = False
        return 0
    if verb == "unmask":
        s["masked"] = False
        return 0
    if verb == "start":
        if s["masked"] or s["runtime_masked"]:
            print("Failed to start intergen.service: Unit intergen.service is masked.",
                  file=sys.stderr)
            return 1
        s["active"] = True
        return 0
    return unmodelled(argv)


sys.exit(main(sys.argv[1:]))
'''

_NVIDIA_SMI_STANDIN = r'''
import json
import os
import sys

STATE = os.environ["HOLD_STANDIN_STATE"]
with open(STATE) as fh:
    s = json.load(fh)
s["gpu_reads"].append({"argv": sys.argv[1:], "masked": s["masked"], "active": s["active"]})
with open(STATE, "w") as fh:
    json.dump(s, fh)
print("memory.used [MiB], memory.free [MiB]")
print("0 MiB, 8192 MiB")
'''


def _fenced_blocks(lines):
    blocks, current = [], None
    for line in lines:
        mark = line.strip()
        if current is None and mark == "```sh":
            current = []
        elif current is not None and mark == "```":
            blocks.append(current)
            current = None
        elif current is not None:
            current.append(line)
    return blocks


def _holds():
    lines = DOC.read_text(encoding="utf-8").splitlines()
    return [b for b in _fenced_blocks(lines) if any(line.strip() == MASK for line in b)]


def _hold():
    holds = _holds()
    if len(holds) != 1:
        raise AssertionError(f"{DOC.name} holds {len(holds)} fenced blocks with {MASK!r}, not 1")
    return holds[0]


class _Scratch:
    """A directory with the two stand-ins and the unit's state."""

    def __init__(self, tmp, *, enabled, masked, active, runtime_masked=False):
        self.tmp = Path(tmp)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name, text in (("systemctl", _SYSTEMCTL_STANDIN), ("nvidia-smi", _NVIDIA_SMI_STANDIN)):
            path = self.bin / name
            path.write_text(f"#!{sys.executable} -IB\n" + text, encoding="utf-8")
            path.chmod(0o755)
        self.state = self.tmp / "state.json"
        self.state.write_text(json.dumps({"enabled": enabled, "masked": masked, "active": active,
                                          "runtime_masked": runtime_masked,
                                          "calls": [], "gpu_reads": []}), encoding="utf-8")
        self.env = {"PATH": str(self.bin), "HOME": str(self.tmp), "LC_ALL": "C",
                    "HOLD_STANDIN_STATE": str(self.state)}

    def bash(self, lines, name):
        script = self.tmp / name
        script.write_text(textwrap.dedent("\n".join(lines)) + "\n", encoding="utf-8")
        return subprocess.run(["/bin/bash", str(script)], env=self.env, cwd=self.tmp,
                              capture_output=True, text=True, timeout=60)

    def systemctl(self, *args):
        return subprocess.run([str(self.bin / "systemctl"), *args], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def read(self):
        return json.loads(self.state.read_text(encoding="utf-8"))


class TheBenchmarkHoldPutsBackWhatItFound(unittest.TestCase):

    def test_the_document_holds_the_assistant_down_in_one_block(self):
        block = _hold()
        self.assertIn(BENCHMARKS, [line.strip() for line in block])

    def held(self, *, enabled, masked, active, runtime_masked=False):
        """The person runs the document's block in one terminal from this state:
        the state it ends in and what the GPU read saw."""
        with tempfile.TemporaryDirectory() as tmp:
            scratch = _Scratch(tmp, enabled=enabled, masked=masked, active=active,
                               runtime_masked=runtime_masked)
            r = scratch.bash(_hold(), "hold.sh")
            s = scratch.read()
        self.assertEqual((r.returncode, r.stderr), (0, ""), r.stdout)
        self.assertEqual(len(s["gpu_reads"]), 1, s["calls"])
        read = s["gpu_reads"][0]
        self.assertEqual((read["masked"], read["active"]), (True, False),
                         "the GPU is read while the unit is masked and stopped")
        return {k: s[k] for k in ("enabled", "masked", "active", "runtime_masked")}

    def assertPutBack(self, **before):
        before.setdefault("runtime_masked", False)
        self.assertEqual(self.held(**before), before)

    def test_an_assistant_turned_off_stays_off(self):
        self.assertPutBack(enabled=True, masked=True, active=False)

    def test_an_assistant_turned_off_before_it_was_ever_on_stays_off(self):
        self.assertPutBack(enabled=False, masked=True, active=False)

    def test_a_running_assistant_comes_back(self):
        self.assertPutBack(enabled=True, masked=False, active=True)

    def test_an_assistant_stopped_for_the_session_stays_stopped(self):
        self.assertPutBack(enabled=True, masked=False, active=False)

    def test_an_assistant_never_turned_on_stays_stopped(self):
        self.assertPutBack(enabled=False, masked=False, active=False)

    def test_an_assistant_running_for_the_session_comes_back_as_it_was(self):
        self.assertPutBack(enabled=False, masked=False, active=True)

    def test_a_runtime_mask_stays_a_runtime_mask(self):
        """A mask the person made with --runtime ends at the next boot; the
        restore must not leave the hold's persistent mask behind it."""
        self.assertPutBack(enabled=True, masked=False, runtime_masked=True, active=False)

    def test_a_restore_with_nothing_read_leaves_the_hold_in_place(self):
        """The last lines run in a terminal where the first two never ran: the
        unit stays masked and stopped rather than being lifted unread."""
        block = _hold()
        at = [line.strip() for line in block].index(BENCHMARKS)
        with tempfile.TemporaryDirectory() as tmp:
            scratch = _Scratch(tmp, enabled=True, masked=False, active=True)
            first = scratch.bash(block[:at + 1], "hold.sh")
            second = scratch.bash(block[at + 1:], "restore.sh")
            s = scratch.read()
        self.assertEqual((first.returncode, first.stderr), (0, ""))
        self.assertEqual((second.returncode, second.stderr), (0, ""))
        self.assertEqual((s["enabled"], s["masked"], s["active"]), (True, True, False))


class TheSystemctlStandInAnswers(unittest.TestCase):
    """The instrument: the stand-in answers each verb the block uses, refuses a
    masked unit's start, and fails what it does not model."""

    def test_it_answers_and_refuses_a_masked_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            sc = _Scratch(tmp, enabled=True, masked=False, active=False)
            self.assertEqual(sc.systemctl("--user", "start", "intergen.service").returncode, 0)
            r = sc.systemctl("--user", "is-active", "intergen.service")
            self.assertEqual((r.stdout, r.returncode), ("active\n", 0))
            self.assertEqual(sc.systemctl("--user", "mask", "--now", "intergen.service").returncode, 0)
            r = sc.systemctl("--user", "is-active", "intergen.service")
            self.assertEqual((r.stdout, r.returncode), ("inactive\n", 3))
            r = sc.systemctl("--user", "is-enabled", "intergen.service")
            self.assertEqual((r.stdout, r.returncode), ("masked\n", 1))
            r = sc.systemctl("--user", "start", "intergen.service")
            self.assertEqual(r.returncode, 1)
            self.assertIn("is masked", r.stderr)
            self.assertEqual(sc.systemctl("--user", "unmask", "intergen.service").returncode, 0)
            r = sc.systemctl("--user", "is-enabled", "intergen.service")
            self.assertEqual((r.stdout, r.returncode), ("enabled\n", 0))
            self.assertEqual(sc.read()["active"], False)
            self.assertEqual(sc.systemctl("--user", "enable", "intergen.service").returncode, 99)
            self.assertEqual(sc.systemctl("--user", "start", "intergen").returncode, 99)

    @unittest.skipUnless(os.access(SYSTEMCTL, os.X_OK) and os.path.exists(DEFAULT_TARGET),
                         "systemd's systemctl and default.target are needed for the comparison")
    def test_its_unit_file_answers_are_systemds(self):
        """mask, unmask and is-enabled from an enabled unit, a disabled one and
        an enabled one under a runtime mask, against systemctl's own install
        logic (offline: --global --root of a scratch root holding the shipped
        unit file)."""
        steps = (("is-enabled",), ("mask",), ("is-enabled",), ("unmask",), ("is-enabled",))
        for enabled, runtime in ((True, False), (False, False), (True, True)):
            with self.subTest(enabled=enabled, runtime_mask=runtime), \
                    tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp, "root")
                lib = root / "usr/lib/systemd/user"
                lib.mkdir(parents=True)
                (lib / "intergen.service").write_bytes(UNIT_FILE.read_bytes())
                (lib / "default.target").write_bytes(Path(DEFAULT_TARGET).read_bytes())
                env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "LC_ALL": "C"}

                def real(verb, *options):
                    r = subprocess.run([SYSTEMCTL, "--global", f"--root={root}", verb, *options,
                                        "intergen.service"], env=env, capture_output=True,
                                       text=True, timeout=60)
                    return (r.stdout.strip() if verb == "is-enabled" else ""), r.returncode

                if enabled:
                    self.assertEqual(real("enable")[1], 0)
                if runtime:
                    self.assertEqual(real("mask", "--runtime")[1], 0)
                sc = _Scratch(_mkdir(tmp, "standin"), enabled=enabled, masked=False, active=False,
                              runtime_masked=runtime)

                def standin(verb):
                    r = sc.systemctl("--user", verb, "intergen.service")
                    return (r.stdout.strip() if verb == "is-enabled" else ""), r.returncode

                for (verb,) in steps:
                    self.assertEqual(standin(verb), real(verb), verb)


def _mkdir(tmp, name):
    path = Path(tmp, name)
    path.mkdir()
    return path


if __name__ == "__main__":
    unittest.main()
