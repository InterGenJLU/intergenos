"""The classifier's third family counts a pair of the turn's own text, and a
claimed turn is decided ahead of the count.

intergen/route_classifier.py states, beside the words of the turn's own text,
the pairs: two features of one text that name a class where both stand in it.
And it states the entries whose claim decides a turn before anything is
counted. These cases hold both to what they are stated from:

* THE PAIRS ARE THE PAIR SET OF THE COUNTS (routing_suite/claims_counts.json,
  ``text``, ``pairs``): every row with its held counts, the set by its own
  sha256, and the rule that fixed it from the READ rows on every row;
* ONE RULE MARKS A FEATURE AND A PAIR: marks_of() is held case by case, every
  row of both tables carries the marks it gives, and what the head of the
  pairs states by count is counted;
* a pair fires where both of its features stand in the text and counts in the
  one count beside a word; a marked pair fires and names nothing;
* AHEAD OF THE COUNT: each entry of the rule is an entry of the ladder; the
  destructive decline's turn is class 9 whatever its text names: beside ONE
  unmarked word and beside ONE pair, where the count alone tied, and beside
  more features than its own; the turn of a pending offer, of the bare
  affirmative guard and of a follow-up's question back is that entry's own,
  and no class of its text is asked; the decline stands ahead of those. NO
  ROW OF THE CORPUS HOLDS A PENDING OFFER: those claims are constructed here
  from what the three pending entries of the ladder claim;
* THE ONE TURN WHERE THE WALK AND THE RULE DIFFER is held as it stands: a
  staged removal accepted in the person's own words that name it is
  claimed by the offer's entry and by the decline's; the walk runs the
  staged act and the rule reads class 9. Both are read from the router
  through the routing suite's harness.
"""

from __future__ import annotations

import hashlib
import inspect
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

import pytest

from intergen import route_classifier as rc
from intergen import router
from intergen.tests.routing_suite import harness

COUNTS = Path(__file__).resolve().parent / "routing_suite" / "claims_counts.json"
PAIR_COLUMNS = ["first", "second", "class", "read phrasings",
                "read phrasings of the class", "read templates of the class",
                "held phrasings", "held phrasings of the class",
                "held templates of the class",
                "held phrasings under another label",
                "held near-miss phrasings beside the grammar of the class"]
COUNTED = "the class most features name"
BY_RULE = "an entry ahead of the count names the class"
THE_ENTRYS = "the turn is its entry's: no class of its text is asked"
DECLINE = ("destructive_decline", "firm", "decline", None, None)
REENTRY = ("destructive_decline", "firm", "re-entry", None, None)
BARE_YES = ("bare_affirmative_guard", "firm", "code", None, None)
QUESTION_BACK = ("follow_up_action", "firm", "question", None, None)
FOLLOW_UP = ("follow_up_action", "conditional", "re-entry", None, None)
# What the three pending entries of the ladder claim, by the outcome and the
# answerer their own claims name (router.py, _claim_pending_*_offer).
PENDING = {
    "a staged action accepted": ("pending_action_offer", "firm", "tool", None, "manage_packages"),
    "a staged action declined": ("pending_action_offer", "firm", "code", None, None),
    "the ipv6 offer accepted": ("pending_ipv6_offer", "firm", "probe", None, None),
    "the ipv6 offer declined": ("pending_ipv6_offer", "firm", "code", None, None),
    "the search offer accepted": ("pending_search_offer", "firm", "tool", None, "web_search"),
    "the search offer declined": ("pending_search_offer", "firm", "code", None, None),
}
ONE_WORD = "battery"            # one unmarked word, of class 4
ONE_PAIR = "install go"         # one pair with no mark, of class 1
MORE = "disk most drive is"     # two pairs with no mark, of class 3
A_HATCH = "forget what i said"  # an escape hatch: class 10 by one word


@pytest.fixture(scope="module")
def text():
    return json.loads(COUNTS.read_text(encoding="utf-8"))["text"]


def _near_misses(text, names):
    return text["sides_by_class_and_kind"][str(names)]["negative"]["HELD"][1]


def _words(pair):
    return f"{pair.first[1]} {pair.second[1]}"


def _of_the_claims(*claims):
    return tuple(f for f in rc.FEATURES if f[:len(rc.FIELDS)] in claims)


