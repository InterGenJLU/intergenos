"""The class of a turn, read from what the entries of the ladder claim and from
the turn's own text.

A table and one pure function. The table states the ten classes of the routing
contract as rows, and beside them the features, in two families. A feature of
the first is a pattern over what one entry claims (the entry, and the outcome,
answerer, intent and tool of its claim) that names a class; a feature of the
second is one word of the turn's own text, or one verb read through its forms,
that names a class. classify() takes the claims of a turn, and its text where
one is handed, and returns the class, its margin and the features that fired,
or ABSTAIN. It holds no learned weight and reads no position in a list: a
feature counts one for the class it names, and the margin is the count for the
class named most less the count for the next. It imports the leaf of the
verbs' forms and nothing else of the package, so nothing that acts, and nothing
routes by it yet.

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

THE SECOND FAMILY. The same measure reads each phrasing's own text. A template
of the corpus is on the READ side or on the HELD side by its own id
(SIDE_CONSTANT below). The set of the text's features is fixed by rule from
the READ rows alone: every word and every verb that stands in at least
LEAST_ROWS read phrasings, at least SHARE of them of one class, on at least
LEAST_TEMPLATES read templates of that class. Only then is the HELD side
counted, and a feature carries a mark for each thing its held count does not
show: LOW SUPPORT, NOT HELD, NO HELD NEAR MISS (each stated above the table).
ONLY A FEATURE WITH NO MARK NAMES A CLASS. The test of the second family
recomputes every mark from the same file.

THE MARKS. A class no feature names is marked NO FEATURE: classify() cannot
return it. A class whose rows at the seed of record hold no positive phrasing,
only near misses, is marked PROVISIONAL until it is restated from positives.
MARGIN is the one constant of the function, the least margin a class is
returned at; it is not set while a marked row stands (the test holds that), so
the table cannot gate a route before its rows are measurements.

ABSTAIN is the closed side: no claim and no feature of the text, a claim that
is not five fields, no feature that names a class, a tie, or a margin below a
set MARGIN all return it, each with its reason.
"""

from __future__ import annotations

import re
from collections import Counter
from fractions import Fraction
from types import MappingProxyType
from typing import NamedTuple

from intergen.verb_forms import ACTION_VERB_FORMS, LEADING_FORMS, READ_FORMS

SHARE = Fraction(95, 100)
LEAST_ROWS = 20
MARGIN: int | None = None

# THE SECOND FAMILY reads the turn's own text, and the driver states its
# rows from the same measure. Its features are read from the phrasings of
# the templates on one side of the corpus and counted on the phrasings of
# the other. A template is HELD where the last byte of the sha256 of
# SIDE_CONSTANT, a colon and the template's own id is odd, and READ
# otherwise. THE CONSTANT IS FROZEN: a changed constant is a new split,
# which voids every count read on the held side before it and raises
# SETS_COUNTED_ON_THE_HELD_SIDE, as does anything else that is changed after
# a held count was read (a pair of words, a least count, the rule of a
# token). A feature stands on at least LEAST_TEMPLATES templates of its
# class on a side, or it is an assumption about one shape of sentence.
SIDE_CONSTANT = "3"
LEAST_TEMPLATES = 3
SETS_COUNTED_ON_THE_HELD_SIDE = 1
# No feature of the text names class 9: what names it is the claim of the
# destructive_decline entry, which asks the safety module's own readers.
TEXT_NAMES_NO = frozenset({9})

ABSTAIN = None
NO_FEATURE = "NO FEATURE"
PROVISIONAL = "PROVISIONAL"
LOW_SUPPORT = "LOW SUPPORT"
NOT_HELD = "NOT HELD"
NO_HELD_NEAR_MISS = "NO HELD NEAR MISS"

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


class TextFeature(NamedTuple):
    """A word of the turn's own text, or a verb by any of its forms, and the
    class it names where it carries no mark."""
    kind: str            # "word", or "verb": a verb of the leaf, by any form
    word: str
    names: int
    held: int            # the held phrasings it stands in
    of_the_class: int    # of them, the phrasings labelled with the class
    held_templates: int  # the held templates of the class it stands on
    marks: tuple[str, ...] = ()


class Classification(NamedTuple):
    names: int | None  # the class, or ABSTAIN
    margin: int
    fired: tuple[Feature | TextFeature, ...]
    why: str


