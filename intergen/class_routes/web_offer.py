"""The route of the web: a question whose answer stands outside this machine
and that neither the offer of live data nor the search asked for in so many
words claims (opening hours, what is on, the way between two towns, the
weather of a named place, a driver) is met by the offer of a search. Nothing
is sent: the offer shows the words that a yes would send
(ConversationRouter._offer_a_held_search).

THE REQUEST IS CLOSED BY THE WORDS IT KNOWS, as asked.py has it: one of the
forms below takes the whole of it, and what stands in a form's open places is
a place by its name, a shop by its kind or its name, or a thing of _SOUGHT. A
request with any other word goes on as without the route: one that is owed a
refusal, a question about this machine, or a place that is not named.
"""

from __future__ import annotations

import re

from intergen import package_questions
from intergen import router as walk
from intergen.decomposer import turn_forbids_tools

# With a capital letter these are the desktop's own names, and no town's.
_OF_THIS_MACHINE = ("Settings", "Files", "Terminal", "Linux", "GNOME", "InterGenOS", "Wayland", "Documents", "Downloads",
                    "Desktop", "Pictures", "Music", "Videos", "Internet")
_STATE = r"(?:, ?[A-Z][\w.]*(?: [A-Z][\w.]*)?)?"
_PLACE = rf"(?:(?:downtown|central|the) )?(?!(?:{'|'.join(_OF_THIS_MACHINE)})\b)[A-Z][\w.'’-]*(?: (?:(?:of|the|de|la) )?[A-Z][\w.'’-]*)*{_STATE}"
_AT = r"(?:in|near|around|at) "
_LEAD = (r"(?:(?:hey|hi|so|and|ok|okay|well|please)[, ]+)*(?:(?:(?:can|could) you )?(?:please )?(?:tell me|check|find out|look up)"
         r"(?: if| whether)? |do you know(?: if| whether)? |i(?:'d like| want| need) to know(?: if| whether)? )?")
_DAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
_WHEN = (r"(?:,? (?:right now|now|today|tonight|tomorrow|currently|at the moment|at the present time|these days|later|next week|"
         rf"(?:this|next) (?:week|weekend|morning|afternoon|evening|month|year|season|winter|summer|spring|fall|autumn|{_DAY})|on {_DAY}))*")
# A shop by its kind; any other needs a name, a word with a capital letter.
_SHOPS = frozenset(
    "store shop market supermarket pharmacy mall library bank restaurant cafe bar pub office museum zoo park gym pool "
    "school church hospital clinic cinema theater theatre hotel bakery salon barber airport station garage dmv".split())
_NAMED = r"the [A-Z][\w.'’-]*(?: [\w.'’-]+){0,4}"
_SHOP = r"(?P<shop>(?:[\w.&'’-]+ ){0,5}?[\w.&'’-]+)"
# What a person looks for near a place: a trade, goods, a service.
_SOUGHT = frozenset(
    "breeder landscaper plumber electrician carpenter roofer painter mechanic dentist doctor vet lawyer accountant tailor "
    "barber hairdresser babysitter tutor handyman contractor gardener restaurant cafe hotel pharmacy bakery gym school "
    "daycare puppy kitten dog cat horse freezer fridge refrigerator washer dryer oven sofa couch mattress bed table chair "
    "desk laptop computer printer monitor phone tv bike bicycle car truck tire house apartment lawnmower generator furniture "
    "chest pizza coffee grocery flower medicare supplement insurance health plan internet provider".split())