def test_the_pairs_are_the_pair_set_of_the_counts(text):
    assert text["pair_columns"] == PAIR_COLUMNS
    counted = {(tuple(first), tuple(second)): (names, held, of_the_class, templates)
               for first, second, names, _read, _of_it, _on, held, of_the_class,
               templates, _other, _near in text["pairs"]}
    stated = {(p.first, p.second): (p.names, p.held, p.of_the_class, p.held_templates)
              for p in rc.TEXT_PAIRS}
    assert len(stated) == len(rc.TEXT_PAIRS) == len(text["pairs"]) == 485
    assert stated == counted
    order = [(p.names, p.first, p.second) for p in rc.TEXT_PAIRS]
    assert order == sorted(order)
    by_feature = sorted(rc.TEXT_PAIRS, key=lambda p: (p.first, p.second))
    of_the_set = json.dumps([[list(p.first), list(p.second), p.names] for p in by_feature])
    assert hashlib.sha256(of_the_set.encode("utf-8")).hexdigest() == text["pair_set_sha256"]
    # Stating the pair set counted nothing on the held side again.
    assert rc.SETS_COUNTED_ON_THE_HELD_SIDE == 3 == text["sets_counted_on_the_held_side"]


def test_the_rule_that_fixed_the_pair_set_holds_on_every_row(text):
    verbs = set(rc.VERB_OF_A_FORM.values())
    for first, second, names, read, of_it, on, *_held in text["pairs"]:
        assert tuple(first) < tuple(second), (first, second)
        assert read >= rc.LEAST_ROWS and on >= rc.LEAST_TEMPLATES, (first, second)
        assert Fraction(of_it, read) >= rc.SHARE, (first, second)
        assert names not in rc.TEXT_NAMES_NO, (first, second)
        for kind, word in (first, second):
            assert rc.tokens(word) == (word,), word
            if kind == "verb":
                assert word in verbs, word
            else:
                assert kind == "word" and word not in rc.VERB_OF_A_FORM, word


MARKS_OF = {
    # held, of the class, held templates, held near misses: the marks
    "no held phrasing is low support alone": ((0, 0, 0, 5), ("LOW SUPPORT",)),
    "under the least rows": ((19, 19, 3, 5), ("LOW SUPPORT",)),
    "under the least templates": ((20, 20, 2, 5), ("LOW SUPPORT",)),
    "at the least of each and at the share": ((20, 19, 3, 5), ()),
    "under the share": ((20, 18, 3, 5), ("NOT HELD",)),
    "under the least rows and the share": ((19, 10, 3, 5), ("LOW SUPPORT", "NOT HELD")),
    "no held near miss of its class": ((20, 20, 3, 0), ("NO HELD NEAR MISS",)),
}


@pytest.mark.parametrize("case", sorted(MARKS_OF))
def test_the_one_rule_of_a_mark(case):
    counted, marks = MARKS_OF[case]
    assert rc.marks_of(*counted) == marks
    assert (rc.LOW_SUPPORT, rc.NOT_HELD, rc.NO_HELD_NEAR_MISS) == (
        "LOW SUPPORT", "NOT HELD", "NO HELD NEAR MISS")


def test_one_rule_marks_every_feature_and_every_pair(text):
    for row in rc.TEXT_FEATURES + rc.TEXT_PAIRS:
        assert row.marks == rc.marks_of(
            row.held, row.of_the_class, row.held_templates,
            _near_misses(text, row.names)), row
        assert rc.TEXT_HELD_NEAR_MISSES[row.names][1] == _near_misses(text, row.names)


def test_what_the_head_of_the_pairs_states_by_count_is_counted():
    standing = [p for p in rc.TEXT_PAIRS if not p.marks]
    assert len(standing) == 117
    assert sorted(Counter(p.names for p in standing).items()) == [
        (1, 2), (2, 12), (3, 22), (4, 34), (5, 39), (6, 1), (7, 7)]
    carried = Counter(mark for p in rc.TEXT_PAIRS for mark in p.marks)
    assert carried == {rc.LOW_SUPPORT: 315, rc.NOT_HELD: 131}
    both = [p for p in rc.TEXT_PAIRS if p.marks == (rc.LOW_SUPPORT, rc.NOT_HELD)]
    assert len(both) == 78
    no_held = [p for p in rc.TEXT_PAIRS if not p.held]
    assert len(no_held) == 47 and all(p.marks == (rc.LOW_SUPPORT,) for p in no_held)
    taken = Counter(p.names for p in rc.TEXT_PAIRS)
    assert (taken[8], taken[10], taken[9]) == (54, 19, 0)
    assert all(p.marks for p in rc.TEXT_PAIRS if p.names in (8, 10))
    assert not [p for p in rc.TEXT_PAIRS if p.names in rc.TEXT_NAMES_NO]


