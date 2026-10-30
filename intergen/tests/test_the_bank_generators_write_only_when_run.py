# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The other bank scripts write only when they are run.

Five scripts in intergen/tests/training_bank/ did their run's work at import.
gen_class1_bank.py, gen_class465_bank.py, gen_retention_bank.py and
gen_round2_bank.py wrote their bank to sys.argv[1]; dedup_pass.py read the
banks named in sys.argv[1:-1], asked the embedding server about every entry
and wrote the survivors to sys.argv[-1]. Imported by a test run, whose own
arguments are in sys.argv, a generator wrote its bank into the working
directory under a file named after pytest's first argument ("-p"), and
dedup_pass.py tried to open that argument as a bank. Each now does that work
only when it is run as a script; imported, a generator builds its entries and
writes nothing, and dedup_pass.py reads, embeds and writes nothing.

THE TEST THAT FINDS THIS CLASS: each script imported from an empty working
directory with three argument shapes in sys.argv (pytest's own, a named output
path, a named bank followed by a named output path). Nothing may appear in the
working directory or at the output path, the named bank stays as it was, the
import raises nothing and no request leaves for the embedding server. The
control: each generator run as a script with the exclusion list writes its
bank, byte for byte the bank committed beside it; dedup_pass.py run as a
script with an empty bank named writes an empty bank at the named path. Its
committed outputs are regenerated only against the machine's embedding
server, which this directory refuses on a routine run (conftest.py).

Run with fewer than two arguments, dedup_pass.py took its last argument
for the output; with none, that was its own file, and it wrote its empty
survivors over its own source. It now writes nothing and exits 2 with a
usage line. THE TEST THAT FINDS THIS CLASS: a copy of the script, run from
a scratch directory with no argument and with one, exits 2, writes nothing
and stays byte for byte the script.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

BANK = Path(__file__).resolve().parent / "training_bank"
GENERATORS = {
    "gen_class1_bank.py": "class1_bank.jsonl",
    "gen_class465_bank.py": "class465_bank.jsonl",
    "gen_retention_bank.py": "retention_bank.jsonl",
    "gen_round2_bank.py": "round2_bank.jsonl",
}
SCRIPTS = [*GENERATORS, "dedup_pass.py"]


def _arguments(shape, bank, out):
    if shape == "pytest_arguments":
        return ["pytest", "-p", "no:cacheprovider"]
    if shape == "named_output":
        return ["pytest", str(out)]
    return ["pytest", str(bank), str(out)]


@pytest.mark.parametrize("shape", ["pytest_arguments", "named_output",
                                   "named_bank_and_output"])
@pytest.mark.parametrize("script", SCRIPTS)
def test_importing_the_script_writes_nothing(script, shape, tmp_path,
                                             monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    # One entry, so that no script's own output is byte for byte this file.
    bank = tmp_path / "named_bank.jsonl"
    bank.write_text((BANK / "retention_bank.jsonl").read_text(
        encoding="utf-8").splitlines(keepends=True)[0], encoding="utf-8")
    before = bank.read_bytes()
    out = tmp_path / "bank.jsonl"
    requests = []

    def refuse(request, *args, **kwargs):
        requests.append(request)
        raise ConnectionRefusedError("the import asked the embedding server")

    monkeypatch.chdir(work)
    monkeypatch.setattr(sys, "argv", _arguments(shape, bank, out))
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    spec = importlib.util.spec_from_file_location(
        f"{Path(script).stem}_imported", BANK / script)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        pytest.fail(f"the import raised {exc!r}")
    assert requests == [], "the import asked the embedding server"
    assert not out.exists(), f"the import wrote the bank to {out}"
    assert bank.read_bytes() == before, f"the import wrote over {bank}"
    assert sorted(p.name for p in work.iterdir()) == [], (
        "the import wrote into the working directory")
    assert callable(getattr(module, "main", None)), "the script has no main"
    if script in GENERATORS:
        assert module.entries, "the import built no entries"


@pytest.mark.parametrize("script", list(GENERATORS))
def test_the_control_run_as_a_script_it_writes_its_bank(script, tmp_path):
    out = tmp_path / "bank.jsonl"
    run = subprocess.run(
        [sys.executable, "-I", str(BANK / script), str(out),
         str(BANK / "excluded-user-texts.txt")],
        cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    assert out.read_bytes() == (BANK / GENERATORS[script]).read_bytes()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bank.jsonl"]


def test_the_control_run_as_a_script_the_dedup_pass_writes_its_survivors(
        tmp_path):
    bank = tmp_path / "empty_bank.jsonl"
    bank.write_bytes(b"")
    out = tmp_path / "bank.jsonl"
    run = subprocess.run(
        [sys.executable, "-I", str(BANK / "dedup_pass.py"), str(bank),
         str(out)],
        cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    assert out.read_bytes() == b""
    assert "entries in: 0  dropped (qualified): 0  survivors: 0" in run.stdout
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bank.jsonl",
                                                          "empty_bank.jsonl"]


@pytest.mark.parametrize("arguments", [[], ["bank.jsonl"]],
                         ids=["no_argument", "one_argument"])
def test_the_dedup_pass_run_with_fewer_than_two_arguments_writes_nothing(
        arguments, tmp_path):
    # A copy, so that a run that writes over its own source writes over the
    # copy and never over the file in the tree.
    script = tmp_path / "dedup_pass.py"
    script.write_bytes((BANK / "dedup_pass.py").read_bytes())
    before = script.read_bytes()
    run = subprocess.run([sys.executable, "-I", str(script), *arguments],
                         cwd=tmp_path, capture_output=True, text=True,
                         timeout=120)
    assert script.read_bytes() == before, "the run wrote over its own source"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["dedup_pass.py"], (
        "the run wrote a file")
    assert run.returncode == 2, run.stderr
    assert run.stderr.startswith("usage: dedup_pass.py "), run.stderr
