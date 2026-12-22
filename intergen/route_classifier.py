"""The class of a turn, read from what the entries of the ladder claim and from
the turn's own text.

A table and one pure function. The table states the ten classes of the routing
contract as rows, and beside them the features, in four families. A feature
of the first is a pattern over what one entry claims (the entry, and the
outcome, answerer, intent and tool of its claim) that names a class; a feature
of the second is one word of the turn's own text, or one verb read through its
forms, that names a class; a feature of the third is a pair of the second's
readings, two words or verbs that both stand in the turn's own text; a feature
of the fourth is the frame of the turn's text with one kind of thing its
subject names and what is asked of it.
classify() takes the claims of a turn, and its text and its subject where they
are handed, and returns the class, its margin and the features that fired, or
ABSTAIN, and beside them the gates that fired. It
holds no learned weight and reads no position in a list: a feature counts one
for the class it names, and the margin is the count for the class named most
less the count for the next. It imports the leaf of the verbs' forms and the
leaf of a request's frame, and nothing else of the package, so nothing that
acts. The ladder's walk asks it
on a turn where a class is dispatched (intergen/route_dispatch.py): one class
there carries no mark, the disk-space class, and a turn of it is routed by
its row; every other class is marked NOT DISPATCHING.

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

THE THIRD FAMILY. The same pass counts every two features of one text as a
pair. The pair set is fixed by the rule of the second family from the READ
rows alone, and a pair carries the marks of that family by the one rule of a
mark (marks_of() below). A pair fires where both of its features stand in the
turn's text, and it counts one in the same count, beside the words.

THE FOURTH FAMILY. The subject of the turn: what kind of thing its words
name, and what is asked of that thing. The walk hands it in (``subject``, a
Subject): the kinds its readers read of the text (the state cache's
subjects, the posture reading, the local probes, a place named elsewhere, a
unit, the system map's words, the assistant's own words, and the kinds of
intergen.subject_kinds: a part of the machine by its family, a name the
machine lists by its kind) and what is asked of it (A where a word asks to
change the machine, S where a word is a state that is read, AS for both, ""
for neither), and the form of a what question (one of WHAT_FORMS: means,
doing, is, do or noun, as intergen.request_asked.read_what_form reads the
words after the what; "" for a text that is no what question). A feature of
the family is one kind with the FRAME of the text (frame_of() below: the
first word that says what the sentence is, a form of be or of have, a
question word, how with the word after it, or a verb of the leaf; "none"
where no word does; where the frame is what and the subject carries a form,
the frame is what- with that form, five values in place of one) and what is
asked; a subject that names no kind stands in the kind "none". The set is
fixed from the READ rows alone by
the rule of the second family (intergen/tests/routing_suite/subject.py, and
subject_counts.json beside it), and a feature of a class the text names none
of is counted and left out. A feature of the family counts one in the same
count, as a word does. THE GATE stands beside the set: a feature that stands
in at least LEAST_ROWS read phrasings, GATE_SHARE of them labelled a class
of the READ-ONLY GROUP, on at least LEAST_TEMPLATES read templates of the
group, gates a turn it fires on: the turn asks for a reading, whether a
class is named for it or not, and classify() returns the gates that fired
beside its answer. THE HELD SIDE HAS NOT COUNTED THIS FAMILY: its rows hold
the READ side's counts and carry no mark; its held count is read once, as
its acceptance, and its marks are then those marks_of() gives. Without a
subject the family is silent and every answer is that of the other three.
THE SAFE RULE: the family never lifts a margin by itself. With a subject,
the margin returned is at most the larger of the margin the other three
families give the class named and SUBJECT_MARGIN, which stands under the
dispatch's least margin: a class the subject names, changes or names more
strongly stands in for the model's own words and for no entry that answers
by code.

AHEAD OF THE COUNT. A turn that one of a few entries claims is decided before
anything is counted (AHEAD_OF_THE_COUNT below): the destructive decline's turn
is class 9 whatever its text names, and the turn of a pending offer, of the
bare affirmative guard, of a follow-up's question back or of the memory slot
(a forget in a request that asks for more than it, and the memory entry) is
that entry's own, so no class of its text is asked and the function abstains
with that reason.
No feature of the text, however many, outvotes such a claim.

THE MARKS. A class no feature names is marked NO FEATURE: classify() cannot
return it. A class whose rows hold no positive phrasing, only near misses, is
marked PROVISIONAL until it is restated from positives: every class of the
corpus this table is stated from has positives, and none carries the mark.
MARGIN is the one constant of the count, the least margin a counted class is
returned at (a class named ahead of the count is returned at margin 0
whatever MARGIN is); it is not set while a marked row stands (the test holds
that), so the table cannot gate a route before its rows are measurements.

ABSTAIN is the closed side: no claim and no feature of the text, a claim that
is not five fields, a turn an entry ahead of the count keeps as its own, two
classes named ahead of the count, a subject that is no Subject, no feature
that names a class, a tie, or a margin below a set MARGIN all return it, each
with its reason.
"""

from __future__ import annotations

import re
from collections import Counter
from fractions import Fraction
from types import MappingProxyType
from typing import NamedTuple

from intergen.request_frames import read_request_frame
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
# which THE THIRD FAMILY below states. Stating it counted nothing again.
SIDE_CONSTANT = "3"
LEAST_TEMPLATES = 3
SETS_COUNTED_ON_THE_HELD_SIDE = 3
# No feature of the text names class 9: what names it is the claim of the
# destructive_decline entry, which asks the safety module's own readers.
TEXT_NAMES_NO = frozenset({9})
# THE GATE of the fourth family: the classes whose turns ask for a reading of
# the machine and change nothing (what is running, what takes the space,
# identity and orientation, the security posture), and the share of a gate's
# read phrasings that stand in them, every one.
READ_ONLY_GROUP = frozenset({2, 3, 6, 8})
GATE_SHARE = Fraction(1)
# THE SAFE RULE's constant: the most margin the fourth family gives a class
# by itself. With a subject, the margin returned is at most the larger of the
# margin the other three families give the class named (0 where they name
# none or another) and this one, which stands under the dispatch's least
# margin (route_dispatch.LEAST_MARGIN; the family's test holds the two
# apart, since the classifier imports nothing of the dispatch). So a class
# the subject alone names, a class it changes and a margin it raises stand
# where the walk lets a class stand in for the model's own words only.
SUBJECT_MARGIN = 1
# What is asked of a subject: A, a word that changes the machine; S, a word
# of a state that is read; both; or neither.
ASKED = ("", "A", "S", "AS")
# The form of a what question, read on the words after its what
# (intergen.request_asked.read_what_form): what it means, what is doing a
# thing, what a thing is, what to do, what thing; "" for a text that is no
# what question.
WHAT_FORMS = ("", "means", "doing", "is", "do", "noun")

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


class TextPair(NamedTuple):
    """Two features of the turn's own text, each (kind, word), and the class
    the pair names where it carries no mark and both stand in the text."""
    first: tuple[str, str]
    second: tuple[str, str]
    names: int
    held: int            # the held phrasings both stand in
    of_the_class: int    # of them, the phrasings labelled with the class
    held_templates: int  # the held templates of the class it stands on
    marks: tuple[str, ...] = ()


class Subject(NamedTuple):
    """What the walk hands in of a turn's subject: the kinds of thing its
    words name, what is asked of it (one of ASKED), and the form of a what
    question (one of WHAT_FORMS)."""
    kinds: frozenset[str]
    asked: str
    what: str = ""


class SubjectFeature(NamedTuple):
    """The frame of a turn's text, one kind of its subject and what is asked
    of it, and the class it names: the fourth family."""
    frame: str
    kind: str
    asked: str
    names: int
    rows: int            # the read phrasings it stands in
    of_the_class: int    # of them, the phrasings labelled with the class
    templates: int       # the read templates of the class it stands on
    marks: tuple[str, ...] = ()


class SubjectGate(NamedTuple):
    """A feature of the fourth family whose read phrasings all stand in the
    read-only group: it gates a turn it fires on."""
    frame: str
    kind: str
    asked: str
    rows: int            # the read phrasings it stands in
    of_the_group: int    # of them, the phrasings labelled a class of the group
    templates: int       # the read templates of the group it stands on


class Ahead(NamedTuple):
    """An entry whose claim decides the turn before anything is counted."""
    entry: str
    answerer: str | None  # the claim's answerer, or None: any claim of it
    names: int | None     # the class of the turn, or ABSTAIN: the entry's own


class Classification(NamedTuple):
    names: int | None  # the class, or ABSTAIN
    margin: int
    fired: tuple[Feature | TextFeature | TextPair | SubjectFeature, ...]
    why: str
    gates: tuple[SubjectGate, ...] = ()  # the gates that fired on the turn


