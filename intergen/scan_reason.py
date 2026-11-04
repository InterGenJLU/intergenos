# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""What a person or the model may read of a scan verdict's reason.

A verdict's ``reason`` is free text when a deep scanner wrote it: the
classifier's reply is generated from the very content it was asked to judge,
so its words can carry that content back into the model's context, onto the
review card, into the record a person reads with ``intergen tool-log`` and into
the log. Every text a verdict's reason reaches is therefore drawn from a closed
set:

- the floor rule's own fixed reason when the rules floor decided (each one a
  sentence written in ``intergen/scanner/local_rules.py``), else
- one fixed phrase, :data:`DEEP_SCAN_REASON`.
"""
from __future__ import annotations

from intergen.interfaces.scanner import ScanDisposition, ScanVerdict
from intergen.scanner.local_rules import LocalRulesScanner

#: The phrase shown for any verdict the rules floor did not decide: a deep
#: scanner's FLAG or BLOCK, and a deep scan that failed closed. A noun phrase,
#: as each floor sentence is, so every text that names a reason reads whole
#: ("it carries ...", "flagged as unsafe to re-enter context (...)").
DEEP_SCAN_REASON = "content the deep scan did not clear"

_FLOOR_NAME = LocalRulesScanner().name
# The floor's rule table, read (never changed) for the sentences its rules own.
_FLOOR_REASONS: frozenset[str] = frozenset(
    rule.reason for rules in LocalRulesScanner._RULES.values() for rule in rules)


def shown_reason(verdict: ScanVerdict) -> str:
    """The reason a person or the model may read for ``verdict``.

    The floor's own fixed reason when the rules floor decided, otherwise
    :data:`DEEP_SCAN_REASON`, and "" for a verdict that holds nothing back. A
    reason that is not one of the floor's sentences is never returned, so a
    scanner's free text cannot reach a text built from this.
    """
    if verdict.disposition is ScanDisposition.ALLOW:
        return ""
    if verdict.scanner == _FLOOR_NAME and verdict.reason in _FLOOR_REASONS:
        return verdict.reason
    return DEEP_SCAN_REASON