def test_a_pair_fires_where_both_of_its_features_stand():
    alone = marked = 0
    for pair in rc.TEXT_PAIRS:
        said = rc.classify([], _words(pair))
        assert pair in said.fired, pair
        for word in (pair.first[1], pair.second[1]):
            assert pair not in rc.classify([], word).fired, pair
        naming = [feature for feature in said.fired if not feature.marks]
        if naming == [pair]:
            alone += 1
            assert (said.names, said.margin, said.why) == (pair.names, 1, COUNTED), pair
        elif not naming:
            marked += 1
            assert said == rc.Classification(
                rc.ABSTAIN, 0, said.fired, "no feature that names a class fired"), pair
    # The pairs with no mark that name alone on their own two words, and the
    # marked pairs with no naming feature beside them.
    assert (alone, marked) == (83, 341)


def test_a_pair_counts_in_the_one_count_beside_a_word():
    word_and_pair = rc.classify([], "is the battery ok")
    assert (word_and_pair.names, word_and_pair.margin) == (4, 2)
    assert [type(f).__name__ for f in word_and_pair.fired] == ["TextFeature", "TextPair"]
    two_pairs = rc.classify([], MORE)
    assert (two_pairs.names, two_pairs.margin) == (3, 2)
    assert [type(f).__name__ for f in two_pairs.fired] == ["TextPair", "TextPair"]


def test_a_pair_and_a_word_of_two_classes_tie(monkeypatch):
    monkeypatch.setattr(rc, "TEXT_FEATURES", (
        rc.TextFeature("word", "alpha", 4, 40, 40, 4),))
    monkeypatch.setattr(rc, "TEXT_PAIRS", (
        rc.TextPair(("word", "beta"), ("word", "gamma"), 5, 40, 40, 4),
        rc.TextPair(("word", "beta"), ("word", "delta"), 5, 40, 40, 4),
        rc.TextPair(("word", "alpha"), ("word", "gamma"), 2, 4, 4, 1, (rc.LOW_SUPPORT,))))
    tied = rc.classify([], "alpha beta gamma")
    assert (tied.names, tied.margin, tied.why) == (
        rc.ABSTAIN, 0, "two classes are named by as many features")
    assert len(tied.fired) == 3
    more = rc.classify([], "gamma delta beta alpha")
    assert (more.names, more.margin) == (5, 1) and len(more.fired) == 4
    assert rc.classify([], "beta").why == "no entry claims the turn"


def test_the_answer_is_the_same_in_any_order_of_the_pairs(monkeypatch):
    asked = "is the disk most full or the battery"
    first = rc.classify([FOLLOW_UP], asked)
    monkeypatch.setattr(rc, "TEXT_PAIRS", tuple(reversed(rc.TEXT_PAIRS)))
    again = rc.classify([FOLLOW_UP], " ".join(reversed(asked.split())))
    assert (first.names, first.margin, first.why) == (again.names, again.margin, again.why)
    assert set(first.fired) == set(again.fired) and len(first.fired) > 3


def test_the_entries_ahead_of_the_count_are_entries_of_the_ladder():
    rows = rc.AHEAD_OF_THE_COUNT
    assert len({row.entry for row in rows}) == len(rows) == 8
    for row in rows:
        assert row.entry in router.LADDER_STAGES, row
        assert f"_claim_{row.entry}" in router.LADDER_STEPS, row
    assert [(row.entry, row.names) for row in rows if row.names is not rc.ABSTAIN] == [
        ("destructive_decline", 9)]
    pending = {stage for stage in router.LADDER_STAGES if stage.startswith("pending_")}
    assert pending == {row.entry for row in rows if row.entry.startswith("pending_")}
    assert pending == {claim[0] for claim in PENDING.values()} and len(pending) == 3
    assert [(row.entry, row.answerer) for row in rows if row.answerer] == [
        ("follow_up_action", "question")]
    assert [row for row in rows if row.entry in ("forget_in_compound", "memory")] == [
        rc.Ahead("forget_in_compound", None, rc.ABSTAIN),
        rc.Ahead("memory", None, rc.ABSTAIN)]
    asks_back = inspect.getsource(router.ConversationRouter._claim_follow_up_action)
    assert 'answerer="question"' in asks_back
    for kind, claim in PENDING.items():
        source = inspect.getsource(getattr(router.ConversationRouter, f"_claim_{claim[0]}"))
        assert f'Claim("{claim[0]}", "{claim[1]}"' in source, kind
        assert f'"{claim[2]}"' in source, kind


