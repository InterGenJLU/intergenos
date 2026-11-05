# The routing suite

The generated routing suite asserts the assistant's **route**, never its reply:
for every class of the assistant's standard, the phrasings a template expander
generates must reach an allowed answerer and never a forbidden one, and the
per-stage run of the ladder must show which earlier stage claims a later
stage's phrasings (the capture matrix).

## contract.tsv — the contract table (leg 2.1)

One row per class of the standard. The answerers are named as the decision
trace spells them, in four vocabularies, each derived from the tree by
`contract.py` and checked by `test_routing_suite_contract.py`:

| column | vocabulary | derived from |
|---|---|---|
| `allowed_sources`, `forbidden_sources` | route `source` values | `intergen/router.py` (`source="…"`, `_record(…, "…")`) |
| `allowed_stages`, `forbidden_stages` | ladder stage names in the trail | `intergen/router.py` (`_stage("…")`) |
| `allowed_intents`, `forbidden_intents` | keyword and semantic intents | `intergen/intents.py` (`register_…("…")`) |
| `allowed_tools`, `forbidden_tools` | tool modules | `intergen/tools/*.py` defining a `BaseTool` |

`group` is `deterministic` (classes 2, 3, 8, 4, 6, 9: the route decides the
answer) or `acting` (classes 1, 7, 5, 10: the acting turn's route is the
assertion; the consent predicate belongs to the replay battery).
`required_argument` names what the tool call must carry for the referent rule
(a package name, the named subject); `-` means none. `near_miss_classes` lists
the classes whose phrasings share words with this one, so the generator's
negative templates and the capture matrix know which confusions to measure.
`note` restates the standard's words for the row.

A cell is a comma-separated set; `-` is the empty set. The table carries no
phrasing: the held-out seed set is never read by anything in this directory.

## grammars/ and grammar.py — the template expander (leg 2.2)

One grammar file per class (`class<N>.grammar`), with the shared slots in
`_common.grammar`. A grammar file is plain text:

```
class 2
slot time = _ | now | right now            # alternatives; _ is the empty one
template 2.p01 = {lead_q} {running_q} {time}{q}
negative 2.n01 class=3 = {lead_q} {nm_space}{q}   # a near-miss of another class
followup 2.f01 prior=2.p01 = and {followup2}{q}   # runs after a prior turn
```

A positive template is a phrasing of the grammar's class; a negative is a
near-miss labelled with the class it belongs to (one of the contract's
`near_miss_classes` for that grammar — the test holds the two tables together);
a follow-up names the positive template whose canonical expansion precedes it.
The forms every grammar carries: a question, an imperative or elliptical form,
a compound, a negated-web form (`{noweb}`: the person forbids the web answerer,
property P3's direction), and a follow-up.

`grammar.py` expands a grammar deterministically from a seed: every slot
combination of a template is enumerated when there are few, drawn with the
seeded generator when there are many (`PER_TEMPLATE_BUDGET`), and every second
combination also gets one perturbation — a casing variant (`CASES`) or one typo
from the fixed set (`TYPO_OPS`: a dropped letter, a swapped pair, a doubled
letter, on one word of four or more letters). The perturbations are two more
positions in the choice sequence, so `render(grammar, template, choices)`
reproduces any phrasing from its recorded choices, and `shrink_candidates`
yields the one-step-smaller sequences the shrinker walks. Per class the
positives are capped (`DEFAULT_CAP`, 2,000), negatives at a quarter and
follow-ups at an eighth, taken round-robin across templates so no template is
starved. `python3 -m intergen.tests.routing_suite.expand --out corpus.tsv`
writes the corpus (`CORPUS_COLUMNS`); the same seed gives the same file.

The held-out rule is mechanised outside this directory: nothing here reads the
seed set, and a check run after generation asserts that no generated phrasing
equals a seed-set line (it prints counts and template ids only).

## harness.py — the whole ladder and the per-stage walk (leg 2.3)

`harness.py` routes every phrasing of a corpus in process, with no network (every
socket connect refused and counted), no dispatch (the tool registry's `execute`
captured), no model (the model client's entry points answer a fixed string) and
no embedder (the semantic stage never clears a threshold), and no memory store
and no state cache. `STUBS` names every stub, and every summary
carries it. Each phrasing gives one JSON row per floor (`lock_dispatch` True, the
locked 2B floor, and False, the native floors) with two runs:

* `whole`: `route()` with `decide_only` (the streaming surface's decision), its
  source, the trail, the tools it dispatched, the intents its matches returned,
  and the ladder's own stage records (`glass.path_stage`, observed and passed on);
* `walk`: the tree's own `_route_impl`, rewritten in memory so that every
  `return` is a recorded claim and the ladder walks on. Every stage is reached
  with its own arguments and decided by the ladder's own gate. A stage's verdict
  is CLAIMED, DECLINED, SKIPPED (its gate false, named by the ladder's reason)
  or ERROR (its method raised; the walk goes on past it).

A follow-up's prior turn is routed whole first. The rows carry no reply text, no
timing and no per-call identifier, and `random` is seeded before every route, so
two runs are byte-equal. A tree without this file (a tag, the base) is driven as
a script — `python3 -I <lane>/intergen/tests/routing_suite/harness.py --tree <tree>
--state <empty dir> --corpus <tsv> --out <jsonl> [--jobs N]` — with nothing of
intergen imported before the tree is first on the path; HOME and the XDG
directories are set into the private `--state` root and asserted first, so no
run writes the account's own state.
`test_routing_suite_harness.py` holds the harness to this on a fixed phrasing set.

## What follows

The properties and the first run at three trees (leg 2.4) and the mutation gate
(leg 2.5) are added beside this file as they land.