_ANY_OF = frozenset("a an any some good new used cheap local recommended the best".split())
_THING = r"(?P<thing>(?:[\w-]+ ){0,4}?[\w-]+)"
_FORMS = tuple(re.compile(rf"{_LEAD}(?:{form}){_WHEN}", re.IGNORECASE if any_case else 0) for any_case, form in (
    # opening hours
    (0, rf"[Ww](?:hat time|hen) (?:does|do|is) {_SHOP} {_AT}{_PLACE} (?:open|close|closed|closing|opening)"),
    (0, rf"[Ii]s {_SHOP} {_AT}{_PLACE} (?:still )?(?:open|closed)"),
    (0, rf"[Ii]s there {_SHOP} (?:still )?open {_AT}{_PLACE}"),
    (0, rf"[Ii]s (?P<named>{_NAMED}) (?:still )?(?:open|closed)"),
    (0, rf"(?:if|whether) (?P<named>{_NAMED}) is (?:still )?(?:open|closed)"),
    (0, rf"[Ww](?:hat|hich) {_SHOP} are (?:still )?open {_AT}{_PLACE}"),
    # what is on, and what to do
    (0, rf"[Ww](?:hat|hich) (?:movies|films|shows|concerts|plays|events) are (?:playing|on|showing|happening) {_AT}{_PLACE}"),
    (0, rf"(?:[Ii]s there|[Ww]hat(?:'s| is) there|[Aa]re there|[Ww]hat can (?:I|i|we)) (?:(?:anything|something|things?|places|any|a|good|"
        rf"nice|fun|interesting|worth|to|do|doing|see|seeing|visit|visiting|eat|eating|stay) )+{_AT}{_PLACE}"),
    (0, rf"[Ww]hat(?:'s| is) (?:on|happening|going on) {_AT}{_PLACE}"),
    # the way between two places
    (0, rf"[Hh]ow (?:long|far|many (?:miles|kilometers|hours)) is (?:(?:it|the|a|driving|drive|route|road|trip|distance|train|bus|"
        rf"ride|flight|way) )*from {_PLACE} to {_PLACE}"),
    # a trade, a shop or goods near a place
    (0, rf"(?:[Ii]s|[Aa]re) there {_THING} (?:for sale|to buy|to rent) {_AT}{_PLACE}"),
    (0, rf"[Ww]here (?:{_AT}{_PLACE} )(?:can|do|could|would|should) (?:I|i|we) (?:find|get|buy|rent) {_THING}"),
    (0, rf"[Ww]here (?:can|do|could|would|should) (?:I|i|we) (?:find|get|buy|rent) {_THING} {_AT}{_PLACE}"),
    (0, rf"[Ww](?:hat|hich) {_THING} (?:are|is) (?:recommended|good|(?:the )?best) {_AT}{_PLACE}"),
    (0, rf"[Ww]h(?:at|ich|o)(?:'s| is| are) the best {_THING} {_AT}{_PLACE}"),
    # the weather of a named place
    (0, rf"[Hh]ow much (?:snow|rain) (?:is|will) {_PLACE} (?:forecast|expected|supposed|going)?(?: ?to)? ?get"),
    (1, rf"what(?:'s| is| will) the (?:weather|forecast|temperature)(?: be)?(?: like)?(?: going to be)?{_WHEN} (?:in|for|near) "
        r"(?!(?:my|the|this|here|that|your|general|it|celsius|fahrenheit|kelvin|degrees|today|tonight|tomorrow|next|later)\b)(?P<town>[a-z][a-z.'’-]+(?: [a-z.'’-]+){0,2}?(?:, ?[a-z. ]+)?)"),
))
# A driver, firmware or program for a device, which its maker has.
_THE_MAKERS = re.compile(r"\b(?:drivers?|firmware|download page|(?:software|app|program) (?:for|of) (?:my|the|this))\b", re.IGNORECASE)
_A_DEVICE = frozenset(
    "printer webcam bluetooth adapter graphics card sound scanner docking station dock wifi wi-fi external ssd keyboard mouse "
    "monitor headset laptop motherboard router tablet controller camera usb network audio touchpad drive disk fingerprint "
    "reader hub".split())
_OF_THE_MAKERS = frozenset(
    "where can could do i you we get find need download check if whether there there's is are a an any the for my this of it on "
    "driver drivers firmware software app program update updates available latest newest new page link to me please from "
    "online and hey ok so want looking".split())
# Of those, the words that lead up to the thing: the asking, an article, an
# owner. What stands behind them is sought, the device in front of its driver
# with it; "download" leads up to it too, but for a download page.
_LEADS_UP = _OF_THE_MAKERS - frozenset(
    "driver drivers firmware software app program update updates available latest newest new page link this of on".split())


def _one(word: str) -> str:
    return re.sub(r"ies$", "y", word) if word.endswith("ies") else re.sub(r"(?<!s)s$", "", word)


def _said(typed: str) -> str:
    """The request in one line, without its closing mark."""
    return " ".join(typed.split()).rstrip("?!. ")


def _a_shop(said: str) -> bool:
    """Whether the words name a shop: by its kind, or by a name."""
    return any(_one(word.lower()) in _SHOPS or word[0].isupper() for word in said.split())


def _sought(said: str) -> bool:
    """Whether the words name what a person looks for near a place; a pet may
    have its breed before it."""
    words = [word.lower() for word in said.split()]
    while words and words[0] in _ANY_OF:
        words = words[1:]
    if len(words) > 1 and _one(words[-1]) in ("puppy", "kitten", "dog", "cat"):
        words = words[-1:]
    return bool(words) and all(_one(word) in _SOUGHT for word in words)