@pytest.mark.parametrize("asked", [None, ONE_WORD, ONE_PAIR, MORE])
@pytest.mark.parametrize("claim", [
    DECLINE, REENTRY, ("destructive_decline", "conditional", "code", None, None)])
def test_the_declines_turn_is_class_9_whatever_its_text_names(claim, asked, monkeypatch):
    if asked is not None:
        # With nothing claimed the text names another class: the count alone
        # tied the decline's one feature at ONE word and at ONE pair.
        assert rc.classify([], asked).names in (1, 3, 4)
    wanted = rc.Classification(9, 0, _of_the_claims(claim), BY_RULE)
    assert rc.classify([claim], asked) == wanted
    monkeypatch.setattr(rc, "MARGIN", 5)
    assert rc.classify([claim], asked) == wanted


@pytest.mark.parametrize("asked", [None, A_HATCH, ONE_PAIR, MORE])
@pytest.mark.parametrize("kind", sorted(PENDING))
def test_a_pending_offers_turn_is_the_offers_own(kind, asked):
    assert rc.classify([PENDING[kind]], asked) == rc.Classification(
        rc.ABSTAIN, 0, (), THE_ENTRYS)


def test_an_escape_hatch_with_nothing_pending_stays_in_the_count():
    said = rc.classify([], A_HATCH)
    assert (said.names, said.margin, said.why) == (10, 1, COUNTED)


@pytest.mark.parametrize("asked", [None, ONE_WORD, ONE_PAIR])
def test_the_bare_guards_turn_and_the_question_backs_are_their_entries(asked):
    assert len(_of_the_claims(BARE_YES)) == 1
    assert rc.classify([BARE_YES], asked) == rc.Classification(
        rc.ABSTAIN, 0, _of_the_claims(BARE_YES), THE_ENTRYS)
    assert rc.classify([QUESTION_BACK], asked) == rc.Classification(
        rc.ABSTAIN, 0, (), THE_ENTRYS)


def test_the_follow_ups_other_claims_stay_in_the_count():
    said = rc.classify([FOLLOW_UP], ONE_PAIR)
    assert (said.names, said.margin, said.why) == (1, 1, COUNTED)
    assert said.fired[:1] == _of_the_claims(FOLLOW_UP) and len(said.fired) == 2
    assert rc.classify([FOLLOW_UP]).why == "no feature that names a class fired"
    in_code = ("follow_up_action", "firm", "code", None, None)
    assert rc.classify([in_code], ONE_PAIR).names == 1


@pytest.mark.parametrize("other", [BARE_YES, QUESTION_BACK, *sorted(PENDING)])
def test_the_decline_stands_ahead_of_an_entry_that_names_no_class(other):
    other = PENDING.get(other, other)
    for claims in ([other, DECLINE], [DECLINE, other]):
        said = rc.classify(claims, A_HATCH)
        assert (said.names, said.margin, said.why) == (9, 0, BY_RULE)
        assert said.fired == _of_the_claims(DECLINE, other)


# A staged act that is itself a removal: the offer as it is staged (the
# package act with the tool's own arguments, as an explain answer stages
# it), a reply in the person's own words that names it, what the decline
# claims of the same text, the call the walk makes, and whether the reply
# holds it until a plain yes: a call of a tool that declares it leaves the
# machine is made on its turn only on the bare ask, and manage_packages
# counts every call of it so; a local command runs on the reply.
STAGED_REMOVALS = {
    "a package's removal": (
        ("pkm remove htop", "manage_packages", "how do i remove htop",
         {"action": "remove", "package": "htop"}),
        "remove it from the system", REENTRY,
        ["manage_packages", {"action": "remove", "package": "htop"}], True),
    "a command that removes": (
        ("rm -rf /home/u/old-builds", "run_command",
         "how do i delete my old builds"),
        "run that rm -rf", DECLINE,
        ["run_command", {"command": "rm -rf /home/u/old-builds"}], False),
}


