#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
# scripts/anchor-tracker.sh — advance the TRACKER anchor to the public repo's
# current HEAD + commit + push the private repo. Invoked by the public repo's
# pre-push gate when an out-of-date anchor is detected.
#
# Workflow:
#   1. Read public-repo's about-to-be-pushed HEAD (passed as $1, or auto-detect)
#   2. Read TRACKER.md's current ANCHOR line
#   3. If they match and the private repository at home holds that commit,
#      no-op (push proceeds); if home does not show it, fail and say so
#   4. Otherwise, rewrite the ANCHOR line in TRACKER.md to point at HEAD
#   5. git add + commit (conventional-commit-formatted) + push private repo
#   6. Public repo's pre-push gate then re-verifies + allows the public push
#
# This is the anti-drift enforcement: every public-repo push to master
# advances the TRACKER anchor in lock-step. Drift becomes mechanically
# impossible at the push boundary.
#
# Operator workflow note: substantive TRACKER content updates (STATE banner
# refresh, new entries, status changes) are handled manually and happen
# as separate manual edits + commits to the private repo. This script only
# advances the ANCHOR line — the bookkeeping piece, not the content piece.
# Operator should still update STATE banner + relevant entries when state
# materially changes; this script ensures the anchor-bookkeeping always
# tracks the public-repo HEAD without operator action.
#
# WHO THE ANCHOR COMMIT IS ATTRIBUTED TO (required)
# -------------------------------------------------
# The anchor commit carries a Co-Authored-By trailer, and a trailer is a
# disclosure of who did the work. Until 2026-08-25 this script carried a
# hard-coded trailer naming one specific model, which it asserted regardless of
# what was actually running — a disclosure the script could not know to be true.
#
# The trailer value is now read from INTERGENOS_COMMIT_COAUTHOR, which the
# session or seat driving the push sets to its own "Name <address>", e.g.
#
#   export INTERGENOS_COMMIT_COAUTHOR='Example Author <noreply@example.invalid>'
#
# When it is unset or malformed this script REFUSES (exit 2) rather than
# stamping a guess. An unattributed commit is the failure this prevents; a
# refused push is recoverable in one command. Also documented in the private
# repository's docs/operations/branch-model.md, anchor section.
#
# Usage:
#   scripts/anchor-tracker.sh                    # auto-detect HEAD
#   scripts/anchor-tracker.sh <SHA>              # anchor to specific SHA
#   scripts/anchor-tracker.sh --dry-run [<SHA>]  # rehearse; change nothing
#
# --dry-run prints the anchor line it would write and the private-repo commit it
# would make, and touches neither repository. It exists so the pre-push gate that
# calls this script can be proved against the REAL hook without performing a real
# outward write. It applies exactly the same checks as the real path — a
# rehearsal that passes where the real run would refuse is a rehearsal of a
# different script.
#
# Exit codes:
#   0 — anchor advanced (or already current; no-op; or dry run completed)
#   1 — anchor advancement failed (network, conflict, etc.)
#   2 — script invocation error (bad arguments, or no co-author stated), or a
#       repository check refused (the message names the check; see below)

set -euo pipefail

# ---- The git variables a hook hands on are dropped at entry ----------------
# git exports GIT_DIR, as an ABSOLUTE path, to a hook run from a linked
# worktree, and other hooks inherit GIT_INDEX_FILE and its kin. Any of them,
# inherited, sends EVERY git command below to the pushing repository whatever
# directory the command names. Measured 2026-11-19 on stand-ins: a push of
# public master from a linked worktree ran this script with the public
# worktree's GIT_DIR, and the anchor commit, carrying the whole private
# ledger, was made on public master and pushed to the public origin. Every
# git call below names its repository with git -C, so none of these is needed.
# GIT_CONFIG_PARAMETERS carries the outer command's -c options (a -c option
# can name a remote URL or a work tree) and GIT_NAMESPACE its ref namespace;
# neither belongs to the private repository's commands. Measured in the same
# run, git also hands a hook GIT_EXEC_PATH, which locates git's own programs
# and names no repository, so it stays.
for _git_var in GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY \
                GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR GIT_PREFIX \
                GIT_CONFIG_PARAMETERS GIT_NAMESPACE; do
    unset "$_git_var"
