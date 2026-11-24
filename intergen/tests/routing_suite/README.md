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
no embedder (the semantic stage never clears a threshold), no memory store, no
state cache, and the service manager answered from a recorded inventory of unit
names (`--record-service-inventory` writes it once, under a header naming the
machine, the time, the tree and the command that recorded it; `--service-inventory`
replays it, and its sha256, `--service-inventory-sha256`, is asserted before every
run and by every shard and named in every summary), so no route depends on the
machine that replays it, and every run of a corpus replays one file. The inventory
answers at one router seam (`_read_service_unit`): the live service-manager read
and its timeout path are outside what the suite measures. The package manager is
answered from two stated tables at two router seams (`_package_in_index` and
`_pkm_record`): one answer for every name and for every pair of a question and a
name that a corpus line or a supplementary row asks, each row holding the fields an
answer reads, so the package manager's resolver and database are never built; an ask
the tables do not state stops the run. A value a route reads from
the live machine is pinned while a harness is open: the filesystem totals
(`os.statvfs`), the clock as `datetime.datetime` gives it at the call, the memory
table (`/proc/meminfo`, through the router module's own name `open`), the port
tables (the router's `_PROC_NET`) and the daily update check's record (the router's
`_PKM_ADVISORY`) each answer one fixed reading, put back when the
last open harness closes, so an answer states the same figures at every route, in
every process and at every tree; the live reads are outside what the suite
measures. `STUBS` names every stub, and every summary
carries it. Each phrasing gives one JSON row per floor (`lock_dispatch` True, the
locked 2B floor, and False, the native floors) with two runs:

* `whole`: `route()` with `decide_only` (the streaming surface's decision), its
  source, the trail, the tools it dispatched, the intents its matches returned,
  and the ladder's own stage records (`glass.path_stage`, observed and passed on);
* `walk`: the tree's own `_route_impl`, rewritten in memory so that every
  `return` is a recorded claim and the ladder walks on (where the ladder is a
  table of steps, `LADDER_STEPS`, each step's answer is the claim, and each step
  is compiled again with its stage-method calls guarded; where a step returns
  what it knows of the turn and `_route_impl` runs the act it names,
  `LADDER_ACTS`, the act's answer is the claim, each act is compiled again the
  same way, and an act that raises ends the walk). Every stage is reached
  with its own arguments and decided by the ladder's own gate. A stage's verdict
  is CLAIMED, DECLINED, SKIPPED (its gate false, named by the ladder's reason)
  or ERROR (its method raised; the walk goes on past it).

A follow-up's prior turn is routed whole first, and a handled prior turn with a
text is written back to the conversation through the router's own writer, as the
delivering services write every delivered turn: a route that answers without
writing its exchange would otherwise leave its follow-up a first turn. The rows
carry no reply text, no
timing and no per-call identifier, and `random` is seeded before every route, so
two runs are byte-equal. A tree without this file (a tag, the base) is driven as
a script — `python3 -I <lane>/intergen/tests/routing_suite/harness.py --tree <tree>
--state <empty dir> --corpus <tsv> --out <jsonl> --service-inventory <units.txt>
--service-inventory-sha256 <its sha256> [--jobs N]` — with nothing of
intergen imported before the tree is first on the path; HOME and the XDG
directories are set into the private `--state` root and asserted first, so no
run writes the account's own state. A run split over `--jobs N` gives every shard
its tree, corpus, floor, trace, limit and inventory, and refuses to merge shards
whose summaries name any other.
`test_routing_suite_harness.py` holds the harness to this on a fixed phrasing set.

## report.py — the failure table and the capture matrix (leg 2.4)

`python3 -m intergen.tests.routing_suite.report --rows <tree>=<rows.jsonl> ...
--out-dir <dir>` judges every row's whole-ladder winner against the contract row
of the class the phrasing belongs to (a negative's label, not its grammar's):
FAIL on the first forbidden facet (source, stage, intent, tool) or a route
error; PASS when every facet is allowed and the required argument is carried by
a dispatched call (a tool route decided without a call yet is PASS with the
clause `unread:required_argument`); NEAR-MISS when the winner is allowed for one
of the class's near-miss classes instead; otherwise FAIL as not allowed. It
writes `failure-rows-<tree>.tsv` (one verdict per row), `failure-table.tsv`
(the counts per tree, floor and class, with the clauses and the shortest failing
phrasing of each) and `capture-matrix.tsv` (per tree, floor, class and stage,
the phrasings the stage CLAIMED in the walk and WON in the whole ladder). A tree
that records no ladder stages is judged without its stage clauses and its
matrix is keyed by source. `test_routing_suite_report.py` pins the judge.

## mutate.py — the mutation gate (leg 2.5)

`python3 -m intergen.tests.routing_suite.mutate --corpus <tsv> --scratch <empty
dir> --out-dir <dir> --service-inventory <units.txt> --service-inventory-sha256
<its sha256> [--jobs N]` (every leg replays that one inventory, and the report
names its sha256) applies each named mutant (`MUTANTS`: a stage
removed, two stages swapped, a stage's gate inverted, a contract clause
loosened) exactly once to a scratch copy of the package or of the contract
table, never to the tree, routes the corpus through the copy with the harness
and judges it with the failure table. A row is RED under a mutant when its
verdict or the clause it broke differs from the unmutated copy's; a mutant is
CAUGHT when a row is RED and MISSED otherwise, with the classes whose routes it
moved without moving a verdict. The unmutated copy is GREEN when a second run
reproduces it and its rows equal the tree's own. `mutation-report.json` holds
the result; the exit status is 0 only when every mutant is CAUGHT and the copy
is GREEN. A later ladder change lands through the same gate with its own
mutants. `test_routing_suite_mutation.py` keeps the fixed mutant set applying
exactly once to the tree and fires one mutant end to end.

## classify.py — the claims driver and its counts

`classify.py` asks every entry of the ladder for its claim on every phrasing of
the corpus, through the harness beside it (its private home, its stubs, its
seed, its stated package record, its stop where an ask of the package manager
was not stated). It writes one row for each phrasing and floor, with two
passes: the claims alone, where no act is run and every write is counted (a
claim's evaluation is to write nothing, and this pass is where a write shows),
and the suite's own walk. Its docstring states the row and the summary.

    python3 -I intergen/tests/routing_suite/classify.py --tree <tree> \
        --state <empty dir> --corpus <corpus.tsv> --out <claims.jsonl> \
        --service-inventory <units.txt> --service-inventory-sha256 <its sha256> \
        [--jobs N]

**The counts.** `--counts <file>` writes, from the rows as written, the rows
each pattern `entry/outcome/answerer/intent/tool` stands in by labelled class
and the rows of each class by kind, with the sha256 of the rows and of the
corpus they were counted from. `claims_counts.json` is that file for the corpus
at the seed of record. The table of `intergen/route_classifier.py` is stated
from it, and `intergen/tests/test_the_classifier_is_a_table.py` recomputes the
table's criterion from it: a pattern is a feature of its largest class where at
least 0.95 of its rows carry that class, and a feature on fewer than 20 rows
names no class.

The counts carry the text pass too (`text`): the classifier's second family
reads each phrasing's own text. A template is on the READ side or the HELD side
by its own id; the set of the text's features is fixed from the READ rows
alone, its sha256 is printed, and only then is the HELD side counted.
`intergen/tests/test_the_classifier_reads_the_turns_own_text.py` recomputes
every mark of that table from the counts.

The same pass counts every two features of one text as a pair (`pairs`), the
pair set fixed the same way and printed by its own sha256. The classifier's
third family states that set, each pair marked by the one rule that marks a
feature, and beside it the classifier names the entries whose claim decides a
turn before anything is counted.
`intergen/tests/test_the_classifier_counts_a_pair_and_decides_a_claimed_turn_first.py`
recomputes every pair and its marks from the counts and holds those entries to
the ladder's own.

**The check.** `--check-counts claims_counts.json`, with the command above,
runs the measure again, compares the counts byte for byte and exits 1 on a
difference (a kept file that is absent is a difference). `--counts` and
`--check-counts` together are refused, exit 64: a file the same run wrote is
no kept file. A change that moves what an entry claims moves the rows, their
sha256 and the counts; the check then fails until the counts are written again
and the table is restated from them. It belongs wherever
`scripts/gen-capability-surface.py --check` is run.
