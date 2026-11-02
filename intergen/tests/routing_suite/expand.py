"""Expand every class grammar into a corpus file (the generated routing suite, leg 2.2).

    python3 -m intergen.tests.routing_suite.expand --seed 20261102 --cap 2000 --out corpus.tsv

Deterministic: the same seed and cap give the same file byte for byte. The
summary on stdout names the seed, the cap and the count per class and kind.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from intergen.tests.routing_suite.grammar import (
    DEFAULT_CAP, DEFAULT_SEED, PER_TEMPLATE_BUDGET, expand_all, load_grammars, write_corpus,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="the recorded expansion seed")
    parser.add_argument("--cap", type=int, default=DEFAULT_CAP, help="positives per class (negatives a quarter, follow-ups an eighth)")
    parser.add_argument("--budget", type=int, default=PER_TEMPLATE_BUDGET, help="slot combinations drawn per template")
    parser.add_argument("--out", type=Path, required=True, help="the corpus file to write (TSV)")
    args = parser.parse_args(argv)

    grammars = load_grammars()
    corpus = expand_all(grammars, seed=args.seed, cap=args.cap, budget=args.budget)
    write_corpus(args.out, corpus)

    counts = Counter((p.grammar_class, p.kind) for p in corpus)
    templates = Counter((p.grammar_class, p.kind, p.template_id) for p in corpus)
    print(f"seed {args.seed} cap {args.cap} budget {args.budget}: {len(corpus)} phrasings from "
          f"{len(grammars)} grammars -> {args.out}")
    for class_id in sorted(grammars):
        g = grammars[class_id]
        kinds = " ".join(f"{kind} {counts.get((class_id, kind), 0)}" for kind in ("positive", "negative", "followup"))
        used = len({t for (c, _k, t) in templates if c == class_id})
        print(f"  class {class_id}: {kinds}; templates {used} of {len(g.templates)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
