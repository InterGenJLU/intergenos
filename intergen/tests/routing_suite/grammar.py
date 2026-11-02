"""The routing suite's template expander (the generated routing suite, leg 2.2).

A grammar file per class of the standard holds slots (the alternatives a slot
may take) and templates (text with ``{slot}`` references). A template is
positive (a phrasing of the grammar's own class), negative (a near-miss that
belongs to another class and is labelled with that class) or a follow-up (a
phrasing that only makes sense after a prior turn of the same class, which the
harness runs first). Expansion is deterministic from a recorded seed and capped
per class; every phrasing is written with its template id and its choice
sequence, so the shrinker can re-render it and drop one choice at a time.

Two perturbations follow the slots in every choice sequence: a casing variant
and one typo from a fixed set (a dropped letter, a swapped pair, a doubled
letter) on one word of at least four letters. Both are choices like any slot:
``render`` reproduces a phrasing from its choices alone.

The expander never opens the held-out seed set. A check outside this package,
run after generation, asserts that no generated phrasing equals a held-out line.
"""
from __future__ import annotations

import itertools
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

HERE = Path(__file__).resolve().parent
GRAMMARS_DIR = HERE / "grammars"
COMMON_GRAMMAR = GRAMMARS_DIR / "_common.grammar"
EMPTY = "_"                          # the empty alternative, written as a bare underscore
KINDS = ("positive", "negative", "followup")
CASES = ("as written", "lower", "sentence", "upper")   # the casing variants, by choice index
TYPO_OPS = ("drop", "swap", "double")                   # the fixed typo set, by op index
TYPO_WORD_MIN = 4                                       # a typo lands only on a word this long
DEFAULT_SEED = 20261102
DEFAULT_CAP = 2000                                      # positives per class; negatives cap // 4; follow-ups cap // 8
PER_TEMPLATE_BUDGET = 600                               # slot combinations drawn per template before the cap

_SLOT_REF = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_LINE = re.compile(r"^(slot|template|negative|followup)\s+(\S+)((?:\s+[a-z]+=\S+)*)\s*=\s*(.*)$")
_ATTR = re.compile(r"([a-z]+)=(\S+)")
_CLASS_LINE = re.compile(r"^class\s+(\d+)\s*$")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,?.!;:])")


class GrammarError(ValueError):
    """A grammar file that cannot be loaded as written (never loaded partially)."""


@dataclass(frozen=True)
class Template:
    template_id: str
    kind: str                 # positive | negative | followup
    grammar_class: int        # the class of the grammar file it sits in
    label_class: int          # the class the phrasing belongs to (differs only for a negative)
    text: str                 # the template text with {slot} references
    slots: tuple[str, ...]    # slot names by occurrence (a repeated reference is a choice each time)
    prior: str                # a follow-up's prior template id; "" otherwise


@dataclass(frozen=True)
class Grammar:
    class_id: int
    path: Path
    slots: dict[str, tuple[str, ...]]     # name -> alternatives ("" is the empty alternative)
    templates: dict[str, Template]        # id -> template, in file order


@dataclass(frozen=True)
class Phrasing:
    grammar_class: int
    kind: str
    label_class: int
    template_id: str
    choices: tuple[int, ...]
    text: str
    prior_template_id: str
    prior_text: str


# ----------------------------------------------------------------------------- loading

def _alternatives(cell: str, where: str) -> tuple[str, ...]:
    alts = []
    for part in cell.split("|"):
        alt = part.strip()
        if not alt:
            raise GrammarError(f"{where}: an alternative is blank (write {EMPTY} for the empty one)")
        if "{" in alt or "}" in alt:
            raise GrammarError(f"{where}: an alternative may not reference a slot: {alt!r}")
        alts.append("" if alt == EMPTY else alt)
    if len(set(alts)) != len(alts):
        raise GrammarError(f"{where}: a repeated alternative")
    return tuple(alts)


def _parse_file(path: Path) -> tuple[int | None, dict[str, tuple[str, ...]], list[tuple[str, str, dict[str, str], str, int]]]:
    """Return (class id or None, the slots, the template lines) of one file."""
    class_id: int | None = None
    slots: dict[str, tuple[str, ...]] = {}
    lines: list[tuple[str, str, dict[str, str], str, int]] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        where = f"{path.name}:{number}"
        m = _CLASS_LINE.match(line)
        if m:
            if class_id is not None:
                raise GrammarError(f"{where}: a second class line")
            class_id = int(m.group(1))
            continue
        m = _LINE.match(line)
        if not m:
            raise GrammarError(f"{where}: not a slot, template, negative, followup or class line")
        kind, name, attr_text, text = m.group(1), m.group(2), m.group(3), m.group(4).strip()
        attrs = dict(_ATTR.findall(attr_text))
        if kind == "slot":
            if attrs:
                raise GrammarError(f"{where}: a slot takes no attributes")
            if name in slots:
                raise GrammarError(f"{where}: slot {name} defined twice in this file")
            slots[name] = _alternatives(text, where)
        else:
            if not text:
                raise GrammarError(f"{where}: an empty template")
            lines.append((kind, name, attrs, text, number))
    return class_id, slots, lines


