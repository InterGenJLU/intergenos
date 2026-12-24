"""The hand-over's check reads only a note that its own act wrote.

The router keeps, per thread, what a typed reader read of the turn's text as typed (ConversationRouter.
_typed_storage): the note `read`, and with a typed command the notes `moved` and `ambiguous`. The check at the
hand-over (_not_as_typed) decides by them whether a call leaves for its tool. A question asked as a reading while
an entry claims builds a tool's arguments as the keyword stage would (_keyword_stage_carries, asked by the readings
of the capability entry and of the explain entry), so it writes these notes too, and the hold that keeps a
question's other writes does not keep them (WRITES_THE_HOLD_CANNOT_KEEP, test_the_ladder_claims_then_acts.py): the
note stands when the claim is made. This file states why such a note decides no hand-over, for every act at once,
by the syntax tree of router.py:

A  THE CENSUS. The functions that touch the store, each with the notes it reads and the notes it writes, are the
   table below and no other: the three notes are read by the check alone. The store also keeps the record of the
   calls the floor withheld this turn (`withheld`: added to by _withhold_network_call, read by _network_withheld),
   the fixed commands the registry did not run this turn (`refused`: kept by _run_code_call, read by
   _fixed_command_refused) and the clauses a re-entry's reader read whole (`reentry_read`: set by
   _act_on_resolved for the re-entry's own routing and given back after it, read by _reentry_clauses_read);
   none of them is one of the three. A turn that is opened a second time, for "check that again", gets its text,
   its two plain forms and those two records back where that walk answered nothing (_the_turn_as_opened). The store is reached in three forms only (an attribute of
   self._typed_storage(), a getattr of it, a local name bound to it) and is never handed on.
B  ONE CHECK, ONE CALLER. Outside its own definition the check is named once: the call in
   _execute_tool_for_intent.
C  THE ACT WRITES BEFORE ITS CHECK READS. In that function's own statements `read` is set to None, then the
   arguments are built, then a build that built nothing returns, then the one screen of the built arguments is
   asked by its name (_the_object_the_person_named), a screen that named nothing returns and the arguments are
   what it gave, then the check is asked: nothing else stands between. The screen reads and writes no note, names
   the store in no form and reaches no function of the census, so the check reads None or what this act's build
   wrote.
D  THE TWO OTHER NOTES ARE USED ONLY BESIDE A TYPED COMMAND'S OWN NOTE. The check uses `moved` and `ambiguous`
   only past its guard that `read` holds a tuple; a tuple is written by _typed_command alone, which writes the
   three notes together, in its own statements, before it returns.
E  THE BUILD REACHES NO OTHER FUNCTION OF THE CENSUS than the two that write an act's note and the two that give
   them the store and the text: no second check, no hand-over, no opening.
F  THE NEXT TURN'S OPENING FINDS NONE. The setter of the turn's text as typed sets the three notes to None, and
   with them the two plain forms the keyword stage notes for its own turn (a status ask's, and a request to act's
   in the package rules' own words), and the records of what was withheld and refused; the ladder's opening, alone, assigns
   that text, in a statement of its own.

Each clause is shown to fail on the router's own source with one change made to it (the changes below); the first
is the act that does not write its note. Four cases run the check and the setter themselves.
"""
from __future__ import annotations

import ast
import inspect
import textwrap

from intergen import router as router_mod
from intergen.router import ConversationRouter

SOURCE = inspect.getsource(router_mod)
STORE_NAMES = ("_typed_storage", "_turn_typed")

