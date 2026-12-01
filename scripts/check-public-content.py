#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Public Content Audit — CI gate for internal-process language in public repo

Scans tracked files for agent attribution names, internal-process vocabulary,
developer-host paths, and credential-like strings that shouldn't appear in
public content. Enforces canonical 10 (secrets handling) in CI.

Exit codes: 0 = clean, 1 = violations found, 2 = script error or refused input

A REFUSAL (exit 2) means the scan did not happen — it is deliberately not
exit 1, so no caller can read "the scanner would not run" as "the scanner
found something" or as a clean pass.

Options:
  --dir <path>     Scan specific directory tree (for testing fixtures). This
                   is the sanctioned way to scan a tree outside the
                   repository; --file refuses such paths.
  --file <path>    Scan specific files (repeatable). The path must live
                   inside the repository root — findings are reported as
                   repository-relative paths, so a path outside the root has
                   no honest way to be reported and is refused. It must also
                   name something this scanner can actually read: a path that
                   does not exist, a directory, a dangling symlink, or any
                   non-regular file is refused rather than skipped, because a
                   skipped input is reported as a clean scan.
  --from-ref <ref> Read file content via `git show <ref>:<file>` instead of
                   the working tree, so the audit scans the actually-being-
                   pushed bytes rather than working-tree state. In a pre-push
                   hook pass the LOCAL SHA git supplies for the ref being
                   updated, NOT HEAD: `git push origin <branch>:dev` publishes
                   <branch> while HEAD may be an unrelated checkout, so a
                   HEAD-pinned audit reads content the push is not publishing.
  --require-both   When set, must find both block and warn violations (for tests)
  --require-clean  When set, expects zero violations (for should-pass tests)
