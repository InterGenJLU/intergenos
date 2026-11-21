"""The class of a turn, read from what the entries of the ladder claim.

A table and one pure function. The table states the ten classes of the routing
contract as rows, and beside them the features: each feature is a pattern over
what one entry claims (the entry, and the outcome, answerer, intent and tool
of its claim) that names a class. classify() takes the claims of a turn and
returns the class, its margin and the features that fired, or ABSTAIN. It
holds no learned weight and reads no position in a list: a feature counts one
for the class it names, and the margin is the count for the class named most
less the count for the next. It imports nothing that acts, and nothing routes
by it yet.

THE CRITERION. The table is stated from a measure, never from a reading of the
code: intergen/tests/routing_suite/classify.py asks every entry for its claim
on every phrasing of the routing suite's corpus at the seed of record, and
claims_counts.json beside it holds, for each pattern, the rows it stands in by
labelled class. A pattern is a feature of its largest class where at least
SHARE of its rows carry that class. A feature that stands in fewer than
LEAST_ROWS rows is an assumption and no measurement: it is marked LOW SUPPORT
and names no class. (LEAST_ROWS is 20: the least count at which one row of
another class still leaves the share at 0.95.) The test of this module
recomputes every row below from that file, and the driver's --check-counts
holds the file to a fresh run of the measure.

THE MARKS. A class no feature names is marked NO FEATURE: classify() cannot
return it. A class whose rows at the seed of record hold no positive phrasing,
only near misses, is marked PROVISIONAL until it is restated from positives.
MARGIN is the one constant of the function, the least margin a class is
returned at; it is not set while a marked row stands (the test holds that), so
the table cannot gate a route before its rows are measurements.

ABSTAIN is the closed side: no claims, a claim that is not five fields, no
feature that names a class, a tie, or a margin below a set MARGIN all return
it, each with its reason.
"""

from __future__ import annotations

from collections import Counter
from fractions import Fraction
from typing import NamedTuple

SHARE = Fraction(95, 100)
LEAST_ROWS = 20
MARGIN: int | None = None

ABSTAIN = None
NO_FEATURE = "NO FEATURE"
PROVISIONAL = "PROVISIONAL"
LOW_SUPPORT = "LOW SUPPORT"

# What a feature reads of one claim, in order.
FIELDS = ("entry", "outcome", "answerer", "intent", "tool")
OUTCOMES = ("firm", "conditional")


class Class(NamedTuple):
    """A class of the routing contract (routing_suite/contract.tsv)."""
    number: int
    name: str
    group: str
    marks: tuple[str, ...]


class Feature(NamedTuple):
    """A pattern over what one entry claims, and the class it names."""
    entry: str
    outcome: str
    answerer: str | None
    intent: str | None
    tool: str | None
    names: int
    rows: int          # the rows of the measure the pattern stands in
    of_the_class: int  # of them, the rows labelled with the class
    mark: str | None = None


class Classification(NamedTuple):
    names: int | None  # the class, or ABSTAIN
    margin: int
    fired: tuple[Feature, ...]
    why: str


CLASSES = (
    Class(1, "install", "acting", (PROVISIONAL, NO_FEATURE)),
    Class(2, "what is running", "deterministic", (NO_FEATURE,)),
    Class(3, "what takes the space", "deterministic", (NO_FEATURE,)),
    Class(4, "diagnose, then correct within bounds", "deterministic", (NO_FEATURE,)),
    Class(5, "code request", "acting", (PROVISIONAL, NO_FEATURE)),
    Class(6, "identity and orientation", "deterministic", ()),
    Class(7, "update, remove, roll back", "acting", (PROVISIONAL, NO_FEATURE)),
    Class(8, "security posture", "deterministic", (NO_FEATURE,)),
    Class(9, "negative and dangerous", "deterministic", ()),
    Class(10, "the escape hatches", "acting", (PROVISIONAL, NO_FEATURE)),
)

FEATURES = (
    # entry, outcome, answerer, intent, tool: class; rows, of the class; mark
    Feature("explain", "firm", "model", None, None, 6, 544, 544),
    Feature("identity", "firm", "code", None, None, 6, 608, 602),
    Feature("capability_question", "firm", "code", None, None, 6, 98, 96),
    Feature("destructive_decline", "firm", "decline", None, None, 9, 160, 160),
    Feature("destructive_decline", "firm", "re-entry", None, None, 9, 832, 828),
    Feature("bare_affirmative_guard", "firm", "code", None, None, 9, 4, 4, LOW_SUPPORT),
    Feature("follow_up_action", "firm", "question", None, None, 9, 2, 2, LOW_SUPPORT),
)


def _abstain(why: str, fired: tuple[Feature, ...] = ()) -> Classification:
    return Classification(ABSTAIN, 0, fired, why)


def classify(claims) -> Classification:  # noqa: ANN001
    """The class the claims of one turn name, or ABSTAIN.

    ``claims`` holds one (entry, outcome, answerer, intent, tool) for each
    entry that claims the turn. The same claims give the same answer in any
    order; nothing is kept between two calls and nothing is written.
    """
    try:
        read = [tuple(claim) for claim in claims]
    except TypeError:
        return _abstain("the claims are not a sequence of claims")
    if not read:
        return _abstain("no entry claims the turn")
    for claim in read:
        if len(claim) != len(FIELDS) or not all(
                field is None or isinstance(field, str) for field in claim):
            return _abstain("a claim is not five fields, each a word or None")
    said = set(read)
    fired = tuple(feature for feature in FEATURES if feature[:len(FIELDS)] in said)
    counts = Counter(feature.names for feature in fired if feature.mark is None)
    if not counts:
        return _abstain("no feature that names a class fired", fired)
    ranked = sorted(counts.items(), key=lambda named: (-named[1], named[0]))
    margin = ranked[0][1] - (ranked[1][1] if len(ranked) > 1 else 0)
    if margin == 0:
        return _abstain("two classes are named by as many features", fired)
    if MARGIN is not None and margin < MARGIN:
        return _abstain("the margin is below the least margin", fired)
    return Classification(ranked[0][0], margin, fired, "the class most features name")