# function -> (the notes it reads, the notes it writes); a property's setter is NAME.setter
CENSUS = {
    "_turn_typed_text": (("text",), ()),
    "_turn_typed_text.setter": ((), ("act_plain_form", "ambiguous", "moved", "plain_form", "read", "refused", "text", "withheld")),
    "_typed_command": (("reentry",), ("ambiguous", "moved", "read")),
    "_typed_arguments": (("act_plain_form", "plain_form", "reentry"), ("read",)),
    "_not_as_typed": (("ambiguous", "moved", "read"), ("ambiguous", "moved", "read")),
    "_execute_tool_for_intent": ((), ("read",)),
    "_act_on_resolved": (("reentry", "reentry_read"), ("reentry", "reentry_read")),
    "_reentry_clauses_read": (("reentry_read",), ()),
    "_try_keyword_match": ((), ("act_plain_form", "plain_form")),
    "_offer_the_held_call": (("act_plain_form",), ()),
    "_withhold_network_call": (("withheld",), ("withheld",)),
    "_network_withheld": (("withheld",), ()),
    "_run_code_call": (("refused",), ("refused",)),
    "_fixed_command_refused": (("refused",), ()),
    "_the_turn_as_opened": (("act_plain_form", "plain_form", "refused", "text", "withheld"),
                            ("act_plain_form", "plain_form", "refused", "text", "withheld")),
}
# what each write of `read` gives it
READ_IS_GIVEN = {
    ("_turn_typed_text.setter", "None"), ("_execute_tool_for_intent", "None"), ("_not_as_typed", "None"),
    ("_typed_command", "a tuple"), ("_typed_arguments", "a dict"),
}
THE_MAKER = """
    local = getattr(self, "_turn_typed", None)
    if local is None:
        local = self._turn_typed = threading.local()
    return local
"""
THE_ACT = """
    self._typed_storage().read = None
    arguments = self._extract_arguments(tool_name, user_input)
    if arguments is None:
        return None, None
"""
# The one screen of the built arguments that clause C admits between the act and its check, by its name: its
# call, its return where it named nothing, the arguments it gave; then the check.
THE_SCREEN = "_the_object_the_person_named"
THE_SCREENS_CALL = f"named = {THE_SCREEN}(tool_name, arguments)"
THE_SCREENS_DECLINE = "named is None"
THE_SCREENS_GIVING = "arguments = named"
THE_CHECK = "refused = self._not_as_typed(tool_name, arguments)"
THE_CHECK_TAKES_THE_NOTES = """
    mark, local.read = getattr(local, "read", None), None
    moved, local.moved = getattr(local, "moved", None), None
    ambiguous, local.ambiguous = getattr(local, "ambiguous", None), None
"""
THE_GUARD = """
    if not isinstance(mark, tuple) or tool_name != "run_command":
        return None
"""
A_TYPED_COMMAND_WRITES_THE_THREE = """
    local.read = (readings, command, clause, typed is not None)
    local.moved = moved
    local.ambiguous = None
"""
THE_BUILD_REACHES = {"_typed_arguments", "_typed_command", "_typed_storage", "_turn_typed_text"}


def _as_written(text: str) -> list[str]:
    """The statements of `text` as the syntax tree writes them back."""
    made = ast.parse("def f():\n" + textwrap.indent(textwrap.dedent(text).strip("\n"), "    "))
    return [ast.unparse(statement) for statement in made.body[0].body]


def _own(function: ast.AST) -> list[str]:
    return [ast.unparse(statement) for statement in function.body]


def _stands_at(statements: list[str], run: list[str]) -> "int | None":
    """Where `run` stands in `statements` as one unbroken run, where it stands exactly once."""
    at = [i for i in range(len(statements) - len(run) + 1) if statements[i:i + len(run)] == run]
    return at[0] if len(at) == 1 else None


def _scopes(tree: ast.Module) -> dict:
    """Each function written at the top of the module or of one of its classes, by name (a property's setter is
    NAME.setter). What a function nests, a def or a lambda, is read as that function's."""
    found: dict = {}
    for owner in [tree, *(node for node in tree.body if isinstance(node, ast.ClassDef))]:
        for node in owner.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                setter = any(isinstance(d, ast.Attribute) and d.attr == "setter" for d in node.decorator_list)
                found.setdefault(node.name + (".setter" if setter else ""), []).append(node)
    return found


def _names_the_store(node: ast.AST) -> bool:
    return (isinstance(node, ast.Attribute) and node.attr in STORE_NAMES) \
        or (isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in STORE_NAMES)


def _given(target: ast.Attribute, parent: dict) -> str:
    """What an assignment gives the note it writes: None, a tuple, a dict or something else."""
    up, value = parent[target], None
    if isinstance(up, ast.Assign) and any(t is target for t in up.targets):
        value = up.value
    elif isinstance(up, ast.Tuple) and isinstance(parent[up], ast.Assign) \
            and isinstance(parent[up].value, ast.Tuple) and len(parent[up].value.elts) == len(up.elts):
        value = parent[up].value.elts[[e is target for e in up.elts].index(True)]
    if isinstance(value, ast.Constant) and value.value is None:
        return "None"
    return {ast.Tuple: "a tuple", ast.Dict: "a dict"}.get(type(value), "something else")