def _build_templates(path: Path, class_id: int, slots: dict[str, tuple[str, ...]],
                     lines: list[tuple[str, str, dict[str, str], str, int]]) -> dict[str, Template]:
    templates: dict[str, Template] = {}
    for kind, name, attrs, text, number in lines:
        where = f"{path.name}:{number}"
        refs = tuple(_SLOT_REF.findall(text))
        for ref in refs:
            if ref not in slots:
                raise GrammarError(f"{where}: template {name} references an unknown slot {{{ref}}}")
        stray = re.sub(_SLOT_REF, "", text)
        if "{" in stray or "}" in stray:
            raise GrammarError(f"{where}: template {name} carries a brace outside a slot reference")
        if name in templates:
            raise GrammarError(f"{where}: template id {name} used twice")
        if kind == "template":
            if attrs:
                raise GrammarError(f"{where}: a positive template takes no attributes")
            label, prior = class_id, ""
        elif kind == "negative":
            if set(attrs) != {"class"} or not attrs["class"].isdigit():
                raise GrammarError(f"{where}: a negative needs exactly class=<n>")
            label, prior = int(attrs["class"]), ""
            if label == class_id:
                raise GrammarError(f"{where}: negative {name} is labelled with its own class")
        else:
            if set(attrs) != {"prior"}:
                raise GrammarError(f"{where}: a followup needs exactly prior=<template id>")
            label, prior = class_id, attrs["prior"]
        templates[name] = Template(
            template_id=name, kind={"template": "positive"}.get(kind, kind), grammar_class=class_id,
            label_class=label, text=text, slots=refs, prior=prior,
        )
    for t in templates.values():
        if t.kind == "followup":
            p = templates.get(t.prior)
            if p is None or p.kind != "positive":
                raise GrammarError(f"{path.name}: followup {t.template_id} names {t.prior!r}, not a positive template of this grammar")
    return templates


def load_grammar(path: Path, common_slots: dict[str, tuple[str, ...]]) -> Grammar:
    class_id, own, lines = _parse_file(path)
    if class_id is None:
        raise GrammarError(f"{path.name}: no class line")
    clash = set(own) & set(common_slots)
    if clash:
        raise GrammarError(f"{path.name}: slots {sorted(clash)} are already defined in the common file")
    slots = dict(common_slots)
    slots.update(own)
    templates = _build_templates(path, class_id, slots, lines)
    if not any(t.kind == "positive" for t in templates.values()):
        raise GrammarError(f"{path.name}: no positive template")
    return Grammar(class_id=class_id, path=path, slots=slots, templates=templates)


def load_common(path: Path = COMMON_GRAMMAR) -> dict[str, tuple[str, ...]]:
    class_id, slots, lines = _parse_file(path)
    if class_id is not None or lines:
        raise GrammarError(f"{path.name}: the common file holds slots only")
    return slots


def load_grammars(directory: Path = GRAMMARS_DIR) -> dict[int, Grammar]:
    """Every class grammar in the directory, keyed by class; a duplicate class or id raises."""
    common = load_common(directory / COMMON_GRAMMAR.name)
    grammars: dict[int, Grammar] = {}
    seen_ids: dict[str, str] = {}
    for path in sorted(directory.glob("class*.grammar")):
        g = load_grammar(path, common)
        if g.class_id in grammars:
            raise GrammarError(f"{path.name}: class {g.class_id} already loaded from {grammars[g.class_id].path.name}")
        for tid in g.templates:
            if tid in seen_ids:
                raise GrammarError(f"{path.name}: template id {tid} already used in {seen_ids[tid]}")
            seen_ids[tid] = path.name
        grammars[g.class_id] = g
    if not grammars:
        raise GrammarError(f"{directory}: no class grammar")
    return grammars


# ----------------------------------------------------------------------------- rendering

def _tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return _SPACE_BEFORE_PUNCT.sub(r"\1", text)


