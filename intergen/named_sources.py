"""An address, a DOI, an ISBN or a page number a model names from memory.

Asked "give me the DOI for that study", a model writes one that looks right and
does not exist, and nothing on this machine can tell the person so. An item of
these kinds is let on only where something GAVE it: the person, a tool's result,
the manual, a note, or a text of ours. One that nothing gave is taken out, and
the answer says that it has no source to give.

What stays although nothing gave it:
- a home page, an address with no path ("support.hp.com"): it names a place and
  no document. Asked for a document (a study, a citation, a DOI), it is none and
  goes too, unless the person or the talk names its owner;
- an address that is an example (example.com, an IP address, localhost, a host
  the person is to fill in). Handed over as the document asked for, in an answer
  that does not call it an example, it goes too;
- what stands in code the person asked to have written.

Read from the text alone: no model is asked and nothing is fetched.
"""

from __future__ import annotations

import re
from typing import Callable, Iterable

from intergen.safety import tells_to_do

#: What the person reads where an item was taken out, behind what is left of the
#: answer or alone.
NO_SOURCE = (
    "I have no source to give for this. One came to me from memory, and I cannot "
    "check that it exists, so I left it out. To find one, say \"search the web "
    "for\" and what it should be about.")

#: What stands for an item that was taken out of a sentence that stays.
THE_ITEM_LEFT_OUT = "(a source that I left out)"

_ADDRESS_RE = re.compile(
    r"(?:https?://|\bwww\.)[^\s<>()\[\]\"'`*|]+"
    r"|(?<![\w@./~$-])(?:[a-z0-9-]+\.)+(?:com|org|net|edu|gov|int|io|dev|info|eu|uk"
    r"|de|fr|ca|au)/[^\s<>()\[\]\"'`*|]+", re.IGNORECASE)
_DOI_RE = re.compile(r"\b10\.\d{4,9}/(?!(?:tcp|udp)\b)[^\s<>()\[\]\"'`*|]+", re.IGNORECASE)
_ISBN_RE = re.compile(
    r"\bISBN(?:-1[03])?:?\s*(?=(?:[\s-]?[\dX]){10,13}\b)[\d][\dX\s-]{8,16}[\dX]\b"
    r"|\b97[89][\s-]?\d(?:[\s-]?\d){9}\b", re.IGNORECASE)
_PAGE_RE = re.compile(r"\b(?:pages?|pp?\.)\s*\d+(?:\s*[-–]\s*\d+)?\b", re.IGNORECASE)
#: A page number is read only where the person asks for one: "page 2 of the
#: installer" names a step.
_ASKS_A_PAGE_RE = re.compile(
    r"\bpage\s+numbers?\b|\b(?:what|which)\s+pages?\b(?!\s+(?:url|address|link))",
    re.IGNORECASE)
#: "Give me the DOI for that study", "link me to the paper", "cite your source":
#: the source itself is what is asked for, not something done with it ("get the
#: file from this link and install it").
_ASKS_FOR_A_SOURCE_RE = re.compile(
    r"\b(?:give|send|show|provide|get|find|share|tell|name|quote)\s+(?:(?:me|us)\s+)?"
    r"(?:(?:a|an|the|your|its|that|some|any|exact|direct|working|clickable|specific"
    r"|official|full|real|actual)\s+){0,5}"
    r"(?:(?:links?(?!\s+(?:speed|state|status|layer|lights?|quality)\b)|urls?|web\s*pages?|citations?|page\s+numbers?)\b|doi\b|isbn\b"
    r"|sources?\s+(?:for|of|behind)\s+(?:that|this|it)\b)"
    r"|\b(?:give|send|show|tell)\s+(?:me|us)\s+your\s+sources?\b(?!\s+code)"
    r"|\bcite\s+(?:your|the|a|its)\b|\blink\s+(?:me|us)\s+to\b"
    r"|\bwhat(?:'s|’s|\s+is)?\s+(?:the\s+)?(?:page\s+number|doi|isbn)\b", re.IGNORECASE)
#: What is asked for is a document, or the place something was read in: a home
#: page is neither. "The link to Firefox" asks for a place.
_A_DOCUMENT_RE = re.compile(
    r"\b(?:doi|isbn|cit(?:e|ing|ations?)|page\s+numbers?|your\s+sources?"
    r"|stud(?:y|ies)|papers?|statutes?|where\s+you)\b", re.IGNORECASE)