def _store_uses(function: ast.AST, parent: dict) -> tuple:
    """(the notes read, the notes written, (note, what it is given) for each write, the lines where the store is
    used in a form this census does not read) for one function."""

    def the_store(node: ast.AST) -> bool:
        """self._typed_storage(), or the accessors' own getattr(self, "_turn_typed", ...)."""
        if not isinstance(node, ast.Call):
            return False
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "_typed_storage":
            return isinstance(func.value, ast.Name) and func.value.id == "self" \
                and not node.args and not node.keywords
        return isinstance(func, ast.Name) and func.id == "getattr" and len(node.args) >= 2 \
            and isinstance(node.args[0], ast.Name) and node.args[0].id == "self" \
            and isinstance(node.args[1], ast.Constant) and node.args[1].value == "_turn_typed"

    bound = {node.targets[0].id for node in ast.walk(function)
             if isinstance(node, ast.Assign) and the_store(node.value)
             and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)}
    reads, writes, given, unread = set(), set(), [], []

    def used(node: ast.AST) -> None:
        up = parent[node]
        if isinstance(up, ast.Attribute) and up.value is node:
            if isinstance(up.ctx, ast.Load):
                reads.add(up.attr)
            else:
                writes.add(up.attr)
                given.append((up.attr, _given(up, parent)))
        elif isinstance(up, ast.Call) and isinstance(up.func, ast.Name) and up.func.id == "getattr" \
                and len(up.args) >= 2 and up.args[0] is node and not up.keywords \
                and isinstance(up.args[1], ast.Constant) and isinstance(up.args[1].value, str):
            reads.add(up.args[1].value)
        elif isinstance(up, ast.Assign) and up.value is node and len(up.targets) == 1 \
                and isinstance(up.targets[0], ast.Name):
            pass                                        # bound to a local name, whose uses are read here too
        elif isinstance(up, ast.Compare) and all(isinstance(op, (ast.Is, ast.IsNot)) for op in up.ops) \
                and all(isinstance(side, ast.Constant) and side.value is None
                        for side in (up.left, *up.comparators) if side is not node):
            pass                                        # asked only whether it is there
        else:
            unread.append(node.lineno)

    for node in ast.walk(function):
        if the_store(node) or (isinstance(node, ast.Name) and node.id in bound and isinstance(node.ctx, ast.Load)):
            used(node)
        elif _names_the_store(node):
            up = parent[node]
            if not (the_store(up) and (up.func is node or node in up.args)):
                unread.append(node.lineno)              # the store named another way than by the call that gives it
    return reads, writes, given, sorted(unread)


def _named(scopes: dict, parent: dict, name: str) -> list:
    """(function, how) wherever `name` is named: called on self, named another way, or written as a string."""
    out = []
    for scope, functions in scopes.items():
        for function in functions:
            for node in ast.walk(function):
                if isinstance(node, ast.Attribute) and node.attr == name:
                    up = parent[node]
                    called = isinstance(up, ast.Call) and up.func is node \
                        and isinstance(node.value, ast.Name) and node.value.id == "self"
                    out.append((scope, "called on self" if called else "named another way"))
                elif isinstance(node, ast.Constant) and node.value == name:
                    out.append((scope, "written as a string"))
    return sorted(out)


def _reached(scopes: dict, start: str) -> set:
    """Every function `start` can reach, read widely: each attribute of any expression, each plain name and each
    string that is the name of a function of the module, followed in turn (an attribute that is assigned reaches
    the setter of that name where there is one)."""
    seen, queue = {start}, [start]
    while queue:
        for function in scopes[queue.pop()]:
            for node in ast.walk(function):
                if isinstance(node, ast.Attribute):
                    name = node.attr
                    if not isinstance(node.ctx, ast.Load) and name + ".setter" in scopes:
                        name += ".setter"
                elif isinstance(node, ast.Name):
                    name = node.id
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    name = node.value
                else:
                    continue
                if name in scopes and name not in seen:
                    seen.add(name)
                    queue.append(name)
    return seen


def _one(scopes: dict, name: str) -> "ast.AST | None":
    functions = scopes.get(name, [])
    return functions[0] if len(functions) == 1 else None


