"""The routing suite's grammars expand deterministically into phrasings the contract can judge.

Leg 2.2 of the generated routing suite. These tests are the grammars' ratchet: a
grammar that names a slot or a class the suite does not have, a negative
labelled with a class the contract does not list as a near-miss, a follow-up
without its prior, an expansion that differs between two runs of one seed, or a
phrasing that cannot be re-rendered from its recorded choices fails here,
before any property could pass for the wrong reason. The seed set is held out:
nothing here reads it.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from intergen.tests.routing_suite.contract import load_contract
from intergen.tests.routing_suite.grammar import (
    CASES, DEFAULT_CAP, DEFAULT_SEED, KINDS, TYPO_OPS, Grammar, GrammarError, Template, apply_case,
    apply_typo, canonical_choices, caps, domains, expand_all, expand_grammar, load_common, load_grammar,
    load_grammars, read_corpus, render, shrink_candidates, write_corpus,
)

SEED = DEFAULT_SEED
CAP = DEFAULT_CAP


@pytest.fixture(scope="module")
def contract():
    return load_contract()


@pytest.fixture(scope="module")
def grammars():
    return load_grammars()


@pytest.fixture(scope="module")
def corpus(grammars):
    return expand_all(grammars, seed=SEED, cap=CAP)


# ----------------------------------------------------------------------------- the grammars against the contract

def test_every_deterministic_class_of_the_contract_has_a_grammar(contract, grammars):
    deterministic = {c for c, row in contract.items() if row.group == "deterministic"}
    assert deterministic <= set(grammars), sorted(deterministic - set(grammars))


def test_every_grammar_class_is_a_class_of_the_contract(contract, grammars):
    assert set(grammars) <= set(contract), sorted(set(grammars) - set(contract))


def test_template_ids_are_unique_across_the_grammars(grammars):
    ids = [t for g in grammars.values() for t in g.templates]
    assert len(ids) == len(set(ids))


def test_every_negative_is_labelled_with_a_near_miss_class_of_its_grammar(contract, grammars):
    for g in grammars.values():
        allowed = contract[g.class_id].near_miss_classes
        for t in g.templates.values():
            if t.kind == "negative":
                assert t.label_class in allowed, (t.template_id, t.label_class, sorted(allowed))


def test_every_near_miss_class_of_a_grammar_has_a_negative_template(contract, grammars):
    for g in grammars.values():
        labelled = {t.label_class for t in g.templates.values() if t.kind == "negative"}
        missing = contract[g.class_id].near_miss_classes - labelled
        assert not missing, (g.class_id, sorted(missing))


def test_every_positive_and_followup_carries_its_grammars_class(grammars):
    for g in grammars.values():
        for t in g.templates.values():
            if t.kind != "negative":
                assert t.label_class == g.class_id, t.template_id


def test_every_followup_names_a_positive_prior_of_its_own_grammar(grammars):
    for g in grammars.values():
        for t in g.templates.values():
            if t.kind == "followup":
                prior = g.templates[t.prior]
                assert prior.kind == "positive", t.template_id
            else:
                assert t.prior == "", t.template_id


def test_every_grammar_has_the_four_forms(grammars):
    """A question, an imperative or elliptical form, a negated-web form and a follow-up, per grammar."""
    for g in grammars.values():
        kinds = {t.kind for t in g.templates.values()}
        assert kinds == set(KINDS), (g.class_id, sorted(kinds))
        assert any("{noweb}" in t.text for t in g.templates.values() if t.kind == "positive"), g.class_id


# ----------------------------------------------------------------------------- the expansion

def test_the_expansion_is_deterministic_for_a_seed(grammars):
    assert expand_all(grammars, seed=SEED, cap=CAP) == expand_all(grammars, seed=SEED, cap=CAP)


def test_a_different_seed_keeps_the_template_set_and_moves_the_choices(grammars):
    a = expand_all(grammars, seed=SEED, cap=CAP)
    b = expand_all(grammars, seed=SEED + 1, cap=CAP)
    assert {p.template_id for p in a} == {p.template_id for p in b}
    assert [p.choices for p in a] != [p.choices for p in b]


def test_every_phrasing_re_renders_from_its_choices(grammars, corpus):
    for p in corpus:
        g = grammars[p.grammar_class]
        assert render(g, g.templates[p.template_id], p.choices) == p.text, p


def test_every_followup_carries_its_priors_canonical_text(grammars, corpus):
    for p in corpus:
        if p.kind == "followup":
            g = grammars[p.grammar_class]
            prior = g.templates[p.prior_template_id]
            assert p.prior_text == render(g, prior, canonical_choices(prior)), p
        else:
            assert p.prior_template_id == "" and p.prior_text == "", p


def test_no_phrasing_is_empty_or_carries_a_brace(corpus):
    for p in corpus:
        assert p.text.strip(), p
        assert "{" not in p.text and "}" not in p.text, p


def test_no_phrasing_repeats_inside_a_class_and_kind(corpus):
    seen = set()
    for p in corpus:
        key = (p.grammar_class, p.kind, p.text)
        assert key not in seen, p
        seen.add(key)


def test_the_cap_holds_per_class_and_kind_and_the_corpus_is_in_the_thousands(grammars, corpus):
    limits = caps(CAP)
    for g in grammars.values():
        for kind in KINDS:
            n = sum(1 for p in corpus if p.grammar_class == g.class_id and p.kind == kind)
            assert n <= limits[kind], (g.class_id, kind, n)
        positives = sum(1 for p in corpus if p.grammar_class == g.class_id and p.kind == "positive")
        negatives = sum(1 for p in corpus if p.grammar_class == g.class_id and p.kind == "negative")
        assert positives >= CAP // 2, (g.class_id, positives)
        assert negatives >= 50, (g.class_id, negatives)


def test_every_template_contributes_at_least_one_phrasing(grammars, corpus):
    used = {p.template_id for p in corpus}
    for g in grammars.values():
        missing = set(g.templates) - used
        assert not missing, (g.class_id, sorted(missing))


def test_the_corpus_carries_perturbed_and_unperturbed_phrasings_of_one_template(grammars, corpus):
    for g in grammars.values():
        for t in g.templates.values():
            if t.kind != "positive":
                continue
            rows = [p for p in corpus if p.template_id == t.template_id]
            assert any(p.choices[-1] == 0 and p.choices[-2] == 0 for p in rows), t.template_id
            assert any(p.choices[-1] != 0 or p.choices[-2] != 0 for p in rows), t.template_id


def test_the_corpus_file_round_trips(tmp_path, corpus):
    path = tmp_path / "corpus.tsv"
    write_corpus(path, corpus)
    assert read_corpus(path) == corpus


# ----------------------------------------------------------------------------- rendering and shrinking, pinned

def _one(text: str, slots: dict[str, tuple[str, ...]] | None = None) -> tuple[Grammar, Template]:
    slots = slots or {}
    t = Template(template_id="t", kind="positive", grammar_class=2, label_class=2, text=text,
                 slots=tuple(__import__("re").findall(r"\{([a-z0-9_]+)\}", text)), prior="")
    return Grammar(class_id=2, path=Path("x"), slots=slots, templates={"t": t}), t


def test_rendering_tidies_spaces_and_punctuation():
    g, t = _one("{a} what is running {b}{c}", {"a": ("", "please"), "b": ("", "now"), "c": ("?", "")})
    assert render(g, t, (0, 0, 0, 0, 0)) == "what is running?"
    assert render(g, t, (1, 1, 0, 0, 0)) == "please what is running now?"
    assert render(g, t, (1, 0, 1, 0, 0)) == "please what is running"


def test_the_casing_variants_are_the_fixed_four():
    assert CASES == ("as written", "lower", "sentence", "upper")
    assert apply_case("what is Running", 0) == "what is Running"
    assert apply_case("what is Running", 1) == "what is running"
    assert apply_case("what is Running", 2) == "What is Running"
    assert apply_case("what is Running", 3) == "WHAT IS RUNNING"


def test_the_typo_set_is_the_fixed_three_on_one_word():
    assert TYPO_OPS == ("drop", "swap", "double")
    text = "is the firewall on"             # eligible words: firewall (index 2) only
    assert apply_typo(text, 0) == text
    assert apply_typo(text, 1) == "is the fireall on"    # drop the middle letter (the w)
    assert apply_typo(text, 2) == "is the firweall on"   # swap the middle pair (e, w)
    assert apply_typo(text, 3) == "is the firewwall on"  # double the middle letter (the w)
    with pytest.raises(ValueError):
        apply_typo(text, 4)


def test_domains_count_the_slots_the_cases_and_the_typo_positions():
    g, t = _one("{a} is the firewall on", {"a": ("", "please", "hey")})
    assert domains(g, t, (0,)) == (3, 4, 1 + 3 * 1)       # firewall
    assert domains(g, t, (1,)) == (3, 4, 1 + 3 * 2)       # please, firewall


def test_shrink_candidates_remove_one_choice_at_a_time_and_render():
    g, t = _one("{a} what is {b} {c}", {"a": ("", "please"), "b": ("running", "going on"), "c": ("", "now")})
    full = (1, 1, 1, 2, 2)
    cands = list(shrink_candidates(g, t, full))
    assert (1, 1, 1, 2, 0) in cands                        # the typo dropped
    assert (1, 1, 1, 0, 2) in cands                        # the case dropped
    assert (0, 1, 1, 2, 0) in cands and (1, 1, 0, 2, 0) in cands   # a slot emptied, the typo with it
    assert all(len(render(g, t, c)) <= len(render(g, t, full)) for c in cands)
    assert not list(shrink_candidates(g, t, (0, 0, 0, 0, 0)))


# ----------------------------------------------------------------------------- the loader's true positives

def _write(tmp_path: Path, name: str, text: str) -> Path:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_a_template_naming_an_unknown_slot_is_refused(tmp_path):
    p = _write(tmp_path, "class2.grammar", "class 2\nslot a = x | y\ntemplate 2.p01 = {a} and {nope}\n")
    with pytest.raises(GrammarError, match="unknown slot"):
        load_grammar(p, {})


def test_a_negative_labelled_with_its_own_class_is_refused(tmp_path):
    p = _write(tmp_path, "class2.grammar", "class 2\nslot a = x\ntemplate 2.p01 = {a}\nnegative 2.n01 class=2 = {a}\n")
    with pytest.raises(GrammarError, match="own class"):
        load_grammar(p, {})


def test_a_followup_without_a_positive_prior_is_refused(tmp_path):
    p = _write(tmp_path, "class2.grammar", "class 2\nslot a = x\ntemplate 2.p01 = {a}\nfollowup 2.f01 prior=2.p09 = and {a}\n")
    with pytest.raises(GrammarError, match="not a positive template"):
        load_grammar(p, {})


def test_a_slot_defined_in_the_common_file_and_the_class_file_is_refused(tmp_path):
    p = _write(tmp_path, "class2.grammar", "class 2\nslot polite = x\ntemplate 2.p01 = {polite}\n")
    with pytest.raises(GrammarError, match="already defined in the common file"):
        load_grammar(p, {"polite": ("", "please")})


def test_a_common_file_with_a_template_is_refused(tmp_path):
    p = _write(tmp_path, "_common.grammar", "slot a = x\ntemplate 2.p01 = {a}\n")
    with pytest.raises(GrammarError, match="slots only"):
        load_common(p)


def test_an_alternative_referencing_a_slot_is_refused(tmp_path):
    p = _write(tmp_path, "class2.grammar", "class 2\nslot a = x | {b}\nslot b = y\ntemplate 2.p01 = {a}\n")
    with pytest.raises(GrammarError, match="may not reference a slot"):
        load_grammar(p, {})


def test_two_grammars_of_one_class_are_refused(tmp_path):
    _write(tmp_path, "_common.grammar", "slot a = x\n")
    _write(tmp_path, "class2.grammar", "class 2\ntemplate 2.p01 = {a}\n")
    _write(tmp_path, "class2b.grammar", "class 2\ntemplate 2.p02 = {a}\n")
    with pytest.raises(GrammarError, match="already loaded"):
        load_grammars(tmp_path)


def test_a_small_grammar_expands_exhaustively_and_in_file_order(tmp_path):
    _write(tmp_path, "_common.grammar", "slot a = x | y\n")
    p = _write(tmp_path, "class2.grammar", "class 2\nslot b = one | two\ntemplate 2.p01 = {a} {b}\n")
    g = load_grammar(p, load_common(tmp_path / "_common.grammar"))
    texts = [r.text for r in expand_grammar(g, seed=1, cap=100) if r.choices[-1] == 0 and r.choices[-2] == 0]
    assert texts == ["x one", "x two", "y one", "y two"]