done

# ---- Argument parsing ----------------------------------------------------
# ANCHOR_TRACKER_DRY_RUN=1 is the environment equivalent of --dry-run. It exists
# because the caller that most needs rehearsing is the pre-push gate, which
# invokes this script with a fixed argument list and cannot be asked to add a
# flag. An environment variable reaches the child process unchanged, so the gate
# can be proved end-to-end against the real hook without an outward write.
DRY_RUN=0
[ "${ANCHOR_TRACKER_DRY_RUN:-0}" = "1" ] && DRY_RUN=1
POSITIONAL=()
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1; shift ;;
        --)        shift; while [ $# -gt 0 ]; do POSITIONAL+=("$1"); shift; done ;;
        -*)        echo "ERROR: unknown option: $1" >&2
                   echo "  usage: $(basename "$0") [--dry-run] [<SHA>]" >&2
                   exit 2 ;;
        *)         POSITIONAL+=("$1"); shift ;;
    esac
done
if [ "${#POSITIONAL[@]}" -gt 1 ]; then
    echo "ERROR: at most one SHA may be given; got ${#POSITIONAL[@]}" >&2
    exit 2
fi
set -- ${POSITIONAL[@]+"${POSITIONAL[@]}"}

# ---- Who this commit is attributed to (checked BEFORE any work) ----------
# Checked up front, and on the rehearsal path too, so --dry-run refuses for the
# same reason and at the same point the real run would.
COAUTHOR="${INTERGENOS_COMMIT_COAUTHOR:-}"
if [ -z "$COAUTHOR" ]; then
    echo "ERROR: INTERGENOS_COMMIT_COAUTHOR is not set." >&2
    echo "  The anchor commit carries a Co-Authored-By trailer, which discloses" >&2
    echo "  who did the work. This script will not guess it." >&2
    echo "  Set it to the author driving this push, then retry:" >&2
    echo "    export INTERGENOS_COMMIT_COAUTHOR='Name <address@example>'" >&2
    exit 2
fi
if ! printf '%s' "$COAUTHOR" | grep -qE '^[^<>]+ <[^<>[:space:]]+@[^<>[:space:]]+>$'; then
    echo "ERROR: INTERGENOS_COMMIT_COAUTHOR is malformed: '$COAUTHOR'" >&2
    echo "  A Co-Authored-By trailer value must be 'Name <address@example>'." >&2
    echo "  Refusing rather than stamping an unusable trailer into a commit." >&2
    exit 2
fi

# ---- Is this path a git repository? --------------------------------------
# ONE function, because the answer must not differ between the discovery chain
# and the assertions that follow it — that split is exactly how this went wrong.
#
# NOT `[ -d "$path/.git" ]`. In a git WORKTREE, .git is a FILE holding a
# `gitdir:` pointer, not a directory, so the directory test calls a real
# repository "not a git repo". Measured 2026-08-25: it refused the ordinary
# development worktree this project authors in, and the anchor gate then blocked
# a push with a message that misstated the cause.
#
# `git rev-parse --git-dir` answers the question actually being asked, in every
# shape git produces: a normal clone, a worktree, a bare repository, or a
# subdirectory of any of them.
is_git_repo() {
    git -C "$1" rev-parse --git-dir >/dev/null 2>&1
}

# Public-repo path defaults to this script's parent dir (anchor-tracker.sh
# lives in scripts/, so parent is the repo root). Override via env for
# non-standard layouts.
SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PUBLIC_REPO="${INTERGENOS_PUBLIC_REPO:-$(cd "$SCRIPT_DIR/.." && pwd)}"

# The private repository's directory name, stated once. Two discovery arms below
# look for it in different parents; naming it here keeps them from drifting apart
# and keeps the literal to a single line.
PRIVATE_REPO_DIRNAME="intergenos-private"

