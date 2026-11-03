# SPDX-License-Identifier: GPL-3.0-or-later
"""Measured admission accounting for local generation retries."""
from __future__ import annotations

from contextlib import contextmanager
import contextvars
import math
import time

DEFAULT_RESPONSE_WINDOW_S = 300.0
REPLY_MARGIN_S = 20.0
_DEADLINE = contextvars.ContextVar('intergen_local_response_deadline', default=None)


@contextmanager
def response_window(seconds=DEFAULT_RESPONSE_WINDOW_S):
    """Charge local retry planning to the enclosing request, including routing."""
    deadline = time.monotonic() + seconds
    outer = _DEADLINE.get()
    token = _DEADLINE.set(min(deadline, outer) if outer is not None else deadline)
    try:
        yield
    finally:
        _DEADLINE.reset(token)


def response_deadline(started):
    """A standalone caller gets the same window as a bound request."""
    bound = _DEADLINE.get()
    return bound if bound is not None else started + DEFAULT_RESPONSE_WINDOW_S


def retry_plan(started, deadline, completed_count, retry_limit):
    """Scale the observed attempt by the requested output count.

    The whole attempt is charged, including prompt evaluation: no prompt-cache
    speedup is assumed. This is an admission estimate at the observed rate,
    not a transport deadline or a guarantee that the next rate stays constant.
    Missing or invalid counts cannot certify that another attempt will fit.
    """
    now = time.monotonic()
    observed = now - started
    remaining = max(0.0, deadline - now)
    measured = (math.isfinite(observed) and observed > 0
                and isinstance(completed_count, int)
                and not isinstance(completed_count, bool) and completed_count > 0)
    estimated = observed * retry_limit / completed_count if measured else None
    fits = estimated is not None and math.isfinite(estimated) and estimated <= remaining
    reason = ('response_window_spent' if remaining <= 0 else
              'unmeasured_completion_rate' if not measured else
              'fits_observed_rate' if fits else 'retry_exceeds_remaining_window')
    return {'verdict': 'admit' if fits else 'skip', 'reason': reason,
            'observed_attempt_seconds': observed, 'completed_count': completed_count,
            'retry_limit': retry_limit, 'estimated_retry_seconds': estimated,
            'remaining_seconds': remaining}