def _substitute(grammar: Grammar, template: Template, slot_choices: tuple[int, ...]) -> str:
    if len(slot_choices) != len(template.slots):
        raise ValueError(f"{template.template_id}: {len(template.slots)} slot choices expected, {len(slot_choices)} given")
    it = iter(slot_choices)

    def one(m: re.Match) -> str:
        alts = grammar.slots[m.group(1)]
        c = next(it)
        if not 0 <= c < len(alts):
            raise ValueError(f"{template.template_id}: choice {c} outside slot {m.group(1)} ({len(alts)} alternatives)")
        return alts[c]

    return _tidy(_SLOT_REF.sub(one, template.text))


def typo_words(text: str) -> tuple[int, ...]:
    """The indexes (among whitespace tokens) of the words a typo may land on."""
    return tuple(i for i, w in enumerate(text.split()) if w.isalpha() and len(w) >= TYPO_WORD_MIN)


def apply_typo(text: str, choice: int) -> str:
    """Choice 0 is no typo; choice n > 0 is op (n-1) % 3 on eligible word (n-1) // 3."""
    if choice == 0:
        return text
    words = text.split()
    eligible = typo_words(text)
    index, op = divmod(choice - 1, len(TYPO_OPS))
    if index >= len(eligible):
        raise ValueError(f"typo choice {choice} outside {1 + len(TYPO_OPS) * len(eligible)} for {text!r}")
    w = words[eligible[index]]
    m = len(w) // 2
    if TYPO_OPS[op] == "drop":
        w = w[:m] + w[m + 1:]
    elif TYPO_OPS[op] == "swap":
        w = w[:m - 1] + w[m] + w[m - 1] + w[m + 1:]
    else:
        w = w[:m] + w[m] + w[m:]
    words[eligible[index]] = w
    return " ".join(words)


def apply_case(text: str, choice: int) -> str:
    if choice == 0:
        return text
    if choice == 1:
        return text.lower()
    if choice == 2:
        for i, ch in enumerate(text):
            if ch.isalpha():
                return text[:i] + ch.upper() + text[i + 1:]
        return text
    if choice == 3:
        return text.upper()
    raise ValueError(f"case choice {choice} outside {len(CASES)}")


def domains(grammar: Grammar, template: Template, slot_choices: tuple[int, ...]) -> tuple[int, ...]:
    """The size of every choice position: the slots, then the casing, then the typo."""
    base = _substitute(grammar, template, slot_choices)
    sizes = tuple(len(grammar.slots[s]) for s in template.slots)
    return (*sizes, len(CASES), 1 + len(TYPO_OPS) * len(typo_words(base)))


def split_choices(template: Template, choices: tuple[int, ...]) -> tuple[tuple[int, ...], int, int]:
    k = len(template.slots)
    if len(choices) != k + 2:
        raise ValueError(f"{template.template_id}: {k + 2} choices expected, {len(choices)} given")
    return tuple(choices[:k]), choices[k], choices[k + 1]


def render(grammar: Grammar, template: Template, choices: tuple[int, ...]) -> str:
    """The phrasing a choice sequence names; the same choices always give the same text."""
    slot_choices, case, typo = split_choices(template, choices)
    text = _substitute(grammar, template, slot_choices)
    return apply_case(apply_typo(text, typo), case)


def canonical_choices(template: Template) -> tuple[int, ...]:
    """Every slot at its first alternative, no perturbation (a follow-up's prior turn)."""
    return (0,) * len(template.slots) + (0, 0)


# ----------------------------------------------------------------------------- shrinking

def shrink_candidates(grammar: Grammar, template: Template, choices: tuple[int, ...]) -> Iterator[tuple[int, ...]]:
    """One-step-smaller choice sequences: a perturbation removed, or a slot set to its empty alternative.

    The shrinker drops a choice while the phrasing still fails; the shortest survivor is the record.
    Every candidate renders (a slot change can shorten the typo domain, so the typo is dropped with it).
    """
    slot_choices, case, typo = split_choices(template, choices)
    if typo:
        yield (*slot_choices, case, 0)
    if case:
        yield (*slot_choices, 0, typo)
    for i, name in enumerate(template.slots):
        alts = grammar.slots[name]
        if "" in alts and alts[slot_choices[i]] != "":
            smaller = list(slot_choices)
            smaller[i] = alts.index("")
            yield (*smaller, case, 0)


# ----------------------------------------------------------------------------- expansion

def _bits(rng: random.Random) -> int:
    return rng.getrandbits(32)


def _slot_combos(grammar: Grammar, template: Template, rng: random.Random, budget: int) -> list[tuple[int, ...]]:
    sizes = [len(grammar.slots[s]) for s in template.slots]
    product = 1
    for s in sizes:
        product *= s
    if product <= budget:
        return [tuple(c) for c in itertools.product(*(range(s) for s in sizes))]
    combos: list[tuple[int, ...]] = []
    seen: set[tuple[int, ...]] = set()
    draws = 0
    while len(combos) < budget and draws < 4 * budget:
        draws += 1
        c = tuple(_bits(rng) % s for s in sizes)
        if c not in seen:
            seen.add(c)
            combos.append(c)
    return combos