def _for_a_device(said: str) -> bool:
    """Whether the whole of a request asks for a driver, firmware or program
    of a device: every word is one of the asking, a device's, or a maker's
    name or model, which holds a capital letter or a digit."""
    if not _THE_MAKERS.search(said) or re.match(r"(?:please )?update\b", said, re.IGNORECASE):
        return False
    words = re.findall(r"[\w'-]+", said.replace("’", "'"))
    rest = [(n, word) for n, word in enumerate(words) if word.lower() not in _OF_THE_MAKERS]
    return any(word.lower() in _A_DEVICE for _n, word in rest) and all(
        word.lower() in _A_DEVICE or (n and re.search(r"[A-Z0-9]", word)) for n, word in rest)


def _query(said: str) -> str:
    """What a yes sends: the request without the words that lead up to it,
    and of one for a driver without what follows it either."""
    if not _for_a_device(said):
        return re.sub(rf"^{_LEAD}", "", said, count=1).strip()
    words = said.replace("’", "'").split()
    while words[0].lower().rstrip(",") in _LEADS_UP and not " ".join(words).lower().startswith("download page"):
        words = words[1:]
    return re.split(r",| can you | please| to me", " ".join(words))[0].strip()


def device_with_model(first: str, reply: str) -> str:
    """Complete a device lookup only with a model given as the whole reply."""
    match = re.fullmatch(
        r"(?i:it['’]s |it is |mine is |the model is |model: )(?:[Aa]n? )?"
        r"([\w-]+(?: [\w-]+){0,5})[.!]?", reply.strip())
    if not match or not any(c.isdigit() for c in match[1]):
        return ""
    if not all(re.search(r"[A-Z0-9]", word) for word in match[1].split()):
        return ""
    said = _said(first)
    if not _for_a_device(said) or turn_forbids_tools(first):
        return ""
    # Only the original request for an unnamed device. Never copy a
    # description or a different model into a new offer.
    query = _query(said)
    if any(word.lower() not in _A_DEVICE | _OF_THE_MAKERS for word in query.split()):
        return ""
    part = re.search(r"\b(?:my|the|this)\s+(\w[\w-]*)\b", query, re.I)
    if not part or part[1].lower() not in _A_DEVICE:
        return ""
    return query[:part.start()] + match[1] + " " + query[part.start(1):]


def place_reply(typed: str) -> str | None:
    """A name, an empty string for another reply, or None to ask again."""
    name = typed.strip().rstrip(".")
    tentative = re.match(r"(?:maybe|perhaps|possibly|probably)\b[, ]*", name, re.I)
    question = name.endswith("?")
    if tentative:
        name = name[tentative.end():]
    if question:
        name = name.rstrip("?").rstrip()
    if (not re.fullmatch(_PLACE, name) or turn_forbids_tools(typed)
            or re.match(r"(?:yes|no|stop|cancel|thanks?|please|ok(?:ay)?|never|open|run|start|help|forget)\b",
                        name, re.I)):
        return ""
    return None if tentative or question else name


def asks_the_web(typed: str) -> bool:
    """Whether the whole of a request asks what this route offers to search for."""
    said = _said(typed)
    for form in _FORMS:
        found = form.fullmatch(said)
        if found is None:
            continue
        parts = found.groupdict()
        if (_a_shop(parts.get("shop") or "Shop") and (parts.get("thing") is None or _sought(parts["thing"]))
                and (parts.get("named") is None or any(_one(word) in _SHOPS for word in parts["named"].lower().split()))):
            return True
    return _for_a_device(said)


def _of_a_program(router, typed: str) -> bool:  # noqa: ANN001
    """Whether the request closes on the name of a package that pkm knows
    ("what can I do in GIMP"): that is no town, and no question for the web."""
    found = re.search(r"\b(?:in|at|near|around) ([A-Z][\w+-]*)$", _said(typed))
    try:
        return found is not None and (router._pkm_record.installed(found[1].lower()) is not None
                                      or router._pkm_record.index_entry(found[1].lower()) is not None)
    except package_questions.RecordUnreadable:
        return False


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    tools = getattr(router, "_tools", None)
    if tools is None or "web_search" not in tools.get_all_names() or not asks_the_web(typed):
        return None
    if _of_a_program(router, typed):
        return None
    if turn_forbids_tools(typed):
        router._conv.pending_search_offer = None
        text = ("That stands outside this machine, and your message asks me not to use tools, so I have not searched for it. "
                "Ask for the search on its own and I will run it.")
    else:
        text = router._offer_a_held_search(turn.user_input, _query(_said(typed)))
    router._append_history(turn.original_input, text)
    result = walk.RouteResult(text=text, source="web_offer", handled=True,
                              answer_linkage=walk.AnswerLinkage(kind="code", renderer="held_search_offer"))
    router._record(result, turn.t0, "web_offer")
    return result