# The private repository's own URL, as its clones' origin names it, built from
# the name stated once above: the anchor step's push allow list, of one. Every
# push URL of the private branch's remote must name this repository in the one
# spelling url_key gives below (scheme, user, port, a trailing slash and .git
# dropped, case folded, ssh.github.com read as github.com), or the step refuses
# before it writes. The private repository's pre-push hook applies the same
# rule, but a clone whose hooks are not active has no such hook, so this check
# stands alone.
PRIVATE_REPO_URL="git@github.com:InterGenJLU/${PRIVATE_REPO_DIRNAME}.git"

# Private-repo discovery chain (first match wins):
#   1. $INTERGENOS_PRIVATE_REPO env var (explicit override)
#   2. $HOME/intergenos-private (common layout — home-dir sibling)
#   3. $PUBLIC_REPO/../intergenos-private (sibling-of-public-repo layout)
# Fails with actionable error if none resolve to a git repo.
if [ -n "${INTERGENOS_PRIVATE_REPO:-}" ]; then
    PRIVATE_REPO="$INTERGENOS_PRIVATE_REPO"
elif is_git_repo "${HOME:-/nonexistent}/$PRIVATE_REPO_DIRNAME"; then
    PRIVATE_REPO="$HOME/$PRIVATE_REPO_DIRNAME"
elif is_git_repo "$PUBLIC_REPO/../$PRIVATE_REPO_DIRNAME"; then
    PRIVATE_REPO="$(cd "$PUBLIC_REPO/.." && pwd)/$PRIVATE_REPO_DIRNAME"
else
    echo "ERROR: private repo not found via any of:" >&2
    echo "  - \$INTERGENOS_PRIVATE_REPO env var" >&2
    echo "  - \$HOME/intergenos-private" >&2
    echo "  - \$PUBLIC_REPO/../intergenos-private" >&2
    echo "  Set INTERGENOS_PRIVATE_REPO to the clone path of InterGenJLU/intergenos-private" >&2
    exit 2
fi
TRACKER="$PRIVATE_REPO/TRACKER.md"

# The message names the test that failed, not just a conclusion. "not a git
# repo" was flatly wrong about a worktree and gave the reader nothing to check.
is_git_repo "$PUBLIC_REPO" || {
    echo "ERROR: PUBLIC_REPO ($PUBLIC_REPO) is not a git repository" >&2
    echo "  (git -C \"$PUBLIC_REPO\" rev-parse --git-dir failed there)" >&2
    exit 2
}
is_git_repo "$PRIVATE_REPO" || {
    echo "ERROR: PRIVATE_REPO ($PRIVATE_REPO) is not a git repository" >&2
    echo "  (git -C \"$PRIVATE_REPO\" rev-parse --git-dir failed there)" >&2
    exit 2
}
[ -f "$TRACKER" ] || { echo "ERROR: TRACKER not found at $TRACKER" >&2; exit 2; }