_ASKS_FOR_CODE_RE = re.compile(
    r"\b(?:script|code|program|function|snippet|html|css|json|yaml|regex|playbook"
    r"|dockerfile|config(?:uration)?|class|module|unit\s+file|cron\s*(?:job|tab)?)\b",
    re.IGNORECASE)

_EXAMPLE_HOST_RE = re.compile(
    r"(?:^|\.)(?:example(?:\.(?:com|org|net|edu))?|test|invalid|localhost|local|lan"
    r"|internal|home\.arpa)$"
    r"|^\d{1,3}(?:\.\d{1,3}){3}$"
    r"|[{}<>$%]"
    r"|(?:^|[.-])(?:your|my)[a-z0-9-]*\.", re.IGNORECASE)
_CALLS_IT_AN_EXAMPLE_RE = re.compile(
    r"\b(?:examples?|placeholders?|template)\b|\be\.g\.", re.IGNORECASE)
_OWN_HOST_RE = re.compile(r"(?:^|\.)intergenos\.org$", re.IGNORECASE)

_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
_MARK = "\ue000"
_MARKED_RE = re.compile(_MARK + r"\d+" + _MARK)
#: A sentence ends at its mark, or behind a taken item that a new sentence
#: follows with no mark between them ("The page is here: <address> It says ...").
#: "The U.S. FDA", "Darwin, C. (1859)" and "e.g. this" hold no end.
_SENTENCE_END_RE = re.compile(
    r"(?<=[.!?])(?<!\b[A-Z]\.)(?<!\b(?:Dr|Mr|Ms|No|ed|vs|pp|cf|al)\.)"
    r"(?<!\b(?:e\.g|i\.e|etc|vol)\.)([\"')\]*_`”’]*)\s+"
    r"(?=[\"'“(\[*_`]*[A-Z0-9" + _MARK + r"])"
    r"|(?<=" + _MARK + r")([\"')\]*_`]*[.!?]?[\"')\]*_`]*)\s+(?=[\"'“(\[*_`]*[A-Z])")
#: What a sentence behind a taken item says of it: with the item gone it speaks
#: of nothing.
_SPEAKS_OF_IT_RE = re.compile(
    r"^\W*(?:there\s*,|it\s+(?:states|says|links|points|takes you|contains))"
    r"|\b(?:this|that|these|those|the)\s+(?:\w+\s+){0,2}"
    r"(?:links?|url|address|web\s*page|page|site|website)\b", re.IGNORECASE)
_POINTS_RE = re.compile(
    r"\b(?:links?|url|address|web\s*page|doi|isbn|citation|visit|here(?:'s|’s| is| are))\b"
    r"|\bpage\s+is\b|:\s*$", re.IGNORECASE)
_OPENER_RE = re.compile(
    r"^\W*(?:sure|of course|certainly|absolutely|yes|got it|no problem|happy to help"
    r"|here you go|here it is)\b[^.!?:]{0,40}[.!?:]*\W*$", re.IGNORECASE)
_LEAST_WORDS = 5


def asks_for_a_source(text: str) -> bool:
    """Whether the text asks for the source of something said: a link, an
    address, a DOI, an ISBN, a citation or a page number."""
    return bool(_ASKS_FOR_A_SOURCE_RE.search(text or ""))


def _bare(address: str) -> str:
    """An address as two spellings of it compare: no scheme, no www, no closing
    mark, small letters."""
    low = address.lower().replace("&amp;", "&").rstrip(".,;:!?…")
    low = re.sub(r"^https?://", "", low)
    return re.sub(r"^www\.", "", low).rstrip("/")


def _gave(item: str, held: str) -> bool:
    """Whether the held text gives this very item, and not a longer one."""
    return bool(item) and re.search(
        r"(?<![\w.-])" + re.escape(item) + r"/?(?![\w%/-]|\.\w)", held) is not None


def _owner_named(host: str, held: str) -> bool:
    """Whether the held text names the owner of a host: "Stack Overflow" for
    stackoverflow.com, "USDA" for fdc.nal.usda.gov."""
    labels = [part for part in host.split(".")[:-1] if part != "www"]
    if len(labels) > 1 and labels[-1] in ("co", "com", "ac", "gov", "org", "net", "edu"):
        labels.pop()
    return bool(labels) and re.search(
        r"(?<![a-z0-9])" + r"[\s-]?".join(map(re.escape, labels[-1])) + r"(?![a-z0-9])",
        held) is not None


