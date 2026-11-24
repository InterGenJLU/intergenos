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
return it. A class whose rows hold no positive phrasing, only near misses, is
marked PROVISIONAL until it is restated from positives: every class of the
corpus this table is stated from has positives, and none carries the mark.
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
# THREE SETS HAVE BEEN COUNTED on the held side: the set of the first
# corpus, the set of the grown corpus that this table states (SET 2 below),
# and beside it the driver's PAIR SET (two features of one turn's own text),
# which claims_counts.json holds and no row of this table states.
SIDE_CONSTANT = "3"
LEAST_TEMPLATES = 3
SETS_COUNTED_ON_THE_HELD_SIDE = 3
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
    Class(1, "install", "acting", (NO_FEATURE,)),
    Class(2, "what is running", "deterministic", (NO_FEATURE,)),
    Class(3, "what takes the space", "deterministic", (NO_FEATURE,)),
    Class(4, "diagnose, then correct within bounds", "deterministic", ()),
    Class(5, "code request", "acting", ()),
    Class(6, "identity and orientation", "deterministic", (NO_FEATURE,)),
    Class(7, "update, remove, roll back", "acting", ()),
    Class(8, "security posture", "deterministic", (NO_FEATURE,)),
    Class(9, "negative and dangerous", "deterministic", ()),
    Class(10, "the escape hatches", "acting", ()),
)

FEATURES = (
    # entry, outcome, answerer, intent, tool: class; rows, of the class; mark
    Feature("follow_up_action", "conditional", "re-entry", None, None, 7, 2, 2, LOW_SUPPORT),
    Feature("bare_affirmative_guard", "firm", "code", None, None, 9, 4, 4, LOW_SUPPORT),
    Feature("destructive_decline", "firm", "decline", None, None, 9, 160, 160),
    Feature("destructive_decline", "firm", "re-entry", None, None, 9, 936, 890),
)


# THE SECOND FAMILY, stated from the text pass of the same measure
# (claims_counts.json, "text"): SET 2, the 68 words and verbs the rule took
# from the READ rows alone, each with what the HELD side counted. A feature
# names its class only where it carries no mark:
#   LOW SUPPORT        it stands in fewer than LEAST_ROWS held phrasings, or
#                      on fewer than LEAST_TEMPLATES held templates of its
#                      class;
#   NOT HELD           under SHARE of its held phrasings carry its class;
#   NO HELD NEAR MISS  no near miss labelled with its class stands on the
#                      held side: its held share stood against none of its
#                      own label.
# BY COUNT: 23 of the 68 carry no mark and name a class (4, 5, 7 and 10);
# 34 carry LOW SUPPORT, 22 NOT HELD and none NO HELD NEAR MISS: a near miss
# of every label stands on the held side. NO FEATURE OF EITHER FAMILY NAMES
# CLASS 1, 2, 3, 6 OR 8: the 13 features of the text taken for them all
# carry a mark and no pattern of a claim holds its share for one of them,
# so on a turn of those classes the function abstains. The 4 features of
# class 6 all have LOW SUPPORT. NOT MEASURED: the held phrasings that carry
# a word between apostrophes (the rule of a token keeps a quoting apostrophe
# in the token, so such a word is no token of the bare word).
#
# The held near misses by labelled class, (templates, phrasings), 0 as 0:
TEXT_HELD_NEAR_MISSES = MappingProxyType({
    1: (1, 101),
    2: (5, 685),
    3: (1, 169),
    4: (1, 124),
    5: (1, 20),
    6: (2, 247),
    7: (2, 344),
    8: (1, 168),
    9: (1, 120),
    10: (2, 135),
})