"""

import os
import re
import subprocess
import sys
import argparse
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST_FILE = Path(__file__).resolve().parent / "check-public-content.allowlist"

# Exit code for "the scanner refused to run on this input" — a bad --dir, a
# path outside the repository root, or a --file path that names something
# unreadable. Held apart from the violations exit (1) on purpose: a refusal
# reports nothing about the content, and a caller that read one as a
# detection, or as a clean scan, would be acting on a scan that never ran.
EXIT_REFUSED = 2

# ---------------------------------------------------------------------------
# PRIVATE PATTERN STORE
#
# The patterns whose TEXT names an identity — session/agent host identifiers,
# username-bearing paths, and the coined tokens blocked bare — are NOT stored
# here. They used to be, and that was the hole: this file published the exact
# strings the gate exists to keep out of public text, and SKIP_PATHS excuses
# this file from its own scan, so nothing measured the leak. They now load at
# run time from a private file outside any repository, the same arrangement the
# public-language gate already uses for its term list.
#
# What stays in this file is everything that reveals nothing on its own:
# address-class regexes, filename and path shapes, format checks, and the
# scanner's machinery.
#
# FAIL-CLOSED. A missing, unreadable, empty, malformed or short pattern file is
# a REFUSAL (exit 2 — the scan did not happen), never a scan with fewer
# patterns that prints PASS. Silently reduced coverage is the failure this
# whole gate exists to prevent, so it cannot be the failure mode of its own
# loader.
# ---------------------------------------------------------------------------
ENV_VAR_PATTERNS = "IGOS_PUBLIC_CONTENT_PATTERNS"
DEFAULT_PATTERNS_PATH = (
    Path.home() / ".config" / "intergenos" / "public-content-patterns")

# Every group the gate requires. A group that is absent, or present with zero
# entries, is a refusal: the alternative is a scan missing a whole tier that
# still reports PASS, which is indistinguishable from a clean tree.
REQUIRED_PRIVATE_GROUPS = (
    "AGENT_NAMES",
    "AGENT_ABBREV",
    "HOME_PATH",
    "FLEET_HOST_BLOCK",
)


class PatternsUnavailable(Exception):
    """The private pattern file is missing, unreadable, or unusable.

    The caller must treat this as a REFUSAL, never as a pass and never as a
    scan with a reduced pattern set."""


def resolve_patterns_path(override=None):
    """Private pattern-file path: explicit override, else env var, else default."""
    if override:
        return Path(override).expanduser()
    env = os.environ.get(ENV_VAR_PATTERNS)
    if env:
        return Path(env).expanduser()
    return DEFAULT_PATTERNS_PATH


def load_private_patterns(path):
    """Load the private pattern groups. Returns {group: [(category, regex)]}.

    Format: a group header alone on a line in [SQUARE_BRACKETS], then one entry
    per line as CATEGORY<TAB>REGEX. Blank lines and # comments are ignored. The
    regex is taken verbatim — no unquoting — so it reads exactly as it would
    inside an r"..." literal.

    Every failure raises PatternsUnavailable naming the exact path and the
    exact line, because the reader of a refusal is usually someone whose push
    just stopped and who needs to know which file to look at.
    """
    if not path.exists():
        raise PatternsUnavailable(f"pattern file not found at {path}")
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as e:
        raise PatternsUnavailable(f"pattern file unreadable at {path}: {e}") from e

    groups = {}
    current = None
    for lineno, line in enumerate(raw.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            current = stripped[1:-1].strip()
            groups.setdefault(current, [])
            continue
        if current is None:
            raise PatternsUnavailable(
                f"{path}:{lineno}: entry before any [GROUP] header")
        if "\t" not in line:
            raise PatternsUnavailable(
                f"{path}:{lineno}: expected CATEGORY<TAB>REGEX, found no tab")
        category, _, regex = line.partition("\t")
        category = category.strip()
        if not category or not regex:
            raise PatternsUnavailable(
                f"{path}:{lineno}: empty category or empty regex")
        try:
            re.compile(regex)
        except re.error as e:
            raise PatternsUnavailable(
                f"{path}:{lineno}: invalid regex for {category}: {e}") from e
        groups[current].append((category, regex))

    missing = [g for g in REQUIRED_PRIVATE_GROUPS if not groups.get(g)]
    if missing:
        raise PatternsUnavailable(
            f"{path}: required group(s) missing or empty: {', '.join(missing)}")
    return groups

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".bmp", ".webp",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".gz", ".bz2", ".xz", ".zst", ".tar", ".zip", ".7z",
    ".pdf", ".mp3", ".mp4", ".ogg", ".wav",
    ".o", ".a", ".so", ".ko", ".bin", ".exe", ".dll",
    ".pyc", ".pyo", ".class", ".jar",
    ".db", ".sqlite", ".sqlite3",
}

# BINARY_PATHS is retired (decided 2026-08-16): the former {"assets/",
# "images/"} prefix skip dropped every file under those directories as if
# binary, and 100+ tracked TEXT files (shell-extension JavaScript, theme CSS,
# the backup application, unit files) shipped to installed systems unscanned —
# 7 BLOCK + 1 WARN sat in them while the tree scan reported PASS. Binary
# detection is extension-driven (BINARY_EXTENSIONS) everywhere, including
# under assets/ and images/.

SKIP_PATHS = {
    ".git/",
    ".github/workflows/public-content-audit.yml",
    "scripts/check-public-content.py",
    # The wiki repository's own scanner (scanned when this gate runs in --dir
    # mode over the wiki tree). Scanner-class disposition, decided 2026-08-16:
    # a denylist necessarily contains its own terms, the same reason this
    # file skips itself.
    "scripts/check-web-content.py",
    "scripts/check-public-content.allowlist",
    "tests/check-public-content/",
    # The detector tests for the three 2026-08-05 tiers. Like the fixtures
    # under tests/check-public-content/, this file must CONTAIN the shapes it
    # asserts on — a persona attribution, a private-repository citation and a
    # host shorthand — plus the legitimate neighbours that must NOT match. A
    # detector whose own test cannot hold a sample of what it detects cannot be
    # tested at all.
    "tests/preflight/test_public_language_detectors.py",
    # Same reason, for the 2026-08-16 scope-fix tests: the file must hold
    # samples of the shapes it proves refused.
    "tests/preflight/test_check_public_content_scope.py",
    # docs/research/fleet_tooling/ — schema documentation for the agent roster
    # format, which necessarily enumerates the roster it specifies. Path-excepted
    # by design; the roster is load-bearing for the safety-gate plugin's
    # getAllowedPrefixes() lookup in plugins/safety-gate-v2-sketch.ts.
    "docs/research/fleet_tooling/",
    # intergenos-wiki signed page manifest — a machine-generated JSON of PUBLIC
    # per-page sha256 hashes (nothing secret; the pages themselves are the
    # public wiki), signed (.asc) and verified fail-closed at cite
    # time by intergen.wiki_citations. The manifest's hex values trip HEX-SECRET by
    # shape, not by substance. Path-exemption authorized per
    # build-rules §3.11 (planned in the package.yml since authoring; executed
    # at the first-mint manifest ceremony, 2026-07-12).
    "packages/desktop/intergenos-wiki/pages-manifest.json",
}

# AGENT_NAMES — session/agent host identifiers, several of them username-
# bearing. PRIVATE: group AGENT_NAMES in the pattern file.

INTERNAL_VOCAB = [
    # The separator is [-\s]+ (hyphen-or-whitespace), NOT \s+: the doctrine
    # phrases leak hyphenated ("Holy-Grail", "Prime-Directive") just as often as
    # spaced, and a whitespace-only pattern reported green while the hyphenated
    # jargon was still shipping — a mask-not-verify hole in the control itself.
    ("INTERNAL-VOCAB", r"\bPRIME[-\s]+DIRECTIVE\b"),
    ("INTERNAL-VOCAB", r"\bHOLY[-\s]+GRAIL\b"),
    ("INTERNAL-VOCAB", r"\bGLASSWING\b"),
]

OTHER_PROJECTS = [
    ("OTHER-PROJECT", r"\bJARVIS\b"),
    ("OTHER-PROJECT", r"\bVOQR\b"),
    ("OTHER-PROJECT", r"\bemelia_paint\b"),
]

# HOME_PATH — developer home-directory paths, username-bearing by definition.
# PRIVATE: group HOME_PATH in the pattern file.

INTERNAL_FILES = [
    ("INTERNAL-FILE", r"signing_key_custody.*draft\.md"),
    ("INTERNAL-FILE", r"project_vps_mirror_tracking\.md"),
    ("INTERNAL-FILE", r"\bfeedback_[a-z0-9_]+\.md\b"),
    ("INTERNAL-FILE", r"\bproject_[a-z0-9_]+\.md\b"),
    ("INTERNAL-FILE", r"\breference_[a-z0-9_]+\.md\b"),
    ("INTERNAL-FILE", r"\bcontext_carryover_[a-z0-9_]+\.md\b"),
]

# AGENT_ABBREV — short identity tokens in CONTEXTUAL usage. Some of these
# tokens are two letters long and have ordinary non-identity meanings, so a
# bare match would be noise; the patterns anchor on the surrounding words that
# only an internal-process sentence puts there — a preposition before the
# token, or a possessive form followed by a work-product noun. PRIVATE: group
# AGENT_ABBREV in the pattern file.
#
# The process-vocabulary pattern below carries no identity of its own, so it
# stays in public source. It matches an internal-process noun after the word
# it qualifies, in either the hyphenated or the spaced spelling.
INTERNAL_PROCESS_VOCAB = [
    ("INTERNAL-VOCAB", r"\bfleet[-\s]+(?:vote|review|dispatch|broadcast|protocol|bus|wide|tooling|agents)\b"),
]

HEX_SECRETS = [
    ("HEX-SECRET", r"[0-9a-fA-F]{64}"),
]

# The private ledger's filename had no category at all (found 2026-08-16 by
# the adversarial release verification: three public files cited it, one of
# them shipped in a unit file). Citations of the private ledger are internal
# references a public reader cannot resolve — same class as INTERNAL-FILE.
# The audit tooling that must LOCATE the ledger to do its work is exempted
# via LEDGER_EXEMPT_PATHS below, mirroring PRIVATE_REPO_PATH_EXEMPT_PATHS.
INTERNAL_LEDGER = [
    ("INTERNAL-LEDGER", r"\bTRACKER(?:_[0-9][0-9._]*)?\.md\b"),
    ("INTERNAL-LEDGER", r"\bTRACKER[ _][0-9]+\.[0-9]+\b"),
]

# Machine-specific leak class (decided 2026-07-06, after the
# docs/sessions relocation: 29 session documents full of development-network
# addresses and development-host identifiers had accumulated in the public
# tree). These facts are private-repository-only. The identity tokens
# themselves are blocked bare by the private FLEET_HOST_BLOCK group — the
# contextual AGENT_ABBREV group catches only the prepositional form, and a
# bare identifier is still a leak.
#
# PRIVATE-IP covers all three RFC1918 blocks (decided 2026-08-20). It used to
# describe ONE /24 — the development LAN — which made the tier's coverage a
# statement about where the development machines happened to sit rather than
# about the class of value being kept out of public text. Two consequences
# were measured before this change:
#   - a virtualization subnet in the same private space carried a real host
#     address through six published lines with the gate reporting PASS, and
#   - any future move of a machine into 10/8 or 172.16/12 would have been
#     invisible to this tier on the day it happened.
# A private address identifies a machine on a network the reader cannot
# reach, so it belongs in the private repository whichever block it sits in;
# scoping the pattern to the blocks themselves makes the tier's coverage
# independent of the current addressing.
#
# Shape guards (the leading/trailing pair, kept from the existing dotted-quad
# and host-shorthand patterns):
#   - the leading lookbehind refuses a digit, dot or letter predecessor, so
#     an address embedded in a longer dotted sequence (1.10.0.0.1) or in an
#     identifier (v10.0.0.1) does not match;
#   - the trailing pair refuses an alphanumeric successor and a further
#     dotted octet, but ALLOWS a sentence-ending period, because an address
#     at the end of a sentence is exactly as much of a leak as one mid-line
#     and the first version of the host-shorthand pattern missed that case;
#   - octets stay \d{1,3} rather than a validated 0-255 range, matching the
#     tier's existing dotted-quad spelling: an out-of-range octet is not a
#     reachable address, and a stricter octet would only narrow coverage.
_RFC1918_LEAD = r"(?<![0-9A-Za-z.])"
_RFC1918_TAIL = r"(?![0-9A-Za-z])(?!\.\d)"
MACHINE_SPECIFICS = [
    # 10.0.0.0/8
    ("PRIVATE-IP",
     _RFC1918_LEAD + r"10(?:\.\d{1,3}){3}" + _RFC1918_TAIL),
    # 172.16.0.0/12 — second octet 16-31 only, so 172.15.x and 172.32.x
    # (both public space) stay unmatched.
    ("PRIVATE-IP",
     _RFC1918_LEAD + r"172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}" + _RFC1918_TAIL),
    # 192.168.0.0/16
    ("PRIVATE-IP",
     _RFC1918_LEAD + r"192\.168(?:\.\d{1,3}){2}" + _RFC1918_TAIL),
    ("SUDO-PASS-PATH", r"Documents/s\.txt"),
    # Global-unicast IPv6 literals (added 2026-08-18, completing this tier:
    # the RFC1918 pattern above had no IPv6 counterpart). Global unicast is
    # 2000::/3, so the first hextet starts with 2 or 3. Shape guards:
    #   - two colons minimum, so USB vendor:product IDs (20a0:42b2) and
    #     standards citations (SMPTE-2086:2014) never match;
    #   - the leading lookbehind refuses a hex-or-colon predecessor, so the
    #     interior segments of a link-local address (fe80::...) never match;
    #   - carved out in-pattern, as public infrastructure rather than
    #     machine-specific values: the RFC 3849 documentation prefix
    #     (2001:db8::/32) and the Cloudflare (2606:4700::/32) and Quad9
    #     (2620:fe::/32) resolver prefixes used by shipped DNS defaults,
    #     their docs, and test fixtures.
    ("GLOBAL-IPV6",
     r"(?<![0-9A-Fa-f:.])\b(?!2001:0?[Dd][Bb]8\b)(?!2606:4700\b)(?!2620:[Ff][Ee]\b)"
     r"[23][0-9A-Fa-f]{3}:[0-9A-Fa-f]{0,4}:[0-9A-Fa-f:]*[0-9A-Fa-f]\b"),
    # Publicly routable IPv4 literals (added 2026-08-24, closing the hole this
    # tier had carried since it was written: it blocked the three PRIVATE
    # blocks and global-unicast IPv6, and had nothing at all for a routable
    # IPv4 address — so a fixture carrying one reported PASS. An address that
    # reaches the whole internet is the clearest case of the thing this tier
    # keeps out of public text, not an exception to it.
    #
    # Built as "any valid dotted quad, MINUS the ranges that are not routable,
    # MINUS a short carve-out list" rather than as an enumeration of routable
    # space, because the non-routable ranges are a closed set written down in
    # RFCs and routable space is everything else. _GLOBAL_IPV4 below composes
    # it; the exclusions are listed there one per line with the RFC that
    # defines each, so a reader can check the tier against the registry
    # instead of against a wall of alternation.
    ("GLOBAL-IPV4", None),  # replaced below by _GLOBAL_IPV4 (see _build_global_ipv4)
]
# FLEET_HOST_BLOCK — coined identity tokens, blocked BARE and case-
# insensitively. PRIVATE: group FLEET_HOST_BLOCK in the pattern file.
#
# Decided 2026-07-08: there are no legitimate uses of these tokens in public
# content, so the category is immune to the allowlist (see
# ALLOWLIST_IMMUNE_CATS + scan_file) and no path exemption can reopen it. The
# 104 pre-existing sites the tier used to warn about were rewritten to
# role-neutral phrasing the day the decision landed. The only exempt surfaces
# are the scanner's own machinery (SKIP_PATHS: this file, its allowlist, its
# tests) and the documented roster-schema directory — mechanical necessities,
# not judgment calls.
#
# Three properties of this tier are load-bearing and each was learned from a
# measured miss; they belong with the pattern, so keep them in step with it:
#   * ONE ALTERNATION, ALL TOKENS. A word boundary does not exist between two
#     adjacent letters, so a token that is a suffix of another token is NOT
#     matched by the shorter one's pattern. A token missing from the
#     alternation therefore passes this tier AND the contextual tier, which is
#     how one of them went undetected until a review caught it.
#   * CASE-INSENSITIVE. The tier was compiled case-sensitively until
#     2026-08-16, so a lowercase spelling passed; one sat in a build-script
#     comment and the gate reported PASS on that file. These tokens have no
#     legitimate lowercase use.
#   * BARE ONLY FOR UNAMBIGUOUS TOKENS. Short tokens with ordinary meanings
#     stay in the contextual tier; bare-blocking them would fire on ordinary
#     acronyms.

# ---------------------------------------------------------------------------
# Language classes this checker could not see until 2026-08-05.
#
# The three tiers below close a measured hole. This scanner passed CLEAN on a
# tree that carried 192 lines of persona attribution, 28 private-repository
# path citations, and 39 development-host shorthands — none of the existing
# tiers described those shapes, so the enforcement for that half of the
# public-language rule was human attention, and human attention does not scale
# to 1,150 recipes. Each tier below was proven against a fixture BEFORE it was
# added to BLOCK_PATTERNS, and the tree was swept before the tier was armed;
# a fail-closed gate armed over a tree still carrying hits blocks every push
# on day one and teaches people to route around it.
# ---------------------------------------------------------------------------

# 1. Attribution of a DECISION to a person or a project role.
#
# The rule is about who a decision is credited to, not about the word
# "operator". Naming a human who PERFORMS A STEP is ordinary technical writing
# and stays legal: "the operator inserts the card", "the operator reads the
# timestamps". What leaves is "the operator ruled/approved/ratified X" — the
# governance voice — which becomes "decided <date>: <rationale>".
#
# Hyphenated compounds are listed before the phrase forms for a reason found
# the hard way while sweeping: a phrase rule that matches "the operator's"
# will happily consume the head of a role-plus-verb compound and leave its
    # verb half
# stranded mid-word.
PERSONA_ATTRIBUTION = [
    ("PERSONA-ATTRIBUTION",
     r"(?i)\b(?:owner|operator|coordinator)-"
     r"(?:ruled|ruling|directed|direct|declared|approved|greenlit|ratified|"
     r"confirmed|mandated|decided|authori[sz]ed|adopted|included|locked|"
     r"paced|ordered|instructed|directive)\b"),
    ("PERSONA-ATTRIBUTION",
     r"(?i)\b(?:the\s+)?(?:owner|operator|coordinator)\s+"
     r"(?:ruled|declared|directed|ratified|mandated|decided|approved)\b"),
    ("PERSONA-ATTRIBUTION",
     r"(?i)\b(?:owner|operator|coordinator)'s\s+"
     r"(?:ruling|decision|directive|direction|word|call|approval|mandate)\b"),
    ("PERSONA-ATTRIBUTION",
     r"(?i)\bper\s+(?:the\s+)?(?:owner|operator|coordinator)\b(?!\s+(?:reads|inserts|enters|types|chooses|selects|confirms\s+the))"),
    ("PERSONA-ATTRIBUTION",
     r"(?i)\b(?:owner|operator)\s+directive\b"),
]

# 2. Citations of the private repository. A reader of the public tree cannot
# follow one, so every citation is also a dangling pointer — and six of them
# used to print inside gate FAILURE output, which is the moment a reader is
# least able to go looking.
#
# EXEMPT, because these files must LOCATE that repository to do their work and
# the path is functional rather than a citation:
#   scripts/anchor-tracker.sh, scripts/audit-package.py,
#   scripts/audit-rule5-sweep.py, scripts/aggregate-package-audits.py — audit
#     tooling that reads the tracker and writes audit output there;
#   .githooks/pre-push — documents the environment variable that points at it;
#   .gitignore — keeps a nested checkout from being committed by accident.
# NOT exempt and NOT swept: intergen/data/destructive-policy-manifest.json,
# whose citation sits in a field covered by a detached OpenPGP signature that
# is verified fail-closed at load against a pinned fingerprint. Editing one
# character there invalidates the signature and fail-closes the
# destructive-policy never-list to its interim floor, so that one is a re-sign
# ceremony item and carries an allowlist entry instead of an edit.
PRIVATE_REPO_PATH = [
    ("PRIVATE-REPO-PATH", r"\bintergenos-private\b"),
]

# Paths exempt from PERSONA-ATTRIBUTION only — every other tier still applies.
# Two reasons, both specific:
#
#   intergen/governance.py, intergen/tests/test_governance.py — "owner-confirmed"
#     here is PRODUCT language, not project-governance voice. It names the
#     person who owns the installed machine, who must confirm an autonomy-tier
#     elevation; the invariant's meaning lives in that word and neutralising it
#     would delete the thing the check is about.
#   intergen/data/destructive-policy-manifest.json — ships with a detached
#     OpenPGP signature verified fail-closed at load against a pinned
#     fingerprint. Editing one character invalidates the signature and
#     fail-closes the destructive-policy never-list to its interim floor, so
#     its one citation is a re-sign ceremony item rather than a text edit.
#
# An entry here without a stated reason is a bug.
PERSONA_ATTRIBUTION_EXEMPT_PATHS = [
    "intergen/governance.py",
    "intergen/tests/test_governance.py",
    "intergen/data/destructive-policy-manifest.json",
]
PERSONA_ATTRIBUTION_CATS = {cat for cat, _ in PERSONA_ATTRIBUTION}

LEDGER_EXEMPT_PATHS = [
    "scripts/anchor-tracker.sh",
    "scripts/audit-package.py",
    "scripts/audit-rule5-sweep.py",
    "scripts/aggregate-package-audits.py",
    ".githooks/pre-push",
]
LEDGER_CATS = {"INTERNAL-LEDGER"}

PRIVATE_REPO_PATH_EXEMPT_PATHS = [
    "scripts/anchor-tracker.sh",
    "scripts/audit-package.py",
    "scripts/audit-rule5-sweep.py",
    "scripts/aggregate-package-audits.py",
    ".githooks/pre-push",
    ".gitignore",
    "intergen/data/destructive-policy-manifest.json",
]
PRIVATE_REPO_PATH_CATS = {cat for cat, _ in PRIVATE_REPO_PATH}

# 3. Development-host shorthand: a bare last octet standing in for a machine,
# as in "observed on .241" or "the .192 box".
#
# This tier is CONTEXTUAL by design, and that is a deliberate accuracy choice
# rather than a weaker rule. A bare `\.\d{1,3}` matches 165 places in this
# tree, and nearly all of them are SVG path coordinates, version fragments and
# sed expressions — a tier that noisy gets exempted into uselessness within a
# week. Anchored to the words that actually surround a machine reference, it
# matched 39 places and every one of them was a real host shorthand. The same
# reasoning already governs the short identity tokens in AGENT_ABBREV above.
#
# The trailing guard allows a sentence-ending period ("seen on .241.") while
# still refusing a real dotted quad, because the first version of this pattern
# missed exactly that line.
_OCTET = r"(?:1?\d?\d|2[0-4]\d|25[0-5])"
HOST_SHORTHAND = [
    ("HOST-SHORTHAND",
     r"(?i)\b(?:on|at|from|the|to|via|onto|against)\s+\."
     + _OCTET + r"(?![0-9A-Za-z])(?!\.\d)"),
    ("HOST-SHORTHAND",
     r"(?<![0-9A-Za-z.])\." + _OCTET
     + r"\s+(?:box|seat|host|machine|workstation|node|target)\b"),
]

# Path prefixes exempt from MACHINE_SPECIFICS ONLY (all other BLOCK tiers
# still apply). Each entry documents WHY it is exempt — an entry without a
# reason is a bug:
#   - intergen/tests/test_ip_answer.py — synthetic ifconfig fixtures; the
#     tests exercise RFC1918 internal-IP parsing, so the fixture addresses
#     MUST be RFC1918 by test semantics (TEST-NET would change behavior).
#     Also carries synthetic global-unicast IPv6 fixtures (2601:abc::...)
#     for the same parsing tests — exempt for the same reason (2026-08-18).
#   (The docs/research/ai_integration/ entry that stood here from 2026-07-06
#   was removed 2026-08-18: the archived transcripts now use placeholder
#   identifiers and the directory scans like every other path. Entries on
#   this list carry an expiry condition, never an open-ended "pending".)
MACHINE_SPECIFICS_EXEMPT_PATHS = [
    "intergen/tests/test_ip_answer.py",
    #   - intergen/data/howto/networking.json — user-facing howto uses
    #     192.168.1.20 as a generic home-router example (idiomatic for
    #     networking docs; not a development-network address; an edit would flip the
    #     intergen template hash for zero leak reduction).
    "intergen/data/howto/networking.json",
    #   The GLOBAL-IPV4 tier (2026-08-24) needs the surfaces that carry upstream
    #   VERSION NUMBERS. A four-component version is textually indistinguishable
    #   from an address — alsa-lib 1.2.15.3 is a valid routable quad — and the
    #   measurement that preceded the tier found no lexical guard that separates
    #   them: of 269 routable-looking quads in the tree, 123 are preceded by a
    #   plain space, and that set holds both package versions and addresses in
    #   prose. So the separation is recorded here, per path, with a reason, and
    #   the residue goes through the allowlist. Each entry below is a surface
    #   whose dotted quads are version numbers by construction:
    #   - THIRD-PARTY-NOTICES.md — generated; every quad is a package version.
    "THIRD-PARTY-NOTICES.md",
    #   - packages/ — recipes and build scripts pin upstream versions, and the
    #     versions change on every bump, so a per-line allowlist would trip
    #     constantly and teach people to route around the gate.
    "packages/",
    #   - build/patches/ — patch headers and filenames carry the upstream
    #     version the patch applies to.
    "build/patches/",
    #   - scripts/update-desktop-versions.py — compares upstream version
    #     strings; its literals are the versions it compares.
    "scripts/update-desktop-versions.py",
    #   - tests/upstream-check/, tests/pkm/test_helper_weak_digest_verify.py —
    #     version-parsing tests whose fixtures must BE version strings.
    "tests/upstream-check/",
    "tests/pkm/test_helper_weak_digest_verify.py",
    #   - three archived research surfaces whose quads are dependency versions.
    #     Named individually rather than exempting docs/research/ wholesale,
    #     because the ai_integration entry that once stood on this list was
    #     removed on 2026-08-18 and that decision is not reopened here: the two
    #     third-party addresses under ai_integration are handled by allowlist
    #     entries instead, and are recommended for redaction separately.
    "docs/research/build_system/",
    "docs/research/gnome_desktop_dependency_chain_2026-04-01.md",
    "docs/research/2026-05-25-gnome49-wayland-regression/",
    #   - tests/check-public-content/should-pass/private-ip-near-misses.txt —
    #     the near-miss control fixture for the PRIVATE-IP patterns. Its whole
    #     purpose is to hold addresses JUST OUTSIDE each private block so a
    #     pattern that widened past its block fails this fixture; "just outside
    #     a private block" is public space by definition, so the fixture cannot
    #     both test that boundary and scan clean under GLOBAL-IPV4. Exempted
    #     from this tier ONLY, and only this one file — its sibling
    #     should-fail/private-ip-rfc1918.txt still depends on MACHINE_SPECIFICS
    #     firing, so the directory is deliberately NOT exempted wholesale.
    "tests/check-public-content/should-pass/private-ip-near-misses.txt",
]
# ---------------------------------------------------------------------------
# GLOBAL-IPV4 pattern construction.
#
# An octet is 0-255 spelled out, so 256.1.1.1 is not an address and does not
# match. The leading and trailing guards are the SAME pair the private-block
# patterns use, so the two tiers agree about what a dotted quad even is: no
# digit/letter/dot before, no alphanumeric or further dotted octet after, but a
# sentence-ending period is allowed.
#
# EXCLUDED BY RANGE — not routable, and each legitimate in public text:
#   0.0.0.0/8          this network (RFC 1122)
#   10.0.0.0/8         private (RFC 1918) — the PRIVATE-IP tier's business
#   100.64.0.0/10      carrier-grade NAT (RFC 6598)
#   127.0.0.0/8        loopback (RFC 1122)
#   169.254.0.0/16     link-local (RFC 3927)
#   172.16.0.0/12      private (RFC 1918) — PRIVATE-IP's business
#   192.0.0.0/24       IETF protocol assignments (RFC 6890)
#   192.0.2.0/24       documentation TEST-NET-1 (RFC 5737)
#   192.88.99.0/24     6to4 relay anycast, deprecated (RFC 7526)
#   192.168.0.0/16     private (RFC 1918) — PRIVATE-IP's business
#   198.18.0.0/15      benchmarking (RFC 2544)
#   198.51.100.0/24    documentation TEST-NET-2 (RFC 5737)
#   203.0.113.0/24     documentation TEST-NET-3 (RFC 5737)
#   224.0.0.0/4        multicast (RFC 5771)
#   240.0.0.0/4        reserved, and 255.255.255.255 broadcast (RFC 1112)
#
# EXCLUDED BY CARVE-OUT — routable, but public infrastructure rather than a
# machine-specific value, exactly the rationale the IPv6 tier uses for the
# Cloudflare and Quad9 prefixes:
#   1.1.1.1, 1.0.0.1              Cloudflare resolvers, shipped DNS defaults
#   8.8.8.8, 8.8.4.4              Google resolvers, named in shipped docs
#   9.9.9.9, 149.112.112.112      Quad9 resolvers, shipped DNS defaults
#   93.184.216.34                 example.com's address, quoted in archived logs
#   1.2.3.4                       the canonical placeholder quad, used in this
#                                 tree's own comments and parser fixtures
#
# WHAT THIS PATTERN DELIBERATELY DOES NOT TRY TO DO. It does not attempt to
# tell a version number from an address. Measured on this tree before the
# pattern was written: of 269 routable-looking quads, 123 are preceded by a
# plain space, and that set contains BOTH package versions ("Cabal 3.14.1.1")
# and real addresses in prose. A lookbehind for a letter, a hyphen or a "v"
# separates neither group cleanly — 1.2.15.3 is alsa-lib's version and a valid
# routable address, spelled identically. So version-bearing surfaces are
# handled by PATH EXEMPTION below, which is a judgement recorded per path with
# a reason, and the residue is handled by the allowlist. A regex that guessed
# at intent would fail silently in both directions.
_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
_IPV4_NOT_ROUTABLE = [
    r"0\.",                       # 0.0.0.0/8
    r"10\.",                      # 10.0.0.0/8
    r"100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.",   # 100.64.0.0/10
    r"127\.",                     # 127.0.0.0/8
    r"169\.254\.",                # 169.254.0.0/16
    r"172\.(?:1[6-9]|2\d|3[01])\.", # 172.16.0.0/12
    r"192\.0\.0\.",               # 192.0.0.0/24
    r"192\.0\.2\.",               # 192.0.2.0/24
    r"192\.88\.99\.",             # 192.88.99.0/24
    r"192\.168\.",                # 192.168.0.0/16
    r"198\.1[89]\.",              # 198.18.0.0/15
    r"198\.51\.100\.",            # 198.51.100.0/24
    r"203\.0\.113\.",             # 203.0.113.0/24
    r"2(?:2[4-9]|3\d)\.",          # 224.0.0.0/4
    r"2(?:4\d|5[0-5])\.",          # 240.0.0.0/4 incl. 255.255.255.255
]
_IPV4_PUBLIC_INFRA = [
    r"1\.1\.1\.1", r"1\.0\.0\.1",
    r"8\.8\.8\.8", r"8\.8\.4\.4",
    r"9\.9\.9\.9", r"149\.112\.112\.112",
    r"93\.184\.216\.34",
    r"1\.2\.3\.4",
]


def _build_global_ipv4():
    """Compose the GLOBAL-IPV4 regex from the documented exclusion lists."""
    negatives = "".join(f"(?!{r})" for r in _IPV4_NOT_ROUTABLE)
    negatives += "".join(
        f"(?!{r}" + r"(?![0-9A-Za-z])(?!\.\d))" for r in _IPV4_PUBLIC_INFRA)
    return (_RFC1918_LEAD + negatives
            + _OCTET + r"(?:\." + _OCTET + r"){3}" + _RFC1918_TAIL)


_GLOBAL_IPV4 = _build_global_ipv4()
MACHINE_SPECIFICS = [
    (cat, _GLOBAL_IPV4 if cat == "GLOBAL-IPV4" else pat)
    for cat, pat in MACHINE_SPECIFICS
]

MACHINE_SPECIFICS_CATS = {cat for cat, _ in MACHINE_SPECIFICS}

# Session evals/analyses/runbooks are private-repo-only, wholesale
# (decided 2026-07-06) — any tracked file under this prefix is a
# violation regardless of content. Scrubbed public derivatives get authored
# under a different path deliberately, never dropped here.
SESSIONS_PRIVATE_PREFIX = "docs/sessions/"

WARN_PATTERNS = [
    # [-\s]+ separator (see INTERNAL_VOCAB) so the hyphenated spelling cannot
    # slip past the warn tier the way it slipped past the block tier.
    ("WARN-VOCAB", r"(?i)\bPrime[-\s]+Directive\b"),
    ("WARN-VOCAB", r"(?i)\bHoly[-\s]+Grail\b"),
]

# Path prefixes where WARN-VOCAB is exempted. The WARN-VOCAB rule catches
# casual leak of internal-strategy jargon ("Prime Directive", "Holy Grail")
# into surfaces where it would read as project-internal noise. The exempt
# paths below are the surfaces where the vocabulary IS the appropriate
# discipline anchor and rephrasing would lose meaning:
#
#   - docs/research/audit/reviews/ — peer-review dispatches prescribe the
#     terms structurally
#   - docs/audit/ — audit docs use Holy Grail as a severity-classification
#     category (Holy-Grail tier = security-only-alignment violation)
#   - docs/research/ — research docs cite the doctrine as motivation
#   - docs/operational/ — operational runbooks cite the doctrine to scope
#     security-posture impact
#   - docs/mirror/ — mirror design doc has a dedicated Holy Grail
#     considerations section
#   - development-status/ — internal dev tracker uses Holy Grail as a
#     categorization tag for security-aligned items
#   - EXPORT-NOTICE.md / TRADEMARK.md — public-facing legal docs that name
#     the doctrine explicitly to scope export-control + trademark posture
#     (the name IS the canonical project-public reference per README.md)
#   - installer/backend/disks.py + scripts/chroot-config-ch9.sh +
#     scripts/reload-slot-9c.sh — code-discipline comments documenting
#     non-obvious security reasoning per CLAUDE.md "comment when WHY is
#     non-obvious" rule; rephrasing would lose the discipline-anchor
#
# BLOCK_PATTERNS still apply — this exempts WARN-only.
WARN_EXEMPT_PATHS = [
    "docs/research/audit/reviews/",
    "docs/audit/",
    "docs/research/",
    "docs/operational/",
    "docs/mirror/",
    "development-status/",
    "EXPORT-NOTICE.md",
    "TRADEMARK.md",
    "installer/backend/disks.py",
    "scripts/chroot-config-ch9.sh",
    "scripts/reload-slot-9c.sh",
]

def build_block_patterns(private):
    """Assemble the full BLOCK tier list from private groups + public patterns.

    The sequence is the reporting order, and it is UNCHANGED by the move to a
    private store: each private group is spliced back at exactly the position
    its patterns held when they lived in this file, so a line carrying two
    hits still reports them in the same order it always did.
    """
    return (
        private["AGENT_NAMES"] + private["AGENT_ABBREV"] + INTERNAL_PROCESS_VOCAB
        + INTERNAL_VOCAB + OTHER_PROJECTS + private["HOME_PATH"]
        + INTERNAL_FILES + HEX_SECRETS + INTERNAL_LEDGER + MACHINE_SPECIFICS
        + private["FLEET_HOST_BLOCK"]
        # Armed LAST, after the tree was swept: 192 persona-attribution lines, 6
        # sweepable private-repository citations and 39 host shorthands were
        # removed first, so arming these three tiers does not block a push against
        # a tree that still carries hits.
        + PERSONA_ATTRIBUTION + PRIVATE_REPO_PATH + HOST_SHORTHAND
    )

# Categories the allowlist can NEVER suppress (decided 2026-07-08:
# no legitimate uses exist, so no allowlist entry may create one). Applied
# per-match in scan_file — the allowlist keeps working for every other tier.
ALLOWLIST_IMMUNE_CATS = {"FLEET-HOST"}


def load_allowlist(path):
    """Load literal allowlist patterns from file, skipping comments and blanks."""
    patterns = []
    if not path.exists():
        return patterns
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            patterns.append(re.compile(re.escape(line), re.IGNORECASE))
    return patterns


def compile_patterns(specs):
    """Compile every pattern, refusing the scan if any pattern is invalid."""
    result = []
    for cat, pat in specs:
        try:
            result.append((cat, re.compile(pat)))
        except re.error as e:
            refuse(f"content audit could not run because the {cat} pattern "
                   f"is invalid ({e}).")
    return result


def refuse(message):
    """Print a named refusal and exit — never a traceback, never exit 1.

    The message names the offending input and says why it is refused, so the
    reader does not have to infer the cause from a stack trace.
    """
    print(f"REFUSED: {message}", file=sys.stderr)
    sys.exit(EXIT_REFUSED)


def repo_relative_path(filepath, repo_root):
    """Return the repository-relative form of a requested path, or refuse.

    Every finding this scanner prints is anchored to a repository-relative
    path, so a requested path that does not live under repo_root has no
    honest way to be reported.

    Before this check, the two shapes of an out-of-repo --file argument both
    failed and both failed badly. An out-of-repo path that EXISTED reached
    Path.relative_to and died with an unhandled ValueError traceback whose
    exit status was 1 — the same status this scanner uses for "violations
    found", so at a glance a crash was indistinguishable from a detection.
    An out-of-repo path that did NOT exist was read as None, skipped, and
    reported as "PASS: no violations found" with exit 0 — a scan of nothing
    presented as a clean result. Both now take the same named refusal.

    Containment is decided LEXICALLY — the path normalised against repo_root,
    with symlinks left unresolved. Resolving them would refuse a tracked
    symlink whose target lives outside the tree, and such a file is still a
    file of this repository that the audit is supposed to read.
    """
    root = os.path.normpath(str(repo_root))
    if os.path.isabs(filepath):
        candidate = os.path.normpath(filepath)
    else:
        candidate = os.path.normpath(os.path.join(root, filepath))

    relative = os.path.relpath(candidate, root)
    if relative == os.pardir or relative.startswith(os.pardir + os.sep):
        refuse(
            f"{filepath}: outside the repository root {root} — this audit "
            f"reports findings as repository-relative paths and will not "
            f"scan a path that has none. Pass a path inside the repository, "
            f"or use --dir to scan a tree outside it."
        )
    return relative


def require_readable_file(filepath, display_path, repo_root, from_ref=None):
    """Refuse a --file argument this scanner cannot honestly read.

    Only caller-named --file paths reach here. A path from --dir comes out of
    os.walk and a path from the git file lists comes out of the index or a
    tree object, so neither is a place a caller can point at nothing; --file
    is.

    Every shape below used to be SKIPPED rather than refused, and a skipped
    input is indistinguishable from a scanned-and-clean one. read_file_content
    turns a missing path into None (the `not full_path.exists()` early return)
    and turns every OSError into None as well, so `--file` on a path that did
    not exist, and `--file` on a DIRECTORY (open() raises IsADirectoryError,
    an OSError), both printed "PASS: no violations found." and exited 0. A
    scan of nothing was reported as a clean result.

    A non-regular file is refused for a sharper reason, measured rather than
    reasoned: `--file` naming a NAMED PIPE did not report anything at all —
    open() blocked on the fifo waiting for a writer and the process never
    returned. A gate that hangs forever is worse than one that answers wrong,
    and no caller of this scanner has a timeout around it.

    With --from-ref the content comes from `git show <ref>:<path>`, not from
    the working tree, so existence is decided against THAT ref. Deciding it
    against the working tree instead would refuse a file that legitimately
    exists only in the ref being pushed, and would let the refusal be turned
    off by adding a flag.
    """
    if from_ref:
        target = f"{from_ref}:{display_path}"
        try:
            result = subprocess.run(
                ["git", "cat-file", "-t", target],
                capture_output=True, text=True, cwd=repo_root, timeout=10,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
            refuse(
                f"{filepath}: could not be looked up in {from_ref} "
                f"(git cat-file -t {target} failed: {e}) — refusing to "
                f"report a scan of input this audit never read."
            )
        if result.returncode != 0:
            refuse(
                f"{filepath}: does not exist in {from_ref} — this audit reads "
                f"--file content from that ref and will not report a path it "
                f"could not read as clean."
            )
        object_type = result.stdout.strip()
        if object_type != "blob":
            refuse(
                f"{filepath}: is a git {object_type} in {from_ref}, not a "
                f"file. Pass a file, or use --dir to scan a tree."
            )
        return

    full_path = Path(filepath) if os.path.isabs(filepath) else Path(repo_root) / filepath

    if not os.path.lexists(full_path):
        refuse(
            f"{filepath}: does not exist — this audit will not report a path "
            f"it could not read as a clean scan. Check the path, or use --dir "
            f"to scan a tree."
        )
    if not os.path.exists(full_path):
        refuse(
            f"{filepath}: is a symbolic link whose target does not exist — "
            f"there is nothing to read, and an unread file must not be "
            f"reported as clean."
        )
    if os.path.isdir(full_path):
        refuse(
            f"{filepath}: is a directory — --file scans one file. Use --dir "
            f"to scan a tree, so every file under it is actually read."
        )
    if not os.path.isfile(full_path):
        refuse(
            f"{filepath}: is not a regular file — this audit reads file "
            f"content, and opening a special file either blocks forever or "
            f"yields nothing that can honestly be reported."
        )


def get_tracked_files(from_ref=None):
    """Return list of tracked text files from git.

    When from_ref is set, returns files in that ref via `git ls-tree -r <ref>`
    instead of the working tree's index. Pre-push gates pass HEAD here so the
    file list matches the bytes the audit will scan.
    """
    try:
        if from_ref:
            cmd = ["git", "ls-tree", "-r", "-z", "--name-only", from_ref]
        else:
            cmd = ["git", "ls-files", "-z"]
        result = subprocess.run(
            cmd,
            capture_output=True, text=True, cwd=REPO_ROOT, timeout=10
        )
        if result.returncode != 0:
            print(f"ERROR: {' '.join(cmd)} failed", file=sys.stderr)
            sys.exit(2)
        files = [f for f in result.stdout.split("\0") if f]
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
        # Narrowed from broad except per §7 GP-10 audit — git/IO errors only.
        # A logic flaw in this function would now propagate uncaught, which
        # is what we want for a gate script (fail loudly, not silently).
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)

    filtered = []
    for f in files:
        skip = False
        for sp in SKIP_PATHS:
            if f.startswith(sp):
                skip = True
                break
        if skip:
            continue
        ext = os.path.splitext(f)[1].lower()
        if ext in BINARY_EXTENSIONS:
            continue
        filtered.append(f)
    return filtered


def get_files_in_dir(directory):
    """Return all text files recursively under directory, as absolute paths.

    The walk starts from the RESOLVED directory, which is what makes the
    returned paths usable by the rest of the scan. main() sets the scan root
    for --dir to Path(args.dir).resolve(), an absolute path, and
    read_file_content joins a relative path onto that root. Walking the
    caller's spelling therefore produced paths that were already relative to
    the root and got joined onto it a second time, so every file resolved to
    a doubled path that does not exist, read as None, and was skipped.

    The effect was a whole scan reporting a clean result having read nothing.
    Measured on a fixture tree whose single file carried three BLOCK
    violations: --dir with an ABSOLUTE path reported all three and exited 1,
    while --dir with a RELATIVE path to the same tree printed "PASS: no
    violations found." and exited 0. Absolute spellings were unaffected,
    which is why this survived: every invocation that mattered used one.

    Resolving here matches what main() already does to build the root, so the
    two agree by construction rather than by the caller's choice of spelling.
    """
    dir_path = Path(directory)
    if not dir_path.is_dir():
        # Same refusal class as an out-of-repo --file: the scan cannot run on
        # this input, so it exits EXIT_REFUSED rather than the violations code.
        # The message names the path AS THE CALLER TYPED IT, not the resolved
        # form, so it is recognisable to whoever passed it.
        print(f"ERROR: not a directory: {directory}", file=sys.stderr)
        sys.exit(EXIT_REFUSED)
    dir_path = dir_path.resolve()
    files = []
    for root, dirs, filenames in os.walk(dir_path):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fn in filenames:
            if fn.startswith("."):
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext in BINARY_EXTENSIONS:
                continue
            full = Path(root) / fn
            # SKIP_PATHS applies in --dir mode too (fixed 2026-08-16: the
            # tracked-files path consulted it, this walk did not, so a --dir
            # scan of another repository flagged that repository's own
            # scanner — the scanner-class skip below only ever worked for
            # tracked-file scans of THIS repository).
            rel = str(full.relative_to(dir_path))
            if any(rel == sp or rel.startswith(sp) for sp in SKIP_PATHS):
                continue
            files.append(str(full))
    return sorted(files)


def is_sha256_line(line):
    """Check if a line references a SHA-256 or checksum context keyword."""
    return bool(re.search(r"(sha-?256(sum)?|checksum)\b", line, re.IGNORECASE))


def is_allowlisted(line, allowlist_patterns):
    """Check if line matches any allowlist pattern."""
    for pat in allowlist_patterns:
        if pat.search(line):
            return True
    return False


def read_file_content(filepath, repo_root, from_ref=None):
    """Read file content from working tree or from a git ref.

    When from_ref is set, content is read via `git show <ref>:<filepath>`
    so the audit operates on the pushed-bytes, not working-tree-bytes.
    Returns text content (decoded UTF-8 with error-replace), or None if
    the file is binary / unreadable / missing.
    """
    if from_ref:
        try:
            result = subprocess.run(
                ["git", "show", f"{from_ref}:{filepath}"],
                capture_output=True, cwd=repo_root, timeout=10
            )
            if result.returncode != 0:
                return None
            return result.stdout.decode("utf-8", errors="replace")
        except Exception:
            return None
    else:
        full_path = repo_root / filepath if not os.path.isabs(filepath) else Path(filepath)
        if not full_path.exists():
            return None
        try:
            with open(full_path, encoding="utf-8", errors="replace") as f:
                return f.read()
        except (OSError, UnicodeDecodeError):
            return None


def scan_file(filepath, block_patterns, warn_patterns, allowlist_patterns, repo_root, from_ref=None):
    """Scan one file for violations. Returns list of violation tuples.

    When from_ref is set, file content is read via git-show against that ref
    so the audit scans the actually-pushed bytes (relevant for pre-push gates
    where working-tree may differ from HEAD).
    """
    violations = []

    # Decide the reported path BEFORE reading anything: an out-of-repo path is
    # refused whether or not the file exists, so a missing one cannot slip
    # through the content-is-None early return and be counted as clean.
    display_path = repo_relative_path(filepath, repo_root)

    # `git show <ref>:<path>` resolves its path against the repository root,
    # so it must be handed the repository-relative form. Handing it the
    # caller's spelling made an ABSOLUTE --file path silently miss: git show
    # failed, read_file_content turned that into None, and the file was
    # reported clean. Measured at 1e8d19b0 on the tree's own agent-name
    # fixture — the relative spelling reported 3 BLOCK violations and exit 1
    # while the absolute spelling of the same file printed "PASS: no
    # violations found." at exit 0. The working-tree read takes the caller's
    # spelling unchanged; it resolves an absolute path correctly on its own.
    read_path = display_path if from_ref else filepath

    content = read_file_content(read_path, repo_root, from_ref=from_ref)
    if content is None:
        return violations

    # Session docs are private-repo-only, wholesale — flag the file itself,
    # not its lines (content is irrelevant; the path is the violation).
    if display_path.startswith(SESSIONS_PRIVATE_PREFIX):
        violations.append(("block", (
            f"{display_path}: [SESSIONS-PRIVATE] session docs are "
            f"private-repo-only (decided 2026-07-06) — author "
            f"scrubbed public derivatives under a different path"
        )))
        return violations

    machine_specifics_exempt = any(
        display_path.startswith(p) for p in MACHINE_SPECIFICS_EXEMPT_PATHS)

    # The files that must LOCATE the private repository to do their work, plus
    # the one signed artifact whose citation cannot be edited without a re-sign
    # ceremony. Every other tier still applies to them.
    private_repo_path_exempt = any(
        display_path == p or display_path.startswith(p.rstrip("/") + "/")
        for p in PRIVATE_REPO_PATH_EXEMPT_PATHS)

    persona_attribution_exempt = any(
        display_path == p or display_path.startswith(p.rstrip("/") + "/")
        for p in PERSONA_ATTRIBUTION_EXEMPT_PATHS)

    ledger_exempt = any(
        display_path == p or display_path.startswith(p.rstrip("/") + "/")
        for p in LEDGER_EXEMPT_PATHS)

    # Per WARN_EXEMPT_PATHS: audit-review files reference WARN-VOCAB terms
    # structurally (dispatch format prescribes them). Skip warn scan for those.
    effective_warn_patterns = warn_patterns
    if any(display_path.startswith(p) for p in WARN_EXEMPT_PATHS):
        effective_warn_patterns = []

    for line_no, line in enumerate(content.splitlines(), 1):
        line_stripped = line.strip()
        if not line_stripped:
            continue

        # Allowlist suppression is applied PER MATCH, not per line: categories
        # in ALLOWLIST_IMMUNE_CATS must block even on an allowlisted line —
        # otherwise a broad allowlist literal would silently reopen a ruled-
        # closed class (the identity-token decision, 2026-07-08).
        line_allowlisted = is_allowlisted(line_stripped, allowlist_patterns)

        for cat, pat in block_patterns:
            match = pat.search(line)
            if match:
                if line_allowlisted and cat not in ALLOWLIST_IMMUNE_CATS:
                    continue
                matched = match.group(0)
                if cat == "HEX-SECRET" and is_sha256_line(line):
                    continue
                if cat in MACHINE_SPECIFICS_CATS and machine_specifics_exempt:
                    continue
                if cat in PRIVATE_REPO_PATH_CATS and private_repo_path_exempt:
                    continue
                if cat in PERSONA_ATTRIBUTION_CATS and persona_attribution_exempt:
                    continue
                if cat in LEDGER_CATS and ledger_exempt:
                    continue
                # One message per line is the deliberate output shape (uniform
                # across tiers), but the count must not under-report: a line
                # carrying several matching values used to read as a single
                # violation. Count every surviving match on the line — same
                # exemption ladder as above — and name the count when it
                # exceeds one (decided 2026-08-21).
                line_matches = 0
                for count_cat, count_pat in block_patterns:
                    if line_allowlisted and count_cat not in ALLOWLIST_IMMUNE_CATS:
                        continue
                    if count_cat == "HEX-SECRET" and is_sha256_line(line):
                        continue
                    if count_cat in MACHINE_SPECIFICS_CATS and machine_specifics_exempt:
                        continue
                    if count_cat in PRIVATE_REPO_PATH_CATS and private_repo_path_exempt:
                        continue
                    if count_cat in PERSONA_ATTRIBUTION_CATS and persona_attribution_exempt:
                        continue
                    if count_cat in LEDGER_CATS and ledger_exempt:
                        continue
                    line_matches += sum(1 for _ in count_pat.finditer(line))
                count_note = (f" ({line_matches} matches on this line)"
                              if line_matches > 1 else "")
                msg = (f"{display_path}:{line_no}: [{cat}] {matched} — remove "
                       f"or replace with public-safe equivalent{count_note}")
                violations.append(("block", msg))
                break

        if line_allowlisted:
            continue

        for cat, pat in effective_warn_patterns:
            match = pat.search(line)
            if match:
                matched = match.group(0)
                msg = f"{display_path}:{line_no}: [{cat}] {matched} — verify this is a legitimate public use"
                violations.append(("warn", msg))

    # WRAP SCAN (decided 2026-08-16): a token split across a comment-line
    # break defeats the per-line scan — a tracked internal filename wrapped
    # over two comment lines passed the gate while the token sat whole in the
    # file. Each adjacent line PAIR is re-scanned with the break and the
    # second line's comment leader removed, for the token-shaped tiers only
    # (filenames and coined identity tokens; the phrasal tiers stay per-line by
    # design). A pair hit already reported by the line scan is not repeated.
    token_cats = {"INTERNAL-FILE", "FLEET-HOST"} | LEDGER_CATS
    token_patterns = [(c, q) for c, q in block_patterns if c in token_cats]
    if token_patterns:
        lines = content.splitlines()
        already = {v[1].split(" — ")[0].rsplit(": ", 1)[-1] for v in violations}
        for i in range(len(lines) - 1):
            second = re.sub(r"^[\s#/*>-]+", "", lines[i + 1])
            joined = lines[i].rstrip() + second
            for cat, pat in token_patterns:
                match = pat.search(joined)
                if not match:
                    continue
                matched = match.group(0)
                if f"[{cat}] {matched}" in already:
                    continue
                if pat.search(lines[i]) or pat.search(lines[i + 1]):
                    continue  # whole on one line: the line scan owns it
                if cat in LEDGER_CATS and ledger_exempt:
                    continue
                already.add(f"[{cat}] {matched}")
                msg = (f"{display_path}:{i + 1}: [{cat}] {matched} — token wrapped "
                       f"across lines {i + 1}-{i + 2}; remove or replace with "
                       f"public-safe equivalent")
                violations.append(("block", msg))

    return violations


def scan_commit_messages(range_spec, block_patterns, warn_patterns, allowlist_patterns):
    """Scan commit messages in a git range for the same patterns we use on file content.

    range_spec is a git rev-list argument like 'origin/master..HEAD' or 'a..b'.
    Returns list of violation tuples like scan_file does.
    """
    violations = []
    try:
        result = subprocess.run(
            ["git", "log", "--format=%H", range_spec],
            capture_output=True, text=True, cwd=REPO_ROOT, timeout=10, check=True,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
        # Fail CLOSED: an audit that could not enumerate its commits has
        # checked nothing, and returning an empty list here made the caller
        # print PASS on unread input (the pre-push hook treats exit 0 as
        # pass). The failure is reported as a blocking violation so the run
        # exits non-zero through the normal reporting path.
        print(f"ERROR: git log {range_spec} failed: {e}", file=sys.stderr)
        violations.append((
            "block",
            f"commit-message audit could not run — git log {range_spec} "
            f"failed ({e}); refusing to report PASS on unread input",
        ))
        return violations

    shas = [s for s in result.stdout.splitlines() if s.strip()]
    for sha in shas:
        try:
            msg_result = subprocess.run(
                ["git", "log", "-1", "--format=%B", sha],
                capture_output=True, text=True, cwd=REPO_ROOT, timeout=10, check=True,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
            # Same class, one commit wide: a message that could not be read
            # is an unchecked commit, not a checked-clean one.
            violations.append((
                "block",
                f"commit {sha[:8]}: message could not be read ({e}) — "
                f"unchecked, refusing to report it clean",
            ))
            continue

        msg_text = msg_result.stdout
        for line_no, line in enumerate(msg_text.splitlines(), 1):
            line_stripped = line.strip()
            if not line_stripped:
                continue
            # Same per-match allowlist rule as scan_file: ALLOWLIST_IMMUNE_CATS
            # block even on an allowlisted line (identity-token decision 2026-07-08).
            line_allowlisted = is_allowlisted(line_stripped, allowlist_patterns)

            for cat, pat in block_patterns:
                match = pat.search(line)
                if match:
                    if line_allowlisted and cat not in ALLOWLIST_IMMUNE_CATS:
                        continue
                    matched = match.group(0)
                    if cat == "HEX-SECRET" and is_sha256_line(line):
                        continue
                    msg = f"commit {sha[:8]} msg:{line_no}: [{cat}] {matched} — remove or replace with public-safe equivalent (amend before push)"
                    violations.append(("block", msg))
                    break

            if line_allowlisted:
                continue

            # Commit messages use WARN_PATTERNS as-is (no path-based exemption;
            # commit messages are unconditionally part of public history).
            for cat, pat in warn_patterns:
                match = pat.search(line)
                if match:
                    matched = match.group(0)
                    msg = f"commit {sha[:8]} msg:{line_no}: [{cat}] {matched} — verify legitimate public use in commit message"
                    violations.append(("warn", msg))

    return violations


def main():
    parser = argparse.ArgumentParser(description="Public content audit scanner")
    parser.add_argument("--dir", help="Scan specific directory tree (for test fixtures)")
    parser.add_argument("--file", action="append", default=[], help="Scan specific file (repeatable)")
    parser.add_argument("--from-ref", help="Read file content via `git show <ref>:<file>` (pre-push: --from-ref HEAD)")
    parser.add_argument("--commit-msgs", help="Scan commit messages in given range (e.g. 'origin/master..HEAD' for pre-push)")
    parser.add_argument("--require-clean", action="store_true", help="Exit 1 if any violations found (for should-pass tests)")
    parser.add_argument("--require-both", action="store_true", help="Exit 0 only if both block and warn violations found")
    parser.add_argument("--require-fail", action="store_true", help="Exit 0 only if violations found (for should-fail tests)")

    args = parser.parse_args()

    # FAIL-CLOSED, and before anything else is read: without the private
    # pattern file this scanner would run a reduced tier set and print PASS,
    # which is the exact failure it exists to prevent. A refusal (exit 2) says
    # the scan did not happen; it is deliberately not exit 1, so no caller can
    # read it as a detection, and not exit 0, so none can read it as clean.
    patterns_path = resolve_patterns_path()
    try:
        private_patterns = load_private_patterns(patterns_path)
    except PatternsUnavailable as e:
        refuse(
            f"{e}\n         the private pattern file is required and must be "
            f"complete. Set {ENV_VAR_PATTERNS} to point at it, or place it at "
            f"{DEFAULT_PATTERNS_PATH}. A missing pattern file is never a "
            f"silent pass and never a scan with fewer patterns."
        )

    allowlist_patterns = load_allowlist(ALLOWLIST_FILE)
    block_compiled = compile_patterns(build_block_patterns(private_patterns))
    warn_compiled = compile_patterns(WARN_PATTERNS)

    all_violations = []

    if args.commit_msgs:
        # Commit-message scan mode (per Group P): scan messages in a range
        # for the same patterns we use on file content. Useful as a pre-push
        # gate to catch agent abbrevs / internal vocab in commit messages
        # before they become public history.
        all_violations.extend(
            scan_commit_messages(args.commit_msgs, block_compiled, warn_compiled, allowlist_patterns)
        )
        # When --commit-msgs is the only mode, skip file scan.
        if not args.dir and not args.file and not args.from_ref:
            files = []
        else:
            if args.dir:
                files = get_files_in_dir(args.dir)
            elif args.file:
                files = args.file
            else:
                files = get_tracked_files(from_ref=args.from_ref)
    else:
        if args.dir:
            files = get_files_in_dir(args.dir)
        elif args.file:
            files = args.file
        else:
            files = get_tracked_files(from_ref=args.from_ref)

    if not files and not args.commit_msgs:
        print("ERROR: no files to scan", file=sys.stderr)
        sys.exit(2)

    repo_root = REPO_ROOT if not args.dir else Path(args.dir).resolve()

    # Refuse every unscannable path up front, before any file is opened, so a
    # run that will be refused does not first emit findings for the files it
    # did manage to scan. Paths from --dir and from the git file lists are
    # inside their root by construction; --file is the surface a caller can
    # point anywhere.
    #
    # Containment is checked for every source. Readability is checked only for
    # caller-named --file paths: --dir paths come from os.walk and git-list
    # paths come from the index or a tree object, so a caller cannot aim those
    # at something that is not there.
    scanning_named_files = bool(args.file) and not args.dir
    for filepath in files:
        display_path = repo_relative_path(filepath, repo_root)
        if scanning_named_files:
            require_readable_file(filepath, display_path, repo_root,
                                  from_ref=args.from_ref)

    for filepath in sorted(files):
        violations = scan_file(filepath, block_compiled, warn_compiled, allowlist_patterns, repo_root, from_ref=args.from_ref)
        all_violations.extend(violations)

    blocks = [v for v in all_violations if v[0] == "block"]
    warns = [v for v in all_violations if v[0] == "warn"]

    for sev, msg in all_violations:
        print(msg)

    if blocks:
        print(f"\nBLOCK violations: {len(blocks)}")
    if warns:
        print(f"WARN violations: {len(warns)}")
    if not blocks and not warns:
        print("PASS: no violations found.")

    if args.require_clean:
        sys.exit(0 if not blocks and not warns else 1)
    if args.require_both:
        sys.exit(0 if blocks and warns else 1)
    if args.require_fail:
        sys.exit(0 if all_violations else 1)

    sys.exit(1 if blocks else 0)


if __name__ == "__main__":
    main()