def _stays(address: str, held: str, is_page: "Callable[[str], bool] | None",
           a_document: bool, an_example: bool) -> bool:
    bare = _bare(address)
    host, _, path = bare.partition("/")
    host = host.rsplit("@", 1)[-1].split(":", 1)[0].split("?", 1)[0].split("#", 1)[0]
    example = _EXAMPLE_HOST_RE.search(host) is not None
    if _gave(bare, held) or example and an_example:
        return True
    if not path and "?" not in bare and "#" not in bare:
        return (not a_document or _OWN_HOST_RE.search(host) is not None
                or not example and _owner_named(host, held))
    if host in ("doi.org", "dx.doi.org") and _gave(path, held):
        return True
    if _OWN_HOST_RE.search(host) and is_page is not None:
        page = path.split("#", 1)[0].split("?", 1)[0].strip("/")
        return any(is_page(p) for p in (page, page + "/index.html", page + ".html"))
    return False


def _taken_from(line: str, held: str, asks_a_page: bool,
                stays: "Callable[[str], bool]") -> "tuple[str, list[str]]":
    """The line with every item nothing gave put behind a mark, and the items."""
    taken: list[str] = []

    def mark(item: str) -> str:
        taken.append(item)
        return f"{_MARK}{len(taken) - 1}{_MARK}"

    def address(m: "re.Match[str]") -> str:
        text = m.group(0)
        whole = text.rstrip(".,;:!?…")
        return text if stays(whole) else mark(whole) + text[len(whole):]

    def plain(m: "re.Match[str]") -> str:
        text = m.group(0)
        whole = text.rstrip(".,;:!?")
        return text if _gave(whole.lower(), held) else mark(whole) + text[len(whole):]

    def digits(m: "re.Match[str]") -> str:
        number = re.sub(r"[^\dx]", "", re.sub(r"(?i)^isbn(?:-1[03])?", "", m.group(0)).lower())
        return (m.group(0) if number in re.sub(r"[\s-]", "", held)
                else mark(m.group(0)))

    line = _ADDRESS_RE.sub(address, line)
    line = _DOI_RE.sub(plain, line)
    line = _ISBN_RE.sub(digits, line)
    if asks_a_page:
        line = _PAGE_RE.sub(plain, line)
    return line, taken


def _sentences(line: str) -> "list[str]":
    """The sentences of a line, each with its closing marks."""
    parts, at = [], 0
    for m in _SENTENCE_END_RE.finditer(line):
        cut = m.end(1) if m.group(1) is not None else m.end(2)
        parts.append(line[at:cut])
        at = m.end()
    return [*parts, line[at:]]


def _without_marked(line: str, gone: bool = False) -> "tuple[str, bool]":
    """(the line without the sentences that hold a taken item, whether one went
    last). A sentence behind it that only speaks of it goes too, `gone` when the
    line before lost one. Where the item stands in brackets, or behind the words
    of a link, the sentence keeps the rest, unless what is left only points at
    it ("the link is ...")."""
    left = []
    sentences = _sentences(line)
    for sentence in sentences:
        if not _MARKED_RE.search(sentence):
            if not (gone and _SPEAKS_OF_IT_RE.search(sentence)):
                left.append(sentence)
                gone = False
            continue
        link = r"\[([^\[\]]+)\]\(\s*" + _MARKED_RE.pattern + r"[^()]*\)"
        kept = re.sub(r"\s*[(\[][^()\[\]]*" + _MARKED_RE.pattern + r"[^()\[\]]*[)\]]", "",
                      re.sub(link, r"\1", sentence))
        beside = re.sub(link, "", sentence)
        gone = bool(_MARKED_RE.search(kept) or _POINTS_RE.search(kept)
                    or len(re.findall(r"\w+", beside)) < _LEAST_WORDS)
        if not gone:
            left.append(kept)
    if len(left) == len(sentences) and not _MARKED_RE.search(line):
        return line, gone
    return " ".join(s for s in left if s.strip()), gone