def _violations(source: str) -> list[str]:
    """Every way `source`, the router's module, departs from the six clauses; none where it holds them."""
    tree = ast.parse(source)
    parent = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    scopes = _scopes(tree)
    found: list[str] = []

    # A: the census
    census: dict = {}
    given_read, given_by_the_setter, inside = set(), [], 0
    for scope, functions in scopes.items():
        for function in functions:
            inside += sum(_names_the_store(node) for node in ast.walk(function))
            if scope == "_typed_storage":
                if _own(function) != _as_written(THE_MAKER):
                    found.append("A the store's maker is not the four statements of a store kept per thread")
                continue
            reads, writes, given, unread = _store_uses(function, parent)
            if reads or writes:
                row = census.setdefault(scope, (set(), set()))
                row[0].update(reads)
                row[1].update(writes)
            given_read.update((scope, what) for note, what in given if note == "read")
            if scope == "_turn_typed_text.setter":
                given_by_the_setter += given
            found += [f"A {scope} uses the store in a form the census does not read (line {line})"
                      for line in unread]
    if inside != sum(_names_the_store(node) for node in ast.walk(tree)):
        found.append("A the store is named outside every function")
    census = {scope: (tuple(sorted(reads)), tuple(sorted(writes))) for scope, (reads, writes) in census.items()}
    for scope in sorted(set(census) | set(CENSUS)):
        if census.get(scope) != CENSUS.get(scope):
            found.append(f"A the census of {scope} is {census.get(scope)}, the table says {CENSUS.get(scope)}")
    if given_read != READ_IS_GIVEN:
        found.append(f"A the note `read` is given otherwise: {sorted(given_read ^ READ_IS_GIVEN)}")

    # B: one check, one caller
    named = _named(scopes, parent, "_not_as_typed")
    everywhere = sum((isinstance(node, ast.Attribute) and node.attr == "_not_as_typed")
                     or (isinstance(node, ast.Constant) and node.value == "_not_as_typed") for node in ast.walk(tree))
    if named != [("_execute_tool_for_intent", "called on self")] or everywhere != len(named):
        found.append(f"B the check is named {everywhere} times: {named}")

    # C: the act writes before its check reads, with the one screen of the built arguments between
    known = set(CENSUS) | {"_typed_storage", "_ladder_opening", "_keyword_stage_carries"}
    hand_over = _one(scopes, "_execute_tool_for_intent")
    act = _stands_at(_own(hand_over), _as_written(THE_ACT)) if hand_over is not None else None
    between = hand_over.body[act + 3:act + 7] if act is not None else []
    declines = len(between) == 4 and isinstance(between[1], ast.If) and not between[1].orelse \
        and ast.unparse(between[1].test) == THE_SCREENS_DECLINE \
        and ast.unparse(between[1].body[-1]) == _as_written("return None, None")[0] \
        and not any(_names_the_store(node) for node in ast.walk(between[1]))
    if not declines or [ast.unparse(between[i]) for i in (0, 2, 3)] != [
            THE_SCREENS_CALL, THE_SCREENS_GIVING, THE_CHECK]:
        found.append("C the hand-over does not set `read` to None, build, return where nothing was built, ask the "
                     "one screen by its name, return where it named nothing, take what it gave and ask its check, "
                     "in statements of its own with nothing between")
    screen = _one(scopes, THE_SCREEN)
    if screen is None:
        found.append(f"C the screen {THE_SCREEN} is not one function of the module")
    else:
        reads, writes, _, unread = _store_uses(screen, parent)
        named_store = sum(_names_the_store(node) for node in ast.walk(screen))
        reached = sorted(_reached(scopes, THE_SCREEN) & known)
        if reads or writes or unread or named_store or reached:
            found.append(f"C the screen {THE_SCREEN} touches the store: it reads {sorted(reads)}, writes "
                         f"{sorted(writes)}, names it {named_store} times and reaches {reached}")

    # D: the two other notes are used only beside a typed command's own note
    check = _one(scopes, "_not_as_typed")
    statements = _own(check) if check is not None else []
    taken = _stands_at(statements, _as_written(THE_CHECK_TAKES_THE_NOTES))
    guard = _stands_at(statements, _as_written(THE_GUARD))
    if taken is None or guard is None or guard < taken:
        found.append("D the check does not take the three notes and then stand its guard that `read` holds a tuple")
    else:
        early = [i for i, statement in enumerate(check.body) if i < guard and any(
            isinstance(node, ast.Name) and node.id in ("moved", "ambiguous") and isinstance(node.ctx, ast.Load)
            for node in ast.walk(statement))]
        bound = sorted(node.id for node in ast.walk(check) if isinstance(node, ast.Name)
                       and node.id in ("mark", "moved", "ambiguous") and not isinstance(node.ctx, ast.Load))
        if early or bound != ["ambiguous", "mark", "moved"]:
            found.append(f"D the check uses `moved` or `ambiguous` before its guard (its statements {early}), "
                         f"or binds a note's name again ({bound})")
    command = _one(scopes, "_typed_command")
    written = _stands_at(_own(command), _as_written(A_TYPED_COMMAND_WRITES_THE_THREE)) if command is not None else None
    if written is None or any(isinstance(node, ast.Return) and node.lineno < command.body[written + 2].lineno
                              for node in ast.walk(command)):
        found.append("D a typed command does not write the three notes together, in its own statements, before "
                     "it returns")

    # E: the build reaches no other function of the census (the census and its neighbours, `known`, as in C)
    reached =(_reached(scopes, "_extract_arguments") & known) if "_extract_arguments" in scopes else set()
    if reached != THE_BUILD_REACHES:
        found.append(f"E the build reaches {sorted(reached)}")

    # F: the next turn's opening finds none
    if sorted(n for n in given_by_the_setter if n[0] != "text") != [
            (note, "None") for note in ("act_plain_form", "ambiguous", "moved", "plain_form", "read", "refused", "withheld")]:
        found.append(f"F the setter of the turn's text does not set each of the three notes, the two plain forms and "
                     f"the records of what was withheld and refused to None, once: {sorted(given_by_the_setter)}")
    assigns = sorted(scope for scope, functions in scopes.items() for function in functions
                     for node in ast.walk(function)
                     if isinstance(node, ast.Attribute) and node.attr == "_turn_typed_text"
                     and not isinstance(node.ctx, ast.Load))
    opening = _one(scopes, "_ladder_opening")
    own = [s for s in (opening.body if opening is not None else [])
           if isinstance(s, ast.Assign) and [ast.unparse(t) for t in s.targets] == ["self._turn_typed_text"]]
    if assigns != ["_ladder_opening"] or len(own) != 1:
        found.append(f"F the turn's text is assigned by {assigns}, {len(own)} times in the opening's own statements")
    return found