CLASSES = (
    Class(1, "install", "acting", ()),
    Class(2, "what is running", "deterministic", ()),
    Class(3, "what takes the space", "deterministic", ()),
    Class(4, "diagnose, then correct within bounds", "deterministic", ()),
    Class(5, "code request", "acting", ()),
    Class(6, "identity and orientation", "deterministic", ()),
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

# AHEAD OF THE COUNT: the entries whose claim decides a turn before a feature
# is counted, each an entry of the ladder. A row that names a class gives the
# turn that class; a row that names none leaves the turn to its entry, and
# the function abstains with that reason. A ROW THAT NAMES A CLASS STANDS
# AHEAD OF A ROW THAT NAMES NONE, whatever the order of the claims: where the
# destructive decline and a pending offer both claim a turn it is class 9,
# the closed side. The follow-up's entry is here by its question back alone;
# its re-entry hands a text on and stays in the count. NO ROW OF THE CORPUS
# HOLDS A PENDING OFFER: those three rows are stated from the ladder's own
# entries and from no count.
#
# THE MEMORY SLOT'S TWO ENTRIES ARE HERE BY THE SLOT'S OWN RULE, and from no
# count: what the assistant keeps (a forget, a recall, a stated preference,
# a remember) is the slot's to answer, never a class's route. Any claim of
# forget_in_compound or of the memory entry leaves the turn to that entry.
#
# THE WALK ASKS A PENDING OFFER BEFORE THE DECLINE, AND THE TWO DIFFER ON ONE
# TURN: a staged act that is itself a removal, accepted in the person's own
# words that name it ("remove it from the system" over a staged package
# removal, "run that rm -rf" over a staged command). Both entries claim
# it: the offer's entry accepts the staged act, and a barrier of the
# decline holds the same text. The walk runs the act, the offer's entry
# standing first in the ladder; this rule reads the turn class 9. Nothing
# here settles it: a dispatch by the class must still run a staged act
# that its reply accepts.
AHEAD_OF_THE_COUNT = (
    # entry, answerer (None: any claim of the entry): class, or ABSTAIN
    Ahead("destructive_decline", None, 9),
    Ahead("pending_action_offer", None, ABSTAIN),
    Ahead("pending_ipv6_offer", None, ABSTAIN),
    Ahead("pending_search_offer", None, ABSTAIN),
    Ahead("bare_affirmative_guard", None, ABSTAIN),
    Ahead("follow_up_action", "question", ABSTAIN),
    Ahead("forget_in_compound", None, ABSTAIN),
    Ahead("memory", None, ABSTAIN),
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
# of every label stands on the held side. NO FEATURE OF THE FIRST TWO
# FAMILIES NAMES CLASS 1, 2, 3, 6 OR 8: the 13 features of the text taken
# for them all carry a mark and no pattern of a claim holds its share for
# one of them. A pair of the third family names four of the five; class 8
# has no feature, and on a turn of it the function abstains. The 4 features of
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


def marks_of(held: int, of_the_class: int, held_templates: int,
             held_near_misses: int) -> tuple[str, ...]:
    """THE ONE RULE OF A MARK, for a feature of the text and for a pair alike:
    the marks of a row from what the held side counted for it. ``held`` is
    the held phrasings it stands in, ``of_the_class`` those labelled with its
    class, ``held_templates`` the held templates of its class it stands on and
    ``held_near_misses`` the held near-miss phrasings labelled with its class.
    A row that stands in no held phrasing has LOW SUPPORT and is not NOT HELD:
    a share of nothing is no share."""
    marks: tuple[str, ...] = ()
    if held < LEAST_ROWS or held_templates < LEAST_TEMPLATES:
        marks += (LOW_SUPPORT,)
    if held and Fraction(of_the_class, held) < SHARE:
        marks += (NOT_HELD,)
    if not held_near_misses:
        marks += (NO_HELD_NEAR_MISS,)
    return marks


# THE THIRD FAMILY, stated from the same pass (claims_counts.json, "text",
# "pairs"): THE PAIR SET, the 485 pairs of two features of one text that the
# rule of the set took from the READ rows alone, each with what the HELD side
# counted and the marks marks_of() gives it. A pair names its class only where
# it carries no mark, and it fires where both of its features stand in the
# turn's text.
# BY COUNT: 117 of the 485 carry no mark and name a class: 2 name class 1,
# 12 class 2, 22 class 3, 34 class 4, 39 class 5, 1 class 6 and 7 class 7;
# 315 carry LOW SUPPORT, 131 NOT HELD (78 carry both) and none NO HELD NEAR
# MISS; 47 stand in no held phrasing, and LOW SUPPORT is their one mark. NO
# PAIR NAMES CLASS 8 OR CLASS 10: the 54 and the 19 taken for them all carry
# a mark; and none is taken for class 9.
TEXT_PAIRS = (
    # first, second, each (kind, word): class; held phrasings, of the class,
    # held templates of the class; marks
    TextPair(("verb", "install"), ("word", "go"), 1, 114, 112, 6),
    TextPair(("verb", "install"),
             ("word", "htop"), 1, 15, 15, 5, (LOW_SUPPORT,)),
    TextPair(("verb", "install"),
             ("word", "it"), 1, 35, 12, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "install"),
             ("word", "nodejs"), 1, 6, 6, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "install"), ("word", "one"), 1, 70, 58, 6, (NOT_HELD,)),
    TextPair(("verb", "install"),
             ("word", "rust"), 1, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "install"), ("word", "steam"), 1, 36, 36, 5),
    TextPair(("verb", "put"),
             ("word", "please"), 1, 16, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "put"), ("word", "wine"), 1, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("verb", "put"),
             ("word", "would"), 1, 12, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "put"),
             ("word", "you"), 1, 32, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "add"), ("word", "tmux"), 1, 5, 5, 4, (LOW_SUPPORT,)),
    TextPair(("word", "docker"), ("word", "set"), 1, 3, 3, 2, (LOW_SUPPORT,)),
    TextPair(("word", "here"), ("word", "on"), 1, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "on"), ("word", "wine"), 1, 5, 5, 1, (LOW_SUPPORT,)),
    TextPair(("word", "set"), ("word", "up"), 1, 136, 109, 8, (NOT_HELD,)),
    TextPair(("verb", "run"),
             ("word", "anything"), 2, 15, 15, 2, (LOW_SUPPORT,)),
    TextPair(("verb", "run"),
             ("word", "currently"), 2, 72, 61, 7, (NOT_HELD,)),
    TextPair(("verb", "run"), ("word", "processes"), 2, 74, 74, 6),
    TextPair(("verb", "run"), ("word", "services"), 2, 62, 46, 5, (NOT_HELD,)),
    TextPair(("verb", "run"), ("word", "which"), 2, 31, 31, 2, (LOW_SUPPORT,)),
    TextPair(("verb", "use"), ("word", "cpu"), 2, 36, 35, 3),
    TextPair(("verb", "use"),
             ("word", "much"), 2, 11, 10, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "use"),
             ("word", "right"), 2, 16, 10, 3, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "use"),
             ("word", "which"), 2, 20, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "active"), ("word", "are"), 2, 37, 37, 3),
    TextPair(("word", "active"), ("word", "services"), 2, 28, 28, 5),
    TextPair(("word", "anything"),
             ("word", "at"), 2, 12, 7, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "anything"),
             ("word", "background"), 2, 14, 14, 2, (LOW_SUPPORT,)),
    TextPair(("word", "anything"),
             ("word", "in"), 2, 15, 15, 2, (LOW_SUPPORT,)),
    TextPair(("word", "anything"), ("word", "is"), 2, 64, 36, 3, (NOT_HELD,)),
    TextPair(("word", "anything"),
             ("word", "me"), 2, 15, 11, 3, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "anything"),
             ("word", "moment"), 2, 12, 7, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "anything"), ("word", "now"), 2, 20, 14, 3, (NOT_HELD,)),
    TextPair(("word", "anything"), ("word", "the"), 2, 30, 17, 3, (NOT_HELD,)),
    TextPair(("word", "are"), ("word", "processes"), 2, 54, 54, 3),
    TextPair(("word", "are"), ("word", "services"), 2, 99, 62, 3, (NOT_HELD,)),
    TextPair(("word", "at"), ("word", "cpu"), 2, 33, 33, 6),
    TextPair(("word", "at"), ("word", "memory"), 2, 10, 10, 2, (LOW_SUPPORT,)),
    TextPair(("word", "at"), ("word", "much"), 2, 19, 19, 4, (LOW_SUPPORT,)),
    TextPair(("word", "at"),
             ("word", "processes"), 2, 12, 12, 3, (LOW_SUPPORT,)),
    TextPair(("word", "at"), ("word", "services"), 2, 30, 18, 3, (NOT_HELD,)),
    TextPair(("word", "background"),
             ("word", "me"), 2, 39, 21, 3, (NOT_HELD,)),
    TextPair(("word", "background"),
             ("word", "moment"), 2, 9, 9, 3, (LOW_SUPPORT,)),
    TextPair(("word", "background"),
             ("word", "now"), 2, 21, 15, 3, (NOT_HELD,)),
    TextPair(("word", "background"), ("word", "tell"), 2, 20, 20, 3),
    TextPair(("word", "been"), ("word", "how"), 2, 85, 85, 2, (LOW_SUPPORT,)),
    TextPair(("word", "been"), ("word", "long"), 2, 81, 81, 2, (LOW_SUPPORT,)),
    TextPair(("word", "been"),
             ("word", "machine"), 2, 38, 38, 2, (LOW_SUPPORT,)),
    TextPair(("word", "been"), ("word", "the"), 2, 39, 39, 2, (LOW_SUPPORT,)),
    TextPair(("word", "been"), ("word", "up"), 2, 39, 39, 2, (LOW_SUPPORT,)),
    TextPair(("word", "cpu"),
             ("word", "currently"), 2, 13, 13, 4, (LOW_SUPPORT,)),
    TextPair(("word", "cpu"), ("word", "days"), 2, 13, 13, 5, (LOW_SUPPORT,)),
    TextPair(("word", "cpu"), ("word", "how"), 2, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "cpu"), ("word", "moment"), 2, 33, 33, 6),
    TextPair(("word", "cpu"), ("word", "now"), 2, 25, 25, 6),
    TextPair(("word", "cpu"),
             ("word", "question"), 2, 15, 12, 5, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "cpu"), ("word", "right"), 2, 12, 12, 4, (LOW_SUPPORT,)),
    TextPair(("word", "cpu"), ("word", "tell"), 2, 23, 21, 6, (NOT_HELD,)),
    TextPair(("word", "cpu"), ("word", "these"), 2, 12, 12, 5, (LOW_SUPPORT,)),
    TextPair(("word", "cpu"),
             ("word", "what's"), 2, 28, 24, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "currently"), ("word", "how"), 2, 40, 40, 4),
    TextPair(("word", "currently"),
             ("word", "memory"), 2, 7, 7, 2, (LOW_SUPPORT,)),
    TextPair(("word", "currently"),
             ("word", "much"), 2, 7, 7, 3, (LOW_SUPPORT,)),
    TextPair(("word", "days"), ("word", "memory"), 2, 4, 4, 2, (LOW_SUPPORT,)),
    TextPair(("word", "days"), ("word", "much"), 2, 20, 20, 4),
    TextPair(("word", "has"), ("word", "how"), 2, 88, 88, 2, (LOW_SUPPORT,)),
    TextPair(("word", "has"), ("word", "long"), 2, 84, 84, 2, (LOW_SUPPORT,)),
    TextPair(("word", "has"),
             ("word", "machine"), 2, 41, 41, 2, (LOW_SUPPORT,)),
    TextPair(("word", "has"), ("word", "up"), 2, 42, 42, 2, (LOW_SUPPORT,)),
    TextPair(("word", "how"),
             ("word", "long"), 2, 117, 107, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "how"), ("word", "memory"), 2, 9, 9, 1, (LOW_SUPPORT,)),
    TextPair(("word", "in"),
             ("word", "memory"), 2, 30, 9, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "in"), ("word", "much"), 2, 10, 10, 1, (LOW_SUPPORT,)),
    TextPair(("word", "is"), ("word", "ram"), 2, 9, 9, 1, (LOW_SUPPORT,)),
    TextPair(("word", "long"),
             ("word", "machine"), 2, 39, 39, 2, (LOW_SUPPORT,)),
    TextPair(("word", "long"), ("word", "the"), 2, 62, 62, 2, (LOW_SUPPORT,)),
    TextPair(("word", "long"), ("word", "up"), 2, 41, 40, 2, (LOW_SUPPORT,)),
    TextPair(("word", "me"), ("word", "memory"), 2, 41, 37, 3, (NOT_HELD,)),
    TextPair(("word", "memory"),
             ("word", "moment"), 2, 8, 8, 2, (LOW_SUPPORT,)),
    TextPair(("word", "memory"), ("word", "much"), 2, 9, 9, 1, (LOW_SUPPORT,)),
    TextPair(("word", "memory"),
             ("word", "now"), 2, 13, 13, 3, (LOW_SUPPORT,)),
    TextPair(("word", "memory"),
             ("word", "right"), 2, 8, 8, 3, (LOW_SUPPORT,)),
    TextPair(("word", "memory"),
             ("word", "tell"), 2, 16, 16, 2, (LOW_SUPPORT,)),
    TextPair(("word", "memory"),
             ("word", "these"), 2, 4, 4, 2, (LOW_SUPPORT,)),
    TextPair(("word", "memory"), ("word", "this"), 2, 4, 4, 1, (LOW_SUPPORT,)),
    TextPair(("word", "memory"),
             ("word", "what"), 2, 62, 26, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "moment"),
             ("word", "much"), 2, 17, 17, 4, (LOW_SUPPORT,)),
    TextPair(("word", "moment"),
             ("word", "processes"), 2, 12, 12, 3, (LOW_SUPPORT,)),
    TextPair(("word", "moment"),
             ("word", "services"), 2, 29, 17, 3, (NOT_HELD,)),
    TextPair(("word", "much"), ("word", "now"), 2, 31, 31, 4),
    TextPair(("word", "much"),
             ("word", "question"), 2, 9, 9, 3, (LOW_SUPPORT,)),
    TextPair(("word", "much"), ("word", "quick"), 2, 9, 9, 3, (LOW_SUPPORT,)),
    TextPair(("word", "much"),
             ("word", "right"), 2, 18, 18, 4, (LOW_SUPPORT,)),
    TextPair(("word", "much"),
             ("word", "these"), 2, 19, 19, 4, (LOW_SUPPORT,)),
    TextPair(("word", "now"), ("word", "ram"), 2, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "now"), ("word", "services"), 2, 37, 25, 4, (NOT_HELD,)),
    TextPair(("word", "processes"),
             ("word", "which"), 2, 20, 20, 2, (LOW_SUPPORT,)),
    TextPair(("word", "ram"), ("word", "the"), 2, 9, 9, 1, (LOW_SUPPORT,)),
    TextPair(("word", "services"), ("word", "the"), 2, 33, 26, 3, (NOT_HELD,)),
    TextPair(("word", "services"),
             ("word", "what"), 2, 42, 25, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "services"),
             ("word", "which"), 2, 39, 19, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "all"),
             ("word", "my"), 3, 47, 17, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "all"), ("word", "space"), 3, 45, 45, 2, (LOW_SUPPORT,)),
    TextPair(("word", "at"), ("word", "drive"), 3, 23, 23, 2, (LOW_SUPPORT,)),
    TextPair(("word", "at"), ("word", "home"), 3, 12, 12, 1, (LOW_SUPPORT,)),
    TextPair(("word", "days"),
             ("word", "my"), 3, 11, 8, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "disk"), ("word", "most"), 3, 40, 40, 3),
    TextPair(("word", "disk"), ("word", "my"), 3, 72, 72, 4),
    TextPair(("word", "disk"), ("word", "space"), 3, 116, 116, 6),
    TextPair(("word", "disk"), ("word", "what's"), 3, 79, 79, 3),
    TextPair(("word", "drive"), ("word", "is"), 3, 79, 79, 4),
    TextPair(("word", "drive"),
             ("word", "moment"), 3, 18, 18, 2, (LOW_SUPPORT,)),
    TextPair(("word", "drive"), ("word", "now"), 3, 26, 24, 3, (NOT_HELD,)),
    TextPair(("word", "drive"), ("word", "on"), 3, 81, 81, 4),
    TextPair(("word", "drive"), ("word", "space"), 3, 47, 47, 4),
    TextPair(("word", "drive"), ("word", "up"), 3, 21, 21, 3),
    TextPair(("word", "drive"), ("word", "what"), 3, 38, 37, 4),
    TextPair(("word", "drive"),
             ("word", "what's"), 3, 16, 16, 2, (LOW_SUPPORT,)),
    TextPair(("word", "hey"), ("word", "space"), 3, 34, 29, 3, (NOT_HELD,)),
    TextPair(("word", "home"), ("word", "moment"), 3, 9, 9, 1, (LOW_SUPPORT,)),
    TextPair(("word", "home"), ("word", "space"), 3, 44, 44, 4),
    TextPair(("word", "home"), ("word", "this"), 3, 7, 7, 2, (LOW_SUPPORT,)),
    TextPair(("word", "home"), ("word", "what's"), 3, 9, 9, 1, (LOW_SUPPORT,)),
    TextPair(("word", "i"),
             ("word", "partition"), 3, 9, 8, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "i"), ("word", "space"), 3, 87, 42, 3, (NOT_HELD,)),
    TextPair(("word", "in"), ("word", "space"), 3, 48, 48, 3),
    TextPair(("word", "is"), ("word", "partition"), 3, 56, 56, 4),
    TextPair(("word", "is"), ("word", "space"), 3, 271, 225, 3, (NOT_HELD,)),
    TextPair(("word", "know"),
             ("word", "partition"), 3, 7, 6, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "know"),
             ("word", "space"), 3, 27, 14, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "me"), ("word", "space"), 3, 51, 28, 3, (NOT_HELD,)),
    TextPair(("word", "most"),
             ("word", "space"), 3, 55, 55, 2, (LOW_SUPPORT,)),
    TextPair(("word", "my"), ("word", "space"), 3, 107, 107, 4),
    TextPair(("word", "need"),
             ("word", "space"), 3, 12, 5, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "now"),
             ("word", "partition"), 3, 25, 25, 2, (LOW_SUPPORT,)),
    TextPair(("word", "ok"),
             ("word", "space"), 3, 20, 16, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "on"), ("word", "partition"), 3, 53, 53, 3),
    TextPair(("word", "on"), ("word", "root"), 3, 53, 53, 3),
    TextPair(("word", "on"), ("word", "space"), 3, 84, 84, 3),
    TextPair(("word", "partition"), ("word", "root"), 3, 68, 68, 4),
    TextPair(("word", "partition"), ("word", "space"), 3, 23, 23, 3),
    TextPair(("word", "partition"),
             ("word", "to"), 3, 7, 7, 1, (LOW_SUPPORT,)),
    TextPair(("word", "partition"),
             ("word", "up"), 3, 4, 4, 1, (LOW_SUPPORT,)),
    TextPair(("word", "partition"), ("word", "what"), 3, 31, 30, 3),
    TextPair(("word", "partition"),
             ("word", "what's"), 3, 5, 5, 2, (LOW_SUPPORT,)),
    TextPair(("word", "please"), ("word", "space"), 3, 25, 24, 4),
    TextPair(("word", "question"),
             ("word", "space"), 3, 14, 5, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "quick"),
             ("word", "space"), 3, 14, 5, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "root"),
             ("word", "space"), 3, 15, 15, 3, (LOW_SUPPORT,)),
    TextPair(("word", "root"), ("word", "what's"), 3, 5, 5, 2, (LOW_SUPPORT,)),
    TextPair(("word", "so"), ("word", "space"), 3, 49, 36, 4, (NOT_HELD,)),
    TextPair(("word", "space"),
             ("word", "tell"), 3, 42, 22, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "space"), ("word", "the"), 3, 321, 310, 6),
    TextPair(("word", "space"), ("word", "this"), 3, 38, 32, 4, (NOT_HELD,)),
    TextPair(("word", "space"),
             ("word", "to"), 3, 23, 16, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "space"), ("word", "what"), 3, 175, 175, 3),
    TextPair(("verb", "display"), ("word", "it"), 4, 7, 7, 2, (LOW_SUPPORT,)),
    TextPair(("verb", "display"),
             ("word", "the"), 4, 16, 16, 4, (LOW_SUPPORT,)),
    TextPair(("verb", "find"), ("word", "fix"), 4, 10, 10, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "find"), ("word", "help"), 4, 15, 15, 3, (LOW_SUPPORT,)),
    TextPair(("verb", "find"), ("word", "it"), 4, 31, 30, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "find"), ("word", "out"), 4, 64, 64, 4),
    TextPair(("verb", "find"), ("word", "slow"), 4, 10, 10, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "find"), ("word", "why"), 4, 54, 54, 4),
    TextPair(("verb", "restart"),
             ("word", "died"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("verb", "restart"),
             ("word", "it"), 4, 50, 26, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "restart"), ("word", "the"), 4, 29, 28, 3),
    TextPair(("verb", "see"), ("verb", "start"), 4, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "see"), ("word", "docker"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("verb", "see"), ("word", "won't"), 4, 3, 3, 2, (LOW_SUPPORT,)),
    TextPair(("verb", "start"),
             ("word", "it"), 4, 16, 7, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "start"), ("word", "why"), 4, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "start"),
             ("word", "won't"), 4, 14, 14, 2, (LOW_SUPPORT,)),
    TextPair(("verb", "stop"), ("word", "fix"), 4, 2, 2, 2, (LOW_SUPPORT,)),
    TextPair(("verb", "stop"), ("word", "is"), 4, 28, 28, 2, (LOW_SUPPORT,)),
    TextPair(("verb", "stop"), ("word", "sound"), 4, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "stop"),
             ("word", "working"), 4, 8, 8, 2, (LOW_SUPPORT,)),
    TextPair(("verb", "update"), ("word", "fix"), 4, 2, 2, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "update"),
             ("word", "stuck"), 4, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "update"), ("word", "why"), 4, 7, 7, 2, (LOW_SUPPORT,)),
    TextPair(("word", "and"), ("word", "fix"), 4, 85, 84, 3),
    TextPair(("word", "and"), ("word", "out"), 4, 65, 65, 4),
    TextPair(("word", "and"), ("word", "slow"), 4, 10, 10, 1, (LOW_SUPPORT,)),
    TextPair(("word", "and"), ("word", "sound"), 4, 18, 18, 3, (LOW_SUPPORT,)),
    TextPair(("word", "and"), ("word", "why"), 4, 22, 22, 2, (LOW_SUPPORT,)),
    TextPair(("word", "audio"), ("word", "the"), 4, 36, 33, 4, (NOT_HELD,)),
    TextPair(("word", "back"), ("word", "bring"), 4, 7, 7, 1, (LOW_SUPPORT,)),
    TextPair(("word", "back"),
             ("word", "nginx"), 4, 6, 1, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "battery"), ("word", "the"), 4, 34, 34, 4),
    TextPair(("word", "bluetooth"),
             ("word", "it"), 4, 7, 7, 2, (LOW_SUPPORT,)),
    TextPair(("word", "bluetooth"),
             ("word", "pair"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "bluetooth"),
             ("word", "reset"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "bluetooth"),
             ("word", "the"), 4, 23, 20, 4, (NOT_HELD,)),
    TextPair(("word", "bluetooth"),
             ("word", "won't"), 4, 3, 3, 1, (LOW_SUPPORT,)),
    TextPair(("word", "bring"), ("word", "it"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "bring"), ("word", "nginx"), 4, 2, 2, 1, (LOW_SUPPORT,)),
    TextPair(("word", "bring"),
             ("word", "up"), 4, 168, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "browser"), ("word", "the"), 4, 32, 32, 4),
    TextPair(("word", "clock"), ("word", "the"), 4, 38, 38, 4),
    TextPair(("word", "cpu"), ("word", "fix"), 4, 3, 3, 2, (LOW_SUPPORT,)),
    TextPair(("word", "crashed"), ("word", "it"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "crashed"), ("word", "the"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "died"), ("word", "hey"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "died"), ("word", "it"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "died"), ("word", "nginx"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "docker"), ("word", "why"), 4, 6, 6, 2, (LOW_SUPPORT,)),
    TextPair(("word", "docker"),
             ("word", "won't"), 4, 3, 3, 1, (LOW_SUPPORT,)),
    TextPair(("word", "download"), ("word", "it"), 4, 23, 21, 3, (NOT_HELD,)),
    TextPair(("word", "download"),
             ("word", "stuck"), 4, 10, 10, 1, (LOW_SUPPORT,)),
    TextPair(("word", "download"),
             ("word", "unstick"), 4, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("word", "dropping"),
             ("word", "fix"), 4, 7, 7, 2, (LOW_SUPPORT,)),
    TextPair(("word", "dropping"),
             ("word", "it"), 4, 14, 14, 2, (LOW_SUPPORT,)),
    TextPair(("word", "dropping"),
             ("word", "keeps"), 4, 19, 19, 2, (LOW_SUPPORT,)),
    TextPair(("word", "dropping"),
             ("word", "the"), 4, 12, 12, 2, (LOW_SUPPORT,)),
    TextPair(("word", "dropping"),
             ("word", "wifi"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "eating"), ("word", "fix"), 4, 3, 3, 2, (LOW_SUPPORT,)),
    TextPair(("word", "fans"), ("word", "it"), 4, 25, 25, 3),
    TextPair(("word", "fans"), ("word", "loud"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "fans"), ("word", "out"), 4, 2, 2, 1, (LOW_SUPPORT,)),
    TextPair(("word", "fans"), ("word", "sort"), 4, 2, 2, 1, (LOW_SUPPORT,)),
    TextPair(("word", "firefox"), ("word", "fix"), 4, 3, 3, 1, (LOW_SUPPORT,)),
    TextPair(("word", "firefox"),
             ("word", "frozen"), 4, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("word", "firefox"),
             ("word", "won't"), 4, 9, 9, 1, (LOW_SUPPORT,)),
    TextPair(("word", "fix"), ("word", "frozen"), 4, 7, 7, 2, (LOW_SUPPORT,)),
    TextPair(("word", "fix"), ("word", "help"), 4, 31, 31, 3),
    TextPair(("word", "fix"), ("word", "hey"), 4, 40, 40, 4),
    TextPair(("word", "fix"), ("word", "is"), 4, 111, 111, 4),
    TextPair(("word", "fix"), ("word", "it"), 4, 221, 219, 4),
    TextPair(("word", "fix"), ("word", "keeps"), 4, 37, 37, 4),
    TextPair(("word", "fix"), ("word", "listen"), 4, 21, 21, 3),
    TextPair(("word", "fix"), ("word", "my"), 4, 25, 25, 1, (LOW_SUPPORT,)),
    TextPair(("word", "fix"),
             ("word", "ok"), 4, 19, 18, 4, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "fix"), ("word", "out"), 4, 32, 32, 3),
    TextPair(("word", "fix"), ("word", "printer"), 4, 9, 9, 2, (LOW_SUPPORT,)),
    TextPair(("word", "fix"),
             ("word", "slow"), 4, 14, 13, 3, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "fix"), ("word", "so"), 4, 38, 34, 4, (NOT_HELD,)),
    TextPair(("word", "fix"), ("word", "sound"), 4, 7, 7, 2, (LOW_SUPPORT,)),
    TextPair(("word", "fix"), ("word", "the"), 4, 186, 186, 5),
    TextPair(("word", "fix"), ("word", "um"), 4, 15, 15, 3, (LOW_SUPPORT,)),
    TextPair(("word", "fix"), ("word", "why"), 4, 22, 22, 2, (LOW_SUPPORT,)),
    TextPair(("word", "fix"), ("word", "wifi"), 4, 3, 3, 1, (LOW_SUPPORT,)),
    TextPair(("word", "fix"), ("word", "won't"), 4, 37, 37, 3),
    TextPair(("word", "fix"),
             ("word", "working"), 4, 15, 15, 2, (LOW_SUPPORT,)),
    TextPair(("word", "frozen"), ("word", "is"), 4, 31, 31, 3),
    TextPair(("word", "frozen"), ("word", "it"), 4, 10, 10, 2, (LOW_SUPPORT,)),
    TextPair(("word", "frozen"), ("word", "the"), 4, 22, 22, 3),
    TextPair(("word", "frozen"), ("word", "you"), 4, 3, 3, 2, (LOW_SUPPORT,)),
    TextPair(("word", "help"), ("word", "why"), 4, 13, 13, 3, (LOW_SUPPORT,)),
    TextPair(("word", "help"),
             ("word", "won't"), 4, 13, 13, 3, (LOW_SUPPORT,)),
    TextPair(("word", "is"), ("word", "slow"), 4, 37, 37, 4),
    TextPair(("word", "is"), ("word", "unstick"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "is"), ("word", "why"), 4, 485, 230, 3, (NOT_HELD,)),
    TextPair(("word", "it"), ("word", "keeps"), 4, 50, 50, 4),
    TextPair(("word", "it"), ("word", "loud"), 4, 7, 7, 2, (LOW_SUPPORT,)),
    TextPair(("word", "it"), ("word", "pair"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "it"), ("word", "printer"), 4, 33, 33, 3),
    TextPair(("word", "it"), ("word", "reset"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "it"), ("word", "slow"), 4, 21, 21, 4),
    TextPair(("word", "it"),
             ("word", "something"), 4, 56, 39, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "it"), ("word", "sort"), 4, 80, 80, 3),
    TextPair(("word", "it"), ("word", "sound"), 4, 11, 11, 2, (LOW_SUPPORT,)),
    TextPair(("word", "it"), ("word", "stuck"), 4, 31, 31, 3),
    TextPair(("word", "it"), ("word", "unstick"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "it"), ("word", "vpn"), 4, 6, 6, 2, (LOW_SUPPORT,)),
    TextPair(("word", "it"), ("word", "why"), 4, 22, 22, 2, (LOW_SUPPORT,)),
    TextPair(("word", "it"),
             ("word", "wifi"), 4, 9, 6, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "it"), ("word", "won't"), 4, 56, 56, 3),
    TextPair(("word", "keeps"),
             ("word", "so"), 4, 18, 14, 3, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "keeps"), ("word", "wifi"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "loud"), ("word", "out"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "loud"), ("word", "sort"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "loud"), ("word", "the"), 4, 23, 23, 3),
    TextPair(("word", "microphone"),
             ("word", "the"), 4, 38, 28, 5, (NOT_HELD,)),
    TextPair(("word", "model"), ("word", "server"), 4, 35, 35, 4),
    TextPair(("word", "model"), ("word", "the"), 4, 41, 36, 4, (NOT_HELD,)),
    TextPair(("word", "nginx"),
             ("word", "up"), 4, 15, 5, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "not"), ("word", "working"), 4, 23, 23, 4),
    TextPair(("word", "ok"), ("word", "won't"), 4, 11, 11, 3, (LOW_SUPPORT,)),
    TextPair(("word", "out"), ("word", "slow"), 4, 10, 10, 1, (LOW_SUPPORT,)),
    TextPair(("word", "out"), ("word", "sort"), 4, 58, 58, 4),
    TextPair(("word", "out"), ("word", "the"), 4, 253, 162, 5, (NOT_HELD,)),
    TextPair(("word", "out"), ("word", "why"), 4, 178, 84, 4, (NOT_HELD,)),
    TextPair(("word", "pair"), ("word", "reset"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "pair"), ("word", "won't"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "printer"),
             ("word", "stuck"), 4, 18, 18, 2, (LOW_SUPPORT,)),
    TextPair(("word", "printer"),
             ("word", "won't"), 4, 4, 4, 2, (LOW_SUPPORT,)),
    TextPair(("word", "reset"), ("word", "won't"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "server"), ("word", "the"), 4, 71, 35, 4, (NOT_HELD,)),
    TextPair(("word", "so"), ("word", "won't"), 4, 26, 26, 3),
    TextPair(("word", "sound"), ("word", "the"), 4, 122, 46, 6, (NOT_HELD,)),
    TextPair(("word", "sound"),
             ("word", "working"), 4, 60, 2, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "stuck"),
             ("word", "unstick"), 4, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "the"),
             ("word", "touchpad"), 4, 19, 19, 4, (LOW_SUPPORT,)),
    TextPair(("word", "the"),
             ("word", "unstick"), 4, 18, 18, 1, (LOW_SUPPORT,)),
    TextPair(("word", "the"), ("word", "vpn"), 4, 34, 34, 4),
    TextPair(("word", "the"), ("word", "webcam"), 4, 60, 27, 4, (NOT_HELD,)),
    TextPair(("word", "the"), ("word", "why"), 4, 409, 246, 5, (NOT_HELD,)),
    TextPair(("word", "the"), ("word", "wifi"), 4, 107, 31, 5, (NOT_HELD,)),
    TextPair(("word", "the"), ("word", "working"), 4, 164, 46, 3, (NOT_HELD,)),
    TextPair(("word", "why"), ("word", "won't"), 4, 35, 35, 4),
    TextPair(("verb", "find"),
             ("word", "duplicate"), 5, 15, 15, 2, (LOW_SUPPORT,)),
    TextPair(("verb", "find"),
             ("word", "files"), 5, 37, 15, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "read"),
             ("word", "a"), 5, 27, 18, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "read"), ("word", "file"), 5, 18, 18, 2, (LOW_SUPPORT,)),
    TextPair(("verb", "write"), ("word", "a"), 5, 289, 289, 9),
    TextPair(("verb", "write"),
             ("word", "bash"), 5, 18, 18, 6, (LOW_SUPPORT,)),
    TextPair(("verb", "write"), ("word", "in"), 5, 52, 52, 5),
    TextPair(("word", "a"), ("word", "bash"), 5, 118, 118, 9),
    TextPair(("word", "a"), ("word", "c"), 5, 77, 77, 8),
    TextPair(("word", "a"), ("word", "code"), 5, 209, 209, 9),
    TextPair(("word", "a"), ("word", "command"), 5, 124, 124, 7),
    TextPair(("word", "a"), ("word", "count"), 5, 33, 33, 3),
    TextPair(("word", "a"), ("word", "csv"), 5, 135, 135, 6),
    TextPair(("word", "a"), ("word", "folder"), 5, 97, 97, 6),
    TextPair(("word", "a"), ("word", "function"), 5, 102, 102, 9),
    TextPair(("word", "a"), ("word", "host"), 5, 29, 29, 5),
    TextPair(("word", "a"), ("word", "javascript"), 5, 98, 98, 8),
    TextPair(("word", "a"), ("word", "liner"), 5, 103, 103, 7),
    TextPair(("word", "a"), ("word", "lines"), 5, 63, 63, 6),
    TextPair(("word", "a"), ("word", "load"), 5, 63, 33, 3, (NOT_HELD,)),
    TextPair(("word", "a"), ("word", "python"), 5, 107, 107, 10),
    TextPair(("word", "a"), ("word", "reverse"), 5, 9, 9, 2, (LOW_SUPPORT,)),
    TextPair(("word", "a"), ("word", "rust"), 5, 95, 95, 8),
    TextPair(("word", "a"), ("word", "shell"), 5, 83, 83, 9),
    TextPair(("word", "a"), ("word", "sql"), 5, 72, 72, 8),
    TextPair(("word", "a"), ("word", "string"), 5, 22, 22, 5),
    TextPair(("word", "a"), ("word", "to"), 5, 287, 196, 7, (NOT_HELD,)),
    TextPair(("word", "a"), ("word", "with"), 5, 149, 149, 3),
    TextPair(("word", "back"),
             ("word", "folder"), 5, 12, 12, 2, (LOW_SUPPORT,)),
    TextPair(("word", "back"), ("word", "home"), 5, 10, 10, 2, (LOW_SUPPORT,)),
    TextPair(("word", "back"), ("word", "my"), 5, 12, 12, 2, (LOW_SUPPORT,)),
    TextPair(("word", "bash"), ("word", "in"), 5, 59, 59, 8),
    TextPair(("word", "bash"), ("word", "the"), 5, 5, 5, 1, (LOW_SUPPORT,)),
    TextPair(("word", "bash"), ("word", "to"), 5, 24, 24, 5),
    TextPair(("word", "command"), ("word", "to"), 5, 44, 34, 3, (NOT_HELD,)),
    TextPair(("word", "count"),
             ("word", "file"), 5, 20, 20, 2, (LOW_SUPPORT,)),
    TextPair(("word", "count"), ("word", "in"), 5, 22, 22, 2, (LOW_SUPPORT,)),
    TextPair(("word", "count"), ("word", "liner"), 5, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "count"),
             ("word", "lines"), 5, 21, 21, 2, (LOW_SUPPORT,)),
    TextPair(("word", "count"), ("word", "me"), 5, 13, 13, 2, (LOW_SUPPORT,)),
    TextPair(("word", "count"), ("word", "one"), 5, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "count"), ("word", "to"), 5, 13, 13, 2, (LOW_SUPPORT,)),
    TextPair(("word", "csv"), ("word", "file"), 5, 88, 88, 5),
    TextPair(("word", "csv"), ("word", "to"), 5, 78, 78, 5),
    TextPair(("word", "duplicate"), ("word", "files"), 5, 36, 36, 5),
    TextPair(("word", "duplicate"),
             ("word", "to"), 5, 9, 9, 1, (LOW_SUPPORT,)),
    TextPair(("word", "file"), ("word", "in"), 5, 127, 127, 6),
    TextPair(("word", "file"), ("word", "liner"), 5, 20, 20, 4),
    TextPair(("word", "file"), ("word", "lines"), 5, 48, 48, 5),
    TextPair(("word", "file"), ("word", "me"), 5, 77, 77, 7),
    TextPair(("word", "file"), ("word", "one"), 5, 25, 25, 4),
    TextPair(("word", "file"), ("word", "to"), 5, 67, 67, 3),
    TextPair(("word", "file"), ("word", "you"), 5, 44, 39, 4, (NOT_HELD,)),
    TextPair(("word", "how"), ("word", "python"), 5, 7, 7, 1, (LOW_SUPPORT,)),
    TextPair(("word", "in"), ("word", "javascript"), 5, 48, 48, 7),
    TextPair(("word", "in"), ("word", "liner"), 5, 31, 31, 3),
    TextPair(("word", "in"), ("word", "lines"), 5, 33, 33, 5),
    TextPair(("word", "in"), ("word", "python"), 5, 27, 27, 7),
    TextPair(("word", "javascript"),
             ("word", "what"), 5, 3, 3, 1, (LOW_SUPPORT,)),
    TextPair(("word", "liner"),
             ("word", "lines"), 5, 13, 13, 2, (LOW_SUPPORT,)),
    TextPair(("word", "liner"), ("word", "one"), 5, 103, 103, 7),
    TextPair(("word", "liner"), ("word", "to"), 5, 25, 25, 2, (LOW_SUPPORT,)),
    TextPair(("word", "lines"), ("word", "me"), 5, 27, 27, 5),
    TextPair(("word", "lines"), ("word", "one"), 5, 14, 14, 3, (LOW_SUPPORT,)),
    TextPair(("word", "lines"), ("word", "to"), 5, 12, 12, 2, (LOW_SUPPORT,)),
    TextPair(("word", "python"),
             ("word", "quick"), 5, 6, 4, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "python"), ("word", "to"), 5, 20, 7, 3, (NOT_HELD,)),
    TextPair(("word", "python"), ("word", "you"), 5, 67, 45, 9, (NOT_HELD,)),
    TextPair(("word", "reverse"),
             ("word", "string"), 5, 9, 9, 2, (LOW_SUPPORT,)),
    TextPair(("word", "reverse"), ("word", "to"), 5, 6, 6, 1, (LOW_SUPPORT,)),
    TextPair(("word", "script"), ("word", "to"), 5, 22, 22, 5),
    TextPair(("word", "sql"), ("word", "to"), 5, 25, 25, 3),
    TextPair(("word", "string"), ("word", "to"), 5, 6, 6, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "install"),
             ("word", "what's"), 6, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "about"),
             ("word", "machine"), 6, 16, 16, 3, (LOW_SUPPORT,)),
    TextPair(("word", "about"), ("word", "this"), 6, 27, 15, 3, (NOT_HELD,)),
    TextPair(("word", "here"), ("word", "how"), 6, 32, 32, 3),
    TextPair(("word", "intergenos"),
             ("word", "of"), 6, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "intergenos"),
             ("word", "version"), 6, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "intergenos"),
             ("word", "you"), 6, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("word", "machine"),
             ("word", "where"), 6, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "manager"),
             ("word", "what"), 6, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "of"),
             ("word", "this"), 6, 13, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "of"),
             ("word", "what"), 6, 4, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "package"),
             ("word", "what"), 6, 10, 10, 1, (LOW_SUPPORT,)),
    TextPair(("word", "shell"),
             ("word", "this"), 6, 27, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "this"),
             ("word", "where"), 6, 3, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "get"), ("word", "of"), 7, 126, 103, 4, (NOT_HELD,)),
    TextPair(("verb", "remove"), ("verb", "use"), 7, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("verb", "uninstall"), ("word", "discord"), 7, 21, 21, 4),
    TextPair(("verb", "uninstall"),
             ("word", "i"), 7, 1, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "update"), ("word", "go"), 7, 41, 37, 3, (NOT_HELD,)),
    TextPair(("verb", "update"), ("word", "kernel"), 7, 65, 65, 4),
    TextPair(("verb", "update"), ("word", "mpv"), 7, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("verb", "update"),
             ("word", "nginx"), 7, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("verb", "use"),
             ("word", "tmux"), 7, 3, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "back"), ("word", "firefox"), 7, 27, 27, 3),
    TextPair(("word", "back"), ("word", "roll"), 7, 140, 140, 5),
    TextPair(("word", "don't"),
             ("word", "steam"), 7, 4, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "downgrade"), ("word", "nginx"), 7, 24, 24, 4),
    TextPair(("word", "firefox"), ("word", "roll"), 7, 22, 22, 3),
    TextPair(("word", "gimp"), ("word", "the"), 7, 21, 7, 3, (NOT_HELD,)),
    TextPair(("word", "go"),
             ("word", "mpv"), 7, 17, 4, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "it"),
             ("word", "libreoffice"), 7, 4, 3, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "it"),
             ("word", "tmux"), 7, 2, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "it"), ("word", "vim"), 7, 3, 3, 1, (LOW_SUPPORT,)),
    TextPair(("word", "it"), ("word", "wine"), 7, 3, 3, 1, (LOW_SUPPORT,)),
    TextPair(("word", "mpv"),
             ("word", "one"), 7, 11, 7, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "mpv"),
             ("word", "the"), 7, 31, 18, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "old"), ("word", "the"), 7, 16, 16, 2, (LOW_SUPPORT,)),
    TextPair(("word", "roll"), ("word", "the"), 7, 124, 124, 4),
    TextPair(("verb", "check"), ("verb", "run"), 8, 33, 7, 3, (NOT_HELD,)),
    TextPair(("verb", "check"),
             ("word", "for"), 8, 26, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "check"),
             ("word", "secure"), 8, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("verb", "do"),
             ("word", "ssh"), 8, 31, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "open"), ("word", "ports"), 8, 80, 68, 3, (NOT_HELD,)),
    TextPair(("word", "are"), ("word", "ports"), 8, 95, 95, 2, (LOW_SUPPORT,)),
    TextPair(("word", "boot"), ("word", "on"), 8, 18, 18, 1, (LOW_SUPPORT,)),
    TextPair(("word", "can"),
             ("word", "ssh"), 8, 9, 1, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "can"), ("word", "status"), 8, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "date"),
             ("word", "system"), 8, 59, 35, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "date"),
             ("word", "the"), 8, 110, 60, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "date"),
             ("word", "to"), 8, 245, 82, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "date"),
             ("word", "up"), 8, 245, 82, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "disk"),
             ("word", "encrypted"), 8, 17, 17, 1, (LOW_SUPPORT,)),
    TextPair(("word", "encrypted"),
             ("word", "is"), 8, 20, 20, 1, (LOW_SUPPORT,)),
    TextPair(("word", "encrypted"),
             ("word", "the"), 8, 20, 20, 1, (LOW_SUPPORT,)),
    TextPair(("word", "exposed"),
             ("word", "is"), 8, 21, 21, 2, (LOW_SUPPORT,)),
    TextPair(("word", "exposed"), ("word", "ssh"), 8, 7, 7, 1, (LOW_SUPPORT,)),
    TextPair(("word", "exposed"),
             ("word", "the"), 8, 11, 11, 1, (LOW_SUPPORT,)),
    TextPair(("word", "in"), ("word", "logged"), 8, 13, 13, 2, (LOW_SUPPORT,)),
    TextPair(("word", "in"), ("word", "who"), 8, 11, 11, 1, (LOW_SUPPORT,)),
    TextPair(("word", "is"), ("word", "logged"), 8, 11, 11, 1, (LOW_SUPPORT,)),
    TextPair(("word", "is"), ("word", "secure"), 8, 17, 17, 1, (LOW_SUPPORT,)),
    TextPair(("word", "is"), ("word", "ssh"), 8, 7, 7, 1, (LOW_SUPPORT,)),
    TextPair(("word", "listening"),
             ("word", "me"), 8, 46, 20, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "logged"), ("word", "me"), 8, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("word", "logged"), ("word", "now"), 8, 5, 5, 1, (LOW_SUPPORT,)),
    TextPair(("word", "logged"), ("word", "the"), 8, 2, 2, 1, (LOW_SUPPORT,)),
    TextPair(("word", "logged"), ("word", "this"), 8, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("word", "logged"),
             ("word", "who"), 8, 11, 11, 1, (LOW_SUPPORT,)),
    TextPair(("word", "logged"), ("word", "you"), 8, 4, 4, 1, (LOW_SUPPORT,)),
    TextPair(("word", "me"),
             ("word", "ssh"), 8, 5, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "me"), ("word", "status"), 8, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "me"),
             ("word", "who"), 8, 10, 1, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "now"),
             ("word", "secure"), 8, 6, 4, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "now"),
             ("word", "security"), 8, 10, 9, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "now"), ("word", "ssh"), 8, 4, 4, 1, (LOW_SUPPORT,)),
    TextPair(("word", "now"), ("word", "status"), 8, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "now"), ("word", "who"), 8, 5, 5, 1, (LOW_SUPPORT,)),
    TextPair(("word", "on"), ("word", "secure"), 8, 17, 17, 1, (LOW_SUPPORT,)),
    TextPair(("word", "please"),
             ("word", "ports"), 8, 11, 8, 3, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "please"),
             ("word", "status"), 8, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "ports"), ("word", "the"), 8, 57, 45, 5, (NOT_HELD,)),
    TextPair(("word", "ports"),
             ("word", "what"), 8, 56, 56, 2, (LOW_SUPPORT,)),
    TextPair(("word", "right"),
             ("word", "security"), 8, 6, 6, 1, (LOW_SUPPORT,)),
    TextPair(("word", "secure"), ("word", "this"), 8, 1, 1, 1, (LOW_SUPPORT,)),
    TextPair(("word", "so"),
             ("word", "who"), 8, 2, 1, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "ssh"),
             ("word", "the"), 8, 43, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "ssh"), ("word", "this"), 8, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "ssh"),
             ("word", "you"), 8, 16, 1, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "status"), ("word", "the"), 8, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "status"), ("word", "you"), 8, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "the"), ("word", "there"), 8, 8, 8, 2, (LOW_SUPPORT,)),
    TextPair(("word", "the"),
             ("word", "who"), 8, 20, 2, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("verb", "start"),
             ("word", "over"), 10, 15, 15, 1, (LOW_SUPPORT,)),
    TextPair(("word", "about"),
             ("word", "remember"), 10, 26, 26, 2, (LOW_SUPPORT,)),
    TextPair(("word", "are"),
             ("word", "still"), 10, 30, 11, 1, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "can"),
             ("word", "last"), 10, 27, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "conversation"),
             ("word", "the"), 10, 6, 6, 1, (LOW_SUPPORT,)),
    TextPair(("word", "drop"),
             ("word", "now"), 10, 6, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "drop"),
             ("word", "please"), 10, 10, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "drop"), ("word", "the"), 10, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "drop"),
             ("word", "you"), 10, 21, 0, 0, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "hold"), ("word", "on"), 10, 13, 13, 1, (LOW_SUPPORT,)),
    TextPair(("word", "i"),
             ("word", "last"), 10, 20, 17, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "i"), ("word", "told"), 10, 28, 28, 2, (LOW_SUPPORT,)),
    TextPair(("word", "last"), ("word", "please"), 10, 60, 19, 3, (NOT_HELD,)),
    TextPair(("word", "last"), ("word", "thing"), 10, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "last"), ("word", "you"), 10, 109, 59, 3, (NOT_HELD,)),
    TextPair(("word", "me"),
             ("word", "remember"), 10, 32, 26, 2, (LOW_SUPPORT, NOT_HELD,)),
    TextPair(("word", "now"), ("word", "that"), 10, 0, 0, 0, (LOW_SUPPORT,)),
    TextPair(("word", "told"),
             ("word", "what"), 10, 25, 25, 2, (LOW_SUPPORT,)),
    TextPair(("word", "told"), ("word", "you"), 10, 28, 28, 2, (LOW_SUPPORT,)),
)


