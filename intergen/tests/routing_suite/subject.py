"""The fourth family's driver: the measure the subject family of intergen/route_classifier.py is stated from.

    python3 -I <tree>/intergen/tests/routing_suite/subject.py --tree <tree> --corpus <corpus.tsv> \
        --service-inventory <file> --service-inventory-sha256 <sha256> --names <names.tsv> \
        (--counts <file> | --check-counts <file>)

THE SIDE. A template of the corpus is on the READ side or the HELD side by the classifier's SIDE_CONSTANT and the
template's own id, the split of the second family. ONLY THE READ ROWS ARE READ: the rows are split before anything is
counted, and the function that counts is handed the READ rows alone. The held side is read once, as the family's
acceptance, and nothing of it is in the counts.

THE SUBJECT of a phrasing, as the readers of the package read it:

* THE KINDS. The product's own readers of the turn's subject: the state cache's subjects (cache:KEY), the posture
  reading (posture), the local probes (da:NAME), a place named elsewhere (elsewhere), a unit of the recorded service
  inventory (unit), the system map's words (reading, disk, machine) and the assistant's own words (assistant); and
  the kinds of the subject reader, intergen.subject_kinds.read_subject_kinds: a part of the machine by its family
  (part:FAMILY, from the tree's table of everyday words for a machine's parts, intergen/data/subject-kinds.tsv) and a
  name the machine lists by its kind (package, program, unit, device, devclass, mount, dir, user, from --names).
* WHAT IS ASKED, as intergen.request_asked.read_request_asked reads it: A where a word of the text changes a machine,
  S where a word is a state that is read, AS for both and "" for neither.
* THE FORM OF A WHAT QUESTION, as intergen.request_asked.read_what_form reads it: "" where the frame of the text is
  not what; else means, doing, is, do or noun, read on the words after that what.

THE READERS are the tree's own, the three READERS names, and the counts name them. A tree that lacks one of them is
not measured: its import fails and nothing is counted, for a count made with any other reader would state the family
from readings the product never makes.

THE SET. The features of each phrasing are the classifier's own subject_features(). The set is fixed by the rule of
the second family: every feature that stands in at least LEAST_ROWS read phrasings, at least SHARE of them labelled
one class, on at least LEAST_TEMPLATES read templates of that class; a feature of a class the text names none of
(TEXT_NAMES_NO) is counted and left out. THE GATES beside it: every feature that stands in at least LEAST_ROWS read
phrasings, at least GATE_SHARE of them labelled a class of READ_ONLY_GROUP, on at least LEAST_TEMPLATES read templates
of the group.

``--counts`` writes the counts; ``--check-counts`` holds a kept file to a fresh count, byte for byte, and exits 1 on
a difference; the two together are refused (exit 64). subject_counts.json beside this file is that file for the
corpus at the seed of record: the fourth family's table is stated from it, and its test recomputes the table from it.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FEATURE_COLUMNS = ("frame", "kind", "asked", "class", "read phrasings", "read phrasings of the class",
                   "read templates of the class")
GATE_COLUMNS = ("frame", "kind", "asked", "read phrasings", "read phrasings of the group",
                "read templates of the group")

# THE READERS the counts are counted with, the tree's own, by the name the counts give each.
READERS = {"kinds": "intergen.subject_kinds.read_subject_kinds",
           "asked": "intergen.request_asked.read_request_asked",
           "what": "intergen.request_asked.read_what_form"}


class DriverError(Exception):
    """A measure that cannot be made as stated."""


def put_tree_first(tree: Path) -> None:
    """The tree is put first on the path before anything of the package is imported, and what is imported is
    asserted to be the tree's own."""
    if any(name == "intergen" or name.startswith("intergen.") for name in sys.modules):
        raise DriverError("the package was imported before the tree was put first")
    sys.path.insert(0, str(tree))
    import intergen
    if not Path(intergen.__file__).resolve().is_relative_to(tree.resolve()):
        raise DriverError(f"the package was imported from {intergen.__file__}, not from {tree}")


def read_names(path: Path) -> dict[str, frozenset[str]]:
    """kind TAB name, a line a name: the names a machine lists, by kind."""
    names: dict[str, set[str]] = collections.defaultdict(set)
    for line in path.read_text(encoding="utf-8").splitlines():
        kind, name = line.split("\t")
        names[kind].add(name)
    return {kind: frozenset(found) for kind, found in names.items()}


def what_form_reader():  # noqa: ANN201
    """The reader of a what question's form the tree holds, and its name."""
    from intergen.request_asked import read_what_form
    return read_what_form, READERS["what"]


def subject_reader(tree: Path, inventory: Path, inventory_sha256: str, names_path: Path):  # noqa: ANN201
    """The function that reads a phrasing's Subject, and the names of the readers it asks."""
    put_tree_first(tree)
    from intergen import route_classifier as rc
    from intergen import router
    from intergen.request_asked import read_request_asked
    from intergen.subject_kinds import read_subject_kinds
    from intergen.tests.routing_suite import harness
    units = harness.read_service_inventory(inventory, inventory_sha256)[0]
    names = read_names(names_path)
    what_of, _ = what_form_reader()

    def subject_of(text: str):  # noqa: ANN202
        # The product's own readers, as the walk reads them (router._product_subject_kinds), with the units of the
        # recorded inventory; then the subject reader's kinds.
        found = set(router._product_subject_kinds(text, units))
        found.update(read_subject_kinds(text, names=names))
        return rc.Subject(frozenset(found), read_request_asked(text), what_of(text))

    return rc, subject_of, dict(READERS)


