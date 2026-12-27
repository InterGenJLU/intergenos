# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Read a request's outer frame once, retaining its object for the carrier.

Only complete, affirmative frames are rewritten. Tool selection, argument
validation and consent remain the consumers' decisions. Quoted content and
unrecognised suffixes are retained rather than treated as framing.
"""
from __future__ import annotations

from dataclasses import dataclass
import re


_PATH = r'''(?:"/[^"\n]+"|'/[^'\n]+'|/[^\s"']+)'''
# A quoted home-relative file is one literal operand. Retain the home
# reader's exclusions for hidden components, traversal and patterns.
_HOME_FILE = r'''(?:"~/(?!\.)(?:(?!/\.)[^"\r\n*?])+"|'~/(?!\.)(?:(?!/\.)[^'\r\n*?])+')'''
_CLOSING = r"(?:[\s,]+(?:for me|please|thanks|thank you))*\s*[.!?]*"
READ_FILE_REQUEST = (
    r"^(?:(?:show|read|cat|display|print|view)\s+(?:me\s+)?"
    r"(?:the\s+)?(?:file\s+|contents?\s+(?:of\s+)?)?"
    r"|what(?:'s| is) in\s+)(?P<path>" + _PATH + "|" + _HOME_FILE
    + r"(?=" + _CLOSING + r"$))" + _CLOSING)
_READ_FILE = re.compile(READ_FILE_REQUEST, re.IGNORECASE)
_PATH_WORD = re.compile(r"(?:^|(?<=[\s(\[]))(?P<path>" + _PATH + r")")
_LEAD = re.compile(
    r"^(?:(?:i(?:['’]d| would) like|i want|i need) you to\s+"
    r"|(?:can|could|would|will) you\s+|please[,\s]+|kindly[,\s]+)",
    re.IGNORECASE)
_COURTESY = re.compile(
    r"(?:[\s,]+(?:for me|please|thanks|thank you))+[.!?]*$", re.IGNORECASE)


# THE NAME AFTER ITS KIND. "run the command uname -r", "install the package htop",
# "restart the service cups" and "open the app calculator" say in a noun what the
# words after it are: the request is the one without the noun ("run uname -r"),
# which every reader knows. Read with the noun in it, one reader took "the" for the
# start of a description and another took the noun for the name, so the assistant
# asked which command was meant, or said that it could not find in the request the
# very words that stood there. Each noun is read after the verbs that act on its
# kind, and only where a name follows it.
_KINDS = (
    (r"run|execute", r"(?:(?:shell|terminal|bash)\s+)?command|program|app|application"),
    (r"install|remove|uninstall|update|upgrade", r"package|program|app|application"),
    (r"start|stop|restart|enable|disable", r"service"),
    (r"open|launch", r"program|app|application"))
_KIND_AND_NAME = tuple(re.compile(
    r"^(?P<verb>" + verbs + r")\s+(?:(?P<one>an?)\s+|(?:the|this|that)\s+)?(?:following\s+)?"
    r"(?:" + nouns + r")(?P<called>\s+(?:called|named))?(?:\s*(?P<label>:)\s*|\s+)(?P<name>\S[\s\S]*)$",
    re.IGNORECASE) for verbs, nouns in _KINDS)
# A command after its verb alone: "run `uname -r`", "Run uname -r."
_RUN_AND_COMMAND = re.compile(r"^(?P<verb>run|execute)\s+(?P<name>\S[\s\S]*)$", re.IGNORECASE)
# Any other name in the quotes a phone or a word processor writes: "restart “cups”".
_NAME_IN_CURLY_QUOTES = re.compile(
    r"^(?P<verb>" + "|".join(verbs for verbs, _nouns in _KINDS[1:]) + r")\s+(?P<name>[“‘][\s\S]*)$",
    re.IGNORECASE)
# The word a request to run opens with, that greets or takes up what was said
# ("hey, could you run ...", "great, now run ..."): never a yes, a no or a condition.
_OPENING = (
    r"(?:(?:hey|hi|hello)(?:\s+there)?|ok(?:ay)?|great|perfect|nice|cool|good|thanks|"
    r"thank\s+you|all\s*right|oh|ah|well|so|now|then|also|and|just|go\s+ahead\s+and)\b[\s,.!]*")
_OPENING_WORD = re.compile(r"^(?:" + _OPENING + r")+", re.IGNORECASE)
# THE WORDS IN FRONT OF A REQUEST that are no part of it, for a reader to put in
# front of its own first word: what it opens with and its courtesy, in any order
# ("oh, and", "also, could you please"). Eight at most: without a bound a long run
# of such words is read again from each of them.
WORDS_IN_FRONT = (
    r"(?:" + _OPENING + r"|(?:btw|by\s+the\s+way|pls|plz)\b[\s,.!]*|" + _LEAD.pattern.lstrip("^") + r"){0,8}")
_OPENING_WORDS = re.compile(r"(?:" + _OPENING + r"){0,8}", re.IGNORECASE)
# WHAT STANDS AROUND A COMMAND IS NOT PART OF IT, and is taken off once, here:
# - the words before its colon that only say that it follows ("run this: ...",
#   "run the following command: ..."), with a courtesy anywhere among them ("run
#   this for me, please: ..."). Words that say more ("only if I say so", "for my
#   brother", "as root") are no label, and the request stays as typed;
# - one pair of quotes around the whole of it (_QUOTED_NAME). A quote around one
#   argument is the command's own and stays;
# - the clause that asks to be shown what it printed ("and show me the output",
#   "and tell me what it says"). It belongs to the same request: a command's
#   result is always shown, so it is never a second thing to do.
_LABEL = tuple(re.compile(
    r"(?P<verb>" + verbs + r")(?:\s+(?:(?:this|that)(?:\s+(?:following|next))?(?:\s+(?:" + nouns + r"|one))?"
    r"|(?:(?:the|an?)\s+)?(?:(?:following|next)(?:\s+(?:" + nouns + r"|one))?|" + nouns + r")))"
    + ("?" if verbs == "run|execute" else ""), re.IGNORECASE) for verbs, nouns in _KINDS)
_ASIDE = re.compile(
    r"(?:^|[\s,]+)(?:for\s+(?:me|us)|please|kindly|thanks(?:\s+a\s+lot)?|thank\s+you(?:\s+(?:very|so)\s+much)?"
    r"|if\s+(?:you\s+(?:can|could|would|will|please|(?:do|would)(?:n['’]t|\s+not)\s+mind)"
    r"|(?:it['’]s\s+|it\s+is\s+)?possible)"
    r"|when(?:ever)?\s+you\s+(?:can|could|(?:get|have)\s+(?:an?|the)\s+(?:chance|moment|minute|second|sec))"
    r"|(?:right\s+)?now|right\s+away|real\s+quick|quickly|again|below|here|as\s+follows)"
    r"(?=[\s,]|$)", re.IGNORECASE)
_THE_COMMAND = r"(?:it|this|that|(?:the|this|that)\s+command)"
_ITS_RESULT = (
    r"(?:(?:all\s+(?:of\s+)?)?(?:the|its|that|this)\s+(?:(?:full|whole|entire|complete|exact|raw|actual|final|"
    r"command(?:['’]s)?)\s+)*(?:output|results?|response|outcome|answer)(?:\s+(?:of|from)\s+" + _THE_COMMAND + r")?"
    r"|what(?:ever)?\s+" + _THE_COMMAND + r"\s+(?:says?|said|prints?|printed|shows?|showed|returns?|returned|gives?|"
    r"gave|outputs?|reports?|reported)(?:\s+(?:me|us|you))?(?:\s+(?:back|out))?"
    r"|what(?:ever)?\s+(?:you\s+(?:get|got|see|saw|find|found)|comes?|came|happens?|happened)(?:\s+(?:back|out|up))?"
    r"|what(?:['’]s|\s+is|\s+was)\s+(?:printed|returned|shown)"
    r"|(?:if|whether)\s+" + _THE_COMMAND + r"\s+(?:works?|worked|succeeds?|succeeded|fails?|failed|runs?|ran|went)"
    r"(?:\s+(?:ok(?:ay)?|fine|well|through))?"
    r"|how\s+" + _THE_COMMAND + r"\s+(?:goes|went|did)"
    r"|when\s+(?:" + _THE_COMMAND + r"(?:['’]s|\s+is|\s+has)\s+)?(?:done|finished|completed?|ended))")
_RESULT_REQUEST = (
    r"(?:(?:please|just|kindly)\s+)*(?:(?:(?:show|tell|give|send|print|display|report|paste|read|return|share|post|"
    r"include|see|check)(?:\s+(?:me|us))?(?:\s+back)?|let\s+(?:me|us)\s+(?:see|know|have|read)"
    r"|(?:I|we)\s+can\s+(?:see|read|check|have)|I(?:['’]d|\s+would)\s+like(?:\s+to\s+(?:see|know|read))?"
    r"|I\s+(?:want|need)(?:\s+to\s+(?:see|know|read))?)\s+" + _ITS_RESULT
    + r"|(?:show|tell)\s+(?:me|us)|let\s+(?:me|us)\s+(?:see|know)|report\s+back"
    r"|(?:show|send|give|read|paste)\s+(?:it|that)\s+(?:to\s+(?:me|us)|back(?:\s+to\s+(?:me|us))?|here|out)"
    r"|what\s+(?:does|did|do)\s+(?:" + _THE_COMMAND + r"|you)\s+(?:say|print|show|return|give|output|report|get|see)"
    r"(?:\s+(?:me|us|you))?(?:\s+back)?|what(?:['’]s|\s+is|\s+was)\s+(?:the|its)\s+(?:output|results?|response|"
    r"outcome|answer)|did\s+" + _THE_COMMAND + r"\s+(?:work|succeed|fail))"
    r"(?:[\s,]+(?:here|below|please|for\s+(?:me|us)|(?:to|with)\s+(?:me|us)|thanks|thank\s+you|too|as\s+well|also|now|"
    r"after(?:wards?|\s+that)|in\s+full|in\s+(?:the|this|our)\s+(?:chat|conversation)"
    r"|when\s+(?:it['’]s|it\s+is|you['’]re|you\s+are)\s+(?:done|finished)))*\s*[.!?]*\s*$")
_RESULT_ALONE = re.compile(r"(?:(?:and|then|also)\s+)*" + _RESULT_REQUEST, re.IGNORECASE)
# Before it stands a joining word, a comma or the stop of a sentence, never the "."
# that names a folder ("run du -sh . and show me the output").
_RESULT_CLAUSE = re.compile(
    r"(?:(?:\s*[,;\n]\s*|(?<=[^\s./~])[.!]+\s+)(?:(?:and|then|also|so)\s+)*"
    r"|\s+(?:(?:and|then|also|so(?:\s+that)?|&)\s+)+)" + _RESULT_REQUEST, re.IGNORECASE)
# A request to run a command, never something only described ("run a web search",
# "run the tests"), which another reader takes with all its words.
_ASKS_TO_RUN = re.compile(
    r"(?:" + _OPENING + r"|" + _LEAD.pattern.lstrip("^") + r")*(?:run|execute)\b(?!\s+(?:an?|the|my|your|our|"
    r"some|any|all|every|each)\s+(?!(?:[\w-]+\s+){0,3}?(?:commands?|one|following|next|program|app|application)\b))",
    re.IGNORECASE)
# Words that stand after a kind noun and name nothing: what leads a clause or a
# phrase about it ("the command that shows ...", "the command as root"), what says
# when or how ("again", "now"), and the rest of a longer noun ("command line",
# "package manager", "app store").
_NAMES_NOTHING = frozenset("""
    that which whom whose what where when whenever while if unless until till once because
    since although though so as than like i you we they them he she it this these those the a an
    my your our his her its their some any all each every both one ones same
    to for from in into inside on onto at by of off with without via using through over
    under after before during about against near
    and or but nor not never is are was were be been being has have had does do did can
    could will would should must may might
    now again please first then too also instead here there already anyway above below
    later today tonight tomorrow soon just only manually automatically directly immediately
    quickly safely twice as-is
    containing providing including given shown suggested mentioned listed written described needed required provided
    recommended used posted pasted copied
    line lines prompt history palette output manager managers management list lists group
    groups index database cache metadata details repository repositories menu launcher drawer
    grid store center centre folder window
    """.split())
# One pair of quotes, or a block of one line, from the first character of a name on.
_QUOTED_NAME = re.compile(
    r"^(?:```\s*(?:(?:(?:ba|z)?sh|shell|console|terminal|text)\s+(?![-./~]|\S+\.sh\b))?(?P<block>[^`\n]+?)\s*```"
    r"|(?P<mark>[`\"'])(?P<name>(?:(?!(?P=mark))[^\n])+)(?P=mark)"
    r"|“(?P<double>[^“”\n]+)”|‘(?P<single>[^‘\n]+?)’)"
    r"(?P<rest>\s*[.!?]*\s*|[\s,]+(?:(?:for (?:me|us)|please|thanks|thank you|right now|now|again)\b"
    r"|(?:and|then)\b(?!\s*[`\"'“‘]))[\s\S]*)$", re.IGNORECASE)
# What may stand after such a pair and adds nothing to the name in it.
_ADDS_NOTHING = re.compile(
    r"(?:[\s,]+(?:for (?:me|us)|please|thanks|thank you|right now|now|again))*\s*(?P<stop>[.!?]*)\s*",
    re.IGNORECASE)
# A quoted path with a blank in it is one word, and stays quoted: without its quotes
# another program would be run ("/opt/my tools/report.sh"). A program's folder, an
# option or a second path in it shows a command with its words ("/usr/bin/ls /etc").
_PATH_WITH_A_BLANK = re.compile(
    r"(?!(?:/usr(?:/local)?)?/s?bin/[\w.+-]+\s)(?:~|\.{1,2})?/(?!.*\s(?:[-/~\"']|\.{1,2}/)).*\s")
# One quoted word, then arguments by their look: '"uname" -r'.
_QUOTED_PROGRAM = re.compile(r"""(?P<mark>["'])[^"'\n]+(?P=mark)\s+[-/~."'$]""")
# Words of _NAMES_NOTHING that are programs too, where no noun stands before them.
_A_WORD_AND_A_PROGRAM = re.compile(
    r"(?:which\s+(?!(?:one|command|program|package|service|app)\b)[\w.+-]+|who(?:\s+-\w+)?)\s*[.!]*$", re.IGNORECASE)
# The full stop of the sentence a name closes, never the name of a folder ("ls ."
# and "ls /etc/.." keep theirs).
_SENTENCE_STOP = re.compile(r"(?<=[^\s./~])[.!]+$")


def named_after_its_kind(text: str, *, outright: bool = False) -> str:
    """The name ``text`` gives, the words after a kind noun, to the end of the
    request: without the one pair of quotes or backticks around it and the full
    stop of its sentence. "" when those words name nothing (_NAMES_NOTHING).
    ``outright`` reads the words after a colon or after "run" alone, where no
    noun is described: "run which python3" names a command, "the command which
    ..." does not."""
    name = text.strip()
    quoted = _QUOTED_NAME.match(name)
    if quoted:
        inside = next(filter(None, quoted.group("block", "name", "double", "single"))).strip()
        after = _ADDS_NOTHING.fullmatch(quoted["rest"])
        if after and not after["stop"] and not (quoted["block"] or quoted["mark"] == "`"):
            inside = _SENTENCE_STOP.sub("", inside)  # 'run "uname -r."'
        if _PATH_WITH_A_BLANK.match(inside):
            inside = f"'{inside}'" if '"' in inside else f'"{inside}"'
        return inside if after else (inside + quoted["rest"].rstrip(" .!?")).strip()
    first = re.match(r"(?:\.{0,2}/|~/)?\w[^\s,;:!?'’]*", name)
    if not (_QUOTED_PROGRAM.match(name) or outright and _A_WORD_AND_A_PROGRAM.match(name)) and (
            first is None or first[0].rstrip(".").lower() in _NAMES_NOTHING):
        return ""
    return _SENTENCE_STOP.sub("", name)


def _after_its_label(body: str, wrapped: bool) -> "RequestFrame | None":
    """The request whose name stands after a colon, without the label before it
    ("run this for me, please: uname -r" → "run uname -r"); None when the words
    before the colon are no label, or those after it name nothing."""
    label, colon, name = body.partition(":")
    label = _RESULT_CLAUSE.sub("", label)
    words = re.sub(r"[\s,]+", " ", _ASIDE.sub(" ", label)).strip()
    led = _LEAD.match(words)
    words = words[led.end():] if led else words
    found = next(filter(None, (pattern.fullmatch(words) for pattern in _LABEL)), None)
    name = named_after_its_kind(name, outright=True) if found and colon else ""
    if not name:
        return None
    asked = label[re.search(r"\b" + found["verb"] + r"\b", label).start():] + body[body.index(":"):]
    return RequestFrame(f"{found['verb']} {name}", wrapped or bool(led), asked)


def _without_the_kind(body: str) -> str:
    """The request without the kind noun before the name it gives ("run the command
    uname -r" → "run uname -r"), or "" when no name stands after one."""
    for pattern in _KIND_AND_NAME:
        found = pattern.match(body)
        if found and not (found["one"] and not (found["label"] or found["called"])):
            name = named_after_its_kind(found["name"])
            return f"{found['verb']} {name}" if name else ""
    return ""


def _without_the_marks(body: str) -> str:
    """A request to run a command, without what a person writes around the command
    and is no part of it: the one pair of quotes or backticks ("run `uname -r`") and
    the full stop of the sentence ("Run uname -r."). "" when it has neither, or names
    no command ("Run it."). The command itself is handed on as it stands, so the
    guard reads the same command with the marks and without. Another name loses the
    curly quotes alone, which no reader of names knows."""
    found = _RUN_AND_COMMAND.match(body) or _NAME_IN_CURLY_QUOTES.match(body)
    name = named_after_its_kind(found["name"], outright=True) if found else ""
    # Blanks alone are no marks: an operand whose quote is still open keeps its own.
    return f"{found['verb']} {name}" if name and name != found["name"].strip() else ""


def asks_to_run(text: str) -> bool:
    """Whether ``text`` opens as a request to run a command, named or referred to."""
    return _ASKS_TO_RUN.match(text.strip()) is not None


def asks_only_for_the_result(clause: str) -> bool:
    """Whether a clause after a request to run asks for nothing but what the command
    prints ("show me the output"): it belongs to that request."""
    return _RESULT_ALONE.fullmatch(clause.strip()) is not None


def only_opens(clause: str) -> bool:
    """Whether a clause before a request only greets or takes up what was said
    ("Hey", "Great")."""
    return _OPENING_WORD.fullmatch(clause.strip()) is not None


def opening_ends(text: str, at: int) -> int:
    """Where the words end that only greet or take up what was said, read from
    ``at`` on; ``at`` where none stands there."""
    return _OPENING_WORDS.match(text, at).end()


def without_the_result_clause(body: str) -> str:
    """A request to run without the clause that asks to be shown the result. The
    words of a quoted operand are the command's own."""
    while asks_to_run(body) and (clause := _RESULT_CLAUSE.search(body)):
        before = body[:clause.start()]
        quotes = command_quote_spans(before + " ")
        if quotes and quotes[-1][1] > len(before):
            break  # inside an operand whose quote is still open
        body = before
    return body


def command_quote_spans(text: str, *, command: bool = False) -> list[tuple[int, int]]:
    """Literal quote spans after a typed-command introducer, including an
    unclosed operand through the end. ``command`` reads an already extracted
    command. Offsets refer to the original text; no shell parsing is performed.
    """
    start = 0
    if not command:
        leads = {match.start(): match.end() for match in re.finditer(
            r"(?:^|\s)(?:run|execute|shell|\$)\s+", text, re.IGNORECASE)}
        quote = None
        escaped = False
        for index, char in enumerate(text):
            if index in leads and quote is None and not escaped:
                start = leads[index]
                break
            if escaped:
                escaped = False
            elif char == "\\" and quote != "'":
                escaped = True
            elif quote is not None:
                if char == quote:
                    quote = None
            elif char in ("'", '"'):
                # Before a command, a contraction is prose, not shell syntax.
                if (char == "'" and index > 0 and index + 1 < len(text)
                        and text[index - 1].isalnum() and text[index + 1].isalnum()):
                    continue
                quote = char
        else:
            return []
    spans = []
    quote = None
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if escaped:
            escaped = False
        elif char == "\\" and quote != "'":
            escaped = True
        elif quote is not None:
            if char == quote:
                spans.append((opening, index + 1))
                quote = None
        elif char in ("'", '"'):
            quote, opening = char, index
    if quote is not None:
        spans.append((opening, len(text)))
    return spans


def command_frame_matches(pattern: re.Pattern, text: str):
    """Matches wholly outside a typed command's quoted operands."""
    spans = command_quote_spans(text)
    return (match for match in pattern.finditer(text)
            if not any(start < match.end() and end > match.start()
                       for start, end in spans))


def command_frame_sub(pattern: re.Pattern, replacement, text: str) -> str:
    """Rewrite request text only where the match is outside quoted operands."""
    parts, end = [], 0
    for match in command_frame_matches(pattern, text):
        parts.extend((text[end:match.start()],
                      replacement(match) if callable(replacement) else replacement))
        end = match.end()
    return ''.join(parts) + text[end:]


def strip_command_frame(text: str, chars: str | None = None, *, command: bool = False,
                        leading: bool = True) -> str:
    """Strip framing characters, retaining a trailing unclosed operand."""
    left = len(text) - len(text.lstrip(chars)) if leading else 0
    right = len(text.rstrip(chars))
    for start, end in command_quote_spans(text, command=command):
        if end > right:
            right = end
    return text[left:right]


@dataclass(frozen=True)
class RequestFrame:
    text: str
    concrete_action: bool = False
    #: The request as asked, its outer frame aside, where ``text`` also leaves out
    #: the noun before a name or the marks around a command, or where a request to
    #: run lost the clause that asks for its result; else "". The clauses of
    #: a compound request are cut from it: each is looked for again in the turn's
    #: text as typed, which holds those words.
    asked: str = ""


def read_file_path(text: str) -> str | None:
    """Read exactly the path claimed by the file keyword grammar."""
    match = _READ_FILE.match(text.strip())
    if match is None:
        return None
    path = match['path']
    if path[0] in "\"'" and path[-1] == path[0]:
        return path[1:-1]
    path = path.rstrip(",;:!?\"')]")
    while path.endswith('.') and not re.search(r'(?:^|/)\.+$', path):
        path = path[:-1]
    return path


def path_named(text: str) -> str:
    """Read a quoted or unquoted path using the file grammar's own tokens."""
    match = _PATH_WORD.search(text)
    return (read_file_path('read ' + match['path']) or '') if match else ''


def _outer_frame(text: str) -> tuple[str, bool]:
    body = strip_command_frame(text)
    wrapped = False
    while lead := _LEAD.match(body):
        body = body[lead.end():].lstrip()
        wrapped = True
    # Writing and shell arguments can end in literal punctuation. A question
    # mark belongs to an outer question only when that frame was present.
    if wrapped:
        body = command_frame_sub(_COURTESY, '', body)
        if not re.match(r'^(?:write|save|create|overwrite|append|put|store)\b',
                        body, re.IGNORECASE):
            body = strip_command_frame(strip_command_frame(body, '!?', leading=False))
            if not re.search(r'(?:^|/)\.+$', body):
                body = strip_command_frame(strip_command_frame(body, '.', leading=False))
    return body, wrapped


def request_phrase(text: str) -> str:
    """Remove courtesy while retaining the task given to the summarizer."""
    return _outer_frame(text)[0]


def read_request_frame(text: str) -> RequestFrame:
    """Return a bounded request in the grammar its carrier already reads."""
    typed, wrapped = _outer_frame(text)
    body = without_the_result_clause(typed)

    # A name after its kind noun is a concrete object, though the noun is also
    # the one of a question about ability ("could you run a command?").
    labelled = _after_its_label(body, wrapped)
    if labelled:
        return labelled
    plain = _without_the_kind(body)
    if plain:
        return RequestFrame(plain, wrapped, body)
    plain = _without_the_marks(body)
    if plain:
        return RequestFrame(plain, asked=body)
    found = _RUN_AND_COMMAND.match(body)
    if body != typed and found and named_after_its_kind(found["name"], outright=True):
        return RequestFrame(body, asked=body)
    opening = _OPENING_WORD.match(body)
    if opening and not wrapped:
        body_after, wrapped_after = _outer_frame(body[opening.end():])
        labelled = _after_its_label(body_after, wrapped_after)
        if labelled:
            return labelled
        found = _RUN_AND_COMMAND.match(body_after)
        named = _without_the_kind(body_after) if found else ""
        if named or found and named_after_its_kind(found["name"], outright=True):
            return RequestFrame(named or _without_the_marks(body_after) or body_after,
                                bool(named and wrapped_after), body_after)

    # An object question names the path after its description. The path is
    # handed back to the same file grammar used by the argument builder.
    file_question = re.fullmatch(
        r"what (?:does|do) (?:(?:the |my )?[^\n/]+? (?:at|in) )?(" + _PATH
        + r") say" + _CLOSING, body, re.IGNORECASE)
    file_summary = re.fullmatch(
        r"(?:summarize|interpret) (?:the |my )?[^\n/]+? (?:at|in) ("
        + _PATH + r")" + _CLOSING, body, re.IGNORECASE)
    file_contents = re.fullmatch(
        r"(?:tell me what (?:is|'s) in|what are the contents of|"
        r"read or show|show or read)\s+("
        + _PATH + r")" + _CLOSING, body, re.IGNORECASE)
    if found := file_question or file_summary or file_contents:
        path = found[1]
        verb = 'analyze' if path_named(path).lower().endswith('.pdf') else 'read'
        return RequestFrame(verb + ' ' + path)

    file_open = re.fullmatch(
        r"open (" + _PATH + r") and show me what it says" + _CLOSING,
        body, re.IGNORECASE)
    if file_open:
        return RequestFrame('read ' + file_open[1])
    file_diagnosis = re.fullmatch(
        r"what(?:'s| is) wrong with (" + _PATH + r")" + _CLOSING,
        body, re.IGNORECASE)
    if file_diagnosis:
        return RequestFrame('analyze ' + file_diagnosis[1])

    output = re.fullmatch(
        r"(?:what does (.+?) print|(?:summarize|interpret) the output of (.+?))"
        r"(?: on (?:this|my) (?:machine|computer|system))?" + _CLOSING,
        body, re.IGNORECASE)
    if output:
        run = 'run ' + (output[1] or output[2])
        return RequestFrame(_without_the_kind(run) or run)

    summary = re.fullmatch(
        r"put (?:this|the) summary (?:in|into) (" + _PATH
        + r"):\s*([\s\S]+)", body, re.IGNORECASE)
    if summary:
        return RequestFrame('write the following to ' + summary[1] + ': ' + summary[2])

    package = re.fullmatch(
        r"(?:summarize|describe|tell me) (?:the )?package details (?:for|of) "
        r"([\w.+-]+)" + _CLOSING, body, re.IGNORECASE)
    if package:
        return RequestFrame('package info ' + package[1].rstrip('.!?'))

    status = re.fullmatch(
        r"(?:describe|summarize|tell me) (?:the )?(?:current )?status of "
        r"([\w@.+-]+)" + _CLOSING, body, re.IGNORECASE)
    if status:
        return RequestFrame('status of ' + status[1].rstrip('.!?'))

    disk = re.fullmatch(
        r"(?:summarize|describe|interpret) (?:the |my )?disk usage"
        r"(?: on (?:this|my) (?:machine|computer|system))?" + _CLOSING,
        body, re.IGNORECASE)
    if disk:
        return RequestFrame('show disk usage')

    launch = re.fullmatch(
        r"((?:open|launch) [\w .+-]+?) so I can (?:read|view|see) "
        r"(?:the|a|my|this) (?:summary|report|notes)" + _CLOSING,
        body, re.IGNORECASE)
    if launch:
        return RequestFrame(launch[1])
    search = re.fullmatch(
        r"find (?:the )?(.+?) online and (?:summarize|describe|explain) "
        r"(?:it|them|the results)" + _CLOSING, body, re.IGNORECASE)
    if search:
        return RequestFrame('search the web for ' + search[1])

    # These singular requests have a concrete object even though their nouns
    # also occur in abstract capability questions. Qualifications stay whole.
    concrete = wrapped and bool(re.fullmatch(
        r"(?:take a screenshot|capture (?:my|the) screen|"
        r"(?:start|stop|restart|enable|disable) (?:the )?"
        r"(?!a\b|an\b|any\b|all\b|some\b|services?\b)[\w@.+-]+ service)",
        body, re.IGNORECASE))
    return RequestFrame(body, concrete)