def test_the_router_holds_the_six_clauses():
    found = _violations(SOURCE)
    assert found == [], "\n".join(found)


def _changed(old: str, new: str) -> str:
    assert SOURCE.count(old) == 1, (SOURCE.count(old), old)
    return SOURCE.replace(old, new)


THE_RESET = "        self._typed_storage().read = None\n"
THE_BUILD = "        arguments = self._extract_arguments(tool_name, user_input)\n"
THE_OPERANDS_OPENING = ("        operands, acts, nouns = self._TYPED_OPERANDS[tool_name]\n"
                        "        keys = acts + operands\n"
                        "        handed = tuple(arguments.get(key) for key in keys)\n")
THE_SEARCHS_CHECK = '        return query, self._operand_not_as_typed("web_search", {"query": query}, mark)\n'
THE_GUARD_AS_WRITTEN = ('        if not isinstance(mark, tuple) or tool_name != "run_command":\n'
                        '            return None\n')
THE_BUILDERS_OPENING = ('        self._referent_gap = ""\n        self._install_not_held = None\n'
                        '        request_text = user_input\n')
THE_SETTERS_THREE = "        local.read = None\n        local.moved = None\n        local.ambiguous = None\n"


def test_an_act_that_does_not_write_its_note_is_seen():
    found = _violations(_changed(THE_RESET + THE_BUILD, THE_BUILD))
    assert found == [
        "A the census of _execute_tool_for_intent is None, the table says ((), ('read',))",
        "A the note `read` is given otherwise: [('_execute_tool_for_intent', 'None')]",
        "C the hand-over does not set `read` to None, build, return where nothing was built, ask the one screen by "
        "its name, return where it named nothing, take what it gave and ask its check, in statements of its own "
        "with nothing between",
    ], found


def test_a_statement_between_the_acts_write_and_its_check_is_seen():
    found = _violations(_changed(THE_RESET + THE_BUILD, THE_RESET + THE_BUILD + "        self._note_the_build()\n"))
    assert [line[:1] for line in found] == ["C"], found


