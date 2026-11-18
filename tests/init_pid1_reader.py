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
(pid1_ends_without_exit).

WHAT IT READS. A shell script written with column-0 function definitions, the
way both inits are. Continuation lines are joined first. A line is read with
its quoted text and its comment blanked out to the same length, so a word found
in it is run, not printed, and sits where it sits in the line. A command starts
a line, or follows one of ; & | ( ) { } && || ;; -- past any leading reserved
word (if, then, else, elif, while, until, do, !) and variable assignment. A
command inside ( ) or $( ) runs in a child process, so it is not PID 1's.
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


def masked(line):
    """The line with its quoted text, its escaped characters and its comment
    blanked to spaces, the same length: a position in it is a position in the
    line, and a word in it is a word the shell runs."""
    out, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c == "\\":
            out.append(" " * min(2, n - i))
            i += 2
            continue
        if c == "'":
            j = line.find("'", i + 1)
            j = n - 1 if j < 0 else j
            out.append(" " * (j - i + 1))
            i = j + 1
            continue
        if c == '"':
            j = i + 1
            while j < n and line[j] != '"':
                j += 2 if line[j] == "\\" else 1
            j = min(j, n - 1)
            out.append(" " * (j - i + 1))
            i = j + 1
            continue
        if c == "#" and (i == 0 or line[i - 1] in " \t;&|()"):
            out.append(" " * (n - i))
            break
        out.append(c)
        i += 1
    return "".join(out)


def _segments(line):
    """The masked line and its commands' spans: [(depth, start, end)], depth
    being how many ( or $( the span sits inside."""
    m = masked(line)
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
    """(word, offset) of the command run in a span of the masked line, or
    None: the first word past reserved words and variable assignments."""
    for w in re.finditer(r"\S+", m[start:end]):
        word = w.group(0)
        if word in _LEADING or _ASSIGNMENT.match(word):
            continue
        return word, start + w.start()
    return None


def _walk(lines, depth=None):
    """(word, call text) of every command in the lines, the call text running
    from the word to the end of its command, quotes and all; with depth=0,
    only the commands outside every ( ) and $( )."""
    for line in joined("\n".join(lines)).splitlines():
        m, spans = _segments(line)
        for d, start, end in spans:
            if depth is not None and d != depth:
                continue
            c = _command(m, start, end)
            if c:
                yield c[0], line[c[1]:end].strip()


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


def pid1_ends_without_exit(text):
    """(where, call text, why) of every command PID 1's own process runs that
    can end busybox sh's script, and so PID 1, without the word exit: a return
    outside every function; set -u or -o nounset, at the first unset
    expansion; eval and trap, whose text runs as commands this reader does not
    read (eval 'exit 3' ends the script); . and source, which run another
    file's commands in PID 1; and a redirection on a special built-in."""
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