# THE FOURTH FAMILY, stated from its own pass over the READ rows
# (subject_counts.json, "features" and "gates"). THE HELD SIDE HAS NOT
# COUNTED IT: no row carries a mark, and each holds its read counts alone.
# BY COUNT: of the 1168 features seen on the read side, 65 hold the rule's
# share for one class; the 7 of class 9 are counted and left out, and 58
# name a class: 6 class 1, 13 class 2, 8 class 3, 10 class 4, 2 class 5, 4
# class 6, 4 class 7, 10 class 8 and 1 class 10. 55 gate a turn.
SUBJECT_FEATURES: tuple[SubjectFeature, ...] = (
    # frame, kind, asked: class; read phrasings, of the class, read
    # templates of the class
    SubjectFeature("none", "none", "AS", 1, 21, 20, 3),
    SubjectFeature("verb:install", "package", "A", 1, 164, 164, 6),
    SubjectFeature("verb:put", "assistant", "AS", 1, 93, 93, 3),
    SubjectFeature("verb:put", "machine", "AS", 1, 174, 174, 3),
    SubjectFeature("verb:put", "part:whole", "AS", 1, 141, 141, 3),
    SubjectFeature("verb:put", "unit", "AS", 1, 114, 114, 3),
    SubjectFeature("be", "part:run", "S", 2, 69, 69, 5),
    SubjectFeature("how-quantity", "part:resource", "S", 2, 125, 125, 3),
    SubjectFeature("how-quantity", "unit", "S", 2, 54, 54, 3),
    SubjectFeature("what-doing", "cache:cpu_info", "", 2, 91, 91, 5),
    SubjectFeature("what-doing", "cache:memory_usage", "", 2, 67, 67, 4),
    SubjectFeature("what-doing", "part:resource", "", 2, 175, 175, 5),
    SubjectFeature("what-doing", "reading", "", 2, 150, 150, 5),
    SubjectFeature("what-is", "cache:cpu_info", "", 2, 24, 23, 3),
    SubjectFeature("what-noun", "cache:service_list", "S", 2, 36, 36, 4),
    SubjectFeature("what-noun", "part:run", "S", 2, 50, 50, 4),
    SubjectFeature("which", "cache:service_list", "S", 2, 53, 53, 4),
    SubjectFeature("which", "none", "S", 2, 42, 42, 4),
    SubjectFeature("which", "part:run", "S", 2, 53, 53, 4),
    SubjectFeature("what-doing", "cache:disk_usage", "S", 3, 104, 104, 3),
    SubjectFeature("what-doing", "dir", "", 3, 56, 56, 3),
    SubjectFeature("what-doing", "dir", "S", 3, 79, 79, 3),
    SubjectFeature("what-doing", "disk", "S", 3, 188, 188, 3),
    SubjectFeature("what-doing", "part:storage", "S", 3, 185, 185, 3),
    SubjectFeature("what-doing", "unit", "S", 3, 53, 53, 3),
    SubjectFeature("what-doing", "user", "S", 3, 31, 31, 3),
    SubjectFeature("what-is", "cache:disk_usage", "S", 3, 30, 30, 3),
    SubjectFeature("be", "cache:cpu_info", "A", 4, 22, 22, 3),
    SubjectFeature("be", "part:device", "A", 4, 54, 54, 3),
    SubjectFeature("be", "part:resource", "A", 4, 31, 31, 5),
    SubjectFeature("be", "reading", "A", 4, 30, 30, 4),
    SubjectFeature("be", "unit", "A", 4, 62, 62, 5),
    SubjectFeature("none", "part:device", "A", 4, 98, 98, 7),
    SubjectFeature("none", "part:device", "S", 4, 36, 36, 4),
    SubjectFeature("none", "part:network", "A", 4, 25, 25, 3),
    SubjectFeature("verb:display", "part:device", "", 4, 33, 33, 4),
    SubjectFeature("verb:stop", "part:device", "AS", 4, 29, 29, 3),
    SubjectFeature("how-to", "package", "", 5, 51, 51, 3),
    SubjectFeature("how-to", "program", "", 5, 60, 60, 3),
    SubjectFeature("what-noun", "machine", "", 6, 39, 39, 3),
    SubjectFeature("what-noun", "part:identity", "", 6, 89, 89, 3),
    SubjectFeature("what-noun", "part:whole", "", 6, 27, 27, 3),
    SubjectFeature("which", "part:identity", "", 6, 50, 50, 4),
    SubjectFeature("verb:remove", "program", "A", 7, 22, 22, 4),
    SubjectFeature("verb:update", "cache:kernel", "A", 7, 29, 29, 3),
    SubjectFeature("verb:update", "part:identity", "A", 7, 29, 29, 3),
    SubjectFeature("verb:use", "program", "A", 7, 47, 47, 3),
    SubjectFeature("be", "cache:disk_usage", "S", 8, 103, 99, 4),
    SubjectFeature("be", "part:security", "", 8, 37, 37, 4),
    SubjectFeature("be", "part:security", "S", 8, 490, 486, 7),
    SubjectFeature("verb:check", "assistant", "", 8, 89, 85, 5),
    SubjectFeature("verb:check", "assistant", "S", 8, 56, 54, 5),
    SubjectFeature("verb:check", "mount", "", 8, 95, 95, 3),
    SubjectFeature("verb:check", "part:security", "", 8, 61, 61, 3),
    SubjectFeature("verb:check", "part:security", "S", 8, 51, 51, 5),
    SubjectFeature("what-noun", "part:security", "S", 8, 58, 58, 3),
    SubjectFeature("who", "part:security", "S", 8, 80, 80, 4),
    SubjectFeature("verb:stop", "none", "A", 10, 46, 46, 6),
)