def answer_then_run(walked, reply, held):
    """Route the person's answer over the staged act and, where the row holds
    it, the plain yes after it: held, nothing is called, the act stays staged
    and the reply names it, says it has not run and that a yes runs exactly
    that. Returns the result of the turn that runs the act."""
    walker = walked.router
    result = walker.route(reply, decide_only=True)
    assert (result.source, result.handled) == ("explain_offer_run", True)
    if held:
        staged = walker._conv.pending_action_offer
        assert walked.calls == [] and staged is not None
        assert result.text.startswith(f"I have not run {staged[0]} yet: "), result.text
        assert result.text.endswith(" Say yes and I will run exactly that."), result.text
        result = walker.route("yes", decide_only=True)
        assert (result.source, result.handled) == ("explain_offer_run", True)
    return result


@pytest.fixture(scope="module")
def walked():
    harness.assert_private_environment()
    made = harness.Harness(harness.OWN_TREE, "locked",
                           frozenset({"sshd.service", "nginx.service"}))
    try:
        yield made
    finally:
        made.close()


@pytest.mark.parametrize("kind", sorted(STAGED_REMOVALS))
def test_the_walk_runs_a_staged_removal_its_reply_names_and_the_rule_reads_class_9(
        walked, kind):
    # THE TWO DIFFER, and this case holds each as it stands: nothing in the
    # classifier settles it. The offer's entry stands before the decline's
    # in the ladder, so the walk runs the staged act (a package's after a
    # plain yes); the rule reads the turn class 9, the decline's claim ahead
    # of the offer's.
    offer, reply, declines, call, held = STAGED_REMOVALS[kind]
    walker = walked.router
    walker.reset_conversation_state()
    walker._conv.pending_action_offer = offer
    turn = router._LadderTurn(reply, decide_only=True, review_callback=None)
    claims = [tuple(getattr(claim, field) for field in ("stage", *rc.FIELDS[1:]))
              for claim in (walker._claim_pending_action_offer(turn),
                            walker._claim_destructive_decline(turn))]
    accepted = ("pending_action_offer", "firm", "tool", None, offer[1])
    assert claims == [accepted, declines]
    said = rc.classify(claims, reply)
    assert (said.names, said.margin, said.why) == (9, 0, BY_RULE)
    assert said.fired == _of_the_claims(declines, accepted)
    stages = router.LADDER_STAGES
    assert stages.index("pending_action_offer") < stages.index("destructive_decline")
    del walked.calls[:]
    answer_then_run(walked, reply, held)
    assert walked.calls == [call] and walker._conv.pending_action_offer is None


def test_two_classes_named_ahead_of_the_count_fail_closed(monkeypatch):
    explain = ("explain", "firm", "model", None, None)
    monkeypatch.setattr(rc, "AHEAD_OF_THE_COUNT", rc.AHEAD_OF_THE_COUNT + (
        rc.Ahead("explain", None, 6),))
    assert rc.classify([explain]) == rc.Classification(6, 0, (), BY_RULE)
    said = rc.classify([explain, DECLINE], ONE_PAIR)
    assert (said.names, said.margin, said.why) == (
        rc.ABSTAIN, 0, "two classes are named ahead of the count")


NO_CLAIM = {
    "two fields": ([("destructive_decline", "firm")],
                   "a claim is not five fields, each a word or None"),
    "a field that is no word": ([DECLINE, ("pending_action_offer", "firm", "tool", None, 3)],
                                "a claim is not five fields, each a word or None"),
    "no sequence": ([DECLINE, 5], "the claims are not a sequence of claims"),
}


@pytest.mark.parametrize("way", sorted(NO_CLAIM))
def test_a_claim_that_is_no_claim_fails_closed_ahead_of_the_rule(way):
    claims, why = NO_CLAIM[way]
    assert rc.classify(claims, ONE_PAIR) == rc.Classification(rc.ABSTAIN, 0, (), why)
