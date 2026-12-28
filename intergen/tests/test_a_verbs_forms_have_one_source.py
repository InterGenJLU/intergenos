"""A verb's forms are written in one place.

intergen/verb_forms.py is the one module that writes the forms of a verb the
keyword tables read. These cases hold that: the module imports nothing of the
package; each of its tables is read-only, and each table of -ing forms is
named by one registry; the tables the matcher holds after the registrations
are its tables, tool by tool, none more and none fewer; intents.py hands its
tables over by name and writes none; the package table the record reader reads
is its object and no copy; the table of the action verbs, the one table that
maps a verb to its forms, is the object router.py reads, and router.py writes
none of those forms itself.

Every other table of a verb's forms that still stands in the package is on the
closed list below. An instrument over the package's syntax trees finds them
under two criteria, taken together:

  D  a container literal that holds two or more strings verb_forms.py maps to
     one verb;
  M  a container literal that holds a word and its -ing form (the final e
     dropped, the final consonant doubled, ie to ying), whatever verb_forms.py
     holds.

A container literal is a dict (its keys and its string values), a list, a
tuple or a set, read by its direct string elements and reported once, at the
outermost literal that is one or holds one, by its file, the name it is bound
to and the function it stands in. The tests and verb_forms.py itself are not
read. The list is held both ways: a table the instrument finds that is not
listed fails, and so does a listed row the instrument no longer finds. Each
row says whether the table moves into verb_forms.py, stays where it is because
it is no table of a verb's forms, or is undecided, and why. The -ing rule also
finds word sets that are no table of forms; they stay listed with that reason.

Three more stand by name, because no criterion finds their shape: verbs
written inside the text of a pattern in a function, the -ing forms written
inside the text of a pattern assigned at module level, and a rule that derives
forms. Each stands once under its name, a function or a module-level
assignment, and no criterion finds a table bound to that name or standing in
a function of that name. The instrument does not find forms that stand in
separate rows of a table, one string a row; its control says so.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import MappingProxyType

import pytest

from intergen import intents, router, verb_forms
from intergen.semantic import SemanticMatcher

PACKAGE = Path(verb_forms.__file__).resolve().parent
LEAF = "verb_forms.py"
REGISTRIES = ("LEADING_FORMS", "READ_FORMS")
# The tables of the leaf that map a verb to its forms; every other table maps
# a form to its verb, and a registry names it.
BY_VERB = ("ACTION_VERB_FORMS", "ERASURE_VERB_FORMS")
CONTAINERS = (ast.Dict, ast.List, ast.Tuple, ast.Set)
FATES = ("moves", "stays", "undecided")

# (file, the name the literal is bound to, the function it stands in):
#     (the criteria that find it, what becomes of it, why)
OUTSIDE_THE_LEAF = {
    ("class_routes/memory_use.py", "BY_PROGRAM", "-"): (
        "M", "stays",
        "the words that ask which program holds the memory (hog beside "
        "hogging): a set of words, no mapping of a form to its verb"),
    ("class_routes/packages.py", "noun", "_package_day"): (
        "D", "stays",
        "the operations of pkm's own history with the noun each is told by: "
        "upgrade maps to update, not to a form of the same verb"),
    ("class_routes/services.py", "_CALLED_TO_RESTART", "-"): (
        "M", "stays",
        "names a person has for the network's service: network beside "
        "networking reads as a word and its -ing form"),
    ("class_routes/earlier_run.py", "_ENDED", "-"): (
        "D M", "stays",
        "the words that say how a machine went off (crash beside crashed): a "
        "set of words, no mapping of a form to its verb"),
    ("class_routes/logins.py", "_REFUSED", "-"): (
        "D M", "stays",
        "the words by which a question speaks of a refused login (try beside "
        "trying to log in): a set of words, no mapping of a form to its verb"),
    ("class_routes/processor_use.py", "_SLOW", "-"): (
        "M", "stays",
        "the words that call a machine slow (slow beside slowing): a set of "
        "words, no mapping of a form to its verb"),
    ("class_routes/the_assistant.py", "_A_TALK", "-"): (
        "M", "stays",
        "the words that name a talk and what was said in it (say beside "
        "saying): a set of words, no mapping of a form to its verb"),
    ("class_routes/the_assistant.py", "_OF_THE_NEED", "-"): (
        "D M", "stays",
        "the words by which a question asks whether the internet is needed "
        "(work beside working): a set of words, no mapping of a form to its verb"),
    ("class_routes/the_assistant.py", "_SENT", "-"): (
        "D M", "stays",
        "the words by which a question asks what the assistant sends or "
        "collects (send beside sending): a set of words, no mapping of a form "
        "to its verb"),
    ("class_routes/the_assistant.py", "_SUBJECTS", "-"): (
        "D M", "stays",
        "the words that name each subject of a question about the assistant "
        "(record beside recording): sets of words, no mapping of a form to its "
        "verb"),
    ("class_routes/services.py", "_CALLED", "-"): (
        "D M", "stays",
        "what a person calls the print service: print beside printing are "
        "two names of it, no mapping of a form to its verb"),
    ("config.py", "(unbound)", "_validate_log_level"): (
        "M", "stays",
        "the names of the log levels: WARN beside WARNING reads as a word and "
        "its -ing form"),
    ("howto.py", "_SUBJECT_STOPWORDS", "-"): (
        "D M", "stays",
        "the stop words of a how-to subject: a set of words, no mapping of a "
        "form to its verb"),
    ("package_wishes.py", "(unbound)", "_stem"): (
        "M", "stays",
        "the endings a word is compared without (ing, or, er, e), so that "
        "edit, editing and editors are one: endings, no form of any verb"),
    ("reference.py", "KEYWORD_FORMS", "-"): (
        "M", "stays",
        "the word family of a grounding keyword: nouns and prefixed or "
        "opposite acts beside the forms of a verb (unmount grounds the facts "
        "of mount, and in a dispatch it is the opposite act)"),
    ("route_classifier.py", "WHAT_FORMS", "-"): (
        "D M", "stays",
        "the labels of a what question's frame: doing and do name kinds of "
        "question, not forms handed to a verb reader"),
    ("semantic.py", "_TYPO_FIXES", "-"): (
        "D", "stays",
        "the slips of the key a word is typed by (updat for update, updats "
        "for updates): each word of its own, no mapping of a form to its verb"),
    ("router.py", "_ACTION_NOUN_VERB", "-"): (
        "D", "stays",
        "the nouns that point at an act already named (that install, the "
        "removal), each read as the action asked of a tool: uninstall is remove "
        "there, so it is no mapping of a form to its verb"),
    ("router.py", "_GENERIC_ACTION_OBJECTS", "-"): (
        "D M", "stays",
        "generic object words: the beside thing reads as a word and its -ing "
        "form, and updates beside update is a noun beside a verb"),
    ("router.py", "_NEVER_A_NAMED_OBJECT", "-"): (
        "M", "stays",
        "words that name no action object: the beside thing is found by the "
        "final-e spelling rule, although neither is a verb"),
    ("router.py", "_ONE_AND_MANY", "-"): (
        "D", "stays",
        "the verb a question takes for one thing and for many (does and do), "
        "to write it out with the thing named: no request is read from it"),
    ("router.py", "_REPLY_GRAMMAR_WORDS", "-"): (
        "D", "stays",
        "grammar, courtesy and filler words of a reply: do, does, did and "
        "done belong to that word set, not a mapping of a form to its verb"),
    ("router.py", "_SUBJECT_STOPWORDS", "-"): (
        "D", "stays",
        "words too common to prove two sentences share a subject: a set of "
        "words that holds do, does and did, no mapping of a form to its verb"),
    ("router.py", "_PKG_GERUND_VERB", "-"): (
        "D M", "moves",
        "the -ing forms a how-to names a package act by, each to its verb: a "
        "table of a verb's forms, which comes to stand in verb_forms.py with "
        "the change that makes the code-owned answers read it"),
    ("router.py", "_REQUEST_FIT_OPERATION_WORDS", "-"): (
        "D M", "undecided",
        "the words an operation is asked by, synonyms and nouns beside the "
        "forms: decided with the change that makes the code-owned answers "
        "read verb_forms.py"),
    ("router.py", "(unbound)", "_request_fit_parts_from_readers"): (
        "D M", "undecided",
        "the words an operation is asked by, read for the request fit: "
        "decided with _REQUEST_FIT_OPERATION_WORDS"),
    ("router.py", "_STATEMENT_VERBS", "-"): (
        "D", "stays",
        "the finite forms that mark a statement after the for of a search "
        "phrase: a set of words that holds does and did beside forms of be "
        "and have, no mapping of a form to its verb"),
    ("router.py", "_WEB_SEARCH_EMPTY_WORDS", "-"): (
        "D M", "stays",
        "the words that leave a web search empty: a set of words, no mapping "
        "of a form to its verb"),
    ("router.py", "_CMD_Q_STOPWORDS", "-"): (
        "D", "stays",
        "the stop words after a command's name: a set of words that holds do "
        "beside does, no mapping of a form to its verb"),
    ("router.py", "_FACT_MATCH_STOPWORDS", "-"): (
        "D M", "stays",
        "the stop words of a fact match: a set of words, no mapping of a form "
        "to its verb"),
    ("router.py", "_SPECIFIC_TARGET_NOUNS", "-"): (
        "M", "stays",
        "the nouns of a device: dock beside docking reads as a word and its "
        "-ing form"),
    ("router.py", "_SYSMAP_SLOWNESS_WORDS", "-"): (
        "M", "stays",
        "the word family of the machine's slowness, read by whole words: "
        "adjectives and nouns beside slowing and lagging, no mapping of a "
        "form to its verb"),
    ("safety.py", "_COMPLETION_REPORT", "-"): (
        "D", "undecided",
        "the words a completion report is read by, an act's past form written "
        "as the text of a pattern: decided with the change that makes the "
        "code-owned answers read verb_forms.py"),
    ("safety.py", "(unbound)", "_search_predicate_word"): (
        "D", "stays",
        "auxiliaries that identify a finite clause at the subject boundary, "
        "including does and did, with no mapping to an action"),
    ("safety.py", "(unbound)", "_text_signoff_name"): (
        "D", "stays",
        "auxiliaries that disqualify a sentence after a sign-off from being "
        "a sender's name, with no mapping of an act's forms to its verb"),
    ("safety.py", "_ERASE_GERUND", "-"): (
        "D M", "stays",
        "display labels for disk erasure, keyed by stems and including "
        "different verbs for the same wording"),
    ("safety.py", "_REMOVAL_GERUND", "-"): (
        "D M", "stays",
        "display labels for system removals, mapping stems and command names "
        "to wording for the person, including rm to Deleting"),
    ("safety.py", "_GENERAL_SUBJECTS", "-"): (
        "D", "stays",
        "the words before a state's verb that name nothing that changed: "
        "updates beside update is a noun beside a verb"),
    ("safety.py", "_NOT_A_REVERTS_OBJECT", "-"): (
        "D", "stays",
        "words that name an undo's operation rather than its package: update "
        "and upgrade beside their plurals are nouns in that word set"),
    ("safety.py", "_PROSE_OPENERS", "-"): (
        "D", "stays",
        "words that open a sentence about a tool: a set of words that holds "
        "do, does and did, no mapping of a form to its verb"),
    ("tool_acts.py", "TABLE_ACTS", "-"): (
        "D", "undecided",
        "the acts the keyword tables dispatch with their verb, past and "
        "participle, the claim screen's vocabulary beside TOOL_ACTS, held to "
        "the tables by its own test: whether it reads verb_forms.py is "
        "decided with the change that makes the code-owned answers read it"),
    ("tool_acts.py", "TOOL_ACTS", "-"): (
        "D", "undecided",
        "every act of a tool with its verb, past and participle, the claim "
        "screen's vocabulary, held to the code by its own test: whether it "
        "reads verb_forms.py is decided with the change that makes the "
        "code-owned answers read it"),
    ("tools/manage_packages.py", "_ACTION_VERB", "-"): (
        "D", "stays",
        "package actions mapped to the words of their recorded effects: "
        "update maps to upgraded, not to a form of the same verb"),
    ("wiki_retrieval.py", "_STOPWORDS", "-"): (
        "D", "stays",
        "the stop words of a wiki search: a set of words that holds do beside "
        "does, no mapping of a form to its verb"),
}

# (file, the function or the module-level name): (what becomes of it, why no
# criterion finds it)
BY_NAME = {
    ("router.py", "_action_place"): (
        "moves",
        "the verbs of a table-built action, written inside the text of a "
        "pattern for each tool: it comes to read verb_forms.py with the change "
        "that makes the code-owned answers read it"),
    ("router.py", "_PKG_ACTION_GERUND_RE"): (
        "moves",
        "the -ing forms a how-to names a package act by, written inside the "
        "text of a pattern assigned at module level: it comes to read "
        "verb_forms.py with the table of those forms, in the change that "
        "makes the code-owned answers read it"),
    ("safety.py", "_act_forms"): (
        "moves",
        "a rule that derives the forms of a command word and writes no table: "
        "it comes to read verb_forms.py with the change that makes the "
        "code-owned answers read it"),
}


def _leaf_tables():
    """The tables of verb_forms.py by name, its two registries apart."""
    return {name: value for name, value in vars(verb_forms).items()
            if name.endswith("_FORMS") and name not in REGISTRIES}


def _name_of(table):
    names = [name for name, value in _leaf_tables().items() if value is table]
    assert len(names) == 1, f"a table verb_forms.py names {names!r}"
    return names[0]


def _verb_of():
    """Each string verb_forms.py maps to a verb: a form, or the verb itself."""
    verb_of = {}
    for name, table in _leaf_tables().items():
        pairs = table.items() if name not in BY_VERB else [
            (form, verb) for verb, forms in table.items() for form in forms]
        for form, verb in pairs:
            verb_of[form.lower()] = verb.lower()
            verb_of.setdefault(verb.lower(), verb.lower())
    return verb_of


def _strings(node):
    if isinstance(node, ast.Dict):
        items = [key for key in node.keys if key is not None] + list(node.values)
    else:
        items = list(node.elts)
    return [item.value.lower() for item in items
            if isinstance(item, ast.Constant) and isinstance(item.value, str)]


def _is_the_ing_form(word, form):
    return form in (
        word + "ing",
        word[:-1] + "ing" if word.endswith("e") else None,
        word + word[-1] + "ing" if word else None,
        word[:-2] + "ying" if word.endswith("ie") else None)


def _criteria(strings, verb_of):
    """The criteria under which these strings are a table of forms."""
    forms_of = {}
    for string in set(strings):
        if string in verb_of:
            forms_of.setdefault(verb_of[string], set()).add(string)
    words = {string for string in strings if string.isalpha()}
    found = []
    if any(len(forms) >= 2 for forms in forms_of.values()):
        found.append("D")
    if any(_is_the_ing_form(word, form) for word in words for form in words
           if form.endswith("ing") and form != word):
        found.append("M")
    return found


def _tables_of_forms(path, text, verb_of):
    """{(path, name, function): the criteria of each table found there}."""
    module = ast.parse(text)
    parent = {child: node for node in ast.walk(module)
              for child in ast.iter_child_nodes(node)}
    outermost = {}
    for node in ast.walk(module):
        if not isinstance(node, CONTAINERS):
            continue
        found = _criteria(_strings(node), verb_of)
        if not found:
            continue
        top, up, name, function = node, node, None, None
        while up in parent:
            up = parent[up]
            if isinstance(up, CONTAINERS):
                top = up
            if name is None and isinstance(up, ast.keyword):
                name = f"{up.arg}="
            if name is None and isinstance(up, (ast.Assign, ast.AnnAssign)):
                target = up.targets[0] if isinstance(up, ast.Assign) else up.target
                name = (getattr(target, "id", None)
                        or getattr(target, "attr", None) or "?")
            if function is None and isinstance(
                    up, (ast.FunctionDef, ast.AsyncFunctionDef)):
                function = up.name
        key = (path, name or "(unbound)", function or "-")
        outermost.setdefault((top.lineno, top.col_offset), (key, set()))[1].update(found)
    tables = {}
    for key, found in outermost.values():
        tables.setdefault(key, []).append(" ".join(sorted(found)))
    return {key: tuple(sorted(found)) for key, found in tables.items()}


def _product_sources():
    """The text of each module of the package, the tests and the leaf apart."""
    sources = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE).as_posix()
        if relative != LEAF and not relative.startswith("tests/"):
            sources[relative] = path.read_text(encoding="utf-8")
    return sources


def _found_in(sources):
    verb_of = _verb_of()
    found = {}
    for path, text in sources.items():
        found.update(_tables_of_forms(path, text, verb_of))
    return found


def _held_against(found, listed):
    """(the tables found that the list does not hold so, the rows of the list
    that are not found so)."""
    wanted = {key: (row[0],) for key, row in listed.items()}
    unlisted = sorted(f"{key} found under {found[key]}" for key in found
                      if wanted.get(key) != found[key])
    gone = sorted(f"{key} listed under {wanted[key]}" for key in wanted
                  if found.get(key) != wanted[key])
    return unlisted, gone


def _defs(text, name):
    """Where a module defines the name: each function of that name, and each
    assignment of it at module level."""
    module = ast.parse(text)
    functions = [node for node in ast.walk(module)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and node.name == name]
    assigned = [
        node for node in module.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        and name in [getattr(target, "id", None) for target in (
            node.targets if isinstance(node, ast.Assign) else [node.target])]]
    return functions + assigned


@pytest.fixture(scope="module")
def sources():
    return _product_sources()


@pytest.fixture(scope="module")
def found(sources):
    return _found_in(sources)


def test_the_leaf_imports_nothing_of_the_package():
    module = ast.parse((PACKAGE / LEAF).read_text(encoding="utf-8"))
    imported = []
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            imported += [(0, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported.append((node.level, node.module or ""))
    assert imported, "the module was not read"
    of_the_package = [(level, name) for level, name in imported
                      if level or name.split(".")[0] == "intergen"]
    assert of_the_package == []


def test_each_table_of_the_leaf_is_read_only_and_named_by_one_registry():
    tables = _leaf_tables()
    assert tables
    for name, table in tables.items():
        assert isinstance(table, MappingProxyType), name
        with pytest.raises(TypeError):
            table["a form"] = "a verb"
    for registry in REGISTRIES:
        assert isinstance(getattr(verb_forms, registry), MappingProxyType)
    named = [_name_of(table) for registry in REGISTRIES
             for table in getattr(verb_forms, registry).values()]
    assert sorted(named) == sorted(set(tables) - set(BY_VERB))
    assert set(BY_VERB) <= set(tables)


def test_the_router_reads_the_action_verbs_forms_from_the_leaf():
    table = verb_forms.ACTION_VERB_FORMS
    assert router._ACTION_VERB_FORMS is table
    assert len(table) == 16 and sum(len(forms) for forms in table.values()) == 65
    for verb, forms in table.items():
        assert isinstance(forms, tuple) and forms[0] == verb, verb
    assert router._ACTION_VERB_BASE == {
        form: verb for verb, forms in table.items() for form in forms}
    acts = set(router._STATE_ACT_VERBS)
    assert acts.isdisjoint(table["do"])
    assert {form for verb, forms in table.items() if verb != "do"
            for form in forms} <= acts


def test_the_matcher_holds_the_tables_of_the_leaf_tool_by_tool():
    matcher = SemanticMatcher()
    intents.register_all_intents(matcher)
    held = {"leading_forms": {}, "read_forms": {}}
    for intent in matcher._keyword_intents:
        for kind, by_tool in held.items():
            forms = getattr(intent, kind)
            if forms:
                by_tool.setdefault(intent.tool_name, []).append(dict(forms))
    assert held["leading_forms"] == {
        tool: [dict(table)] for tool, table in verb_forms.LEADING_FORMS.items()}
    assert held["read_forms"] == {
        tool: [dict(table)] for tool, table in verb_forms.READ_FORMS.items()}


def test_intents_hands_its_tables_over_by_name_and_writes_none():
    module = ast.parse((PACKAGE / "intents.py").read_text(encoding="utf-8"))
    handed = [(keyword.arg, keyword.value) for node in ast.walk(module)
              if isinstance(node, ast.Call) for keyword in node.keywords
              if keyword.arg in ("leading_forms", "read_forms")]


    def of_the_leaf(value):
        return (isinstance(value, ast.Attribute)
                and isinstance(value.value, ast.Name)
                and value.value.id == "verb_forms")

    # A name intents.py binds to a table of the leaf at its top level
    # (PACKAGE_LEADING_FORMS, which the record reader reads) is that table.
    bound = {node.targets[0].id: node.value.attr for node in module.body
             if isinstance(node, ast.Assign) and of_the_leaf(node.value)
             and isinstance(node.targets[0], ast.Name)}
    by_name = [(kind, value.attr if of_the_leaf(value) else bound[value.id])
               for kind, value in handed
               if of_the_leaf(value)
               or (isinstance(value, ast.Name) and value.id in bound)]
    assert len(by_name) == len(handed), (
        "a registration hands the matcher a table it does not read from "
        "verb_forms.py by name")
    assert sorted(by_name) == sorted(
        [("leading_forms", _name_of(table))
         for table in verb_forms.LEADING_FORMS.values()]
        + [("read_forms", _name_of(table))
           for table in verb_forms.READ_FORMS.values()])


def test_the_package_table_the_record_reader_reads_is_the_object_of_the_leaf():
    assert intents.PACKAGE_LEADING_FORMS is verb_forms.PACKAGE_LEADING_FORMS
    assert (verb_forms.LEADING_FORMS["manage_packages"]
            is verb_forms.PACKAGE_LEADING_FORMS)


PLANTED = '''
BOTH = ("find", "finding")
BY_THE_RULE = {"zzplant": 1, "zzplanting": 2}
ROWS_OF_PAIRS = [("execute", "executing"), ("other", "words")]


def reader(word):
    return word in ["execute", "executing"]


NEITHER = ("alpha", "beta", "sing")
ONE_STRING_A_ROW = (("find", 1), ("finding", 2))
'''


def test_the_instrument_finds_a_planted_table_under_each_criterion():
    assert _tables_of_forms("planted.py", PLANTED, _verb_of()) == {
        ("planted.py", "BOTH", "-"): ("D M",),
        ("planted.py", "BY_THE_RULE", "-"): ("M",),
        ("planted.py", "ROWS_OF_PAIRS", "-"): ("D M",),
        ("planted.py", "(unbound)", "reader"): ("D M",),
        # NEITHER holds no form, and the forms of ONE_STRING_A_ROW stand in
        # separate rows: neither criterion finds that shape.
    }


def test_the_list_is_held_both_ways(sources, found):
    planted = dict(sources, **{"planted.py": 'SPARE = {"finding": "find"}\n'})
    unlisted, gone = _held_against(_found_in(planted), OUTSIDE_THE_LEAF)
    assert unlisted == ["('planted.py', 'SPARE', '-') found under ('D M',)"]
    assert gone == []

    one_more = dict(OUTSIDE_THE_LEAF)
    one_more[("router.py", "_NO_SUCH_TABLE", "-")] = ("D", "moves", "planted")
    unlisted, gone = _held_against(found, one_more)
    assert unlisted == []
    assert gone == ["('router.py', '_NO_SUCH_TABLE', '-') listed under ('D',)"]

    another_way = dict(OUTSIDE_THE_LEAF)
    key = ("router.py", "_REQUEST_FIT_OPERATION_WORDS", "-")
    another_way[key] = ("M",) + OUTSIDE_THE_LEAF[key][1:]
    unlisted, gone = _held_against(found, another_way)
    assert unlisted == [f"{key} found under ('D M',)"]
    assert gone == [f"{key} listed under ('M',)"]


def test_every_table_of_forms_outside_the_leaf_is_on_the_closed_list(found):
    unlisted, gone = _held_against(found, OUTSIDE_THE_LEAF)
    assert unlisted == [], "a table of a verb's forms stands outside the list"
    assert gone == [], "a listed table no longer stands as listed"


def test_each_row_says_what_becomes_of_its_table():
    rows = ([row[1:] for row in OUTSIDE_THE_LEAF.values()]
            + list(BY_NAME.values()))
    assert len(rows) == len(OUTSIDE_THE_LEAF) + len(BY_NAME)
    for fate, why in rows:
        assert fate in FATES
        assert len(why.split()) >= 6, why
    for criteria, _fate, _why in OUTSIDE_THE_LEAF.values():
        assert criteria in ("D", "M", "D M")


def test_the_rows_by_name_stand_and_no_criterion_finds_them(sources, found):
    for (path, name), _row in BY_NAME.items():
        assert len(_defs(sources[path], name)) == 1, (path, name)
        assert [key for key in found
                if key[0] == path and name in key[1:]] == [], (path, name)
