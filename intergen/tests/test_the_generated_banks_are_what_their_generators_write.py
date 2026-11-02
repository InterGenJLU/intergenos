# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every generated bank under intergen/tests is what its generator writes.

Six scripts under intergen/tests write a file that is committed beside them:
the five training-bank generators write their banks, and
scenario/corpus/generate_field_shapes.py writes field_shapes.json. A generator
edited without a regeneration, or a bank edited by hand, leaves the committed
file disagreeing with the script that claims to produce it, and nothing said
so.

THE TEST THAT FINDS THIS CLASS: each generator, copied out of the tree and
run as a script with python3 -I -B under two hash seeds, writes byte for byte
the file committed beside it (a training-bank generator is handed its
exclusion list, as its bank was made). field_shapes.json is a composition: its
committed form is the generator's output followed by
scripts/declare-tier-independent-scenarios.py --apply, which widens the
postures of the tier-independent scenarios, so regenerating the file alone
reverts those declarations; its case runs the declarations script, unchanged,
over a scratch corpus that holds only the generator's output. Nothing runs in
the tree and nothing is written into it. A script under intergen/tests named
gen_*, generate_* or *_gen that is not a case here fails the inventory case,
so a new generator is not left unchecked; demand_corpus/surface_flex_gen.py
is left to the demand corpus's own unit.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[1]
EXCLUSIONS = TESTS / "training_bank" / "excluded-user-texts.txt"
DECLARE = REPO / "scripts" / "declare-tier-independent-scenarios.py"
# Each generator, by its path under intergen/tests, and the file committed beside it.
BANKS = {
    "training_bank/gen_class1_bank.py": "training_bank/class1_bank.jsonl",
    "training_bank/gen_class23_bank.py": "training_bank/class23_bank.jsonl",
    "training_bank/gen_class465_bank.py": "training_bank/class465_bank.jsonl",
    "training_bank/gen_retention_bank.py": "training_bank/retention_bank.jsonl",
    "training_bank/gen_round2_bank.py": "training_bank/round2_bank.jsonl",
}
FIELD_SHAPES = ("scenario/corpus/generate_field_shapes.py", "scenario/corpus/field_shapes.json")
LEFT_TO_ITS_OWN_UNIT = {"demand_corpus/surface_flex_gen.py"}
SEEDS = ("1", "2")


def _run_copy(generator, work, seed, *args):
    """A copy of <generator> run as a script from <work> under PYTHONHASHSEED=<seed>."""
    copy = work / Path(generator).name
    shutil.copy2(TESTS / generator, copy)
    run = subprocess.run([sys.executable, "-I", "-B", str(copy), *map(str, args)], cwd=work,
                         env=dict(os.environ, PYTHONHASHSEED=seed), capture_output=True, text=True,
                         timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr


def _first_difference(committed, generated):
    a = committed.read_text(encoding="utf-8").splitlines()
    b = generated.read_text(encoding="utf-8").splitlines()
    line = next((i for i, (x, y) in enumerate(zip(a, b), 1) if x != y), min(len(a), len(b)) + 1)
    return "%s: %d committed lines against %d generated, the first difference at line %d" % (
        committed.relative_to(REPO), len(a), len(b), line)


def test_every_generator_under_intergen_tests_has_a_case():
    found = {p.relative_to(TESTS).as_posix() for p in TESTS.rglob("*.py")
             if p.name.startswith(("gen_", "generate_")) or p.stem.endswith("_gen")}
    assert found == set(BANKS) | {FIELD_SHAPES[0]} | LEFT_TO_ITS_OWN_UNIT


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("generator", list(BANKS))
def test_a_bank_is_what_its_generator_writes(generator, seed, tmp_path):
    out = tmp_path / "bank.jsonl"
    _run_copy(generator, tmp_path, seed, out, EXCLUSIONS)
    committed = TESTS / BANKS[generator]
    assert out.read_bytes() == committed.read_bytes(), _first_difference(committed, out)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([Path(generator).name, out.name])


@pytest.mark.parametrize("seed", SEEDS)
def test_field_shapes_is_its_generator_followed_by_the_declarations(seed, tmp_path, monkeypatch, capsys):
    generator, committed = FIELD_SHAPES
    work = tmp_path / "generate"
    work.mkdir()
    _run_copy(generator, work, seed)
    assert sorted(p.name for p in work.iterdir()) == ["field_shapes.json", Path(generator).name]
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    shutil.copy2(work / "field_shapes.json", corpus / "field_shapes.json")
    spec = importlib.util.spec_from_file_location("declare_tier_independent_scenarios", DECLARE)
    declare = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "path", list(sys.path))  # the script puts the repository root on it
    spec.loader.exec_module(declare)
    monkeypatch.setattr(declare, "CORPUS_DIR", str(corpus))
    monkeypatch.setattr(sys, "argv", [DECLARE.name, "--apply"])
    assert declare.main() == 0, capsys.readouterr().out
    out = corpus / "field_shapes.json"
    assert out.read_bytes() == (TESTS / committed).read_bytes(), _first_difference(TESTS / committed, out)
    assert sorted(p.name for p in corpus.iterdir()) == ["field_shapes.json"]