# ---- Which repository each git call reaches: checked BEFORE any write -------
# The dry run applies the same checks (it exits after them, below). Each
# refusal names the check that refused and writes nothing.
refuse() {   # <check> <what failed>
    echo "[anchor-tracker] REFUSED by the $1 check: $2" >&2
    echo "  Nothing was written to either repository." >&2
    exit 2
}
url_key() {   # <url>: one spelling for every spelling git accepts for one repository's URL
    # The scheme, the user, a port, a trailing slash and a trailing .git are
    # dropped and the case is folded: GitHub resolves owner and repository
    # names without regard to case, and serves ssh on ssh.github.com as well.
    # A local path keeps its own spelling, folded.
    local u="$1" host
    u="${u%/}"; u="${u%.git}"; u="${u%/}"
    case "$u" in
        file://*) u="${u#file://}" ;;
        /*|.*|~*) ;;
        *://*)    u="${u#*://}"; u="${u#*@}"; host="${u%%/*}"; u="${host%:*}/${u#*/}" ;;
        *:*)      u="${u#*@}"; u="${u%%:*}/${u#*:}" ;;
    esac
    case "$u" in ssh.github.com/*) u="github.com/${u#ssh.github.com/}" ;; esac
    printf '%s' "${u,,}"
}
index_digest() {   # <repo>: the hash of its index file, or "none" when it has none
    local idx
    idx=$(git -C "$1" rev-parse --path-format=absolute --git-path index) || return 1
    if [ -f "$idx" ]; then git -C "$1" hash-object --no-filters -- "$idx"; else printf none; fi
}
[ "$(git -C "$PRIVATE_REPO" rev-parse --is-inside-work-tree 2>/dev/null)" = "true" ] \
    && [ -z "$(git -C "$PRIVATE_REPO" rev-parse --show-prefix 2>/dev/null)" ] \
    || refuse "private top level" "$PRIVATE_REPO is not the top level of a work tree"
PRIV_GIT=$(git -C "$PRIVATE_REPO" rev-parse --path-format=absolute --git-common-dir) \
    || refuse "private git dir" "git cannot name the git dir of $PRIVATE_REPO"
PUB_GIT=$(git -C "$PUBLIC_REPO" rev-parse --path-format=absolute --git-common-dir) \
    || refuse "public git dir" "git cannot name the git dir of $PUBLIC_REPO"
[ "$PRIV_GIT" != "$PUB_GIT" ] \
    || refuse "private git dir" "$PRIVATE_REPO answers with the public repository's git dir ($PUB_GIT)"
git -C "$PRIVATE_REPO" ls-files --error-unmatch -- TRACKER.md >/dev/null 2>&1 \
    || refuse "private ledger" "TRACKER.md is not a tracked file of $PRIVATE_REPO"
PUB_ROOTS=$(git -C "$PUBLIC_REPO" rev-list --max-parents=0 HEAD) \
    || refuse "public history" "git cannot list the root commits of $PUBLIC_REPO"
PRIV_ROOTS=$(git -C "$PRIVATE_REPO" rev-list --max-parents=0 HEAD) \
    || refuse "private history" "git cannot list the root commits of $PRIVATE_REPO"
for _root in $PRIV_ROOTS; do
    case $'\n'"$PUB_ROOTS"$'\n' in
        *$'\n'"$_root"$'\n'*)
            refuse "private history" "$PRIVATE_REPO shares the root commit $_root with the public repository: it is a clone of it" ;;
    esac
done
PRIV_BRANCH=$(git -C "$PRIVATE_REPO" symbolic-ref -q --short HEAD) \
    || refuse "private remote" "$PRIVATE_REPO is not on a branch"
PRIV_REMOTE=$(git -C "$PRIVATE_REPO" config --get "branch.$PRIV_BRANCH.remote") \
    || refuse "private remote" "branch $PRIV_BRANCH of $PRIVATE_REPO names no remote"
PRIV_MERGE=$(git -C "$PRIVATE_REPO" config --get "branch.$PRIV_BRANCH.merge") \
    || refuse "private remote" "branch $PRIV_BRANCH of $PRIVATE_REPO names no upstream branch"
# A push goes to EVERY push URL of the remote, so every one is checked. One is
# refused when, in one spelling, it names the public repository on any host
# (an ssh host alias or a mirror included), or equals the public repository
# itself or any URL of the public repository's own remotes; those refusals say
# so by name. Every other one that is not the private repository's own URL
# (PRIVATE_REPO_URL above) is refused as well: a local path, a mirror, another
# repository of the same owner. The private repository's own pre-push hook
# applies the same rule where its hooks are active; this check does not rely
# on it.
PRIV_URLS=$(git -C "$PRIVATE_REPO" remote get-url --push --all "$PRIV_REMOTE") \
    || refuse "private remote" "remote $PRIV_REMOTE of $PRIVATE_REPO has no push URL"
PRIV_URL_KEY=$(url_key "$PRIVATE_REPO_URL")
PUB_KEYS="$(url_key "$PUBLIC_REPO")"$'\n'"$(url_key "$PUB_GIT")"$'\n'
_pub_remotes=$(git -C "$PUBLIC_REPO" remote) \
    || refuse "push target" "git cannot list the remotes of $PUBLIC_REPO"
while IFS= read -r _r; do
    [ -n "$_r" ] || continue
    _urls=$(git -C "$PUBLIC_REPO" remote get-url --all "$_r" \
            && git -C "$PUBLIC_REPO" remote get-url --push --all "$_r") \
        || refuse "push target" "git cannot read the URLs of remote $_r of $PUBLIC_REPO"
    while IFS= read -r _u; do PUB_KEYS+="$(url_key "$_u")"$'\n'; done <<< "$_urls"
done <<< "$_pub_remotes"
while IFS= read -r _url; do
    [ -n "$_url" ] || continue
    _key=$(url_key "$_url")
    case "$_key" in
        intergenjlu/intergenos|*/intergenjlu/intergenos)
            refuse "push target" "the private remote $PRIV_REMOTE pushes to $_url, which names the public repository InterGenJLU/intergenos" ;;
    esac
    case $'\n'"$PUB_KEYS" in
        *$'\n'"$_key"$'\n'*)
            refuse "push target" "the private remote $PRIV_REMOTE pushes to $_url, a URL of the public repository" ;;
    esac
    [ "$_key" = "$PRIV_URL_KEY" ] \
        || refuse "push target" "the private remote $PRIV_REMOTE pushes to $_url, which is not the private repository ($PRIVATE_REPO_URL)"