THE_SCREENS_CALL_AS_WRITTEN = "        named = _the_object_the_person_named(tool_name, arguments)\n"
THE_SCREENS_GIVING_AS_WRITTEN = "        arguments = named\n"
THE_SCREENS_OPENING = '    keys = [k for k in (_OBJECT_ARGUMENT.get(tool), "query") if k and k in out]\n'


def test_a_statement_between_the_screen_and_the_check_is_seen():
    found = _violations(_changed(THE_SCREENS_GIVING_AS_WRITTEN,
                                 THE_SCREENS_GIVING_AS_WRITTEN + "        self._note_the_build()\n"))
    assert [line[:1] for line in found] == ["C"], found


def test_a_screen_by_another_name_is_seen():
    found = _violations(_changed(THE_SCREENS_CALL_AS_WRITTEN,
                                 THE_SCREENS_CALL_AS_WRITTEN.replace(THE_SCREEN, "_the_arguments_as_read")))
    assert [line[:1] for line in found] == ["C"], found


def test_a_screen_that_reads_a_note_is_seen():
    found = _violations(_changed(THE_SCREENS_OPENING, THE_SCREENS_OPENING
                                 + '    seen = getattr(arguments.get("router"), "_turn_typed", None)\n'))
    assert [line[:1] for line in found] == ["A", "C"] and found[1] == (
        "C the screen _the_object_the_person_named touches the store: it reads [], writes [], names it 1 times "
        "and reaches []"), found


def test_a_screen_that_writes_a_note_is_seen():
    found = _violations(_changed(THE_SCREENS_OPENING, THE_SCREENS_OPENING
                                 + '    arguments["router"]._typed_storage().read = None\n'))
    assert [line[:1] for line in found] == ["A", "C"] and found[1] == (
        "C the screen _the_object_the_person_named touches the store: it reads [], writes [], names it 1 times "
        "and reaches ['_typed_storage']"), found


def test_a_screen_that_reaches_a_function_of_the_census_is_seen():
    found = _violations(_changed(THE_SCREENS_OPENING, THE_SCREENS_OPENING
                                 + "    reader = ConversationRouter._typed_command\n"))
    assert found == [
        "C the screen _the_object_the_person_named touches the store: it reads [], writes [], names it 0 times "
        "and reaches ['_turn_typed_text', '_typed_command', '_typed_storage']"], found


def test_a_second_reader_of_a_note_is_seen():
    found = _violations(_changed(THE_OPERANDS_OPENING, THE_OPERANDS_OPENING
                                 + '        stale = getattr(self._typed_storage(), "moved", None)\n'))
    assert found == ["A the census of _operand_not_as_typed is (('moved',), ()), the table says None"], found


def test_the_store_handed_on_is_seen():
    found = _violations(_changed(THE_OPERANDS_OPENING, THE_OPERANDS_OPENING
                                 + "        self._note(self._typed_storage())\n"))
    assert len(found) == 1 and found[0].startswith(
        "A _operand_not_as_typed uses the store in a form the census does not read (line "), found


def test_a_second_caller_of_the_check_is_seen():
    found = _violations(_changed(
        THE_SEARCHS_CHECK, '        return query, self._not_as_typed("web_search", {"query": query})\n'))
    assert found == ["B the check is named 2 times: [('_execute_tool_for_intent', 'called on self'), "
                     "('_typed_search', 'called on self')]"], found


def test_a_guard_that_no_longer_asks_for_a_tuple_is_seen():
    found = _violations(_changed(THE_GUARD_AS_WRITTEN,
                                 '        if tool_name != "run_command":\n            return None\n'))
    assert found == ["D the check does not take the three notes and then stand its guard that `read` holds a "
                     "tuple"], found


def test_a_note_used_before_the_guard_is_seen():
    found = _violations(_changed(THE_GUARD_AS_WRITTEN, "        if moved is not None:\n            return None\n"
                                 + THE_GUARD_AS_WRITTEN))
    assert found == ["D the check uses `moved` or `ambiguous` before its guard (its statements [6]), "
                     "or binds a note's name again (['ambiguous', 'mark', 'moved'])"], found


def test_a_typed_command_that_writes_one_of_the_three_only_sometimes_is_seen():
    found = _violations(_changed("        local.moved = moved\n",
                                 "        if moved is not None:\n            local.moved = moved\n"))
    assert found == ["D a typed command does not write the three notes together, in its own statements, before "
                     "it returns"], found