def _the_item_alone(line: str) -> str:
    """The line with words in place of each taken item: its brackets go with it,
    the words of a link stay."""
    line = re.sub(r"\[([^\[\]]+)\]\(\s*" + _MARKED_RE.pattern + r"[^()]*\)",
                  lambda m: f"{m[1]} {THE_ITEM_LEFT_OUT}", line)
    return re.sub(rf"\(\s*<?{_MARKED_RE.pattern}>?\s*\)|<{_MARKED_RE.pattern}>|{_MARKED_RE.pattern}",
                  THE_ITEM_LEFT_OUT, line)


def without_unheld_sources(
        draft: str, held: "Iterable[str]", *, question: str = "",
        is_page: "Callable[[str], bool] | None" = None,
        every_sentence: bool = False) -> "tuple[str, list[str], bool]":
    """(the text to deliver, the items taken out, whether it names any).

    `held` are the texts that can give one: the request's messages and what the
    tools returned. `question` is the person's sentence of this turn. `is_page`
    says whether a path is a page of the manual, for an address of our own.
    A sentence that tells a step or a warning stays, and the item alone goes from
    its line; with `every_sentence`, of a text that tells a command, each stays.
    With nothing to take out the draft comes back as it is."""
    text = draft or ""
    if not (_ADDRESS_RE.search(text) or _DOI_RE.search(text) or _ISBN_RE.search(text)
            or _ASKS_A_PAGE_RE.search(question or "") and _PAGE_RE.search(text)):
        return draft, [], False
    given = "\n".join([question or "", *(h or "" for h in held)]).lower()
    given = re.sub(r"https?://(?:www\.)?|\bwww\.", " ", given.replace("&amp;", "&"))
    asks_a_page = bool(_ASKS_A_PAGE_RE.search(question or ""))
    a_document = bool(asks_for_a_source(question) and _A_DOCUMENT_RE.search(question))
    an_example = not a_document or bool(
        _CALLS_IT_AN_EXAMPLE_RE.search(_ADDRESS_RE.sub(" ", text)))
    code_asked = bool(_ASKS_FOR_CODE_RE.search(question or ""))
    taken: list[str] = []
    lines: list[str] = []
    gap = False   # something was taken out right behind the last kept line
    gone = False  # the last sentence read was taken out
    fenced = False

    def stays(address: str) -> bool:
        return _stays(address, given, is_page, a_document, an_example)

    def close_a_lead() -> None:
        # "Here is the link:" leads to nothing once the link is gone.
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and re.search(r":[\s*_`]*$", lines[-1]):
            kept = [s for s in _sentences(lines[-1])
                    if not re.search(r":[\s*_`]*$", s)]
            lines[-1] = " ".join(kept)
            if not kept:
                lines.pop()

    for line in text.split("\n"):
        if _FENCE_RE.match(line):
            fenced = not fenced
            if not fenced and lines and _FENCE_RE.match(lines[-1]) and gap:
                lines.pop()   # the fence held the taken item and nothing else
                close_a_lead()
                continue
            lines.append(line)
            continue
        if fenced and code_asked:
            lines.append(line)
            continue
        marked, items = _taken_from(line, given, asks_a_page, stays)
        if not items and gone and line.strip() and not fenced:
            line, gone = _without_marked(line, True)
            if not re.search(r"\w", line):
                continue
        if not items:
            if gap and line.strip() and not fenced and not re.match(
                    r"\s*(?:[-*+•]|\d+[.)])\s|\s{2,}", line):
                close_a_lead()
            if line.strip():
                gap = False
            lines.append(line)
            continue
        taken.extend(items)
        if every_sentence or any(tells_to_do(said) for said in _sentences(marked)
                                 if _MARKED_RE.search(said)):
            lines.append(_the_item_alone(marked))
            continue
        kept, gone = ("", True) if fenced else _without_marked(marked, gone)
        if re.search(r"\w", re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s*", "", kept)):
            lines.append(kept)
        gap = True
    if not taken:
        return draft, [], True
    if gap:
        close_a_lead()
    rest = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    said = " ".join(s for l in rest.split("\n") for s in _sentences(l)
                    if not _OPENER_RE.match(s))
    if len(re.findall(r"\w+", said)) < _LEAST_WORDS:
        return NO_SOURCE, taken, True
    return rest + "\n\n" + NO_SOURCE, taken, True
