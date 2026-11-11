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
_CLOSING = r"(?:[\s,]+(?:for me|please|thanks|thank you))*\s*[.!?]*"
READ_FILE_REQUEST = (
    r"^(?:(?:show|read|cat|display|print|view)\s+(?:me\s+)?"
    r"(?:the\s+)?(?:file\s+|contents?\s+(?:of\s+)?)?"
    r"|what(?:'s| is) in\s+)(?P<path>" + _PATH + r")" + _CLOSING)
_READ_FILE = re.compile(READ_FILE_REQUEST, re.IGNORECASE)
_PATH_WORD = re.compile(r"(?:^|(?<=[\s(\[]))(?P<path>" + _PATH + r")")
_LEAD = re.compile(
    r"^(?:(?:i(?:['’]d| would) like|i want|i need) you to\s+"
    r"|(?:can|could|would|will) you\s+|please[,\s]+|kindly[,\s]+)",
    re.IGNORECASE)
_COURTESY = re.compile(
    r"(?:[\s,]+(?:for me|please|thanks|thank you))+[.!?]*$", re.IGNORECASE)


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
    body, wrapped = _outer_frame(text)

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
        return RequestFrame('run ' + (output[1] or output[2]))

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