def _records(grammar: Grammar, template: Template, rng: random.Random, budget: int) -> list[tuple[tuple[int, ...], str]]:
    out: list[tuple[tuple[int, ...], str]] = []
    for j, sc in enumerate(_slot_combos(grammar, template, rng, budget)):
        base = (*sc, 0, 0)
        out.append((base, render(grammar, template, base)))
        if j % 2 == 1:
            typo_domain = domains(grammar, template, sc)[-1]
            if typo_domain == 1 or _bits(rng) % 2 == 0:
                ch = (*sc, 1 + _bits(rng) % (len(CASES) - 1), 0)
            else:
                ch = (*sc, 0, 1 + _bits(rng) % (typo_domain - 1))
            out.append((ch, render(grammar, template, ch)))
    return out


def caps(cap: int) -> dict[str, int]:
    return {"positive": cap, "negative": max(1, cap // 4), "followup": max(1, cap // 8)}


def expand_grammar(grammar: Grammar, seed: int = DEFAULT_SEED, cap: int = DEFAULT_CAP,
                   budget: int = PER_TEMPLATE_BUDGET) -> list[Phrasing]:
    """Expand one grammar: deterministic for a seed, balanced across templates, capped per kind.

    Each template's records are drawn in file order; the kinds are capped separately by taking the
    first record of every template, then the second, and so on, so no template is starved by a wide
    neighbour. A text already emitted for the same kind is skipped.
    """
    rng = random.Random(seed * 1009 + grammar.class_id)
    per_template = {t.template_id: _records(grammar, t, rng, budget) for t in grammar.templates.values()}
    out: list[Phrasing] = []
    limits = caps(cap)
    for kind in KINDS:
        templates = [t for t in grammar.templates.values() if t.kind == kind]
        if not templates:
            continue
        seen: set[str] = set()
        emitted = 0
        depth = 0
        remaining = True
        while remaining and emitted < limits[kind]:
            remaining = False
            for t in templates:
                records = per_template[t.template_id]
                if depth < len(records):
                    remaining = True
                    choices, text = records[depth]
                    if text in seen:
                        continue
                    seen.add(text)
                    prior = grammar.templates[t.prior] if t.prior else None
                    out.append(Phrasing(
                        grammar_class=grammar.class_id, kind=kind, label_class=t.label_class,
                        template_id=t.template_id, choices=choices, text=text,
                        prior_template_id=prior.template_id if prior else "",
                        prior_text=render(grammar, prior, canonical_choices(prior)) if prior else "",
                    ))
                    emitted += 1
                    if emitted >= limits[kind]:
                        break
            depth += 1
    return out


def expand_all(grammars: dict[int, Grammar], seed: int = DEFAULT_SEED, cap: int = DEFAULT_CAP,
               budget: int = PER_TEMPLATE_BUDGET) -> list[Phrasing]:
    out: list[Phrasing] = []
    for class_id in sorted(grammars):
        out.extend(expand_grammar(grammars[class_id], seed=seed, cap=cap, budget=budget))
    return out


# ----------------------------------------------------------------------------- the corpus file

CORPUS_COLUMNS = ("grammar_class", "kind", "label_class", "template_id", "choices", "text",
                  "prior_template_id", "prior_text")


def write_corpus(path: Path, corpus: list[Phrasing]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write("\t".join(CORPUS_COLUMNS) + "\n")
        for p in corpus:
            row = (str(p.grammar_class), p.kind, str(p.label_class), p.template_id,
                   " ".join(str(c) for c in p.choices), p.text, p.prior_template_id, p.prior_text)
            handle.write("\t".join(row) + "\n")


def read_corpus(path: Path) -> list[Phrasing]:
    out: list[Phrasing] = []
    with path.open(encoding="utf-8", newline="") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        if tuple(header) != CORPUS_COLUMNS:
            raise ValueError(f"{path}: columns {header} != {CORPUS_COLUMNS}")
        for raw in handle:
            cells = raw.rstrip("\n").split("\t")
            if len(cells) != len(CORPUS_COLUMNS):
                raise ValueError(f"{path}: a row with {len(cells)} cells")
            out.append(Phrasing(
                grammar_class=int(cells[0]), kind=cells[1], label_class=int(cells[2]), template_id=cells[3],
                choices=tuple(int(c) for c in cells[4].split()) if cells[4] else (),
                text=cells[5], prior_template_id=cells[6], prior_text=cells[7],
            ))
    return out