def test_a_build_that_reaches_another_function_of_the_census_is_seen():
    found = _violations(_changed(THE_BUILDERS_OPENING, THE_BUILDERS_OPENING
                                 + "        self._keyword_stage_carries(user_input)\n"))
    assert found == ["E the build reaches ['_keyword_stage_carries', '_turn_typed_text', '_typed_arguments', "
                     "'_typed_command', '_typed_storage']"], found


def test_an_opening_that_leaves_one_of_the_three_notes_is_seen():
    found = _violations(_changed(THE_SETTERS_THREE, "        local.read = None\n        local.ambiguous = None\n"))
    assert found == [
        "A the census of _turn_typed_text.setter is ((), ('act_plain_form', 'ambiguous', 'plain_form', 'read', 'refused', 'text', 'withheld')), the table says ((), ('act_plain_form', 'ambiguous', 'moved', 'plain_form', 'read', 'refused', 'text', 'withheld'))",
        "F the setter of the turn's text does not set each of the three notes, the two plain forms and the records of what was withheld and refused to None, once: [('act_plain_form', 'None'), ('ambiguous', 'None'), ('plain_form', 'None'), ('read', 'None'), ('refused', 'None'), ('text', 'something else'), ('withheld', 'None')]",
    ], found


def test_an_opening_that_leaves_the_plain_form_of_a_request_to_act_is_seen():
    found = _violations(_changed("        local.plain_form = None\n        local.act_plain_form = None\n",
                                 "        local.plain_form = None\n"))
    assert found == [
        "A the census of _turn_typed_text.setter is ((), ('ambiguous', 'moved', 'plain_form', 'read', 'refused', 'text', 'withheld')), the table says ((), ('act_plain_form', 'ambiguous', 'moved', 'plain_form', 'read', 'refused', 'text', 'withheld'))",
        "F the setter of the turn's text does not set each of the three notes, the two plain forms and the records of what was withheld and refused to None, once: [('ambiguous', 'None'), ('moved', 'None'), ('plain_form', 'None'), ('read', 'None'), ('refused', 'None'), ('text', 'something else'), ('withheld', 'None')]",
    ], found


def _a_router_with_only_its_store() -> ConversationRouter:
    return object.__new__(ConversationRouter)


def test_run_the_check_hands_over_a_command_no_typed_reader_read_and_leaves_none_of_the_three_notes():
    """The store as a question asked as a reading leaves it where it reached a typed command's reader, after the
    act's own write of `read`: the two other notes stand, the check does not use them, and it leaves none."""
    router = _a_router_with_only_its_store()
    store = router._typed_storage()
    store.read, store.moved, store.ambiguous = None, "ls -la", ("ls a?", "ls a")
    assert router._not_as_typed("run_command", {"command": "uptime"}) is None
    assert (store.read, store.moved, store.ambiguous) == (None, None, None)


def test_run_the_openings_write_of_the_turns_text_leaves_none_of_the_three_notes():
    router = _a_router_with_only_its_store()
    store = router._typed_storage()
    store.read, store.moved, store.ambiguous = {"tool": "read_file"}, "ls -la", ("ls a?", "ls a")
    router._turn_typed_text = "what time is it"
    assert (store.text, store.read, store.moved, store.ambiguous) == ("what time is it", None, None, None)


def test_run_the_openings_write_of_the_turns_text_leaves_no_plain_form_of_an_earlier_turn():
    """The keyword stage notes a status ask's plain form for the typed re-read of its own turn. The next turn's
    opening leaves none: a clause of that turn is never read against the plain form of an earlier one."""
    router = _a_router_with_only_its_store()
    store = router._typed_storage()
    store.plain_form = "is nginx running"
    router._turn_typed_text = "is nginx running"
    assert (store.text, store.plain_form) == ("is nginx running", None)


def test_run_the_openings_write_of_the_turns_text_leaves_no_plain_form_of_an_earlier_request_to_act():
    """The keyword stage notes a request to act's plain form in the package rules' own words ("need git
    insatlled" as "install git") for the typed re-read of its own turn. The next turn's opening leaves none."""
    router = _a_router_with_only_its_store()
    store = router._typed_storage()
    store.act_plain_form = "install git"
    router._turn_typed_text = "install git"
    assert (store.text, store.act_plain_form) == ("install git", None)
