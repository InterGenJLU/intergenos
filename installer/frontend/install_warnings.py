# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""The install's warnings, ordered for the person who reads them at the end.

run_install (installer/backend/install.py) records every non-fatal problem as a
plain string on InstallResult.warnings. Six of them leave the installed system
less safe than the person chose, and each needs the person to act: an SSH
public key that was refused, SSH password authentication left on where a key
was given, earlier Machine Owner Keys still trusted, a MOK enrollment not
queued, a test account left on the target, and a failed scrub of those
accounts. The strings carry no category, so the six are recognised by the
words each one begins with, as install.py writes them.

Both final screens, the graphical Done page and the text installer's closing
summary, read this ONE module: they list the six first, then the rest, each in
the backend's own words, under a title that names how many there are.
tests/installer/test_the_install_warnings_security_sites.py reads every
warning install.py can record and fails unless exactly the six classify as
security-relevant here.
"""

#: The words each security-relevant warning begins with (install.py writes
#: them; the test above holds the full text of each).
SECURITY_LEADING_WORDS = (
    "SSH public key not installed — ",
    "no usable SSH public key was installed, so password authentication is "
    "still enabled for SSH",
    "retiring earlier Machine Owner Keys did not happen",
    "MOK enrollment queueing failed",
    "LFS test account(s) ",
    "test-account scrub failed",
)

SECURITY_HEADING = "Security — act on these first:"
OTHER_HEADING = "Other warnings:"
#: The heading when none of the warnings is security-relevant.
WARNINGS_HEADING = "Warnings:"


def is_security_relevant(warning):
    """True for a warning that leaves the system less safe than chosen."""
    return str(warning).startswith(SECURITY_LEADING_WORDS)


def security_first(warnings):
    """(security-relevant, other): every warning, each list in the order the
    install recorded them."""
    texts = [str(w) for w in warnings or ()]
    security = [w for w in texts if is_security_relevant(w)]
    other = [w for w in texts if not is_security_relevant(w)]
    return security, other


def headed_groups(warnings):
    """[(heading, warnings)]: the security-relevant group first, then the
    rest; a group with nothing in it is left out."""
    security, other = security_first(warnings)
    groups = []
    if security:
        groups.append((SECURITY_HEADING, security))
    if other:
        groups.append((OTHER_HEADING if security else WARNINGS_HEADING, other))
    return groups


def count_phrase(count):
    """'1 warning', '5 warnings'."""
    return f"{count} warning" if count == 1 else f"{count} warnings"


def completion_title(count):
    """The success title: a plain 'Install complete' only when nothing was
    recorded, so a success is never reported unqualified beside a warning."""
    if not count:
        return "Install complete"
    return f"Install complete, with {count_phrase(count)}"
