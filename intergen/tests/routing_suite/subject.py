"""The fourth family's driver: the measure the subject family of intergen/route_classifier.py is stated from.

    python3 -I <tree>/intergen/tests/routing_suite/subject.py --tree <tree> --corpus <corpus.tsv> \
        --service-inventory <file> --service-inventory-sha256 <sha256> --names <names.tsv> --table <table.tsv> \
        (--counts <file> | --check-counts <file>)

THE SIDE. A template of the corpus is on the READ side or the HELD side by the classifier's SIDE_CONSTANT and the
template's own id, the split of the second family. ONLY THE READ ROWS ARE READ: the rows are split before anything is
counted, and the function that counts is handed the READ rows alone. The held side is read once, as the family's
acceptance, and nothing of it is in the counts.

THE SUBJECT of a phrasing, as the readers of the package read it:

* THE KINDS. The product's own readers of the turn's subject: the state cache's subjects (cache:KEY), the posture
  reading (posture), the local probes (da:NAME), a place named elsewhere (elsewhere), a unit of the recorded service
  inventory (unit), the system map's words (reading, disk, machine) and the assistant's own words (assistant); and
  the kinds of the subject reader: a part of the machine by its family (part:FAMILY, from the table of everyday words
  for a machine's parts) and a name the machine lists by its kind (package, program, unit, device, devclass, mount,
  dir, user, from --names).
* WHAT IS ASKED: A where a word of the text changes a machine, S where a word is a state that is read; a word of
  both lists is S where a form of be stands within three words before it, and A otherwise.
* THE FORM OF A WHAT QUESTION: "" where the frame of the text is not what; else, read on the words after that what,
  the first that holds of means (a word of MEANS or a pair of MEANS_PAIRS anywhere after it), doing (a word of DOING
  or DOING_S in the five words after it), is (the word is what's or whats, or a form of be stands next), do (a word
  of WHAT_DO stands next) and noun (the rest).

The subject reader (intergen.subject_kinds), the reader of what is asked and the reader of a what question's form
(intergen.request_asked) are read from the tree where it holds them. Where it holds none, the readers of the first
measure of the family and the forms page's reader of a what question stand in, copied below and named as such in the
counts: the counts always name the readers they were counted with.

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
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FEATURE_COLUMNS = ("frame", "kind", "asked", "class", "read phrasings", "read phrasings of the class",
                   "read templates of the class")
GATE_COLUMNS = ("frame", "kind", "asked", "read phrasings", "read phrasings of the group",
                "read templates of the group")

# THE READERS OF THE FIRST MEASURE, standing in where the tree holds no subject reader or no reader of what is asked:
# the words a subject word is not, the assistant's own words, and the two typed lists of what is asked.
STAND_IN = "the first measure's readers, copied in subject.py"
_SKIP = frozenset("can could will would should may might shall must do does did you i we me us please".split())
_BE = frozenset("is are was were am be been being isn't aren't".split())
_HAVE = frozenset("has have had".split())
_WH = frozenset("what which who where when why what's whats who's where's".split())
_HOW_TO = frozenset("do can to would should does did could".split())
ASSISTANT = frozenset("you your yours yourself".split())
_FUNCTION = (_SKIP | _BE | _HAVE | _WH | _HOW_TO | ASSISTANT | frozenset(
    "how how's the a an of in on to it its this that these those my mine and or for with not no at by from as if "
    "there here now then so just any some all very too also".split()))
ACT = frozenset("stop start restart kill close open enable disable turn switch install uninstall remove delete "
                "update upgrade downgrade set change make create add block allow unblock mount unmount connect "
                "disconnect reboot shutdown suspend lock unlock clear clean fix repair run launch quit mute unmute "
                "pair reset format wipe rename move copy save write edit put give grant revoke".split())
STATE = frozenset("running active inactive enabled disabled on off up down open closed installed connected "
                  "mounted listening pending available logged free used full left exposed encrypted working "
                  "charging playing locked blocked allowed healthy current latest outdated update lock".split())
# THE FORMS PAGE's READER OF A WHAT QUESTION (form a, with its verbs' forms in s), standing in where the tree holds no
# intergen.request_asked.read_what_form: its four closed lists and its one rule.
MEANS = frozenset("mean meaning means meant".split())
MEANS_PAIRS = frozenset((("short", "for"), ("stand", "for"), ("stands", "for")))
DOING = frozenset("blocking causing consuming doing draining eating filling happening hogging holding keeping making "
                  "slowing taking using".split())
DOING_S = frozenset("blocks causes consumes drains eats fills happens hogs holds keeps makes slows takes uses".split())
WHAT_DO = frozenset("can could did do does should will would".split())
WHAT_WORDS = frozenset(("what", "what's", "whats"))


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


def read_table(path: Path) -> tuple[dict[str, frozenset[str]], list[tuple[re.Pattern, str, str]]]:
    """family TAB entry, a line an entry, # a comment: the table's words, each with its families, and its
    phrases (an entry that holds a space or a hyphen), each with its family."""
    words: dict[str, set[str]] = collections.defaultdict(set)
    phrases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        family, entry = line.split("\t")
        if " " in entry or "-" in entry:
            phrases.append((re.compile(r"\b" + re.escape(entry) + r"\b"), family, entry))
        else:
            words[entry].add(family)
    return {word: frozenset(found) for word, found in words.items()}, phrases


def stand_in_kinds(text: str, rc, howto, names, table) -> dict[str, set[str]]:  # noqa: ANN001
    """The first measure's subject reader: kind to the subject words that gave it."""
    table_words, table_phrases = table
    low = text.lower()
    toks = set(rc.tokens(low))
    words = (set(toks) | howto._subject_words(text)) - _FUNCTION
    found: dict[str, set[str]] = collections.defaultdict(set)
    for word in words:
        for family in table_words.get(word, ()):
            found[f"part:{family}"].add(word)
    for pattern, family, entry in table_phrases:
        if pattern.search(low):
            found[f"part:{family}"].add(entry)
    tabled = {word for got in found.values() for word in got} | set(table_words)
    for kind, known in names.items():
        for word in words:
            if len(word) >= 3 and word in known and word not in tabled:
                found[kind].add(word)
    if toks & ASSISTANT:
        found["assistant"].add("you")
    return found


