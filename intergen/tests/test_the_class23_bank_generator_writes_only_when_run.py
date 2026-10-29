# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The class 2/3 bank generator writes its bank only when it is run.

intergen/tests/training_bank/gen_class23_bank.py built its bank and wrote it
to sys.argv[1] at import. Imported by a test run, whose own arguments are in
sys.argv, it wrote the bank into the working directory under a file named
after pytest's first argument ("-p"). It now writes only when it is run as a
script; imported, it builds its entries and writes nothing.

THE TEST THAT FINDS THIS CLASS: the module imported with pytest's argument
shape and with a named output path in sys.argv, from an empty working
directory; nothing may appear there or at the path. The control: the same
file run as a script with the exclusion list writes the bank, byte for byte
the bank committed beside it.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

BANK = Path(__file__).resolve().parent / "training_bank"
GENERATOR = BANK / "gen_class23_bank.py"


@pytest.mark.parametrize("named", [False, True],
                         ids=["pytest_arguments", "named_output"])
def test_importing_the_generator_writes_nothing(named, tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    out = tmp_path / "bank.jsonl"
    monkeypatch.chdir(work)
    monkeypatch.setattr(sys, "argv", ["pytest", str(out)] if named
                        else ["pytest", "-p", "no:cacheprovider"])
    spec = importlib.util.spec_from_file_location("gen_class23_bank_imported",
                                                  GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert not out.exists(), f"the import wrote the bank to {out}"
    assert sorted(p.name for p in work.iterdir()) == [], (
        "the import wrote into the working directory")
    assert module.entries, "the import built no entries"


def test_the_control_run_as_a_script_it_writes_its_bank(tmp_path):
    out = tmp_path / "bank.jsonl"
    run = subprocess.run(
        [sys.executable, "-I", str(GENERATOR), str(out),
         str(BANK / "excluded-user-texts.txt")],
        cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    assert out.read_bytes() == (BANK / "class23_bank.jsonl").read_bytes()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bank.jsonl"]
