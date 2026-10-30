# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The committed surface-flex half is its generator's output at this tree.

surface_flex.jsonl is generated from the tree's own data files by
surface_flex_gen.py, so it goes stale whenever those files change and the half
is not regenerated: an entry can name a how-to card the corpus no longer has,
and new cards and state classes go unflexed. The half is regenerated here in
memory, serialised as the generator's main() writes it, and compared with the
committed file byte for byte.

demand_distribution.jsonl, the other half in this directory, is authored rather
than generated, so it has no generator to compare against.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from intergen.tests.demand_corpus import surface_flex_gen

_HALF = Path(__file__).with_name("surface_flex.jsonl")


def _generated_bytes() -> bytes:
    # the serialisation of surface_flex_gen.main(): one JSON object per line
    return "".join(json.dumps(e, ensure_ascii=False) + "\n"
                   for e in surface_flex_gen.build_bank()).encode("utf-8")


def test_committed_surface_flex_half_is_the_generators_output():
    committed = _HALF.read_bytes()
    generated = _generated_bytes()
    if committed == generated:
        return
    old = committed.decode("utf-8").splitlines()
    new = generated.decode("utf-8").splitlines()
    first = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b),
                 min(len(old), len(new)))
    pytest.fail(
        f"{_HALF.name} is not its generator's output at this tree: "
        f"{len(old)} committed lines against {len(new)} generated, the first "
        f"difference at line {first + 1}. Regenerate it with: python3 "
        f"intergen/tests/demand_corpus/surface_flex_gen.py", pytrace=False)