def side_of(template_id: str, constant: str) -> str:
    """HELD or READ: a function of the template's own id and the one constant."""
    return "HELD" if hashlib.sha256(f"{constant}:{template_id}".encode("utf-8")).digest()[-1] & 1 else "READ"


def corpus_rows(corpus: Path) -> list[dict]:
    with open(corpus, encoding="utf-8", newline="") as handle:
        return [{"text": row["text"], "label": int(row["label_class"]), "template": row["template_id"]}
                for row in csv.DictReader(handle, delimiter="\t", quoting=csv.QUOTE_NONE)]


def the_read_rows(rows: list[dict], constant: str) -> list[dict]:
    """The rows whose template stands on the READ side: the only rows a count is handed."""
    return [row for row in rows if side_of(row["template"], constant) == "READ"]


def subject_counts(read_rows: list[dict], rc, subject_of) -> dict:  # noqa: ANN001
    """THE SET and THE GATES, fixed from the rows handed in, which are the READ rows alone."""
    seen: dict[str, frozenset] = {}
    stand: dict[tuple, collections.Counter] = collections.defaultdict(collections.Counter)
    on: dict[tuple, dict[int, set]] = collections.defaultdict(lambda: collections.defaultdict(set))
    for row in read_rows:
        text = row["text"]
        if text not in seen:
            seen[text] = rc.subject_features(text, subject_of(text))
        for feature in seen[text]:
            stand[feature][row["label"]] += 1
            on[feature][row["label"]].add(row["template"])
    features, gates, left_out = [], [], 0
    for feature in sorted(stand):
        by = stand[feature]
        total = sum(by.values())
        top, count = max(by.items(), key=lambda pair: (pair[1], -pair[0]))
        if total >= rc.LEAST_ROWS and count >= rc.SHARE * total and len(on[feature][top]) >= rc.LEAST_TEMPLATES:
            if top in rc.TEXT_NAMES_NO:
                left_out += 1
            else:
                features.append([*feature, top, total, count, len(on[feature][top])])
        inside = sum(by[label] for label in rc.READ_ONLY_GROUP)
        templates = set().union(*(on[feature][label] for label in rc.READ_ONLY_GROUP))
        if total >= rc.LEAST_ROWS and inside >= rc.GATE_SHARE * total and len(templates) >= rc.LEAST_TEMPLATES:
            gates.append([*feature, total, inside, len(templates)])
    features.sort(key=lambda row: (row[3], row[0], row[1], row[2]))
    return {"features": features, "gates": gates, "seen_on_the_read_side": len(stand),
            "read_features_left_out_for_a_class_the_text_names_none_of": left_out,
            "read_phrasings": len(read_rows), "read_templates": len({row["template"] for row in read_rows}),
            "read_texts": len(seen)}


def counts_text(args) -> str:  # noqa: ANN001
    rc, subject_of, readers = subject_reader(Path(args.tree), Path(args.service_inventory),
                                             args.service_inventory_sha256, Path(args.names))
    corpus = Path(args.corpus)
    rows = corpus_rows(corpus)
    counted = subject_counts(the_read_rows(rows, rc.SIDE_CONSTANT), rc, subject_of)
    print(f"SUBJECT SET {len(counted['features'])} features and {len(counted['gates'])} gates of "
          f"{counted['seen_on_the_read_side']} seen on {counted['read_phrasings']} read phrasings; readers "
          f"{readers['kinds']}, {readers['asked']} and {readers['what']}", file=sys.stderr)

    def sha256(path: str) -> str:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    counted_from = {"corpus_sha256": sha256(args.corpus), "rows": len(rows),
                    "service_inventory_sha256": sha256(args.service_inventory), "names_sha256": sha256(args.names),
                    "readers": readers, "held_side": "not counted"}
    return json.dumps(dict(counted, counted_from=counted_from, side_constant=rc.SIDE_CONSTANT,
                           least_rows=rc.LEAST_ROWS, least_templates=rc.LEAST_TEMPLATES, share=str(rc.SHARE),
                           gate_share=str(rc.GATE_SHARE), read_only_group=sorted(rc.READ_ONLY_GROUP),
                           names_no_class_of=sorted(rc.TEXT_NAMES_NO), feature_columns=list(FEATURE_COLUMNS),
                           gate_columns=list(GATE_COLUMNS)), sort_keys=True, indent=1) + "\n"


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tree", required=True, help="the tree whose classifier and readers are measured")
    ap.add_argument("--corpus", required=True, help="the corpus TSV (grammar.py's columns)")
    ap.add_argument("--service-inventory", required=True, help="the recorded unit names")
    ap.add_argument("--service-inventory-sha256", required=True, help="the inventory's sha256, asserted")
    ap.add_argument("--names", required=True, help="kind TAB name: the names a machine lists")
    ap.add_argument("--counts", help="write the counts to this file")
    ap.add_argument("--check-counts", help="hold this kept file to a fresh count, byte for byte")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if bool(args.counts) == bool(args.check_counts):
        print("one of --counts and --check-counts, and not both", file=sys.stderr)
        return 64
    text = counts_text(args)
    sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if args.counts:
        Path(args.counts).write_text(text, encoding="utf-8")
        print(f"COUNTS WRITTEN {args.counts} sha256 {sha256}", file=sys.stderr)
        return 0
    kept = Path(args.check_counts)
    if not kept.is_file() or kept.read_bytes() != text.encode("utf-8"):
        print(f"COUNTS DIFFERENT: {kept} is absent or is not the counts of this run (sha256 {sha256})",
              file=sys.stderr)
        return 1
    print(f"COUNTS EQUAL {kept} sha256 {sha256}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