def stand_in_asked(text: str, rc) -> str:  # noqa: ANN001
    """The first measure's reader of what is asked of a subject: A, S, AS or ""."""
    toks = rc.tokens(text.lower())
    acts = states = False
    for at, token in enumerate(toks):
        if token in ACT and token in STATE:
            if any(before in _BE for before in toks[max(0, at - 3):at]):
                states = True
            else:
                acts = True
        elif token in ACT:
            acts = True
        elif token in STATE:
            states = True
    return ("A" if acts else "") + ("S" if states else "")


def stand_in_what_form(text: str, rc, read_request_frame) -> str:  # noqa: ANN001
    """The forms page's reader of a what question's form: "" where the frame of the text is not what; else means,
    doing, is, do or noun, by the first rule that holds, read on the words after that what."""
    if rc.frame_of(text) != "what":
        return ""
    toks = rc.tokens(read_request_frame(text).text)
    # The frame's what is the first word of the three: no word of a frame stands before it.
    at = next(at for at, token in enumerate(toks) if token in WHAT_WORDS)
    word, rest = toks[at], toks[at + 1:]
    if MEANS & set(rest) or MEANS_PAIRS & set(zip(rest, rest[1:])):
        return "means"
    if (DOING | DOING_S) & set(rest[:5]):
        return "doing"
    if word != "what" or (rest and rest[0] in rc.FRAME_BE):
        return "is"
    if rest and rest[0] in WHAT_DO:
        return "do"
    return "noun"


def what_form_reader(rc):  # noqa: ANN001, ANN201
    """The reader of a what question's form the tree holds (intergen.request_asked.read_what_form), or the forms
    page's standing in for it, and its name."""
    try:
        from intergen.request_asked import read_what_form
    except ImportError as error:
        if error.name != "intergen.request_asked":
            raise
        from intergen.request_frames import read_request_frame

        def what_of(text):  # noqa: ANN001, ANN202
            return stand_in_what_form(text, rc, read_request_frame)
        return what_of, STAND_IN
    return read_what_form, "intergen.request_asked.read_what_form"


def subject_reader(tree: Path, inventory: Path, inventory_sha256: str, names_path: Path, table_path: Path):  # noqa: ANN201
    """The function that reads a phrasing's Subject, and the names of the readers it asks."""
    put_tree_first(tree)
    from intergen import route_classifier as rc
    from intergen import howto, intents, router
    import intergen.state_cache as sc
    from intergen.tests.routing_suite import harness
    units = harness.read_service_inventory(inventory, inventory_sha256)[0]
    unit_words = {name.lower() for name in units} | {name.lower().rsplit(".", 1)[0] for name in units}
    conversation = router.ConversationRouter
    sets = (("reading", frozenset(conversation._SYSMAP_USING_READINGS)),
            ("disk", frozenset(conversation._SYSMAP_DISK_WORDS)),
            ("machine", frozenset(conversation._SYSMAP_MACHINE_WORDS)), ("assistant", ASSISTANT))
    names = read_names(names_path)
    try:
        from intergen.subject_kinds import read_subject_kinds
        kinds_reader = "intergen.subject_kinds.read_subject_kinds"
        def subject_kinds(text):  # noqa: ANN001, ANN202
            return read_subject_kinds(text, names=names)
    except ModuleNotFoundError as error:
        if error.name != "intergen.subject_kinds":
            raise
        table = read_table(table_path)
        kinds_reader = STAND_IN
        def subject_kinds(text):  # noqa: ANN001, ANN202
            return stand_in_kinds(text, rc, howto, names, table)
    try:
        from intergen.request_asked import read_request_asked
        asked_reader = "intergen.request_asked.read_request_asked"
        asked_of = read_request_asked
    except ModuleNotFoundError as error:
        if error.name != "intergen.request_asked":
            raise
        asked_reader = STAND_IN
        def asked_of(text):  # noqa: ANN001, ANN202
            return stand_in_asked(text, rc)
    what_of, what_reader = what_form_reader(rc)

    def subject_of(text: str):  # noqa: ANN202
        toks = set(rc.tokens(text.lower()))
        found = {f"cache:{key}" for key in sc._query_cache_keys(text)}
        if router._DA_POSTURE_RE.search(text):
            found.add("posture")
        found.update(f"da:{probe[0]}" for probe in router._DA_LOCAL_PROBES if probe[1].search(text))
        if intents.another_place_named(text):
            found.add("elsewhere")
        if toks & unit_words:
            found.add("unit")
        found.update(name for name, words in sets if toks & words)
        found.update(subject_kinds(text))
        return rc.Subject(frozenset(found), asked_of(text), what_of(text))

    return rc, subject_of, {"kinds": kinds_reader, "asked": asked_reader, "what": what_reader}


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
                                             args.service_inventory_sha256, Path(args.names), Path(args.table))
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
                    "table_sha256": sha256(args.table) if readers["kinds"] == STAND_IN else None,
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
    ap.add_argument("--table", required=True, help="family TAB entry: read only where the tree holds no subject reader")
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
