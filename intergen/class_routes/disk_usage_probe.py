"""The route of the disk-space class: what takes the space on this machine.

The bounded disk-usage probe's own answer (ConversationRouter._da_disk_usage),
read from the turn's text as it was typed and delivered as the direct answer
delivers it: composed in code from the probe's measurement, with no dispatch
and no model. A turn that asks for a command or a figure to be explained is
taught, and nothing is measured for it. None where the probe declines: the
question names another place, or the probe cannot read.
"""

from __future__ import annotations

from intergen import router as walk


def answer(router: walk.ConversationRouter, turn: walk._LadderTurn,
           typed: str) -> walk.RouteResult | None:
    if walk._EXPLAIN_PRIOR_RE.search(typed):
        command = next((command for intent, detector, command, _render in walk._DA_LOCAL_PROBES
                        if intent == "disk_free" and detector.search(typed)), None)
        if command:
            return walk.RouteResult(
                text=f"Use `{command}` to show filesystem space.",
                source="explain", handled=True,
                answer_linkage=walk.AnswerLinkage(kind="code", renderer="command_explanation"))
        taught, _prior = router._try_explain(typed, offer_action=False)
        return taught
    # "What does eject mean on a USB drive" asks for the meaning of a word: no disk is read for it.
    if walk._DA_TEACH_GUARD_RE.search(typed):
        taught, _prior = router._try_explain(typed, offer_action=False)
        return taught
    measured = router._da_disk_usage(typed)
    if measured is None:
        return None
    return router._direct_answer_result(
        turn.user_input, measured, "disk_usage", "local", turn.t0,
        linkage=walk.AnswerLinkage(kind="code", renderer="disk_usage_probe"))
