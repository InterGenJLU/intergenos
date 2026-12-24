"""An address, a DOI, an ISBN or a page number a model names from memory.

Asked "give me the DOI for that study", a model writes one that looks right and
does not exist, and nothing on this machine can tell the person so. An item of
these kinds is let on only where something GAVE it: the person, a tool's result,
the manual, a note, or a text of ours. One that nothing gave is taken out, and
the answer says that it has no source to give.

THE ITEM GOES, AND ITS SENTENCE STAYS: it may be the warning of the command
beside it ("This cannot be undone, as <address> says"), or the check to make
before it ("See that it is the official site: <address>"). A sentence goes with
its item only where it says where the source is and nothing else: in names alone
("Source: <address>"), for more of the same ("For more, see <address>"), or by a
look right at it ("You can find it here: <address>"). What may go is a closed
list, and what is not on it stays.

What stays although nothing gave it:
- a home page, an address with no path ("support.hp.com"): it names a place and
  no document. Asked for a document (a study, a citation, a DOI), it is none and
  goes too, unless the person or the talk names its owner;
- an address that is an example (example.com, an IP address, localhost, a host
  the person is to fill in: "yourdomain.com", not dev.mysql.com), or one of their
  own network (a name with no dot in it). Handed over as the document asked for,
  in an answer that does not call it an example, it goes too;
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
    r"|[{}<>$%]|^[^.]+$"
    r"|(?:^|[.-])(?:your|my)(?:-[a-z0-9-]+|\.?(?:domain|(?:web)?site|server|host(?:name)?"
    r"|company|org(?:ani[sz]ation)?|app|(?:user)?name|user|project|bank|isp|provider|router|subdomain"
    r"|tenant)(?:name|url)?)\.",
    re.IGNORECASE)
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
#: The words of a sentence that only points at a source. None of them is a verb that tells a person to do something:
#: that may be the check of the command beside it.
_POINTING = frozenset(
    "a an the this that these those it its it's is are at on in of to for from by with and or as also here here's there there's where "
    "you your i i'll me we can could may might would let's please if want wish like "
    "more further additional general info information detail details reading background about "
    "link links url urls address addresses page pages web webpage webpages website websites site sites online internet "
    "doi isbn citation citations cited source sources reference references "
    "paper article articles study studies research publication book documentation docs guide guides "
    "manual statute text full official original exact direct specific relevant related following below above available some "
    "states says links points contains".split())
#: A verb of looking points only beside a word for more of the same, or right at the source: nothing but the source
#: follows it, or the "it" that a person can find there. Each clause of a sentence is held to it by itself.
_LOOKING = frozenset("see visit read find look up open click refer consult learn view access browse".split())
_FOR_MORE_RE = re.compile(
    r"\b(?:more|further|additional)\b"
    r"|\bfor (?:(?:general|background|some|the|full|relevant|related|specific) )*(?:info|information|details?|background|reference)\b")
_RIGHT_AT_IT_RE = re.compile(
    r"(?:and |or |also |please )*(?:(?:see|visit|consult|refer to)(?: also| here| at)*"
    r"|(?:see|visit)(?: (?:also|here|at|on|the|this|these|a|an|its|full|official|original|following|related|relevant))*"
    r"(?: (?:links?|urls?|address(?:es)?|(?:web ?)?(?:pages?|sites?)|articles?|papers?|stud(?:y|ies)|documentation|docs|guides?|manual"
    r"|references?|publication|book)(?: here| below| online)?)+)"
    r"|(?:and |or |also )*(?:you|we) (?:can|could|may|might)(?: also)? (?:find|read|see|view|access|visit|open|browse)"
    r"(?: (?:it|this|that|these|those|them|info|information|details))?(?: (?:also|here|there|online|below|above|at|on|in|from|by))*")
#: A clause ends at a mark, or at the word that joins the next verb of looking to it.
_CLAUSE_END_RE = re.compile(
    r"[,;:()–—…]+|\s[-/]+\s|\.\.+|\b(?:and|or|but|then|so)\b(?=\s+(?:(?:also|then|please|you|we|can|could|may|might)\s+)*(?:"
    + "|".join(sorted(_LOOKING)) + r")\b)", re.IGNORECASE)
#: "See that it is the official site", "look at where it is from": a verb of looking that tells what to check.
_A_CHECK_RE = re.compile(
    r"\b(?:" + "|".join(sorted(_LOOKING)) + r") (?:\w+ )*(?:is|are|points|comes)\b|"
    r"\b(?:" + "|".join(sorted(_LOOKING)) + r")(?: (?:also|here|to it|for yourself))* (?:that (?:it|the|this|these|those|you|your|its|a|an|there|we)|if|where it|what it)\b")
#: A noun of the list that is a verb in front of its object ("Study the manual", "Source it from the official site").
_TELLS_RE = re.compile(
    r"^(?:(?:and|or|but|then|so|also|please|you can|you could|you may|you might|we can|let's) )*"
    r"(?:study|research|source|reference|cite|link|book|guide|page|text|address|document|background|state)"
    r" (?:the|it|this|that|these|those|your|a|an|its|where|what|who|if|whether|how)\b")
#: What leads to the item behind it: a line that ends in a colon, or a heading.
_LEADS_RE = re.compile(r":[\s*_`]*$|^\s*#{1,6}\s|^\s*\*\*[^*]+\*\*\s*$")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+")
_OPENS = r"^\W*(?:sure(?: thing)?|of course|certainly|absolutely|yes|okay|ok|got it|no problem|here you go|here it is|there you go)\b"
#: Words that say nothing about the matter: an opener or a courtesy. What stands behind them is asked by itself.
_SAYS_NOTHING_RE = re.compile(
    _OPENS + r"|^\W*(?:(?:i['’]m |i am |i['’]d be |i would be )?(?:always |only |more than )*(?:happy|glad) to help"
    r"|(?:i )?hope (?:this|that|it) helps)\b(?: you\b)?(?: out\b)?(?: with (?:this|that|it)\b)?", re.IGNORECASE)
#: A yes is the answer itself, but where a source was asked for, or how or what in one clause; the other openers are
#: one where the question can be answered by yes ("Sure, see <address>").
_YES_RE = re.compile(r"\W*(yes|no problem|sure|of course|certainly|absolutely|okay|ok)\b", re.IGNORECASE)
_ONE_QUESTION_WORD_RE = re.compile(
    r"\W*(?:(?:so|and|but|ok|okay|hey|hi|well)\W+)*(?:how|what|where|when|who|whom|whose|why|which)\b[^,;:.?!]*(?:[?!.]\W*)?", re.IGNORECASE)
_YES_OR_NO_RE = re.compile(
    r"(?=.*\?\W*$)(?!.*\b(?:how|what|where|when|who|whom|whose|why|which)\b)|.*\b(?:tell me|know|check|say) (?:if|whether)\b"
    r"|\W*(?:(?:so|and|but|ok|okay|hey|hi|well)\W+)*(?:is|are|am|was|were|can|could|should|shall|do|does|did|will|would|may|might|must"
    r"|has|have|had|isn['’]t|aren['’]t|can['’]t|don['’]t|doesn['’]t|didn['’]t|won['’]t|shouldn['’]t)\b", re.IGNORECASE | re.DOTALL)
#: "Is there a study that shows it?", "do you have a link?", "any docs on this?": a yes there says only that a source
#: is, and goes with it. What backs a claim is that whatever stands behind the word ("evidence for that"); the word for
#: a place may head another name ("a page file", "a link between the two"), so what stands behind it is read too.
_KIND_OF_SOURCE = r"(?:(?:a|an|any|some|the|your|its|that|more|another|other|good|better|proper|real|recent|solid|hard|official|online|public|scientific) )*"
_BACKS_A_CLAIM = r"(?:sources?|references?|citations?|stud(?:y|ies)|research|papers?|articles?|evidence|proof)(?![\w-])"
_BEHIND_A_PLACE = (
    r"(?= (?:for|on|about|of|behind|that|which|to|with|from|where|i|you|we|please|somewhere|anywhere|online|here|there|out|available"
    r"|(?!settings?\b)\w+ing)\b|\W*$)")
_ASKS_IF_THERE_IS_ONE_RE = re.compile(
    r"(?:^\W*(?:(?:and|so|but|ok|okay|hey|hi|well|please|also|then)\W+)*(?:(?:have )?(?:you |we )?got |(?:you )?know (?:of )?)?"
    r"|\b(?:is|are) there |\bdo(?:es)? (?:you|we|they|it|anyone|anybody) (?:have|know(?: of)?) "
    r"|\b(?:have|has) (?:you|we|they|it|anyone|anybody) got )" + _KIND_OF_SOURCE
    + r"(?:" + _BACKS_A_CLAIM + r"|(?:links?|urls?|address(?:es)?|(?:web ?)?(?:pages?|sites?)"
    r"|guides?|tutorials?|docs?|documents?|documentation|manuals?|books?)" + _BEHIND_A_PLACE
    # A question that names nothing is the last one's: "is there one?", "got anything on that?", "is there somewhere I can read about it?".
    + r"|(?:one|any)\b\W*$|(?:any|some)thing (?:on|about) (?:it|this|that|these|those)\b"
    r"|(?:any|some)where (?:to|(?:i|we) (?:can|could)) (?:read|look|see|find|learn)\b)"
    r"|\b(?:can|could|may) (?:i|we) (?:see|have|get) " + _KIND_OF_SOURCE + r"(?:links?|urls?|" + _BACKS_A_CLAIM + r")" + _BEHIND_A_PLACE
    + r"|\b(?:has|have) (?:anyone|anybody|someone|somebody|they|scientists|researchers) (?:\w+ )?(?:studied|written|published|researched|documented|tested)\b"
    r"|\b(?:is|are) (?:this|that|it|these|those) (?:\w+ )?"
    r"(?:documented\b|(?:backed(?: up)?|supported) by (?:\w+ )?" + _BACKS_A_CLAIM + r")", re.IGNORECASE)
#: A short answer with nothing of a source in it: "It is.", "You can't."
_SHORT_ANSWER_RE = re.compile(
    r"\W*(?:it|this|that|you|they|these|those|there|we|i) (?:is|are|was|were|can|could|may|might|will|would|do|does|did|should|must|has|have)"
    r"(n['’]t|not| not)?\W*", re.IGNORECASE)
#: A number says something ("It is 42"), but for the one of a source ("Source 2", "[1]").
_OF_A_SOURCE_RE = re.compile(
    r"\[\d+\]|\b((?:sources?|links?|urls?|references?|citations?|articles?|papers?|stud(?:y|ies)|pages?) )\d+\b", re.IGNORECASE)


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
    """Whether a sentence says nothing but where a source is: its opener ("Sure,")
    and the source itself left out, every word of it is one that points, and a
    verb of looking stands for more of the same or right at the source. Every
    clause does so by itself: a word for more beside a check leaves the check."""
    said = _OF_A_SOURCE_RE.sub(r"\1", _MARKED_RE.sub(" ", re.sub(_OPENS, "", sentence, flags=re.IGNORECASE)))
    more = False   # "For more details," and "To learn more," lead the clause behind them
    for clause in _CLAUSE_END_RE.split(said):
        words = re.findall(r"[^\W_]+(?:'[^\W_]+)*", clause.lower().replace("’", "'"))
        told = re.sub(r"\bfind out\b", "find", " ".join(words))
        if not _POINTING.union(_LOOKING).issuperset(told.split()) or _TELLS_RE.match(told) or _A_CHECK_RE.search(told):
            return False
        looks, for_more = not _LOOKING.isdisjoint(told.split()), _FOR_MORE_RE.search(told) is not None
        if looks and not (more or for_more or _RIGHT_AT_IT_RE.fullmatch(told)):
            return False
        more = for_more and (not looks or re.match(r"(?:if you (?:want|wish|would like) )?to ", told) is not None) or more and not told
    return True


def _says_nothing(sentence: str, a_source: bool = False) -> bool:
    """Whether a sentence of what is left is no answer: behind its opener and its
    courtesy it only points, or nothing stands there. "Certainly not." is an answer,
    and so is "Happy to help, but unmount it first.". `a_source`: whether there is one
    was asked, so "There is." says that and no more."""
    short = _SHORT_ANSWER_RE.fullmatch(sentence)
    if short:
        return a_source and not short[1]
    rest = sentence.replace(THE_ITEM_LEFT_OUT, " ")
    while (behind := _SAYS_NOTHING_RE.sub("", rest)) != rest:
        rest = behind
    return _only_points(rest)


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
    points; of every other sentence, and of a row of a table, the item alone goes.
    `gone`: the line before lost its last one."""
    if line.lstrip().startswith("|"):
        return _the_item_alone(line), False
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
        apart = bool(lines) and not lines[-1].strip()
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and _LEADS_RE.search(lines[-1]):
            *kept, lead = _sentences(lines[-1])
            if _only_points(lead):
                lines[-1] = " ".join(kept)
                if not kept:
                    lines.pop()
        if apart:
            lines.append("")   # what stood apart stays apart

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
    asked = question or ""
    a_source = asks_for_a_source(asked) or _ASKS_IF_THERE_IS_ONE_RE.search(asked) is not None
    yes = None if a_source else _YES_RE.match(text)
    if yes and (yes[1].lower() == "yes" and not _ONE_QUESTION_WORD_RE.fullmatch(asked) or _YES_OR_NO_RE.match(asked)):
        rest = rest if re.match(r"\W*" + yes[1], rest, re.IGNORECASE) else f"{yes[1].capitalize()}. {rest}".strip()
        return rest + "\n\n" + NO_SOURCE, taken, True
    # A short answer is one all the same ("No, never do that: <address>").
    if all(_says_nothing(s, a_source) for l in rest.split("\n") for s in _sentences(_LIST_ITEM_RE.sub("", l, count=1))):
        return NO_SOURCE, taken, True
    return rest + "\n\n" + NO_SOURCE, taken, True
