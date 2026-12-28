# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A Ctrl-C where nothing is half done ends pkm with one line.

At the question about a file no package owns, in the middle of an upgrade, it
ended with a Python traceback.
"""
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_a_ctrl_c_at_a_question_ends_with_one_line(tmp_path):
    done = subprocess.run(
        [sys.executable, "-c",
         "import sys\n"
         f"sys.path.insert(0, {str(ROOT)!r})\n"
         "from pathlib import Path\n"
         "from pkm import cli\n"
         f"cli.install_root = lambda: Path({str(tmp_path)!r})\n"
         "def stopped():\n"
         "    raise KeyboardInterrupt\n"
         "cli._main = stopped\n"
         "cli.main()\n"],
        capture_output=True, text=True, timeout=60)
    assert "Traceback" not in done.stderr
    assert done.stderr.split() == (
        "pkm: stopped. What it had finished before stays as it is.".split())
    # A shell or a script still sees the interrupt it sent.
    assert done.returncode in (-signal.SIGINT, 128 + signal.SIGINT)
