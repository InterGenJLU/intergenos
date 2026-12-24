"""An address, a DOI, an ISBN or a page number a model names from memory.

Asked "give me the DOI for that study", a model writes one that looks right and
does not exist, and nothing on this machine can tell the person so. An item of
these kinds is let on only where something GAVE it: the person, a tool's result,
the manual, a note, or a text of ours. One that nothing gave is taken out, and
the answer says that it has no source to give.

THE ITEM GOES, AND ITS SENTENCE STAYS: it may be the warning of the command
beside it ("This cannot be undone, as <address> says"). A sentence goes with its
item only where every word of it points and nothing else is said ("For more, see
<address>"): what may go is a closed list, and what is not on it stays.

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
#: The words of a sentence that only points at a source.
_POINTING = frozenset(
    "a an the this that these those it its it's is are at on in of to for from by with and or as also here here's there there's where "
    "you your i i'll me we can could may might will would let's please if want wish like "
    "more further additional general info information detail details reading background about "
    "see visit read find check out look up open go click follow refer consult learn view access browse "
    "link links url urls address addresses page pages web webpage webpages website websites site sites online internet "
    "doi isbn citation citations cite cited source sources reference references "
    "paper article articles study studies research publication book documentation docs guide guides "
    "manual statute text full official original exact direct specific relevant related following below above available some "
    "states says links points contains".split())
_LEADS_RE = re.compile(r":[\s*_`]*$")
_LIST_ITEM_RE = re.compile(r"\s*(?:[-*+•]|\d+[.)])\s+")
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


def _only_points(sentence: str) -> bool:
    """Whether a sentence says nothing but where a source is: its opener ("Sure,"),
    a number and the source itself left out, every word of it is one that points."""
    said = _MARKED_RE.sub(" ", re.sub(r"^\W*(?:sure|of course|certainly|absolutely|yes|okay|ok)\b", "", sentence, flags=re.IGNORECASE))
    return all(word.isdigit() or word in _POINTING
               for word in re.findall(r"[^\W_]+(?:'[^\W_]+)*", said.lower().replace("’", "'")))


def _the_item_alone(line: str) -> str:
    """The line with words in place of each taken item. The words of a link stay
    before them; brackets that only point go, and so do the marks around an item."""
    line = re.sub(r"\[([^\[\]]+)\]\(\s*(" + _MARKED_RE.pattern + r")[^()]*\)", r"\1 \2", line)
    line = re.sub(r"\s*[(\[]([^()\[\]]*" + _MARKED_RE.pattern + r"[^()\[\]]*)[)\]]",
                  lambda m: "" if _only_points(m[1]) else m[0], line)
    return re.sub(rf"([`\"'*_]{{1,2}}){_MARKED_RE.pattern}\1|<{_MARKED_RE.pattern}>|{_MARKED_RE.pattern}", THE_ITEM_LEFT_OUT, line)


def _without_the_pointers(line: str, gone: bool) -> "tuple[str, bool]":
    """(the line without its taken items, whether its last sentence went). One that
    only points at the item goes with it, and so does one behind it that only
    points; of every other sentence the item alone goes. `gone`: the line before
    lost its last one."""
    begins = _LIST_ITEM_RE.match(line)
    begins = begins[0] if begins else ""
    left, sentences = [], _sentences(line[len(begins):])
    for sentence in sentences:
        held = _MARKED_RE.search(sentence) is not None
        gone = (held or gone) and _only_points(sentence)
        if not gone:
            left.append(_the_item_alone(sentence) if held else sentence)
    if len(left) == len(sentences) and not _MARKED_RE.search(line):
        return line, False
    rest = " ".join(s for s in left if s.strip())
    return rest and begins + rest, gone


def without_unheld_sources(
        draft: str, held: "Iterable[str]", *, question: str = "",
        is_page: "Callable[[str], bool] | None" = None) -> "tuple[str, list[str], bool]":
    """(the text to deliver, the items taken out, whether it names any).

    `held` are the texts that can give one: the request's messages and what the
    tools returned. `question` is the person's sentence of this turn. `is_page`
    says whether a path is a page of the manual, for an address of our own.
    Where an item goes its sentence stays, unless it only points at it.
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
        if lines and _LEADS_RE.search(lines[-1]):
            *kept, lead = _sentences(lines[-1])
            if _only_points(lead):
                lines[-1] = " ".join(kept)
                if not kept:
                    lines.pop()

    def led_to() -> bool:
        # "Its guideline on leftovers is here:" says more than where: the place
        # of what it leads to stays with it.
        last = next((line for line in reversed(lines) if line.strip()), "")
        return bool(_LEADS_RE.search(last)) and not _only_points(_sentences(last)[-1])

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
            line, gone = _without_the_pointers(line, True)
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
        if fenced:
            kept, gone = ("", True) if _only_points(marked) else (_the_item_alone(marked), False)
        else:
            kept, gone = _without_the_pointers(marked, gone)
        if not kept and led_to():
            kept, gone = _the_item_alone(marked), False
        if re.search(r"\w", kept):
            lines.append(kept)
        gap = gone
    if not taken:
        return draft, [], True
    if gap:
        close_a_lead()
    rest = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    said = " ".join(s for l in rest.split("\n") for s in _sentences(l)
                    if not _OPENER_RE.match(s))
    if len(re.findall(r"\w+", said.replace(THE_ITEM_LEFT_OUT, ""))) < _LEAST_WORDS:
        return NO_SOURCE, taken, True
    return rest + "\n\n" + NO_SOURCE, taken, True