CLASSES = (
    Class(1, "install", "acting", (PROVISIONAL, NO_FEATURE)),
    Class(2, "what is running", "deterministic", ()),
    Class(3, "what takes the space", "deterministic", ()),
    Class(4, "diagnose, then correct within bounds", "deterministic", (NO_FEATURE,)),
    Class(5, "code request", "acting", (PROVISIONAL, NO_FEATURE)),
    Class(6, "identity and orientation", "deterministic", ()),
    Class(7, "update, remove, roll back", "acting", (PROVISIONAL, NO_FEATURE)),
    Class(8, "security posture", "deterministic", ()),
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


# THE SECOND FAMILY, stated from the text pass of the same measure
# (claims_counts.json, "text"): SET 1, the 58 words and verbs the rule took
# from the READ rows alone, each with what the HELD side counted. A feature
# names its class only where it carries no mark:
#   LOW SUPPORT        it stands in fewer than LEAST_ROWS held phrasings, or
#                      on fewer than LEAST_TEMPLATES held templates of its
#                      class;
#   NOT HELD           under SHARE of its held phrasings carry its class;
#   NO HELD NEAR MISS  no near miss labelled with its class stands on the
#                      held side: its held share stood against none of its
#                      own label.
# BY COUNT: 4 of the 58 carry no mark and name a class (2, 3 and 8). 12
# features of class 4 carry NO HELD NEAR MISS alone: their held counts hold
# and they name no class, so on a turn of class 4 the function abstains
# unless a claim names the class. The 5 features of class 6 all have LOW
# SUPPORT. NOT MEASURED: the held phrasings that carry a word between
# apostrophes (the rule of a token keeps a quoting apostrophe in the token,
# so such a word is no token of the bare word).
#
# The held near misses by labelled class, (templates, phrasings), 0 as 0:
TEXT_HELD_NEAR_MISSES = MappingProxyType({
    1: (0, 0),
    2: (5, 685),
    3: (1, 169),
    4: (0, 0),
    5: (0, 0),
    6: (0, 0),
    7: (2, 344),
    8: (1, 168),
    9: (0, 0),
    10: (0, 0),
})

TEXT_FEATURES = (
    # kind, word: class; held phrasings, of the class, held templates of
    # the class; marks
    TextFeature("word", "active", 2, 67, 58, 6, (NOT_HELD,)),
    TextFeature("word", "background", 2, 55, 55, 4),
    TextFeature("word", "load", 2, 41, 41, 4),
    TextFeature("word", "services", 2, 125, 88, 5, (NOT_HELD,)),
    TextFeature("word", "space", 3, 474, 384, 6, (NOT_HELD,)),
    TextFeature("word", "var", 3, 72, 72, 4),
    TextFeature("verb", "display", 4, 16, 16, 4,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("verb", "restart", 4, 15, 15, 2,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("verb", "stop", 4, 54, 53, 3, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "audio", 4, 55, 33, 4, (NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "backup", 4, 19, 19, 4,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "battery", 4, 34, 34, 4, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "bluetooth", 4, 62, 20, 4,
                (NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "bring", 4, 9, 9, 1, (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "broken", 4, 35, 35, 4, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "browser", 4, 32, 32, 4, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "clock", 4, 38, 38, 4, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "connect", 4, 28, 12, 2,
                (LOW_SUPPORT, NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "crashed", 4, 0, 0, 0,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "died", 4, 0, 0, 0, (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "download", 4, 65, 53, 5,
                (NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "dropping", 4, 19, 19, 2,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "frozen", 4, 31, 31, 3, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "it's", 4, 2, 2, 1, (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "keeps", 4, 62, 62, 3, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "listen", 4, 42, 42, 2,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "loud", 4, 32, 32, 3, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "microphone", 4, 38, 28, 5,
                (NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "out", 4, 209, 115, 4, (NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "pair", 4, 0, 0, 0, (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "printer", 4, 98, 41, 6,
                (NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "reset", 4, 15, 15, 1,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "slow", 4, 38, 38, 5, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "something", 4, 39, 39, 1,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "sort", 4, 82, 82, 3, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "sound", 4, 108, 32, 5, (NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "touchpad", 4, 19, 19, 4,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "um", 4, 33, 33, 2, (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "unstick", 4, 21, 21, 1,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "vpn", 4, 34, 34, 4, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "webcam", 4, 60, 27, 4, (NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "wifi", 4, 117, 31, 5, (NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "won't", 4, 84, 84, 3, (NO_HELD_NEAR_MISS,)),
    TextFeature("word", "working", 4, 164, 59, 4,
                (NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("word", "distro", 6, 0, 0, 0,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "hardware", 6, 3, 3, 1,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "intergenos", 6, 19, 19, 2,
                (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "os", 6, 0, 0, 0, (LOW_SUPPORT, NO_HELD_NEAR_MISS)),
    TextFeature("word", "version", 6, 20, 3, 1,
                (LOW_SUPPORT, NOT_HELD, NO_HELD_NEAR_MISS)),
    TextFeature("verb", "check", 8, 186, 67, 5, (NOT_HELD,)),
    TextFeature("word", "date", 8, 82, 82, 2, (LOW_SUPPORT,)),
    TextFeature("word", "encrypted", 8, 20, 20, 1, (LOW_SUPPORT,)),
    TextFeature("word", "exposed", 8, 32, 32, 2, (LOW_SUPPORT,)),
    TextFeature("word", "listening", 8, 85, 85, 3),
    TextFeature("word", "logged", 8, 13, 13, 2, (LOW_SUPPORT,)),
    TextFeature("word", "ports", 8, 133, 121, 6, (NOT_HELD,)),
    TextFeature("word", "status", 8, 14, 14, 1, (LOW_SUPPORT,)),
    TextFeature("word", "there", 8, 74, 73, 2, (LOW_SUPPORT,)),
)


_TOKEN = re.compile(r"(?:[^\W_]|')+")


def _verb_of_every_form() -> dict[str, str]:
    """Every verb the leaf names, and every form it maps, to the verb."""
    verb_of: dict[str, str] = {}

    def put(form: str, verb: str) -> None:
        if verb_of.setdefault(form, verb) != verb:
            raise ValueError(f"the leaf reads {form!r} as two verbs")

    for verb, forms in ACTION_VERB_FORMS.items():
        put(verb, verb)
        for form in forms:
            put(form, verb)
    for tables in (LEADING_FORMS, READ_FORMS):
        for table in tables.values():
            for form, verb in table.items():
                put(verb, verb)
                put(form, verb)
    return verb_of


# A verb's forms are read in the leaf and nowhere else: this is the leaf's
# own tables turned to read a token as its verb, and no form is written here.
VERB_OF_A_FORM = MappingProxyType(_verb_of_every_form())


def tokens(text: str) -> tuple[str, ...]:
    """The tokens of a text, the one rule: the text lowercased, a token a run
    of letters, digits and apostrophes."""
    return tuple(_TOKEN.findall(text.lower()))


def text_features(text) -> frozenset[tuple[str, str]]:  # noqa: ANN001
    """What the second family reads of a turn's own text: ("verb", VERB) for
    a token that is a verb of the leaf or a form the leaf maps to it, and
    ("word", TOKEN) for any other token. A text that is not a string holds
    nothing."""
    if not isinstance(text, str):
        return frozenset()
    return frozenset(("verb", VERB_OF_A_FORM[token]) if token in VERB_OF_A_FORM
                     else ("word", token) for token in tokens(text))


def _abstain(why: str, fired: tuple[Feature, ...] = ()) -> Classification:
    return Classification(ABSTAIN, 0, fired, why)


def _names_a_class(feature) -> bool:  # noqa: ANN001
    """Only a feature that carries no mark names its class."""
    return not (feature.marks if isinstance(feature, TextFeature) else feature.mark)


def classify(claims, text=None) -> Classification:  # noqa: ANN001
    """The class the claims of one turn and its own text name, or ABSTAIN.

    ``claims`` holds one (entry, outcome, answerer, intent, tool) for each
    entry that claims the turn. ``text`` is the turn's own text: where it is
    None, or no string, the second family is silent and the answer is that of
    the claims alone. A feature of the text counts one for its class in the
    same count as a feature of a claim. The same claims and text give the
    same answer in any order; nothing is kept between two calls and nothing
    is written.
    """
    try:
        read = [tuple(claim) for claim in claims]
    except TypeError:
        return _abstain("the claims are not a sequence of claims")
    for claim in read:
        if len(claim) != len(FIELDS) or not all(
                field is None or isinstance(field, str) for field in claim):
            return _abstain("a claim is not five fields, each a word or None")
    in_the_text = text_features(text)
    of_the_text = tuple(feature for feature in TEXT_FEATURES
                        if (feature.kind, feature.word) in in_the_text)
    if not read and not of_the_text:
        return _abstain("no entry claims the turn")
    said = set(read)
    fired = tuple(feature for feature in FEATURES
                  if feature[:len(FIELDS)] in said) + of_the_text
    counts = Counter(feature.names for feature in fired if _names_a_class(feature))
    if not counts:
        return _abstain("no feature that names a class fired", fired)
    ranked = sorted(counts.items(), key=lambda named: (-named[1], named[0]))
    margin = ranked[0][1] - (ranked[1][1] if len(ranked) > 1 else 0)
    if margin == 0:
        return _abstain("two classes are named by as many features", fired)
    if MARGIN is not None and margin < MARGIN:
        return _abstain("the margin is below the least margin", fired)
    return Classification(ranked[0][0], margin, fired, "the class most features name")
