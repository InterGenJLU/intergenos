# SPDX-License-Identifier: GPL-3.0-or-later
"""Conditions in a request to find a personal file, independent of the reader."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, timedelta

# A place can introduce the search or qualify its object. A file type alone
# with no further condition belongs to the existing collection reader.
_LOCATION = (r"(?:my |our |the )?(?P<place>home|downloads|desktop|documents|pictures|"
             r"music|videos)(?: folder| directory)?")
_ACTION = (r"(?:find(?: me)?|locate|look for|search for|show(?: me)?|list|where(?: is|'s| are)"
           r"|where can i find|do i have|have i got|is there|are there|what|which)")
_OPENING = re.compile(
    r"(?:(?:please|can you|could you|would you|will you|i want to|i need to|help me|tell me)[, ]+)*")
_ENDING = re.compile(r"(?:[, ]+(?:for me|please|thanks|thank you))*[.?! ]*$")
_PERSONAL = (r"(?:agreements?|receipts?|invoices?|contracts?|checklists?|budgets?|"
             r"statements?|reports?|essays?|letters?|drafts?|notes?|plans?|leases?|"
             r"spreadsheets?|resumes?|résumés?|certificates?|returns?|tickets?)")
# Free words describe a name or a topic only inside a complete local request.
# Other sources, another clause and instructions about how to act stay out.
_OTHER = re.compile(
    r"\b(?:and|or|then|also|except|but|without|never|not|don't|instead|only|"
    r"online|web|internet|google|website|server|phone|cloud|external|remote|usb|"
    r"package|packages|pkm|trash|hidden|passwords?|credentials?|secrets?|"
    r"install|open|delete|remove|send|email|mail|move|copy|write|save|print|run|"
    r"upload|share|edit|rename|erase|execute|other|another)\b")
_TERM = re.compile(r"[\w][\w-]*(?: [\w][\w-]*){0,7}")
_BASE_VERB = r"(?:save|change|modify|download|edit)"
_PAST_VERB = r"(?:saved|changed|modified|downloaded|edited)"
_WHEN = r"today|yesterday|(?:this|last) (?:week|month|year|summer|winter|spring|autumn|fall)"
_FILE = r"(?:files?|documents?|pdfs?|pdf files?|pictures?|photos?|images?|videos?|text files?|notes?)"


def _term(words: str) -> str:
    return re.sub(r"^(?:the|a|an|my|our) ", "", words.strip("\"'“”‘’"))


@dataclass(frozen=True)
class Search:
    place: str = "home"
    words: str = ""
    kind: str = ""
    when: str = ""
    mode: str = "name"

    def score(self, text: str) -> int:
        """Match words across filename separators, preserving a literal phrase."""
        if not self.words:
            return 1
        text = text.casefold()
        if self.mode == "exact":
            return int(self.words in text)
        if self.mode == "contents":
            return int(self.words in " ".join(text.split()))
        parts = re.findall(r"[^\W_]+", self.words)
        if not parts:
            return 0
        hits = sum(_stem(part) in text for part in parts)
        return hits if self.mode == "nearest" or hits == len(parts) else 0


def _stem(part: str) -> str:
    if part == "taxes":
        return "tax"
    return part[:-1] if len(part) > 4 and part.endswith("s") and not part.endswith(("ss", "us", "is")) else part


def _kind(noun: str) -> str:
    noun = noun.removesuffix(" files").removesuffix(" file").removesuffix("s")
    return {"file": "", "document": "", "note": "text"}.get(noun, noun)


def requested(text: str) -> Search | None:
    """Recognise an entire search before choosing a local or outside source."""
    if len(text) > 320 or "\n" in text:
        return None
    text = " ".join(text.casefold().replace("’", "'").split())
    text = _ENDING.sub("", text[_OPENING.match(text).end():])
    # A past save describes an existing file. A command to save one is a
    # separate request, even when it follows a search.
    rest = re.sub(r"^(?:where (?:did|have) i |what did i )(?:put|save) ", "", text)
    if _OTHER.search(rest.replace("a copy of ", "")):
        return None

    # The place and time can qualify each other in either order.
    place, when = "", ""
    for _ in range(2):
        location = re.search(rf" (?:in|under|inside|from|on) {_LOCATION}$", text)
        earlier = re.search(rf" (?:from )?({_WHEN})$", text)
        if location and not place:
            place, text = location["place"], text[:location.start()]
        elif earlier and not when:
            when, text = earlier[1], text[:earlier.start()]
        else:
            break
    if when:
        if re.fullmatch(rf"what (?:did i {_BASE_VERB}|have i {_PAST_VERB})", text):
            return Search(place or "home", when=when)
        text = re.sub(rf" (?:that |which )?(?:did i {_BASE_VERB}|"
                      rf"(?:(?:have i|i|i've|i have|were|were last|i last) )?{_PAST_VERB})$", "", text)

    placed = re.fullmatch(rf"(?:search|look|check|find)(?: in| through)? {_LOCATION} for (.+)", text)
    if placed:
        if place:
            return None
        place, subject = placed["place"], placed[2]
    else:
        inside = re.fullmatch(r"(?:search|check|look (?:in|through)) (?:my|our) (files|notes|text files) for (.+)", text)
        saved = re.fullmatch(r"where (?:did|have) i (?:put|save|saved|keep|store|stored|download|downloaded) (.+)", text)
        if inside:
            subject = f"{inside[1]} containing {inside[2]}"
        elif saved:
            subject = f"file named {_term(saved[1])}"
        else:
            action = re.fullmatch(rf"(?:{_ACTION}|search(?= my )) (.+)", text)
            if not action:
                return None
            subject = action[1]
    result = _subject(subject, place or "home", scoped=bool(place), dated=bool(when))
    if result and when:
        return replace(result, when=when)
    return result


def _search(words: str, place: str, *, kind: str = "", mode: str = "name") -> Search | None:
    words = words.strip("\"'“”")
    if not _TERM.fullmatch(words):
        return None
    return Search(place, words, kind, mode=mode)


def _subject(subject: str, place: str, *, scoped: bool, dated: bool) -> Search | None:
    subject = re.sub(r"^(?:all |any |some )?(?:of )?(?:a copy of )?(?:an? |the |my |our )?", "", subject)
    if (dated or scoped) and re.fullmatch(_FILE, subject):
        return Search(place, kind=_kind(subject))
    if dated and re.fullmatch(_PERSONAL, subject):
        return _search(subject, place)
    if renamed := re.fullmatch(rf"({_FILE}) (?:that )?i renamed (?:after|before|during) (?:the |my )?\w+", subject):
        return Search(place, kind=_kind(renamed[1]), mode="rename")
    if match := re.fullmatch(rf"({_FILE}) (?:that |which |i wrote )?(mentions?|contains?|about|containing) (.+)", subject):
        kind = _kind(match[1])
        mode = "topic" if match[2] == "about" else "contents"
        words = re.sub(r"^(?:the )?(?:exact )?(?:words?|phrase) ", "", match[3])
        return _search(_term(words), place, kind=kind, mode=mode)
    if match := re.fullmatch(rf"({_FILE}) (?:with|having) (.+) in (?:its|their|the) names?", subject):
        phrase = re.sub(r"^(?:the )?(?:exact )?(?:words?|phrase) ", "", match[2])
        return _search(phrase, place, kind=_kind(match[1]), mode="exact")
    if match := re.fullmatch(rf"({_FILE}) (?:called|named) (.+)", subject):
        return _search(match[2], place, kind=_kind(match[1]))
    if match := re.fullmatch(r"(?:closest|nearest) match (?:to|for) (.+?) (?:filename|file name)", subject):
        return _search(_term(match[1]), place, mode="nearest")
    if match := re.fullmatch(r"(?:draft )?(?:letter|note) (?:i wrote )?(?:to|for|from) (.+)", subject):
        return _search(_term(match[1]), place, mode="correspondent")
    if scoped or re.fullmatch(rf"(?:[\w-]+ ){{1,4}}{_PERSONAL}", subject):
        return _search(subject, place)
    return None


def period(when: str, today: date) -> tuple[date, date]:
    """Half-open local calendar interval. Last summer is the last complete one."""
    day = timedelta(days=1)
    if when in ("today", "yesterday"):
        start = today if when == "today" else today - day
        return start, start + day
    which, unit = when.split()
    if unit == "week":
        start = today - timedelta(days=today.weekday() + (7 if which == "last" else 0))
        return start, start + timedelta(days=7)
    if unit == "month":
        start = today.replace(day=1)
        if which == "last":
            start = (start - day).replace(day=1)
        return start, (start + timedelta(days=32)).replace(day=1)
    if unit == "year":
        year = today.year - (which == "last")
        return date(year, 1, 1), date(year + 1, 1, 1)
    month = {"spring": 3, "summer": 6, "autumn": 9, "fall": 9, "winter": 12}[unit]
    year = today.year - (which == "last" and today.month < month + 3)
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 3, 1)
    if which == "last" and end > today:
        return start.replace(year=year - 1), end.replace(year=end.year - 1)
    return start, end