done <<< "$PRIV_URLS"
PRIV_HEAD_BEFORE=$(git -C "$PRIVATE_REPO" rev-parse HEAD)
PUB_HEAD_BEFORE=$(git -C "$PUBLIC_REPO" rev-parse HEAD)
PUB_INDEX_BEFORE=$(index_digest "$PUBLIC_REPO") \
    || refuse "public index" "git cannot name the index of $PUBLIC_REPO"

# Determine target SHA.
if [ $# -ge 1 ]; then
    TARGET_SHA="$1"
else
    TARGET_SHA=$(git -C "$PUBLIC_REPO" rev-parse HEAD)
fi
TARGET_SHORT=$(git -C "$PUBLIC_REPO" rev-parse --short=8 "$TARGET_SHA")

# Read current anchor.
CURRENT_ANCHOR=$(grep -oE '<!-- ANCHOR: public-master HEAD [a-f0-9]+ -->' "$TRACKER" | head -1 | awk '{print $5}' || true)

if [ -z "$CURRENT_ANCHOR" ]; then
    echo "[anchor-tracker] no ANCHOR line in TRACKER; cannot proceed without bootstrap" >&2
    exit 1
fi

if [ "$CURRENT_ANCHOR" = "$TARGET_SHORT" ] || [ "$CURRENT_ANCHOR" = "$TARGET_SHA" ]; then
    # The line in the file is not the anchor at home: a commit or a push that
    # was refused leaves it standing here, and the next try of the same public
    # push finds it. So "already at" is said only when the ledger is committed
    # and the address the push goes to shows this very commit; no answer from
    # there is not a yes. Measured 2026-12-22 on stand-ins: after each of four
    # refusals the second try ended 0 with the anchor not at home.
    HOME_HEAD=$(git -C "$PRIVATE_REPO" ls-remote "${PRIV_URLS%%$'\n'*}" "$PRIV_MERGE" | cut -f1) || HOME_HEAD=""
    LEDGER="committed"; git -C "$PRIVATE_REPO" diff --quiet HEAD -- TRACKER.md || LEDGER="not committed"
    if [ "$LEDGER" = "committed" ] && [ "$HOME_HEAD" = "$PRIV_HEAD_BEFORE" ]; then
        echo "[anchor-tracker] anchor already at $CURRENT_ANCHOR; no-op"
        exit 0
    fi
    echo "[anchor-tracker] ERROR: the anchor line names $CURRENT_ANCHOR here, but home does not show this commit" >&2
    echo "  $PRIVATE_REPO is at $PRIV_HEAD_BEFORE, the line $LEDGER; home shows ${HOME_HEAD:-no answer}." >&2
    echo "  Commit and push the private repository, then try again: git -C \"$PRIVATE_REPO\" status" >&2
    exit 1
fi

if [ "$DRY_RUN" = "1" ]; then
    echo "[anchor-tracker] DRY RUN — nothing is written to either repository."
    echo "  public repo:      $PUBLIC_REPO"
    echo "  private repo:     $PRIVATE_REPO"
    echo "  tracker file:     $TRACKER"
    echo "  anchor line now:  <!-- ANCHOR: public-master HEAD $CURRENT_ANCHOR -->"
    echo "  anchor line would become:"
    echo "                    <!-- ANCHOR: public-master HEAD $TARGET_SHORT -->"
    echo "  would commit to:  $PRIVATE_REPO (subject below), then push it"
    echo "    chore(anchor): advance TRACKER anchor to public-master \`${TARGET_SHORT}\`"
    echo "  attributed to:    Co-Authored-By: $COAUTHOR"
    exit 0
fi

echo "[anchor-tracker] advancing anchor: $CURRENT_ANCHOR → $TARGET_SHORT"

# Rewrite the ANCHOR line in place.
python3 - "$TRACKER" "$TARGET_SHORT" <<'PY'
import sys, re, pathlib
path = pathlib.Path(sys.argv[1])
new_sha = sys.argv[2]
text = path.read_text()
new_text, n = re.subn(
    r'<!-- ANCHOR: public-master HEAD [a-f0-9]+ -->',
    f'<!-- ANCHOR: public-master HEAD {new_sha} -->',
    text,
    count=1,
)
if n != 1:
    sys.stderr.write(f"ERROR: expected exactly 1 ANCHOR line, found {n}\n")
    sys.exit(1)
path.write_text(new_text)
PY

# Stage + commit + push the private repository, every git call naming it.
git -C "$PRIVATE_REPO" add -- TRACKER.md
git -C "$PRIVATE_REPO" commit -m "$(cat <<EOF
chore(anchor): advance TRACKER anchor to public-master \`${TARGET_SHORT}\`

Auto-generated by scripts/anchor-tracker.sh as part of the public-repo
pre-push anti-drift discipline. Anchor advances from \`${CURRENT_ANCHOR}\` →
\`${TARGET_SHORT}\` to track the public-repo HEAD being pushed.

This commit is bookkeeping only — substantive TRACKER content updates
(STATE banner refresh, entry changes) land separately as manually-authored
commits.

Co-Authored-By: ${COAUTHOR}
EOF
)" >/dev/null

# ---- After the commit: it is in the private repository, and nothing else moved
refuse_after() {   # <what failed>
    echo "[anchor-tracker] REFUSED by the after-commit check: $1" >&2
    echo "  The anchor commit was made and is NOT pushed; inspect $PRIVATE_REPO and $PUBLIC_REPO." >&2
    exit 2
}
NEW_COMMIT=$(git -C "$PRIVATE_REPO" rev-parse HEAD)
[ "$NEW_COMMIT" != "$PRIV_HEAD_BEFORE" ] \
    || refuse_after "the private repository's HEAD did not move, so the anchor commit is not in it"
[ "$(git -C "$PRIVATE_REPO" rev-parse "$NEW_COMMIT^")" = "$PRIV_HEAD_BEFORE" ] \
    || refuse_after "the new private commit's parent is not the private HEAD it started from"
[ "$(git -C "$PRIVATE_REPO" diff-tree --no-commit-id --name-only -r "$NEW_COMMIT")" = "TRACKER.md" ] \
    || refuse_after "the new private commit changes more than TRACKER.md"
[ "$(git -C "$PUBLIC_REPO" rev-parse HEAD)" = "$PUB_HEAD_BEFORE" ] \
    || refuse_after "the public repository's HEAD moved during the anchor commit"
[ "$(index_digest "$PUBLIC_REPO")" = "$PUB_INDEX_BEFORE" ] \
    || refuse_after "the public repository's index changed during the anchor commit"

# Both streams of the push go to standard error, so a refusal says why: git
# and the remote write their reasons to the push's standard error, and git
# hands a pre-push hook's standard output, where the private repository's own
# hook prints its refusals, to the push's standard output (measured on git
# 2.39). Discarding them left a refused push with no reason shown.
git -C "$PRIVATE_REPO" push "$PRIV_REMOTE" "HEAD:$PRIV_MERGE" >&2 || {
    echo "[anchor-tracker] ERROR: private-repo push to $PRIV_REMOTE failed" >&2
    echo "[anchor-tracker] anchor committed locally at $(git -C "$PRIVATE_REPO" rev-parse --short HEAD) in $PRIVATE_REPO but not pushed" >&2
    exit 1
}

echo "[anchor-tracker] anchor advanced + pushed: $TARGET_SHORT"
exit 0
