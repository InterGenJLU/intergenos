"""The route of the manual: a question that a page of the installed manual
answers is answered by the model from that page alone, and the page is cited.

The page is the one the manual's own search hands over (intergen.wiki_retrieval:
by meaning and by the request's own words, above both its floors), verified
against the signed manifest. Neither the notes on installed tools, nor a reading
of this machine, nor a tool stands in front of it. A how-to of our own does: it
was checked by hand, and where the explain entry has one the turn is the ladder's.

It takes a question, a request to be told, or one to look in the manual: never a
request to do something, which has its card in the ladder, and never a question
about what is the person's own, which this machine or the memory answers. Where
the search hands over no page the route has no answer and the walk goes on as
without it, so no page about something else is put in front of the model for the
kind's sake. One request is answered here all the same: one that names the
manual itself is told that no page of it was found, and is not left to an answer
that would claim one.

The manual is this system's own. A program's man page, the docs of another
project and the manual of a device are none of its pages: a request that names
one goes on as without the route.
"""

from __future__ import annotations

import re

from intergen.class_routes import asked
from intergen.wiki_citations import WIKI_URL_BASE

_ASKS = re.compile(
    r"\?|\b(?:what|which|where|when|who|whose|why|how)\b|\b(?:tell|show|teach|give|walk) me\b|\bexplain\b", re.IGNORECASE)
_THEIR_OWN = re.compile(
    r"\b(?:do|did) i (?:use|have|like|prefer|own|run)\b"
    r"|^(?:(?:hey|so|and|ok|okay|please)[, ]+)*(?:is|are|am|was|were|has|have|what(?:'s|’s| is| are| was)) (?:my|this|i)\b",
    re.IGNORECASE)
# The words for a manual, and what is said of ours.
_BOOK = r"(?:manual|wiki|handbook|documentation|docs|faq|guides?)"
_OURS = (r"(?:intergenos|intergen|assistant|system|machine|computer|laptop|pc|desktop|os|distro|distribution|project"
         r"|pkm|forge|chronicle)")
# What may stand right before the word where ours is meant, the names of our
# manual's own parts among it: any other word there names whose it is ("the arch
# wiki", "the python docs", "the grep manual page").
_BEFORE_OURS = (rf"(?:{_OURS}|install(?:er|ation)?|packag(?:es?|ing)|gpu|security|sysadmin|network(?:ing)?|troubleshooting"
                r"|dev(?:eloper)?|community|the|an?|any|some|no|this|that|your|our|its|each|every|which|what|right|other|own"
                r"|users?|main|full|whole|complete|entire|installed|local|offline|online|official|and|or|in|from|of|to|by|on"
                r"|per|with|through|via|is|are|does|do|did|has|have|check|search|read|open|see|use|find|show|consult|browse|if)")
_ANOTHERS = re.compile(
    r"\bman ?pages?\b"
    rf"|\b{_BOOK}(?: pages?)? (?:for|of) (?!(?:(?:the|this|my|your) )?(?:{_OURS}|{_BOOK})\b"
    r"|(?:me|us|offline|help|more|details?|reference|beginners|new|example|instance)\b)"
    rf"|\bmy (?!{_OURS}\b)(?:(?!(?:the|your|this)\b)[\w.+-]+ ){{0,2}}{_BOOK}\b"
    rf"|\b(?!(?:what|that|it|where|who|how|here|there|let|{_OURS})['’]s)[\w.+-]+['’]s (?:[\w.+-]+ )?{_BOOK}\b"
    rf"|(?<![\w.+'’-])(?!{_BEFORE_OURS} )[\w.+-]+ (?:manual|wiki|documentation|docs|faq)\b", re.IGNORECASE)
# "look in the manual for backups": what stands behind this "for" is looked for.
_LOOKED_IN = re.compile(rf"\b(?:search|check|look|scan|browse|consult|go)\b[^.?!:]{{0,30}}?\b{_BOOK}(?= for\b)", re.IGNORECASE)
# Ours by name. What is done by hand is manual too, and names no book.
_NAMES_OURS = re.compile(
    r"\b(?:the|this|that|your|our|its|which)\b(?: (?!(?:to|on|in|by|from|with|for|of|is|are|do|does)\b)[\w&'’-]+){0,3}?"
    rf" {_BOOK}\b(?! (?:install|partition|set|config|mode|way|step|update))|\bintergenos(?:['’]s)? {_BOOK}\b", re.IGNORECASE)
_NO_PAGE = ("I searched the installed manual and found no page that answers this. To look through it yourself, open "
            "`/usr/share/doc/intergenos/wiki/index.html`; the same pages are at the "
            f"[InterGenOS wiki]({WIKI_URL_BASE}).")


def _another_manual(typed: str) -> bool:
    """Whether the request names a manual that is not this system's."""
    return bool(_ANOTHERS.search(_LOOKED_IN.sub("the manual,", typed)))


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    if (not (_ASKS.search(typed) or _LOOKED_IN.search(typed)) or _THEIR_OWN.search(typed.strip())
            or _another_manual(typed)):
        return None
    _prior, _records, _notes, how_to = router._explain_reading(turn.user_input)
    if how_to is not None:
        return None
    page = router._wiki_grounding(turn.user_input)
    if page[0] is not None:
        return router._the_models_answer(turn, page=page, kind="manual")
    # _wiki_grounding also gives none where it did not ask the search: only a
    # search that was made and handed over nothing is told as one.
    manual = router._wiki_retrieval
    if (not _NAMES_OURS.search(typed) or manual is None or not manual.available
            or manual.retrieve(turn.user_input) is not None):
        return None
    return asked.answered(router, turn, _NO_PAGE, "manual_page")