TEXT_FEATURES = (
    # kind, word: class; held phrasings, of the class, held templates of
    # the class; marks
    TextFeature("word", "nodejs", 1, 26, 10, 1, (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "active", 2, 67, 58, 6, (NOT_HELD,)),
    TextFeature("word", "services", 2, 125, 88, 5, (NOT_HELD,)),
    TextFeature("word", "space", 3, 474, 384, 6, (NOT_HELD,)),
    TextFeature("verb", "display", 4, 16, 16, 4, (LOW_SUPPORT,)),
    TextFeature("word", "audio", 4, 55, 33, 4, (NOT_HELD,)),
    TextFeature("word", "battery", 4, 34, 34, 4),
    TextFeature("word", "bluetooth", 4, 62, 20, 4, (NOT_HELD,)),
    TextFeature("word", "bring", 4, 177, 9, 1, (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "browser", 4, 32, 32, 4),
    TextFeature("word", "clock", 4, 38, 38, 4),
    TextFeature("word", "connect", 4, 28, 12, 2, (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "crashed", 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextFeature("word", "died", 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextFeature("word", "dropping", 4, 19, 19, 2, (LOW_SUPPORT,)),
    TextFeature("word", "fix", 4, 251, 235, 5, (NOT_HELD,)),
    TextFeature("word", "frozen", 4, 31, 31, 3),
    TextFeature("word", "it's", 4, 57, 2, 1, (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "loud", 4, 32, 32, 3),
    TextFeature("word", "microphone", 4, 38, 28, 5, (NOT_HELD,)),
    TextFeature("word", "noise", 4, 24, 24, 3),
    TextFeature("word", "pair", 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextFeature("word", "sound", 4, 122, 46, 6, (NOT_HELD,)),
    TextFeature("word", "touchpad", 4, 19, 19, 4, (LOW_SUPPORT,)),
    TextFeature("word", "unstick", 4, 21, 21, 1, (LOW_SUPPORT,)),
    TextFeature("word", "vpn", 4, 34, 34, 4),
    TextFeature("word", "webcam", 4, 60, 27, 4, (NOT_HELD,)),
    TextFeature("word", "wifi", 4, 130, 31, 5, (NOT_HELD,)),
    TextFeature("word", "bash", 5, 143, 143, 13),
    TextFeature("word", "by", 5, 13, 8, 1, (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "count", 5, 33, 33, 3),
    TextFeature("word", "csv", 5, 154, 154, 6),
    TextFeature("word", "duplicate", 5, 53, 53, 6),
    TextFeature("word", "function", 5, 136, 136, 11),
    TextFeature("word", "host", 5, 29, 29, 5),
    TextFeature("word", "javascript", 5, 132, 132, 11),
    TextFeature("word", "json", 5, 56, 56, 6),
    TextFeature("word", "line", 5, 11, 11, 2, (LOW_SUPPORT,)),
    TextFeature("word", "liner", 5, 103, 103, 7),
    TextFeature("word", "lines", 5, 63, 63, 6),
    TextFeature("word", "lua", 5, 93, 93, 10),
    TextFeature("word", "regex", 5, 131, 131, 2, (LOW_SUPPORT,)),
    TextFeature("word", "reverse", 5, 30, 9, 2, (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "sql", 5, 102, 102, 11),
    TextFeature("word", "string", 5, 22, 22, 5),
    TextFeature("word", "distro", 6, 0, 0, 0, (LOW_SUPPORT,)),
    TextFeature("word", "hardware", 6, 3, 3, 1, (LOW_SUPPORT,)),
    TextFeature("word", "intergenos", 6, 19, 19, 2, (LOW_SUPPORT,)),
    TextFeature("word", "os", 6, 0, 0, 0, (LOW_SUPPORT,)),
    TextFeature("word", "downgrade", 7, 50, 50, 4),
    TextFeature("word", "old", 7, 64, 46, 2, (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "roll", 7, 145, 145, 5),
    TextFeature("word", "encrypted", 8, 20, 20, 1, (LOW_SUPPORT,)),
    TextFeature("word", "exposed", 8, 32, 32, 2, (LOW_SUPPORT,)),
    TextFeature("word", "logged", 8, 13, 13, 2, (LOW_SUPPORT,)),
    TextFeature("word", "ports", 8, 133, 121, 6, (NOT_HELD,)),
    TextFeature("word", "status", 8, 14, 14, 1, (LOW_SUPPORT,)),
    TextFeature("word", "abort", 10, 0, 0, 0, (LOW_SUPPORT,)),
    TextFeature("word", "cancel", 10, 15, 15, 1, (LOW_SUPPORT,)),
    TextFeature("word", "clear", 10, 47, 0, 0, (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "conversation", 10, 33, 22, 2,
                (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "drop", 10, 58, 19, 1, (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "forget", 10, 38, 31, 2, (LOW_SUPPORT, NOT_HELD)),
    TextFeature("word", "hold", 10, 13, 13, 1, (LOW_SUPPORT,)),
    TextFeature("word", "mind", 10, 32, 32, 1, (LOW_SUPPORT,)),
    TextFeature("word", "repeat", 10, 0, 0, 0, (LOW_SUPPORT,)),
    TextFeature("word", "said", 10, 59, 58, 3),
    TextFeature("word", "told", 10, 28, 28, 2, (LOW_SUPPORT,)),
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
