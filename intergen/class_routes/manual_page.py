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
one goes on as without the route. A word before "manual" or behind "docs for"
names one where pkm or a man page of this machine knows a program by it, or it
is another system's name. A subject is no such word ("the firewall
documentation", "the recovery manual"), and neither is what a page of ours is
called by: that one of them is a program's name too says nothing.
"""

from __future__ import annotations

import glob
from pathlib import Path
import re

from intergen.class_routes import asked
from intergen.package_questions import RecordUnreadable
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
# manual's own parts among it: the words between it and the book say whose it
# is, or what it is about ("the arch wiki", "the disk encryption manual").
_BEFORE_OURS = (rf"(?:{_OURS}|install(?:er|ation)?|packag(?:es?|ing)|gpu|security|sysadmin|network(?:ing)?|troubleshooting"
                r"|dev(?:eloper)?|community|the|an?|any|some|no|this|that|your|our|its|each|every|which|what|right|other|own"
                r"|users?|main|full|whole|complete|entire|installed|local|offline|online|official|and|or|in|from|of|to|by|on"
                r"|per|with|through|via|is|are|does|do|did|has|have|check|search|read|open|see|use|find|show|consult|browse|if)")
_ANOTHERS = re.compile(
    r"\bman ?pages?\b"
    rf"|\bmy (?!{_OURS}\b)(?:(?!(?:the|your|this)\b)[\w.+-]+ ){{0,2}}{_BOOK}\b"
    rf"|\b{_BOOK}(?: pages?)? (?:for|of) my (?!{_OURS}\b)"
    rf"|\b(?!(?:what|that|it|where|who|how|here|there|let|{_OURS})['’]s)[\w.+-]+['’]s (?:[\w.+-]+ )?{_BOOK}\b", re.IGNORECASE)
# The words that say whose a manual is, or what it is about.
_WHOSE = (re.compile(rf"(?<![\w.+'’-])((?:(?!{_BEFORE_OURS} )[\w.+-]+ ){{1,3}})(?:manual|wiki|documentation|docs|faq)\b", re.IGNORECASE),
          re.compile(rf"\b{_BOOK}(?: pages?)? (?:for|of) ((?:(?!(?:and|or|to|in|on|with|from|that|which|is|are|does|do|say)\b)[\w.+-]+ ?)"
                     r"{1,4})", re.IGNORECASE),
          re.compile(r"\bman (?:[1-9] )?([a-z0-9][\w.+-]*)", re.IGNORECASE))
_ANOTHER_SYSTEM = frozenset(
    "arch manjaro debian ubuntu mint fedora redhat rhel centos suse opensuse gentoo nixos nix alpine void slackware lfs blfs "
    "freebsd openbsd windows microsoft macos mac apple android gnome kde wikipedia".split())
# Programs whose names are as well what a person asks the manual about.
_A_SUBJECT_TOO = frozenset(
    "boot chronicle date display file files forge install link locale login mount patch pkm screen script sleep snapshot test time "
    "top training update users what when where who why how is this that".split())
_MAN = Path("/usr/share/man")
# "look in the manual for backups": what stands behind this "for" is looked for.
_LOOKED_IN = re.compile(rf"\b(?:search|check|look|scan|browse|consult|go)\b[^.?!:]{{0,30}}?\b{_BOOK}(?= for\b)", re.IGNORECASE)
# Ours by name. What is done by hand is manual too, and names no book.
_NAMES_OURS = re.compile(
    r"\b(?:the|this|that|your|our|its|which)\b(?: (?!(?:to|on|in|by|from|with|for|of|is|are|do|does)\b)[\w&'’-]+){0,3}?"
    rf" {_BOOK}\b(?! (?:install|partition|set|config|mode|way|step|update))|\bintergenos(?:['’]s)? {_BOOK}\b", re.IGNORECASE)
_NO_PAGE = ("I searched the installed manual and found no page that answers this. To look through it yourself, open "
            "`/usr/share/doc/intergenos/wiki/index.html`; the same pages are at the "
            f"[InterGenOS wiki]({WIKI_URL_BASE}).")


def _a_program(router, word: str) -> bool:  # noqa: ANN001
    """Whether pkm or a man page of this machine knows a program of the name."""
    try:
        if router._pkm_record.index_entry(word) or router._pkm_record.installed(word):
            return True
    except RecordUnreadable:
        pass
    return any(next((_MAN / section).glob(f"{glob.escape(word)}.*"), None) for section in ("man1", "man8"))


def _another_manual(router, typed: str) -> bool:  # noqa: ANN001
    """Whether the request names a manual that is not this system's."""
    typed = _LOOKED_IN.sub("the manual,", typed)
    if _ANOTHERS.search(typed):
        return True
    ours = _A_SUBJECT_TOO.union(*(re.findall(r"[a-z]+", page.lower()) for page in getattr(router._wiki_retrieval, "pages", ())))
    words = {word.strip(".") for form in _WHOSE for found in form.findall(typed) for word in found.lower().split()}
    return any(word in _ANOTHER_SYSTEM or word not in ours and _a_program(router, word) for word in words if len(word) > 1)


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    if (not (_ASKS.search(typed) or _LOOKED_IN.search(typed)) or _THEIR_OWN.search(typed.strip())
            or _another_manual(router, typed)):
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
