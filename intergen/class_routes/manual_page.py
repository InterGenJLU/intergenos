"""The route of the manual: a question that a page of the installed manual
answers is answered by the model from that page alone, and the page is cited.

The page is the one the manual's own search hands over (intergen.wiki_retrieval:
by meaning and by the request's own words, above both its floors), verified
against the signed manifest. Neither the notes on installed tools, nor a reading
of this machine, nor a tool stands in front of it. A how-to of our own does: it
was checked by hand, and where the explain entry has one the turn is the ladder's.

It takes a question, or a request to be told: never a request to do something,
which has its card in the ladder, and never a question about what is the
person's own, which this machine or the memory answers. Where the search hands
over no page the route has no answer and the walk goes on as without it, so no
page about something else is put in front of the model for the kind's sake. One
request is answered here all the same: one that names the manual itself is told
that no page of it was found, and is not left to an answer that would claim one.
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
_THE_MANUAL = re.compile(r"\b(?:manual|wiki|guides?|handbook|documentation|docs|faq)\b", re.IGNORECASE)
_NO_PAGE = ("I searched the installed manual and found no page that answers this. To look through it yourself, open "
            "`/usr/share/doc/intergenos/wiki/index.html`; the same pages are at the "
            f"[InterGenOS wiki]({WIKI_URL_BASE}).")


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    if not _ASKS.search(typed) or _THEIR_OWN.search(typed.strip()):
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
    if (not _THE_MANUAL.search(typed) or manual is None or not manual.available
            or manual.retrieve(turn.user_input) is not None):
        return None
    return asked.answered(router, turn, _NO_PAGE, "manual_page")
