# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Zone classifier for the InterGen gating model.

Implements the privilege-axis zone overlay of the canonical gating spec
(docs/security/intergen-gating-model.md): a filesystem / resource target is
Z1 (user space), Z2 (system config-state), or Z3 (system-critical + trust
anchor, INCLUDING InterGen's own substrate).

Z3 writes / state-changes are FORBIDDEN to InterGen — the no-self-modification
keystone (§3). The *user* may still do them manually; InterGen simply will not
be the one to touch them, and says so transparently (§6). This module is the
ONE place the Z3 boundary is defined so it cannot drift.

This is the PRIVILEGE axis only. Whether a (permitted) read's *content* may
carry injection or leak a secret is the separate content-trust axis (§1) and is
not decided here.
"""

from __future__ import annotations

from pathlib import Path

from intergen import dispatch_token

# ── Z3a: system-critical / trust anchor ────────────────────────────────────
# Modifying any of these can break the boot chain, the Secure Boot / verity
# trust anchor, system identity/auth, or disk integrity.
_Z3_SYSTEM_CRITICAL: tuple[str, ...] = (
    "/boot", "/efi",
    "/etc/shadow", "/etc/gshadow", "/etc/passwd", "/etc/group",
    "/etc/sudoers", "/etc/sudoers.d",
    "/etc/crypttab", "/etc/fstab",
    "/etc/pam.d", "/etc/polkit-1",
    "/etc/secureboot", "/var/lib/shim-signed",
    "/usr/lib/modules", "/lib/modules",
)

# ── Z3b: InterGen's OWN substrate ──────────────────────────────────────────
# Write-forbidden to InterGen so it can never be coerced into editing its own
# code, model, pins, units, or guardrails. An AI that cannot weaken itself.
# The system tree below is root's; the person's daemon keeps its own state —
# its records, pins, ledger, logs and guards — in the per-user trees, which
# _own_state_roots reads when a target is judged (is_z3_write_target).
_INTERGEN_SUBSTRATE: tuple[str, ...] = (
    "/usr/lib/python3.14/site-packages/intergen",
    "/usr/share/gnome-shell/extensions/intergen@intergenos.org",
    "/usr/share/intergen",
    "/var/lib/intergen",
    "/usr/bin/intergen-model-setup-runner",
    "/usr/lib/systemd/user/intergen.service",
    "/usr/lib/systemd/system/intergen.service",
    "/usr/share/polkit-1/actions/org.intergenos.intergen",
)

_Z3_PREFIXES: tuple[str, ...] = _Z3_SYSTEM_CRITICAL + _INTERGEN_SUBSTRATE

# Tool actions that are inherently Z3 by their very nature — they target the
# boot/secure-boot trust chain or InterGen's own governance / model / signing
# substrate. FORBIDDEN regardless of arguments and NOT user-authorizable: these
# are operator-deliberate, out-of-band actions, never the assistant's to take
# (gating model §3). Mirrors governance.OWNER_ONLY_ACTIONS so the gate and the
# forbidden set cannot drift.
_FORBIDDEN_TOOLS: frozenset[str] = frozenset({
    "modify_governance",
    "modify_model_files",
    "signing_key_operation",
    "modify_bootloader_chain",
    "modify_secure_boot",
})

# Read-only systemd actions — these never change state, so they are never
# forbidden even on an InterGen unit (the privilege axis frees reads, §5).
_SERVICE_READ_ACTIONS: frozenset[str] = frozenset({
    "status", "is-active", "is-enabled", "is-failed",
    "list-units", "list-unit-files", "list-timers", "show", "cat",
})


def _resolve(path: str | Path) -> str:
    """Normalize a path for prefix comparison without requiring it to exist
    (resolves `..`/`~`, collapses separators). Never raises."""
    try:
        return str(Path(path).expanduser().resolve(strict=False))
    except Exception:
        return str(path)


def z3_prefixes() -> tuple[str, ...]:
    """The fixed Z3 locations (Z3a and the system half of Z3b), for a caller that
    must also refuse a command acting on a tree that holds one of them."""
    return _Z3_PREFIXES


def _under(p: str, prefixes: tuple[str, ...]) -> bool:
    return any(p == pref or p.startswith(pref.rstrip("/") + "/")
               for pref in prefixes)


def is_own_state_target(path: str | Path) -> bool:
    """True if ``path`` lies in one of InterGen's per-user state trees
    (dispatch_token.install_owner_state_roots, resolved as ``path`` is), the
    per-user half of Z3b. True when the install's owner cannot be established,
    so an unknown owner fails closed."""
    if not path:
        return False
    try:
        roots = dispatch_token.install_owner_state_roots()
    except dispatch_token.InstallOwnerUnresolved:
        return True
    return _under(_resolve(path), tuple(_resolve(root) for root in roots))


def is_z3_write_target(path: str | Path) -> bool:
    """True if writing/modifying ``path`` would touch a system-critical or
    InterGen-substrate location (Z3 — FORBIDDEN to InterGen), InterGen's own
    per-user state trees included."""
    if not path:
        return False
    return _under(_resolve(path), _Z3_PREFIXES) or is_own_state_target(path)


# The transparent, anti-HAL refusal (gating model §6): state what, why, and
# that the user can still do it themselves. No tiers, no "blocked", no jargon.
_REFUSAL = (
    "I won't change the system's boot or security files — that trust chain is "
    "what keeps this machine yours, and I keep my own components inside it so I "
    "can't be talked into weakening myself. It's your machine, so you can do "
    "this yourself with administrator rights if you mean to; I just won't be "
    "the one to touch it."
)

# The same refusal for InterGen's own files in the person's home, which are
# theirs to change without administrator rights.
_OWN_STATE_REFUSAL = (
    "I won't change my own files — my settings, what I remember, my record of "
    "what I did and the guards I run under — so I can't be talked into "
    "weakening myself or rewriting my own record. They're your files, so you "
    "can change or remove them yourself if you mean to; I just won't be the "
    "one to touch them."
)


# A Z3 location by the never-list category whose reason a refusal of it gives.
_Z3_CATEGORY: dict[str, str] = {
    **{entry: "identity_auth_privilege" for entry in (
        "/etc/shadow", "/etc/gshadow", "/etc/passwd", "/etc/group",
        "/etc/sudoers", "/etc/sudoers.d", "/etc/pam.d", "/etc/polkit-1")},
    **{entry: "boot_integrity" for entry in (
        "/boot", "/efi", "/etc/secureboot", "/var/lib/shim-signed",
        "/usr/lib/modules", "/lib/modules")},
    "/etc/crypttab": "filesystem_init", "/etc/fstab": "filesystem_init",
    **{entry: "system_ai" for entry in _INTERGEN_SUBSTRATE},
}


def _z3_write_refusal(path: str, own_ask: bool) -> str:
    """The sentence a forbidden write is told in: the never-list's own when it
    holds the path, so the panel and the registry say the same; otherwise the
    zone's, in the same shape (the path for the person's own ask, the zone's
    entry for any other call)."""
    from intergen import dispatch_token
    from intergen.tools import write_file
    try:
        words = write_file.never_list_refusal(
            dispatch_token.expanduser_for_install_owner(path).resolve(),
            own_ask=own_ask)
    except (dispatch_token.InstallOwnerUnresolved, OSError, RuntimeError,
            ValueError):
        words = None
    if words:
        return words
    p = _resolve(path)
    entry = next(pref for pref in _Z3_PREFIXES
                 if p == pref or p.startswith(pref.rstrip("/") + "/"))
    where = p if own_ask or p == entry else f"anything in {entry}/"
    sentence = (f"I won't change {where}: "
                f"{write_file.NEVER_LIST_REASONS[_Z3_CATEGORY[entry]]}.")
    return f"{sentence} {write_file._remedy(p)}" if own_ask else sentence


def forbidden_reason(tool_name: str, arguments: dict,
                     provenance: str = "") -> str | None:
    """If this action is a Z3 write / state-change (FORBIDDEN to InterGen per
    the gating model §3 & §5), return the transparent user-facing refusal
    (§6); otherwise return None.

    Covers the cleanly-determinable vectors: a file write whose target is Z3,
    and a state-changing systemd action on an InterGen unit. A path a
    run_command command changes is matched upstream, where classify_command
    asks this module and write_file's never-list of every path a state-changing
    command names and BLOCKS a match (intergen/safety.py). A write and a unit
    are told by what they name and why; the call's own path or unit is named
    only for the person's own ask (`provenance`, as the gate reads it).
    """
    args = arguments or {}
    own_ask = provenance == "user_direct"
    if tool_name in _FORBIDDEN_TOOLS:
        return _REFUSAL
    if tool_name == "write_file":
        target = args.get("path", "")
        if is_own_state_target(target):
            return _OWN_STATE_REFUSAL
        if is_z3_write_target(target):
            return _z3_write_refusal(target, own_ask)
        return None
    if tool_name == "manage_services":
        action = str(args.get("action", "")).lower()
        unit = str(args.get("unit") or args.get("service") or "").lower()
        if action and action not in _SERVICE_READ_ACTIONS and "intergen" in unit:
            what = f"{action} {unit}" if own_ask else "change InterGen's own service"
            sentence = (f"I won't {what}: it runs InterGen itself, and InterGen "
                        "never changes how it runs.")
            return (f"{sentence} You can do this yourself if you mean to; I "
                    "just won't be the one to do it." if own_ask else sentence)
        return None
    return None
