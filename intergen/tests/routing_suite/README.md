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

## What follows

The expander and the grammars (leg 2.2), the whole-ladder and per-stage
harness (leg 2.3), the properties and the first run at three trees (leg 2.4),
and the mutation gate (leg 2.5) are added beside this file as they land.
