# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Phone-a-Friend consent modal — show-before-send (Sentinel design plan §4).

The consent surface for the consent-first escalation: BEFORE any conversation
content leaves the machine for the user's configured frontier model, show the
user the EXACT outbound content + the destination provider and require an explicit
Send. This is the show-before-send seam the security review requires: the genuine
initial human-authorized hop is NOT egress-scanned (decision #6), so its entire
safety rests on the human actually SEEING what is about to be sent — including any
secret already sitting in the conversation — before they authorize it.

Why a standalone helper and not review_modal.prompt_review: that surface is coupled
to (ToolCall, DispatchDecision) — the AI-6 dispatch-review domain. Phone-a-friend
consent is a different decision (an egress payload + a provider, Send/Cancel), so it
gets its own modal but REUSES review_modal's proven session-detect + zenity-primary +
libnotify-degrade discipline.

Fail-closed: anything other than an explicit Send is denied. zenity
unavailable / session inactive / notify-send unavailable / any error -> deny.
An egress to a third party must never default to send, and the dialog this
module opens must not carry the send as its default response: the zenity
fallback opens with Send disabled and a box the person ticks to say they have
read the content, which is the only thing that enables it.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from typing import Callable

# Reuse review_modal's session-active probe so the two consent surfaces behave
# identically about when a GUI modal is reachable vs the console path.
from intergen import consent_dialog, consent_dialog_proto, eval_consent
from intergen.consent_dialog_sanitize import sanitize_as_block, sanitize_on_one_line
from intergen.review_modal import _session_active

logger = logging.getLogger(__name__)

# WHAT THE CONSENT STEP ESTABLISHED, for a caller that passes ``outcome=[]``.
# A send that did not happen has two different causes, and the reply must say
# which: the person saw the content and did not send it, or the content could
# not be shown to them at all (no unlocked desktop session, or no dialog could
# open) and so nobody was asked. Until 2026-09-22 both came back as the same
# False and both callers told the person "Cancelled", which records a refusal
# the product made on its own behalf as the person's decision.
SEND = "send"
DECLINED = "declined"
NOT_SHOWN = "not-shown"
TOO_LARGE = "too-large"
DIALOG_FAILED = consent_dialog.CONSENT_DIALOG_FAILED
DIALOG_TIMED_OUT = consent_dialog.CONSENT_DIALOG_TIMED_OUT
# The request the consent was for ended before an answer was taken (on the web
# surface, a door that ends the conversation it was asked from): the question
# was withdrawn, and it counts as no consent. Neither the person's decline nor
# a send nobody was asked about; no reply carries it, because its caller has
# ended.
WITHDRAWN = "withdrawn"
# A dialog the consent step had to take down (withdrawn, unanswered at its
# deadline, or never rendered) could not be verified closed: it may still be on
# screen. No consent, nothing sent, no fallback opened beside it; never recorded
# as a withdrawal, a decline or a dialog that could not be shown.
NOT_TAKEN_DOWN = "not-taken-down"

DECLINED_SENTENCE = "Cancelled — nothing was sent to the frontier model."
NOT_SHOWN_SENTENCE = (
    "Not sent — there was no way to show you the content for review first "
    "(no unlocked desktop session, or no dialog could open), so nothing was "
    "sent to the frontier model.")
TOO_LARGE_SENTENCE = (
    "Not sent — the content is too large to show you in full for review first "
    f"(over {consent_dialog_proto.MAX_PAYLOAD_BYTES:,} bytes), so nothing was "
    "sent to the frontier model.")
NOT_TAKEN_DOWN_SENTENCE = (
    "Not sent — the review dialog could not be closed, so nothing was sent to "
    "the frontier model; if it is still on screen, answering it sends nothing.")
DIALOG_FAILED_SENTENCE = (
    "Not sent — the review window failed before an answer could be confirmed. "
    "Nothing was sent to the frontier model.")
DIALOG_TIMED_OUT_SENTENCE = (
    "Not sent — the review window reached its deadline without a confirmed "
    "answer. Nothing was sent to the frontier model.")

# WHAT THE PERSON DOES IN THE FALLBACK DIALOG BEFORE A SEND IS POSSIBLE.
# The text-info dialog's default response is its OK button, labelled Send here,
# so Return on the freshly opened dialog used to send the content. This is the
# label of the box that has to be ticked first: with it the OK response opens
# DISABLED and is enabled only while the box is ticked, so the default response
# cannot send and the person states that they have read what is about to leave.
REVIEW_ACKNOWLEDGED = "I have read the content above and want to send it"

# What GTK writes to standard error when zenity cannot open a display: GTK 4
# and GTK 3 wording. GTK then exits 1, the status a Cancel also gives.
_DISPLAY_FAILURE_TEXTS = ("Failed to open display", "cannot open display")


def refusal_sentence(outcome: list) -> str:
    """The reply for a send the consent step did not allow.

    ``outcome`` is the list passed to :func:`prompt_send_consent`. Only a
    recorded NOT_SHOWN or TOO_LARGE says the person was never asked;
    DIALOG_FAILED and DIALOG_TIMED_OUT say no answer was confirmed after a
    rendered card; NOT_TAKEN_DOWN says the dialog could not be closed.
    The person's own Cancel, or a stand-in that records nothing, keeps the
    sentence this reply has always had.
    """
    if NOT_TAKEN_DOWN in outcome:
        return NOT_TAKEN_DOWN_SENTENCE
    if TOO_LARGE in outcome:
        return TOO_LARGE_SENTENCE
    if DIALOG_FAILED in outcome:
        return DIALOG_FAILED_SENTENCE
    if DIALOG_TIMED_OUT in outcome:
        return DIALOG_TIMED_OUT_SENTENCE
    return NOT_SHOWN_SENTENCE if NOT_SHOWN in outcome else DECLINED_SENTENCE


def _too_large_to_show(content: str) -> bool:
    """True when no dialog may show the content: the branded dialog refuses a
    payload over its limit rather than show part of it, and show-before-send
    forbids a truncated view anywhere. Measured as the dialog measures it."""
    return (len(content.encode("utf-8", "surrogatepass"))
            > consent_dialog_proto.MAX_PAYLOAD_BYTES)


def _display_unreachable(stderr) -> bool:
    """True when zenity's standard error says it could not open a display."""
    return isinstance(stderr, str) and any(t in stderr for t in _DISPLAY_FAILURE_TEXTS)


def _format_body(content: str, provider: str, reason: str) -> str:
    """Render the consent dialog body: destination + reason + the whole payload.

    show-before-send completeness (security review note #2): the body contains the
    FULL outbound content, never truncated. The consented hop is not egress-scanned,
    so this dialog is the ONLY thing between a secret and the network — it must show
    100% of what can leave. The scrollable --text-info dialog (not --question, whose
    text gets unwieldy and was previously display-capped below the send size) keeps an
    arbitrarily long payload fully reviewable, so SHOWN always equals SENT.

    Every field is shown through the display sanitizer the branded dialog
    applies (consent_dialog_sanitize.sanitize_for_display): a character that
    reorders, hides or does not print, in the payload, the provider or the
    reason, is shown as its 〈U+XXXX〉 badge, so the eye reads every character
    that leaves. Only the rendering changes: what is sent is the caller's
    content, untouched.

    The body is ONE text, so a line break inside a field would start a line
    of the body's own: a payload, a provider or a reason ending in a line
    break and "Why:" put a second reason on the dialog. The provider and the
    reason show their line breaks as the 〈U+000A〉 badge
    (consent_dialog_sanitize.sanitize_on_one_line); the outbound content, a
    block under its own heading, shows every line behind the block's mark
    (consent_dialog_sanitize.sanitize_as_block), a value of one line too, so
    every line of it is still shown and none can read as the body's own.
    """
    shown = sanitize_on_one_line
    lines = [
        f"InterGen wants to send the content below to your configured frontier "
        f"model ({shown(str(provider))}).",
        "",
        "This leaves your machine. Review ALL of it before allowing it —",
        "including anything sensitive already in the conversation.",
    ]
    if reason:
        lines += [f"Why: {shown(str(reason))}"]
    lines += ["", "──────── Outbound content (exactly what will be sent) ────────", "",
              sanitize_as_block(content)]
    return "\n".join(lines)


def _prompt_consent_zenity(content: str, provider: str, reason: str,
                           should_stop: Callable[[], bool] | None = None,
                           ) -> bool | str | None:
    """Synchronous zenity --text-info modal (scrollable, full payload). Returns
    True (Send) / False (Cancel), DIALOG_FAILED on another process exit,
    or None if zenity is unavailable, cannot start, or cannot open the display,
    so the caller can route to the fallback.
    Handed the caller's stop (``should_stop``), the program is killed once the
    stop is set and False is returned: the dialog withdrawn, nothing sent.

    Button mapping: --ok-label "Send" -> rc 0 (True); --cancel-label "Cancel" /
    Esc / window-close -> rc != 0 (False). The text-info dialog's default
    response is its OK button, labelled Send here, and zenity 4.2.2 applies
    --default-cancel to question dialogs only — so passing that flag here, as
    this code did, left the send as the response a bare Return activates on a
    dialog nobody had read yet. What this dialog type does honour is
    --checkbox: zenity disables the OK response while the dialog is built and
    re-enables it only from the box's own state, so the default response cannot
    send until the person ticks REVIEW_ACKNOWLEDGED. A display zenity cannot
    open also exits 1; its warning on standard error tells it apart, and that
    case returns None (nothing was shown).

    The call carries the deadline the branded dialog already carries,
    ``consent_dialog_proto.POST_RENDER_DEADLINE_SECONDS`` — the same constant,
    read from there rather than restated, whose own comment says the branded
    path and the fallback expire identically. They did not: this call had no
    deadline at all, so a dialog program that never returned held the calling
    thread for as long as the process lived, with no record anywhere that a
    person had been asked and had not answered. At the deadline the program is
    taken down and the answer is None, which the caller records as the content
    not having been shown — never as the person's decline, and never as a
    send. Every run, with a stop or without, goes through
    ``consent_dialog.run_bounded``, whose teardown is the branded dialog's (a
    kill, a bounded reap and a poll): subprocess.run's own waited for the
    killed program without a bound. A program that cannot be verified ended
    raises ``consent_dialog.DialogNotTakenDown``.
    """
    zenity = shutil.which("zenity")
    if zenity is None:
        logger.warning("zenity not found — routing phone-a-friend consent to fallback")
        return None
    body = _format_body(content, provider, reason)
    card_id = consent_dialog.new_card_id()

    def no_answer(outcome: str, visibility: str, reason: str) -> None:
        consent_dialog.record_card_answer(
            card_id, "desktop_zenity", "send_consent", None, outcome,
            visibility=visibility, reason=reason, provider=provider)

    try:
        # --text-info renders a SCROLLABLE view of the full body fed on stdin, so the
        # entire outbound payload is reviewable regardless of length (note #2: SHOWN ==
        # SENT). Send/Cancel via ok/cancel labels. --checkbox is what makes the send
        # something the person has to reach for: zenity opens the OK response disabled
        # and enables it from the box alone, so the dialog's default response is not a
        # send. --default-cancel is NOT passed: a text-info dialog in zenity 4.2.2
        # ignores it (it applies to question dialogs only), and a flag that reads as a
        # safeguard while doing nothing is worse than its absence.
        argv = [
            zenity, "--text-info",
            "--title=InterGen — send to your frontier model?",
            "--width=760", "--height=520",
            "--ok-label=Send",
            "--cancel-label=Cancel",
            f"--checkbox={REVIEW_ACKNOWLEDGED}",
        ]
        # The stop is passed only when the caller hands one.
        stop_kwargs = {} if should_stop is None else {"should_stop": should_stop}
        result = consent_dialog.run_bounded(
            argv, input=body,
            timeout=consent_dialog_proto.POST_RENDER_DEADLINE_SECONDS,
            **stop_kwargs)
        if result is None:
            logger.info("consent: the request this dialog asked about has "
                        "ended — the dialog was withdrawn; nothing sent")
            no_answer(WITHDRAWN, "unknown", "withdrawn")
            return False
    except subprocess.TimeoutExpired:
        # Nobody answered inside the deadline. The runner has taken the
        # dialog program down and verified it ended, so nothing is left
        # holding the display or the payload. This is not the person's Cancel.
        # zenity gives no render marker here, so glass marks visibility unknown;
        # the caller's existing fallback still reports NOT_SHOWN.
        logger.error("zenity did not return within %.0fs — the dialog was killed "
                     "at the deadline and nothing was sent; no answer was "
                     "confirmed and visibility is unknown",
                     consent_dialog_proto.POST_RENDER_DEADLINE_SECONDS)
        no_answer(DIALOG_TIMED_OUT, "unknown", "deadline")
        return None
    except OSError as e:
        # zenity could not be started, so nothing was shown and nobody was
        # asked: that is the fallback's case (a notification, no send), not a
        # Cancel. Returning False here told the person they had cancelled.
        logger.error("zenity invocation failed: %s — no dialog could open; "
                     "routing to the fallback (no send)", e)
        no_answer(NOT_SHOWN, "not_shown", "invocation_failed")
        return None
    if result.returncode != 0 and _display_unreachable(result.stderr):
        # GTK exits 1 when it cannot open the display, the status a Cancel
        # also gives. Nothing was shown, so nobody was asked: the fallback's
        # case, not a Cancel. Until 2026-09-22 this told the person they had
        # cancelled.
        logger.error("zenity could not open the display — no dialog could "
                     "open; routing to the fallback (no send)")
        no_answer(NOT_SHOWN, "not_shown", "display_unavailable")
        return None
    if result.returncode not in (0, 1):
        logger.error("zenity exited %d without a Send or Cancel — nothing sent",
                     result.returncode)
        no_answer(DIALOG_FAILED, "unknown", "process_error")
        return DIALOG_FAILED
    # Only a clean Send or Cancel response establishes that zenity showed its
    # card. Other exits and diagnostic stderr cannot certify a human answer.
    if result.returncode in (0, 1) and not (result.stderr or "").strip():
        consent_dialog.record_card_shown(
            card_id, "desktop_zenity", "send_consent",
            {"title": "InterGen — send to your frontier model?",
             "body": body, "buttons": ["Send", "Cancel"],
             "checkbox": REVIEW_ACKNOWLEDGED},
            "response_no_stderr", provider=provider)
        consent_dialog.record_card_answer(
            card_id, "desktop_zenity", "send_consent",
            "send" if result.returncode == 0 else "cancel",
            "approved" if result.returncode == 0 else "declined",
            provider=provider)
    elif (result.stderr or "").strip():
        no_answer("unverified_response", "unknown", "diagnostic_stderr")
    return result.returncode == 0


def _prompt_consent_libnotify(provider: str) -> bool:
    """Headless / no-zenity fallback. We cannot render a full reviewable payload
    in a notification, and show-before-send REQUIRES the user actually see the
    content — so the fallback fails CLOSED (no send) and tells the user to retry
    in an active graphical session. A best-effort notification explains why.

    Returns False always (deny): an unattended egress to a third party must never
    proceed without the human having seen the content.

    notify-send is given five seconds, as the review gate gives it, through
    the dialogs' bounded runner: it had no bound at all, so a notification
    program that never returned held the consent step with it. The provider
    is shown through the display sanitizer, as every field of the send's
    dialogs is.
    """
    notify_send = shutil.which("notify-send")
    if notify_send is not None:
        shown_provider = sanitize_on_one_line(str(provider))
        try:
            consent_dialog.run_bounded(
                [
                    notify_send, "--urgency=critical",
                    "InterGen — frontier-model send blocked",
                    (f"A phone-a-friend send to {shown_provider} needs your review, but no "
                     "graphical prompt is available. Nothing was sent. Retry in an "
                     "active desktop session so you can review the content first."),
                ],
                timeout=5, what="notify-send",
                consequence="it may still be running; nothing sent",
            )
        except (subprocess.TimeoutExpired, OSError,
                consent_dialog.DialogNotTakenDown) as e:
            logger.error("notify-send failed: %s", e)
    logger.warning("phone-a-friend consent unavailable (no session/zenity); "
                   "denied — show-before-send cannot be honored headless")
    return False


def prompt_send_consent(content: str, provider: str, reason: str = "", *,
                        outcome: list | None = None,
                        should_stop: Callable[[], bool] | None = None) -> bool:
    """Show-before-send consent gate. Return True only on an explicit human Send.

    Routes to the branded GTK send-confirm dialog when the desktop session is
    active (zenity as fallback), else the fail-closed libnotify path. Fail-closed
    everywhere: the only path to True is the user clicking Send on a dialog that
    showed them the full outbound content.

    ``outcome``, when a list is passed, receives exactly one of SEND, DECLINED,
    NOT_SHOWN, TOO_LARGE, DIALOG_FAILED, DIALOG_TIMED_OUT, WITHDRAWN or
    NOT_TAKEN_DOWN, so a caller can tell the person WHY nothing was sent.
    It is a list the caller owns rather than a new return type, so every
    existing caller and stand-in returning plain True or False keeps working.
    NOT_SHOWN is recorded when
    no dialog showed the content: no unlocked desktop session, or neither
    dialog could open (zenity unable to open the display included). TOO_LARGE
    is recorded, before any dialog starts, when the content is over the size a
    dialog may show in full. The unattended evaluation responder's refusal is
    recorded as DECLINED — it stands in for the person, by design. The branded
    dialog reports a crash and its deadline, both after it has shown the
    content, distinctly from the person's Cancel; neither authorizes a send.

    ``should_stop``, when given, is the caller's stop: a callable that returns
    True once the request this consent is for has ended (on the web surface,
    a door that ends the conversation it was asked from). Once it is set the
    question is withdrawn: no dialog opens if it is set before one would, an
    open dialog is taken down (its program killed, and no fallback opens in
    its place), and an answer given as it is set is not taken. It counts as
    no consent and is recorded as WITHDRAWN. A caller that hands no stop (the
    command line, the bus) is asked exactly as before.
    """
    allowed = _ask(content, provider, reason, should_stop)
    if outcome is not None:
        outcome.append(allowed)
    return allowed == SEND


def _withdrawn(should_stop: Callable[[], bool] | None) -> bool:
    """True once the caller's stop is set: the request has ended, and the
    question with it."""
    if should_stop is None or not should_stop():
        return False
    logger.info("consent: the request this consent was for has ended — the "
                "question is withdrawn; nothing sent")
    return True


def _ask(content: str, provider: str, reason: str,
         should_stop: Callable[[], bool] | None = None) -> str:
    """The consent outcome, including failures distinct from a human Cancel."""
    if _withdrawn(should_stop):
        return WITHDRAWN
    # A caller that hands no stop makes exactly the calls it made before.
    stop_kwargs = {} if should_stop is None else {"should_stop": should_stop}
    # Eval-mode deny-and-record. UNARMED in production, where this guard is False
    # and the function continues into the identical code path below — so shipped
    # consent behavior is unchanged. When an unattended baseline run has armed the
    # responder, the send is refused immediately and recorded, rather than raising
    # a dialog no one is present to answer. The responder can only ever return
    # False here, so this branch cannot authorize an egress.
    if eval_consent.is_armed():
        return SEND if eval_consent.send_verdict(content, provider, reason) else DECLINED
    if _too_large_to_show(content):
        # No dialog may show part of the content, so nobody can be asked.
        # Until 2026-09-22 the branded dialog's refusal came back as the same
        # False as a Cancel and the person was told they had cancelled. No
        # desktop notification: it tells the person to retry in a desktop
        # session, which cannot help here.
        logger.warning(
            "consent: outbound payload exceeds %d bytes — not sent; no dialog "
            "may show a truncated view, so nobody was asked",
            consent_dialog_proto.MAX_PAYLOAD_BYTES)
        return TOO_LARGE
    if _session_active():
        # Log the path BEFORE the blocking modal (same SSH-observable proof signal
        # as review_modal — invariant #7): the dialog blocks on a click, so an
        # after-the-fact log would never fire without interaction.
        logger.info(
            "consent: session active — rendering the branded GTK send-confirm "
            "dialog (zenity fallback ready)")
        try:
            gtk_result = consent_dialog.run_consent_dialog(
                content, provider, reason, **stop_kwargs)
        except consent_dialog.DialogNotTakenDown:
            # The dialog could not be verified closed (logged with its pid):
            # nothing is sent, no fallback opens beside it, and the record is
            # neither a withdrawal nor a decline.
            return NOT_TAKEN_DOWN
        if _withdrawn(should_stop):
            return WITHDRAWN
        if gtk_result == DIALOG_FAILED:
            return DIALOG_FAILED
        if gtk_result == DIALOG_TIMED_OUT:
            return DIALOG_TIMED_OUT
        if gtk_result is not None:
            return SEND if gtk_result else DECLINED
        logger.warning(
            "consent: branded GTK send-confirm did not render — falling back to "
            "the zenity show-before-send modal")
        try:
            result = _prompt_consent_zenity(content, provider, reason,
                                            **stop_kwargs)
        except consent_dialog.DialogNotTakenDown:
            # As for the branded dialog: not verified closed, nothing sent.
            return NOT_TAKEN_DOWN
        if _withdrawn(should_stop):
            return WITHDRAWN
        if result == DIALOG_FAILED:
            return DIALOG_FAILED
        if result is not None:
            return SEND if result else DECLINED
    else:
        logger.warning(
            "consent: NO active session — phone-a-friend send blocked "
            "(show-before-send cannot be honored headless; nothing sent)")
    # Nothing showed the content, so nobody was asked. The fallback only
    # notifies and always denies.
    _prompt_consent_libnotify(provider)
    return NOT_SHOWN
