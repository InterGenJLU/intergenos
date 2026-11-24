# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The one reader both PID-1 tests read an initramfs /init with.

WHY THIS EXISTS. tests/test_fde_init_never_ends_pid_1.py and
tests/test_live_init_never_ends_pid_1.py each carried a copy of a line reader,
and each copy missed shapes of what its test says it catches. Fired by
mutating the shipped inits, the tests passed with an `exit` inside a top-level
one-line `if ...; then exit 1; fi`; with an `exit` in a function PID 1 calls
from its top level (the unlock init's restore_console); with a stop made after
`||` or in a case arm, which neither the call reader nor the count saw (the
unlock init's count was "at least five", not tied to its stop lines); and with
`continue 2` in the live init's refusal loop, which runs the steps again.
Read again by firing busybox sh, more commands end its script without the
word exit: a return outside every function, set -u at an unset expansion, an
eval that carries an exit, and a redirection that fails on a special built-in
(pid1_ends_without_exit). Read once more: a ${name?} or ${name:?} expansion of
a name not set, an arithmetic expansion that fails, a name made readonly and
then assigned or unset, and command eval or command exit end it too, and the
reader passed them: it dropped assignments from PID 1's commands, so an
expansion in one was never read, and it took `command` for the command run.
Read a fourth time, seven more forms end it, each a special built-in's own
error or an expansion error the reader had no rule for: export of a word that
is not a name, local outside every function, unset with an option it does not
take, break 0 or continue 0, shift with a word that is not a number, ${1:=word},
and a ${name:offset} whose arithmetic fails; and a command word in quotes was
not read at all. A list of the endings found so far is always one short, so
PID 1's own level is read against an allowlist (PID1_WORDS, PID1_OPERANDS,
PID1_EXPANSIONS): the words and expansion forms the shipped inits run there,
each fired through busybox sh as running on, and anything else is refused with
its call named. A word or form a shipped init gains fails its test at test time,
the call named, never at boot; it joins the allowlist once busybox sh is shown
to run on after it.

WHAT IT READS. A shell script written with column-0 function definitions, the
way both inits are. Continuation lines are joined first. A line is read with
its quoted text and its comment blanked out to the same length, so a word found
in it is run, not printed, and sits where it sits in the line; the words of a
command are read with its quoted text and escaped characters standing in them
(as NUL characters), so a quoted or escaped command word is a word the
allowlist refuses, never one the reader misses. A command starts
a line, or follows one of ; & | ( ) { } && || ;; -- past any leading reserved
word (if, then, else, elif, while, until, do, !), variable assignment and
`command`, which runs the word after it (command -v and -V only look a name
up). The assignments written there are read as a command of their own, its
word "=", so the expansions in them are read. A ${...} or $((...)) is part of
the word it sits in, and $((...)) runs in the shell that reads it; a command
inside ( ) or $( ) runs in a child process, so it is not PID 1's.
Text inside a here-document is read as lines like any other; neither init has
one in the code PID 1 itself runs.
"""

import re

FUNC_OPEN = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\(\) \{$")
FUNC_ONE_LINE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\(\) \{(.*)\}$")
_DEFINITION = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\(\)")
_OPERATOR = re.compile(r"\|\||&&|;;|[;&|(){}]")
_LEADING = {"!", "if", "then", "else", "elif", "while", "until", "do"}
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_QUOTED = "\0"  # what quoted text and an escaped character stand as in the words a command is read from


def split(text):
    """(functions, top) of the script: functions maps each name to its body
    lines, a one-line definition's body being its one line; top is the list of
    (line number, line) outside every body, comments and blanks left out."""
    functions, top, current = {}, [], None
    for number, line in enumerate(text.splitlines(), 1):
        if current is not None:
            if line == "}":
                current = None
            else:
                functions[current].append(line)
            continue
        m = FUNC_OPEN.match(line)
        if m:
            current = m.group(1)
            functions[current] = []
            continue
        m = FUNC_ONE_LINE.match(line)
        if m:
            functions[m.group(1)] = [m.group(2)]
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        top.append((number, line))
    assert current is None, f"the body of {current}() never closes"
    return functions, top


def joined(text):
    """The text with each continuation line joined to the line it continues."""
    return re.sub(r"\\\n[^\S\n]*", " ", text)


def masked(line, fill=" "):
    """The line with its quoted text, its escaped characters and its comment
    blanked, the same length: a position in it is a position in the line, and a
    word in it is a word the shell runs. Quoted text and escaped characters are
    blanked to `fill`, a space unless one is named (_segments names _QUOTED, so
    a quoted word stays a word); the comment always to spaces."""
    out, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c == "\\":
            out.append(fill * min(2, n - i))
            i += 2
            continue
        if c == "'":
            j = line.find("'", i + 1)
            j = n - 1 if j < 0 else j
            out.append(fill * (j - i + 1))
            i = j + 1
            continue
        if c == '"':
            j = i + 1
            while j < n and line[j] != '"':
                j += 2 if line[j] == "\\" else 1
            j = min(j, n - 1)
            out.append(fill * (j - i + 1))
            i = j + 1
            continue
        if c == "#" and (i == 0 or line[i - 1] in " \t;&|()"):
            out.append(" " * (n - i))
            break
        out.append(c)
        i += 1
    return "".join(out)


def _close(s, i, opening, closing):
    """The index just past the bracket that closes the one opened at s[i],
    nested ones counted; the line's end when none closes it."""
    depth = 0
    for j in range(i, len(s)):
        if s[j] == opening:
            depth += 1
        elif s[j] == closing:
            depth -= 1
            if depth == 0:
                return j + 1
    return len(s)


def _as_words(m):
    """The masked line with each ${...} and $((...)) made one run of x's, the
    same length: the expansion stays in the word it sits in, its braces and
    parentheses no operator."""
    out, i = [], 0
    while i < len(m):
        if m.startswith("${", i):
            j = _close(m, i + 1, "{", "}")
        elif m.startswith("$((", i):
            j = _close(m, i + 1, "(", ")")
        else:
            out.append(m[i])
            i += 1
            continue
        out.append("x" * (j - i))
        i = j
    return "".join(out)


def _segments(line):
    """The masked line and its commands' spans: [(depth, start, end)], depth
    being how many ( or $( the span sits inside."""
    m = _as_words(masked(line, _QUOTED))
    m = re.sub(r"[<>]&", "  ", m)  # 2>&1 is a redirection, not an operator
    m = _DEFINITION.sub(lambda d: " " * len(d.group(0)), m)  # name() defines
    spans, depth, pos = [], 0, 0
    for op in _OPERATOR.finditer(m):
        spans.append((depth, pos, op.start()))
        if op.group(0) == "(":
            depth += 1
        elif op.group(0) == ")":
            depth = max(0, depth - 1)  # a case pattern's ) closes nothing
        pos = op.end()
    spans.append((depth, pos, len(m)))
    return m, spans


def _command(m, start, end):
    """[(word, offset)] of what a span of the masked line runs: its assignments
    as the word "=" at the first of them, then the command, the first word past
    reserved words, assignments and a leading `command` that runs the word
    after it."""
    words = list(re.finditer(r"\S+", m[start:end]))
    found, k = [], 0
    while k < len(words):
        word = words[k].group(0)
        if word in _LEADING:
            k += 1
        elif _ASSIGNMENT.match(word):
            if not any(w == "=" for w, _ in found):
                found.append(("=", start + words[k].start()))
            k += 1
        else:
            break
    if k < len(words) and words[k].group(0) == "command":
        after = [w.group(0) for w in words[k + 1:]]
        if after and after[0] not in ("-v", "-V"):
            k += 1
            while k < len(words) and words[k].group(0) == "-p":
                k += 1
    if k < len(words):
        found.append((words[k].group(0), start + words[k].start()))
    return found


def _walk(lines, depth=None):
    """(word, call text) of every command in the lines, the call text running
    from the word to the end of its command, quotes and all (an assignment's
    word is "="); with depth=0, only the commands outside every ( ) and $( )."""
    for line in joined("\n".join(lines)).splitlines():
        m, spans = _segments(line)
        for d, start, end in spans:
            if depth is not None and d != depth:
                continue
            for word, offset in _command(m, start, end):
                yield word, line[offset:end].strip()


def commands(text, word):
    """The call text of every command in the text whose word is `word`."""
    return [call for w, call in _walk(text.splitlines()) if w == word]


def word_count(text, word):
    """How many times the word is written outside strings, comments and
    function definitions. A command reader that misses a shape of call shows
    as a count of calls that differs from this one."""
    n = 0
    for line in joined(text).splitlines():
        m = _DEFINITION.sub(lambda d: " " * len(d.group(0)), masked(line))
        n += len(re.findall(rf"(?<![\w-]){re.escape(word)}(?![\w-])", m))
    return n


def pid1_commands(text):
    """(where, word, call text) of every command PID 1's own process runs: the
    top level outside ( ) and $( ), and every function those commands call,
    followed through the functions they call in turn, each read once."""
    functions, top = split(text)
    found, seen = [], set()

    def read(where, lines):
        for word, call in _walk(lines, depth=0):
            found.append((where, word, call))
            if word in functions and word not in seen:
                seen.add(word)
                read(f"{word}()", functions[word])

    read("the top level", [line for _, line in top])
    return found


def pid1_runs(text, word):
    """(where, call text) of each command PID 1's own process runs with that
    word: `exit` ends PID 1, `exec` hands it to another program."""
    return [(where, call) for where, w, call in pid1_commands(text) if w == word]


# A `set` call that turns errexit on: -e among its single-letter options, or -o errexit.
ERREXIT = re.compile(r"^set\b.*\s(-[A-Za-z]*e[A-Za-z]*|-o\s+errexit)\b")

# A `set` call that turns nounset on: -u among its single-letter options, or -o nounset.
NOUNSET = re.compile(r"^set\b.*\s(-[A-Za-z]*u[A-Za-z]*|-o\s+nounset)\b")

# The special built-ins (POSIX 2.14): a redirection on one of them that fails
# ends a non-interactive shell, where the same failure on any other command, a
# compound one included, does not.
SPECIAL_BUILTINS = frozenset({"break", ":", "continue", ".", "eval", "exec", "exit",
                              "export", "readonly", "return", "set", "shift", "times",
                              "trap", "unset"})


# A parameter expansion that ends the script when the name is not set (with
# the colon, also when it is empty): ${name?word} and ${name:?word}.
PARAM_ERROR = re.compile(r"\$\{(?:[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[@*#?$!-]):?\?")


def expanded(call):
    """The call text as the shell that runs it expands it, the same length:
    single-quoted text, escaped characters and the comment blanked to spaces,
    double-quoted text kept (the shell expands $ inside it), and each command
    substitution, $( ) or ` `, blanked too, since it runs in a child."""
    out, i, n, quoted = [], 0, len(call), False
    while i < n:
        c = call[i]
        j = None
        if c == "\\":
            j = min(n, i + 2)
        elif c == "'" and not quoted:
            j = call.find("'", i + 1)
            j = n if j < 0 else j + 1
        elif c == "#" and not quoted and (i == 0 or call[i - 1] in " \t;&|()"):
            j = n
        elif c == "`":
            j = call.find("`", i + 1)
            j = n if j < 0 else j + 1
        elif call.startswith("$(", i) and not call.startswith("$((", i):
            j = _close(call, i + 1, "(", ")")
        if j is not None:
            out.append(" " * (j - i))
            i = j
            continue
        if c == '"':
            quoted = not quoted
        out.append(c)
        i += 1
    return "".join(out)


# THE ALLOWLIST. The words PID 1's own process runs in the shipped inits
# (installer/init/init.sh and installer/init/fde-init.sh, read with this
# reader), each fired through busybox sh 1.37.0 as running on after it, its own
# failure included where it can fail. Anything else PID 1 runs is refused with
# its call named, whether busybox would end there or not. command and return
# are here for the cases the suites write: a lookup, and a return in a function
# PID 1 calls.
PID1_WORDS = frozenset({
    "=",                         # an assignment: its expansions are read against PID1_EXPANSIONS
    ":", "[", "echo", "read", "rm", "sleep", "true",
    "break",                     # bare (PID1_OPERANDS): break 0 ends the script
    "done", "fi",                # the reserved words that close a loop and an if
    "/bin/sh",                   # a shell started as a child
    "exec",                      # the switch to the root, the one exec the exec tests allow
    "info", "restore_console",   # the inits' own functions, whose bodies are read as PID 1's
    "command",                   # -v or -V, a lookup (PID1_OPERANDS); command NAME is read as NAME
    "return",                    # with a number (PID1_OPERANDS), in a function; refused at the top level
})

# The operands a word in PID1_WORDS is run with where its own error ends the
# script (break 0, return x): the whole call, read with its quoted text standing
# in it, matches.
PID1_OPERANDS = {
    "break": re.compile(r"break"),
    "command": re.compile(r"command\s+-[vV](\s.*)?"),
    "return": re.compile(r"return(\s+[0-9]+)?"),
}

# The expansion forms PID 1's own process runs in the shipped inits, each fired
# through busybox sh as running on after it, named as expansions() names them;
# ${name:-word} is here for the case the suites write, and its word is read
# too. A $( ) or ` ` substitution is a child's text, which expanded() blanks;
# "$(" is the $ left where the reader splits a line at an unquoted $(.
PID1_EXPANSIONS = frozenset({"$name", "$?", "$*", "$(", "${name:-word}"})

_PARAMETER = r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[@*#?$!-]"
_BRACED_OPERATORS = (":-", ":=", ":?", ":+", "-", "=", "?", "+", "%%", "%", "##", "#", "//", "/", ":")


def expansions(own):
    """The expansion forms in a call's expanded() text, named as PID1_EXPANSIONS
    names them: $name, $N, $? and the other special parameters, ${name} and
    ${name<operator>word} with the operator written (${name:-word}, ${N:=word},
    ${name:word} for an offset), ${#name}, $((...)), $[...], "$(" for the $ left
    where the reader split the line at an unquoted $(, and "$" for a $ no form
    is read in; the word of a ${...} is read for its own forms too."""
    found, i, n = [], 0, len(own)
    while i < n:
        if own[i] != "$":
            i += 1
            continue
        after = own[i + 1:]
        if after.startswith("(("):
            found.append("$((...))")
            i = _close(own, i + 1, "(", ")")
        elif after.startswith("{"):
            j = _close(own, i + 1, "{", "}")
            body = own[i + 2:j - 1]
            m = re.match(_PARAMETER, body)
            if re.fullmatch(rf"#(?:{_PARAMETER})", body):
                found.append("${#name}")
            elif not m:
                found.append("${...}")
            else:
                parameter, rest = m.group(0), body[m.end():]
                kind = ("name" if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", parameter)
                        else "N" if parameter.isdigit() else parameter)
                op = next((o for o in _BRACED_OPERATORS if rest.startswith(o)), None)
                if not rest:
                    found.append("${%s}" % kind)
                elif op is None:
                    found.append("${%s...}" % kind)
                else:
                    found.append("${%s%sword}" % (kind, op))
                    found.extend(expansions(rest[len(op):]))
            i = j
        elif after.startswith("["):
            found.append("$[...]")
            i += 2
        elif not after:
            found.append("$(")
            i += 1
        elif after[0] in "@*#?$!-":
            found.append("$" + after[0])
            i += 2
        elif after[0].isdigit():
            found.append("$N")
            i += 2
        elif re.match(r"[A-Za-z_]", after):
            found.append("$name")
            i += 1 + re.match(r"[A-Za-z_][A-Za-z0-9_]*", after).end()
        else:
            found.append("$")
            i += 1
    return found


def pid1_ends_without_exit(text):
    """(where, call text, why) of every command PID 1's own process runs that
    can end busybox sh's script, and so PID 1, without the word exit: a return
    outside every function; set -u or -o nounset, at the first unset
    expansion; eval and trap, whose text runs as commands this reader does not
    read (eval 'exit 3' ends the script); . and source, which run another
    file's commands in PID 1; a redirection on a special built-in; readonly,
    after which an assignment or unset of the name ends the script; and a
    ${name?} or ${name:?} expansion or an arithmetic expansion, in a command or
    in an assignment, which ends it when the name is not set or the arithmetic
    fails (a division by zero, a word that is not a number). Read through
    `command`, a command is refused as it would be without it, though busybox
    sh runs on after `command :` whose redirection fails: the reader refuses
    more than busybox ends, never less. Beyond those, PID 1's own level is read
    against the allowlist: a command whose word is not in PID1_WORDS, a word of
    PID1_OPERANDS run with other operands, and an expansion form not in
    PID1_EXPANSIONS are refused, each with its call named."""
    found = []
    for where, word, call in pid1_commands(text):
        if word == "return" and where == "the top level":
            found.append((where, call, "a return outside every function ends the script"))
        if word == "set" and NOUNSET.match(call):
            found.append((where, call, "set -u ends the script at the first unset expansion"))
        if word in ("eval", "trap"):
            found.append((where, call, f"{word} runs text this reader does not read as commands"))
        if word in (".", "source"):
            found.append((where, call, f"{word} runs another file's commands in PID 1"))
        if word in SPECIAL_BUILTINS and re.search(r"[<>]", masked(call)[len(word):]):
            found.append((where, call,
                          "a redirection on a special built-in that fails ends the script"))
        if word == "readonly":
            found.append((where, call,
                          "readonly makes a later assignment or unset of the name end the script"))
        own = expanded(call)
        if PARAM_ERROR.search(own):
            found.append((where, call,
                          "a ${name?} or ${name:?} expansion ends the script when the name is not set"))
        if "$((" in own:
            found.append((where, call, "an arithmetic expansion that fails ends the script"))
        if word not in PID1_WORDS:
            found.append((where, call, "PID 1 runs no such command today: its word is not in PID1_WORDS"))
        elif word in PID1_OPERANDS and not PID1_OPERANDS[word].fullmatch(masked(call, _QUOTED).strip()):
            found.append((where, call,
                          f"PID 1 runs {word} only as PID1_OPERANDS allows ({PID1_OPERANDS[word].pattern})"))
        for form in sorted(set(expansions(own)) - PID1_EXPANSIONS):
            found.append((where, call, f"PID 1 runs no {form} expansion today: it is not in PID1_EXPANSIONS"))
    return found


def stops_that_do_not_say_what_exit_does(text, name="stop_with"):
    """Every stop that does not say what typing exit does, and a line naming
    the gap when the calls read differ in number from the stops written."""
    calls = commands(text, name)
    written = word_count(text, name)
    found = [call for call in calls if "type exit" not in call and "Typing exit" not in call]
    if not calls or len(calls) != written:
        found.append(f"{len(calls)} {name} calls read where the script writes {written}")
    return found
