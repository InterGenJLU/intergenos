# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The committed surface-flex half is its generator's output at this tree.

surface_flex.jsonl is generated from the tree's own data files by
surface_flex_gen.py, so it goes stale whenever those files change and the half
is not regenerated: an entry can name a how-to card the corpus no longer has,
and new cards and state classes go unflexed. The half is regenerated here
through surface_flex_gen.write_half, the writer main() commits it with, into a
scratch file, and compared with the committed file byte for byte, so a change
to how main() serialises the half fails here until the half is regenerated.

demand_distribution.jsonl, the other half in this directory, is authored rather
than generated, so it has no generator to compare against.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from intergen.tests.demand_corpus import surface_flex_gen

_HALF = Path(__file__).with_name("surface_flex.jsonl")


def test_committed_surface_flex_half_is_the_generators_output(tmp_path):
    committed = _HALF.read_bytes()
    scratch = tmp_path / _HALF.name
    surface_flex_gen.write_half(surface_flex_gen.build_bank(), scratch)
    generated = scratch.read_bytes()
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