SUBJECT_GATES: tuple[SubjectGate, ...] = (
    # frame, kind, asked; read phrasings, of the group, read templates of
    # the group
    SubjectGate("be", "cache:disk_usage", "S", 103, 103, 6),
    SubjectGate("be", "machine", "", 49, 49, 5),
    SubjectGate("be", "machine", "S", 72, 72, 6),
    SubjectGate("be", "part:run", "S", 69, 69, 5),
    SubjectGate("be", "part:security", "", 37, 37, 4),
    SubjectGate("be", "part:whole", "S", 20, 20, 3),
    SubjectGate("how-quantity", "cache:memory_usage", "", 77, 77, 5),
    SubjectGate("how-quantity", "part:resource", "", 120, 120, 6),
    SubjectGate("how-quantity", "part:resource", "S", 125, 125, 3),
    SubjectGate("how-quantity", "reading", "", 120, 120, 6),
    SubjectGate("how-quantity", "unit", "", 22, 22, 3),
    SubjectGate("how-quantity", "unit", "S", 54, 54, 3),
    SubjectGate("verb:check", "assistant", "", 89, 89, 6),
    SubjectGate("verb:check", "assistant", "S", 56, 56, 6),
    SubjectGate("verb:check", "mount", "", 95, 95, 3),
    SubjectGate("verb:check", "part:security", "", 61, 61, 3),
    SubjectGate("verb:check", "part:security", "S", 51, 51, 5),
    SubjectGate("verb:use", "part:network", "S", 37, 37, 3),
    SubjectGate("what-doing", "cache:cpu_info", "", 91, 91, 5),
    SubjectGate("what-doing", "cache:disk_usage", "", 57, 57, 4),
    SubjectGate("what-doing", "cache:disk_usage", "S", 104, 104, 3),
    SubjectGate("what-doing", "cache:memory_usage", "", 67, 67, 4),
    SubjectGate("what-doing", "dir", "", 56, 56, 3),
    SubjectGate("what-doing", "dir", "S", 79, 79, 3),
    SubjectGate("what-doing", "disk", "", 187, 187, 4),
    SubjectGate("what-doing", "disk", "S", 188, 188, 3),
    SubjectGate("what-doing", "machine", "", 84, 84, 6),
    SubjectGate("what-doing", "part:resource", "", 175, 175, 5),
    SubjectGate("what-doing", "part:storage", "", 175, 175, 4),
    SubjectGate("what-doing", "part:storage", "S", 185, 185, 3),
    SubjectGate("what-doing", "part:whole", "", 69, 69, 5),
    SubjectGate("what-doing", "reading", "", 150, 150, 5),
    SubjectGate("what-doing", "unit", "S", 53, 53, 3),
    SubjectGate("what-doing", "user", "S", 31, 31, 3),
    SubjectGate("what-is", "cache:cpu_info", "", 24, 24, 4),
    SubjectGate("what-is", "cache:disk_usage", "S", 30, 30, 3),
    SubjectGate("what-is", "machine", "", 57, 57, 5),
    SubjectGate("what-is", "machine", "S", 43, 43, 5),
    SubjectGate("what-is", "part:run", "", 59, 59, 3),
    SubjectGate("what-is", "part:whole", "", 30, 30, 4),
    SubjectGate("what-is", "part:whole", "S", 32, 32, 4),
    SubjectGate("what-noun", "cache:cpu_info", "", 28, 28, 3),
    SubjectGate("what-noun", "cache:service_list", "S", 36, 36, 4),
    SubjectGate("what-noun", "machine", "", 39, 39, 3),
    SubjectGate("what-noun", "part:identity", "", 89, 89, 3),
    SubjectGate("what-noun", "part:run", "S", 50, 50, 4),
    SubjectGate("what-noun", "part:security", "S", 58, 58, 3),
    SubjectGate("what-noun", "part:whole", "", 27, 27, 3),
    SubjectGate("which", "assistant", "", 29, 29, 3),
    SubjectGate("which", "cache:service_list", "S", 53, 53, 4),
    SubjectGate("which", "none", "S", 42, 42, 4),
    SubjectGate("which", "part:identity", "", 50, 50, 4),
    SubjectGate("which", "part:run", "S", 53, 53, 4),
    SubjectGate("which", "unit", "", 39, 39, 3),
    SubjectGate("who", "part:security", "S", 80, 80, 4),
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


# THE FRAME of a text: its first word that says what the sentence is, read
# after the request's own frame is taken off (a polite opening, a command
# frame: intergen/request_frames.py). The words a frame passes over, then the
# forms of be and of have, the question words, and the words after how that
# make a question of a quantity or of a way to do a thing.
FRAME_PASSED_OVER = frozenset(
    "can could will would should may might shall must do does did you i we me "
    "us please".split())
FRAME_BE = frozenset("is are was were am be been being isn't aren't".split())
FRAME_HAVE = frozenset("has have had".split())
FRAME_QUESTION = frozenset(
    "what which who where when why what's whats who's where's".split())
FRAME_HOW_QUANTITY = frozenset(
    "much many long fast hot often big full far old".split())
FRAME_HOW_TO = frozenset("do can to would should does did could".split())


def frame_of(text: str) -> str:
    """The frame of a text: "be", "have", a question word ("what", "which",
    "who", "where", "when", "why"), "how-quantity", "how-to", "how-other",
    "verb:VERB" for a verb of the leaf by any of its forms, or "none"."""
    toks = tokens(read_request_frame(text).text)
    for at, token in enumerate(toks):
        if token in FRAME_PASSED_OVER:
            continue
        if token in FRAME_BE:
            return "be"
        if token in FRAME_HAVE:
            return "have"
        if token in FRAME_QUESTION:
            return token.replace("'s", "").replace("whats", "what")
        if token in ("how", "how's"):
            after = toks[at + 1] if at + 1 < len(toks) else ""
            if after in FRAME_HOW_QUANTITY:
                return "how-quantity"
            return "how-to" if after in FRAME_HOW_TO else "how-other"
        verb = VERB_OF_A_FORM.get(token)
        if verb:
            return f"verb:{verb}"
    return "none"


def _is_a_subject(subject) -> bool:  # noqa: ANN001
    """A Subject of kinds that are words, an ``asked`` of ASKED and a
    ``what`` of WHAT_FORMS."""
    return (isinstance(subject, Subject)
            and isinstance(subject.kinds, frozenset)
            and all(isinstance(kind, str) and kind for kind in subject.kinds)
            and subject.asked in ASKED
            and subject.what in WHAT_FORMS)


def subject_features(text, subject) -> frozenset[tuple[str, str, str]]:  # noqa: ANN001
    """What the fourth family reads of a turn: (frame, kind, asked) for each
    kind of its subject, or for the kind "none" where it names none; where
    the frame is what and the subject carries the form of a what question,
    the frame is what- with that form. A text that is not a string, or a
    subject that is no Subject, holds nothing."""
    if not isinstance(text, str) or not _is_a_subject(subject):
        return frozenset()
    frame = frame_of(text)
    if frame == "what" and subject.what:
        frame = f"what-{subject.what}"
    return frozenset((frame, kind, subject.asked)
                     for kind in (subject.kinds or {"none"}))


def _abstain(why: str, fired: tuple[Feature, ...] = (),
             gates: tuple[SubjectGate, ...] = ()) -> Classification:
    return Classification(ABSTAIN, 0, fired, why, gates)


def _names_a_class(feature) -> bool:  # noqa: ANN001
    """Only a feature that carries no mark names its class."""
    return not (feature.mark if isinstance(feature, Feature) else feature.marks)


def _ahead_of_the_count(read) -> tuple[Ahead, ...]:  # noqa: ANN001
    """The rows of AHEAD_OF_THE_COUNT that a claim of the turn stands in."""
    return tuple(row for row in AHEAD_OF_THE_COUNT
                 if any(claim[0] == row.entry
                        and row.answerer in (None, claim[2]) for claim in read))


def classify(claims, text=None, subject=None) -> Classification:  # noqa: ANN001
    """The class the claims of one turn, its own text and its subject name,
    or ABSTAIN, and beside it the gates that fired.

    ``claims`` holds one (entry, outcome, answerer, intent, tool) for each
    entry that claims the turn. ``text`` is the turn's own text: where it is
    None, or no string, the second, third and fourth families are silent and
    the answer is that of the claims alone. ``subject`` is the turn's Subject:
    where it is None the fourth family is silent, and where it is no Subject
    the function abstains. A claim of an entry that stands AHEAD
    OF THE COUNT decides the turn first: its class at margin 0, or ABSTAIN
    where the turn is the entry's own, and nothing of the text or the subject
    is read. Otherwise a feature of the text, a pair and a feature of the
    subject count one for their class in the same count as a feature of a
    claim, and a gate of the subject is returned whatever the count names.
    Where a feature of the subject fired, the margin returned is held by THE
    SAFE RULE: at most the larger of the margin the other three families
    give the class named (0 where they name none or another) and
    SUBJECT_MARGIN. The same claims, text and subject give the same answer in any order;
    nothing is kept between two calls and nothing is written.
    """
    try:
        read = [tuple(claim) for claim in claims]
    except TypeError:
        return _abstain("the claims are not a sequence of claims")
    for claim in read:
        if len(claim) != len(FIELDS) or not all(
                field is None or isinstance(field, str) for field in claim):
            return _abstain("a claim is not five fields, each a word or None")
    said = set(read)
    of_the_claims = tuple(feature for feature in FEATURES
                          if feature[:len(FIELDS)] in said)
    ahead = _ahead_of_the_count(read)
    if ahead:
        named = sorted({row.names for row in ahead if row.names is not ABSTAIN})
        if len(named) > 1:
            return _abstain("two classes are named ahead of the count",
                            of_the_claims)
        if named:
            return Classification(named[0], 0, of_the_claims,
                                  "an entry ahead of the count names the class")
        return _abstain("the turn is its entry's: no class of its text is asked",
                        of_the_claims)
    if subject is not None and not _is_a_subject(subject):
        return _abstain("the subject is no Subject of kinds and what is asked",
                        of_the_claims)
    in_the_text = text_features(text)
    of_the_text = tuple(feature for feature in TEXT_FEATURES
                        if (feature.kind, feature.word) in in_the_text)
    of_the_pairs = tuple(pair for pair in TEXT_PAIRS
                         if pair.first in in_the_text and pair.second in in_the_text)
    in_the_subject = subject_features(text, subject)
    of_the_subject = tuple(feature for feature in SUBJECT_FEATURES
                           if feature[:3] in in_the_subject)
    gates = tuple(gate for gate in SUBJECT_GATES if gate[:3] in in_the_subject)
    if not read and not of_the_text and not of_the_pairs and not of_the_subject \
            and not gates:
        return _abstain("no entry claims the turn")
    fired = of_the_claims + of_the_text + of_the_pairs + of_the_subject
    counts = Counter(feature.names for feature in fired if _names_a_class(feature))
    if not counts:
        return _abstain("no feature that names a class fired", fired, gates)
    ranked = sorted(counts.items(), key=lambda named: (-named[1], named[0]))
    margin = ranked[0][1] - (ranked[1][1] if len(ranked) > 1 else 0)
    if margin == 0:
        return _abstain("two classes are named by as many features", fired, gates)
    if of_the_subject:
        # THE SAFE RULE: the fourth family never lifts a margin by itself.
        alone = classify(read, text)
        kept = alone.margin if alone.names == ranked[0][0] else 0
        margin = min(margin, max(kept, SUBJECT_MARGIN))
    if MARGIN is not None and margin < MARGIN:
        return _abstain("the margin is below the least margin", fired, gates)
    return Classification(ranked[0][0], margin, fired,
                          "the class most features name", gates)
