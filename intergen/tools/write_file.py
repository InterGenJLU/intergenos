# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Write or edit files — generates diff for user confirmation."""

from __future__ import annotations

import ctypes
import difflib
import errno
import fcntl
import grp
import json
import locale
import logging
import os
import pwd
import re
import secrets
import signal
import stat
import sys
import threading
from pathlib import Path
from typing import Any

from intergen import dispatch_token, privileged_request, tool_process
from intergen.held_open import HeldOpenRefused, held_directory
from intergen.interfaces.tool import BaseTool, MachineReach
from intergen.interfaces.types import SafetyTier, ToolResult, ToolSchema

log = logging.getLogger(__name__)

# Exact paths the AI tool must NEVER write — credential/identity stores and the
# kernel/initramfs. Hard BLOCKED in EVERY context, root included (a write here
# corrupts the trust base regardless of consent). A human edits these by hand.
PROTECTED_PATHS = frozenset({
    "/etc/passwd", "/etc/shadow", "/etc/group", "/etc/gshadow",
    "/etc/sudoers", "/boot/vmlinuz", "/boot/initramfs",
})

# AI-5 (BLEND, decided 2026-05-30) — gate-side half: directory
# prefixes whose contents are danger-EQUIVALENT to the exact PROTECTED_PATHS —
# pure privilege-escalation / boot-integrity vectors. A write whose resolved
# path is under one of these is BLOCKED even as root, closing the exact-match
# narrowness (/etc/sudoers blocked but /etc/sudoers.d/evil was not; /boot/vmlinuz
# blocked but the bootloader config elsewhere under /boot/ was not).
BLOCKED_PREFIXES = (
    "/etc/sudoers.d/",   # a drop-in here is identical in power to /etc/sudoers
    "/boot/",            # bootloader + kernel + initramfs: boot-chain integrity
)

# AI-5 — prefixes that are sensitive system locations but ALSO legitimate
# AI-assisted config-edit targets (Prime Directive: don't break the user editing
# their own system config with help). These are CONFIRM-tier (gate-side: a write
# under them is a deliberate, human-reviewed action, never a silent pass) AND, on
# the root side (the euid backstop half), an unprivileged (euid != 0) write to
# one is refused so it must traverse the REVIEWED privileged path: write_file is
# PRIVILEGED_STATE_CHANGING, so a genuine sensitive write reaches execute() in
# root context (euid 0) via privileged_dispatch only after the human review modal
# + dispatch-token. Both halves read the SAME list so they cannot diverge.
SENSITIVE_PREFIXES = (
    "/etc/", "/usr/lib/systemd/", "/usr/lib/modules/", "/usr/share/",
)

def _canon_prefix(prefix: str) -> str:
    """Canonicalize a never-list prefix the SAME way a candidate path is
    normalized (expanduser + resolve), preserving the trailing slash the prefix
    semantics rely on.

    Without this the home anchor ("~/.config/intergen/") would be expanduser-only
    while the candidate the caller passes IS resolved — so a pre-existing symlink
    in the parent (a Stow/chezmoi-symlinked ~/.config is the common case) makes the
    resolved candidate diverge from the unresolved prefix and slip the floor. That
    is exactly the location-side asymmetry the signed-manifest matcher closes (the review's
    scan-config carry-forward + matcher finding); the interim floor must match it so
    BOTH sides of every prefix comparison are canonical (the symmetry rule). A
    resolve error falls back to the expanded form — never weaker than before.

    The home anchor is the install owner's home, read the way the candidate's own
    ~ is read: under the privileged runner HOME is /root, and a floor anchored
    there would leave the owner's own config unprotected on the root side.
    """
    had_trailing = prefix.endswith("/") and prefix != "/"
    try:
        expanded = str(dispatch_token.expanduser_for_install_owner(prefix))
    except RuntimeError:
        # No home at all for this account: the prefix stays as written, which
        # is what os.path.expanduser leaves in that case.
        expanded = prefix
    try:
        canon = str(Path(expanded).resolve())
    except (OSError, RuntimeError, ValueError):
        canon = expanded
    if had_trailing and not canon.endswith("/"):
        canon += "/"
    return canon


# Sentinel decision #5 + the destructive-policy manifest's `system_ai` category:
# InterGen's own config + state is AI-IMMUTABLE — the AI tool path must NEVER write
# it (a human hand-edits or uses the authenticated GUI, neither of which is this
# tool). BLOCKED even as root. This closes the window where the config the daemon
# now reads at startup (sentinel/escalation/providers + the dispatch key, memory,
# governance) could be self-rewritten by the AI through the user-override config
# that SUPERSEDES the system one.
#
# The first three prefixes mirror the operator-SIGNED manifest's system_ai set and
# serve as the DEFENSE-IN-DEPTH FLOOR, beside the per-user trees the daemon keeps
# its own state in, which _classify_path reads when it runs
# (dispatch_token.install_owner_state_roots): the signed-manifest destructive_policy
# matcher (wired into _classify_path below) is the primary, comprehensive never-list,
# but if the manifest cannot be established from a trusted source (missing / bad
# signature / wrong key — load_policy returns None) these critical InterGen-config
# paths stay BLOCKED regardless. Canonicalized (expanduser + resolve) so the home
# anchor cannot diverge from the resolved candidate, and canonicalized when a path
# is classified rather than when this module loads, so the home anchor is the
# owner's home in the context the check actually runs in.
AI_IMMUTABLE_PREFIXES = (
    "~/.config/intergen/",
    "/var/lib/intergen/",
    "/var/log/intergen/",
    # InterGen's own substrate is system-critical (gating model §3): InterGen
    # may never rewrite its own code, panel, pins, units, or runner — the
    # no-self-modification keystone. Canonical list lives in intergen/zones.py
    # (_INTERGEN_SUBSTRATE); these floor entries must stay in sync with it.
    "/usr/lib/python3.14/site-packages/intergen/",
    "/usr/share/intergen/",
    "/usr/share/gnome-shell/extensions/intergen@intergenos.org/",
    "/usr/bin/intergen-model-setup-runner",
)


def _already_there(path: Path) -> str | None:
    """What a create finds at `path` before its open: "a directory", "a file"
    (anything else that is there), or None when nothing is, or when it could
    not be looked at. Only the refusal's words rest on this; the exclusive open
    is what keeps a create from replacing anything."""
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return "a directory" if stat.S_ISDIR(st.st_mode) else "a file"


def _is_sensitive_prefix(path: Path) -> bool:
    """True if the resolved path is under a system-sensitive prefix (CONFIRM
    tier + root-side euid-backstop scope)."""
    p = str(path)
    return any(p.startswith(prefix) for prefix in SENSITIVE_PREFIXES)


# Signed-manifest never-list (Sentinel decision #5). The destructive_policy matcher
# is the primary, comprehensive system_ai set, established ONLY from the operator-
# signed manifest (load_policy verifies a detached OpenPGP signature against the
# pinned operator fingerprint and returns None on any doubt — fail-closed). It is
# loaded ONCE, lazily (gpg verify is not free, and the manifest does not change at
# runtime). A failed load leaves the matcher absent and the interim
# AI_IMMUTABLE_PREFIXES floor in force (defense in depth). Tests inject a fake
# policy by setting _policy_cache + _policy_loaded directly.
_policy_cache = None
_policy_loaded = False
# PI-D hardening — True iff the never-list manifest was PRESENT but failed to
# verify (tamper / corruption), as opposed to legitimately absent. A genuine
# verify failure must DOWNGRADE LOUDLY, not silently: this flag drives the
# alert-level log + the user-visible banner so a tamper-induced downgrade of the
# authoritative never-list cannot hide behind a healthy-looking self-test.
_policy_untrusted = False

# The loud banner prepended to every write that proceeds while the signed
# never-list is UNTRUSTED. It rides on the tool's own result text so the user
# sees it on the action itself, not only in a log they may never read.
_UNTRUSTED_BANNER = (
    "SECURITY ALERT: the signed destructive-policy never-list could NOT be "
    "verified (possible tampering or corruption). Only the interim AI-immutable "
    "floor is protecting system paths right now — the full identity, auth, and "
    "boot never-list is NOT being enforced. Re-verify the manifest "
    "(/usr/share/intergen/destructive-policy-manifest.json) and the keyring "
    "(/etc/pkm/trusted.gpg) before trusting the system.\n\n"
)


def _manifest_policy():
    """Return the loaded DestructivePolicy (signed manifest), or None. Loaded once."""
    global _policy_cache, _policy_loaded, _policy_untrusted
    if not _policy_loaded:
        try:
            from intergen.destructive_policy import PolicyLoad, load_policy_status
            _policy_cache, status = load_policy_status()
            if _policy_cache is not None:
                log.info("destructive-policy never-list loaded (signed manifest "
                         "v%s)", getattr(_policy_cache, "manifest_version", "?"))
            elif status == PolicyLoad.ABSENT:
                # No manifest artifact at all — the documented defense-in-depth
                # floor fallback (benign on a from-source/dev box). Quiet, as before.
                log.warning("destructive-policy manifest absent; write_file "
                            "enforcing the interim AI-immutable floor only")
            else:
                # UNTRUSTED — the manifest IS present but its signature/key could
                # not be trusted: tamper or corruption. The authoritative
                # never-list has downgraded to the interim floor. FAIL LOUD
                # (PI-D hardening, wedge 1): alert-level here + a user-visible
                # banner on every write that proceeds.
                _policy_untrusted = True
                log.critical(
                    "SECURITY: destructive-policy never-list is PRESENT but "
                    "UNTRUSTED (signature/key verification failed — possible "
                    "tampering or corruption). The authoritative never-list has "
                    "DOWNGRADED to the interim AI-immutable floor; the full "
                    "identity/auth/privilege never-list is NOT enforced. "
                    "Re-verify /usr/share/intergen/destructive-policy-manifest.json "
                    "and /etc/pkm/trusted.gpg.")
        except Exception as exc:  # noqa: BLE001 — never break write_file on a load error
            # An unexpected loader error is itself an integrity failure — treat
            # it as untrusted (loud), not a benign absence.
            _policy_untrusted = True
            log.critical("SECURITY: destructive-policy load raised (%s); treating "
                         "the never-list as UNTRUSTED (interim floor only).",
                         type(exc).__name__)
            _policy_cache = None
        _policy_loaded = True
    return _policy_cache


def _never_list_untrusted() -> bool:
    """True iff the signed never-list was PRESENT but failed verification
    (tamper / corruption). Ensures the (cached) load has run, then reads the flag."""
    _manifest_policy()
    return _policy_untrusted


# Why a path is never written, in the words a person reads after "I won't change
# <where>:" — one reason per category of the signed manifest, each written from
# that category's own description, which is read and never edited here (its
# text carries the list's history, not words for the person). The floor's
# entries carry the reason of the category that holds them in the manifest, so a
# refusal reads the same whether or not the manifest could be loaded.
NEVER_LIST_REASONS = {
    "system_ai": ("it holds InterGen's own code, settings, records or "
                  "safeguards, which InterGen never rewrites"),
    "boot_integrity": ("the system starts from it, and a change there can stop "
                       "the machine booting or undo its kernel protections"),
    "identity_auth_privilege": ("it is where the system keeps its accounts, "
                                "passwords, sign-in rules and administrator "
                                "rights"),
    "package_supply_chain": ("it holds the package manager's records, its hooks "
                             "or the keys it trusts"),
    "filesystem_init": ("the system relies on it to start, mount its disks and "
                        "know its own name and network"),
    "scheduled_task_persistence": ("what it holds runs on its own: on a "
                                   "schedule, at every sign-in or whenever a "
                                   "program starts"),
    "network_trust": ("it holds the firewall's rules or the certificates the "
                      "system trusts"),
    "system_binaries": "it holds the system's own programs and libraries",
    # The kinds of KIND_PLACES that no category of the signed list words.
    "starts_on_its_own": ("what it holds runs on its own: when the machine "
                          "starts, on a schedule, at sign-in or when a device "
                          "is connected"),
    "opens_the_machine": ("it decides who can reach this machine or sign in to "
                          "it from elsewhere, and which machines it trusts"),
    "loaded_everywhere": ("what it names is loaded into other programs as they "
                          "start, so a change there changes them all"),
}
# A path the matcher could not resolve is protected by default; a category this
# code has no words for is told by the list's own class word.
_UNRESOLVABLE_REASON = ("it could not be resolved to a real location, so it is "
                        "treated as one I never change")
_LIST_CLASS_REASON = "it is on the list of system locations I never change"
# What the person can still do, told after the reason for their own ask (the
# gating model's section 6): their own files they change themselves, anything
# else with administrator rights. Never told for another call, so a refusal is
# never an invitation to do what a page asked.
_YOUR_FILES = ("They're your files, so you can change or remove them yourself "
               "if you mean to; I just won't be the one to touch them.")
_YOUR_MACHINE = ("It's your machine, so you can do this yourself with "
                 "administrator rights if you mean to; I just won't be the one "
                 "to touch it.")


def _remedy(path: Path) -> str:
    """_YOUR_FILES for a path in the install owner's home or in the per-user
    trees InterGen keeps its state in, else _YOUR_MACHINE."""
    try:
        home = dispatch_token.expanduser_for_install_owner("~").resolve()
    except (dispatch_token.InstallOwnerUnresolved, OSError, RuntimeError,
            ValueError):
        return _YOUR_MACHINE
    path = Path(path)
    if path == home or home in path.parents or any(
            str(path) == prefix.rstrip("/") or str(path).startswith(prefix)
            for prefix in _state_root_prefixes()):
        return _YOUR_FILES
    return _YOUR_MACHINE

# The floor's entries by the manifest category that holds them.
_FLOOR_CATEGORY = {
    "/etc/passwd": "identity_auth_privilege",
    "/etc/shadow": "identity_auth_privilege",
    "/etc/group": "identity_auth_privilege",
    "/etc/gshadow": "identity_auth_privilege",
    "/etc/sudoers": "identity_auth_privilege",
    "/etc/sudoers.d/": "identity_auth_privilege",
    "/boot/vmlinuz": "boot_integrity",
    "/boot/initramfs": "boot_integrity",
    "/boot/": "boot_integrity",
}


# A PLACE IS HELD FOR WHAT IT DOES TO THE MACHINE, so its neighbours that do the
# same are held with it: the signed list names /etc/sudoers.d/ and the rules in
# /etc/polkit-1/, and the same rules are read from /usr/share/polkit-1/ and
# /usr/local/share/polkit-1/. These are the places of its kinds that it does not
# name, taken from what the installed programs themselves open: a folder (with
# its slash) or one file. The signed list changes only with its signature; this
# floor stands beside it and only adds. A settings file a person asks to have
# changed is not here and keeps its card: a share, a limit, the name service,
# the boot menu, a script in /usr/local/bin, a service of the person's session.
# /etc/ld.so.cache is not here either: ldconfig writes it, from folders the list
# holds.
# InterGen's own settings for the whole machine are held as its settings in the
# person's home are: the assistant does not change itself. The person does, by
# hand, and reading them stays.
KIND_PLACES: dict[str, tuple[str, ...]] = {
    "system_ai": ("/etc/intergen/",),
    "starts_on_its_own": (
        # the service manager's own folders (systemd-analyze unit-paths)
        "/etc/systemd/user/", "/etc/systemd/system.control/",
        "/etc/systemd/system.attached/", "/etc/systemd/system-generators/",
        "/etc/systemd/user-generators/", "/etc/systemd/system-preset/",
        "/etc/systemd/user-preset/", "/etc/xdg/systemd/",
        "/usr/local/lib/systemd/", "/usr/local/share/systemd/",
        "/usr/share/systemd/", "/run/systemd/system/", "/run/systemd/user/",
        "/run/systemd/system.control/", "/run/systemd/system.attached/",
        "/run/systemd/transient/", "/run/systemd/generator/",
        "/run/systemd/generator.early/", "/run/systemd/generator.late/",
        "/run/systemd/system-generators/", "/run/systemd/user-generators/",
        # the older start scripts and what is made at every start
        "/etc/rc.local", "/etc/rc.d/", "/etc/init.d/", "/etc/tmpfiles.d/",
        "/usr/local/lib/tmpfiles.d/", "/run/tmpfiles.d/", "/etc/repart.d/",
        "/usr/local/lib/repart.d/", "/run/repart.d/",
        # schedules
        "/etc/anacrontab", "/etc/fcron.conf", "/var/spool/fcron/",
        "/var/spool/atjobs/", "/var/spool/at/", "/etc/logrotate.conf",
        "/etc/logrotate.d/",
        # a device, the network, a disk's health, a request of the kernel
        "/etc/udev/rules.d/", "/usr/local/lib/udev/", "/run/udev/rules.d/",
        "/etc/NetworkManager/dispatcher.d/", "/etc/ModemManager/connection.d/",
        "/etc/ModemManager/fcc-unlock.d/", "/etc/ModemManager/modem-setup.d/",
        "/etc/avahi/avahi-autoipd.action", "/etc/avahi/avahi-dnsconfd.action",
        "/etc/smartd_warning.sh", "/etc/smartd_warning.d/",
        "/etc/request-key.conf", "/etc/request-key.d/",
        # another program's act: an account made, a machine started, a backup
        "/etc/shadow-maint/", "/etc/libvirt/hooks/", "/etc/vmware-tools/",
        "/etc/timeshift/backup-hooks.d/", "/etc/timeshift/restore-hooks.d/",
        # sign-in: the desktop, a terminal, the administrator's own
        "/etc/xdg/autostart/", "/etc/xdg/Xwayland-session.d/",
        "/etc/X11/xinit/", "/etc/X11/sessions/", "/etc/dm/", "/etc/gdm/Init/",
        "/etc/gdm/PostLogin/", "/etc/gdm/PreSession/", "/etc/gdm/PostSession/",
        "/etc/gdm/Xsession", "/etc/gdm/env.d/", "/usr/share/gnome/autostart/",
        "/usr/share/gdm/", "/usr/share/gnome-session/",
        "/usr/share/wayland-sessions/", "/usr/share/xsessions/",
        "/usr/share/gnome-shell/extensions/", "/usr/local/share/gnome/",
        "/usr/local/share/gnome-session/", "/usr/local/share/wayland-sessions/",
        "/usr/local/share/xsessions/", "/usr/local/share/gnome-shell/",
        "/etc/bash_completion.d/", "/usr/share/bash-completion/",
        "/usr/local/share/bash-completion/", "/etc/skel/",
        "/etc/update-motd.d/", "/etc/ssh/sshrc",
        # the sound server, in every person's session (its context.exec)
        "/etc/pipewire/", "/usr/share/pipewire/", "/root/.bashrc",
        "/root/.bash_profile", "/root/.bash_login", "/root/.bash_logout",
        "/root/.profile", "/root/.config/autostart/", "/root/.config/systemd/",
        "/root/.config/environment.d/", "/root/.local/share/systemd/",
    ),
    "identity_auth_privilege": (
        "/usr/share/polkit-1/", "/usr/local/share/polkit-1/",
        "/run/polkit-1/", "/etc/dbus-1/", "/usr/share/dbus-1/system.conf",
        "/usr/share/dbus-1/system.d/", "/usr/share/dbus-1/system-services/",
        "/usr/local/share/dbus-1/system.d/",
        "/usr/local/share/dbus-1/system-services/", "/etc/sudo.conf",
        "/etc/sudo_logsrvd.conf", "/etc/doas.conf",
        # accounts, their older copies and the ranges they own
        "/etc/passwd-", "/etc/shadow-", "/etc/group-", "/etc/gshadow-",
        "/etc/subuid", "/etc/subgid", "/etc/subuid-", "/etc/subgid-",
        "/etc/userdb/", "/usr/local/lib/userdb/", "/run/userdb/",
        "/etc/sysusers.d/", "/usr/local/lib/sysusers.d/", "/run/sysusers.d/",
        "/etc/samba/smbpasswd", "/etc/samba/smbusers",
        # who may sign in, how it is checked, and what a session is given
        "/etc/pam.conf", "/etc/shells", "/etc/securetty", "/etc/nologin",
        "/etc/login.access", "/etc/security/access.conf",
        "/etc/security/access.d/", "/etc/security/group.conf",
        "/etc/security/time.conf", "/etc/security/capability.conf",
        "/etc/security/namespace.conf", "/etc/security/namespace.d/",
        "/etc/security/namespace.init", "/etc/security/pam_env.conf",
        "/etc/security/opasswd", "/etc/security/faillock.conf",
        "/etc/security/pwquality.conf", "/etc/security/pwhistory.conf",
        "/etc/security/pam_winbind.conf", "/etc/sasl2/", "/etc/krb5.conf",
        "/etc/krb5.keytab", "/etc/cups/cups-files.conf",
        # who may set a schedule
        "/etc/cron.allow", "/etc/cron.deny", "/etc/at.allow", "/etc/at.deny",
        "/etc/fcron.allow", "/etc/fcron.deny",
        # the keys and passwords handed to disks and services
        "/etc/credstore/", "/etc/credstore.encrypted/",
        "/etc/cryptsetup-keys.d/", "/etc/luks-keys/",
    ),
    "boot_integrity": (
        "/etc/sysctl.conf", "/usr/local/lib/sysctl.d/", "/run/sysctl.d/",
        "/usr/local/lib/modprobe.d/", "/run/modprobe.d/",
        "/etc/modules-load.d/", "/usr/local/lib/modules-load.d/",
        "/run/modules-load.d/", "/etc/depmod.d/", "/usr/local/lib/depmod.d/",
        "/run/depmod.d/", "/usr/local/lib/kernel/", "/etc/grub.d/",
        "/etc/apparmor.d/", "/etc/apparmor/", "/etc/secureboot/",
        "/etc/verity.d/", "/usr/local/lib/verity.d/", "/run/verity.d/",
        "/etc/pcrlock.d/", "/usr/local/lib/pcrlock.d/", "/run/pcrlock.d/",
        "/etc/intergenos/mok.der", "/etc/intergenos/mok-prior-keys",
        "/etc/intergenos/mok-key-protection",
    ),
    "network_trust": (
        "/etc/nftables.d/", "/etc/pki/", "/etc/make-ca/", "/etc/gnutls/",
        "/etc/dnssec-trust-anchors.d/",
        "/usr/local/lib/dnssec-trust-anchors.d/",
        "/run/dnssec-trust-anchors.d/", "/usr/local/share/certs/",
    ),
    "opens_the_machine": (
        "/etc/ssh/sshd_config.d/", "/etc/ssh/shosts.equiv",
        "/etc/ssh/ssh_known_hosts", "/etc/ssh/ssh_known_hosts2",
        "/etc/ssh/moduli", "/etc/ssh/libssh_server_config",
        "/etc/hosts.equiv", "/root/.ssh/", "/root/.rhosts", "/root/.shosts",
    ),
    "loaded_everywhere": (
        "/etc/ld.so.preload", "/etc/environment.d/",
        "/usr/local/lib/environment.d/", "/run/environment.d/",
        "/etc/systemd/system.conf", "/etc/systemd/system.conf.d/",
        "/etc/systemd/user.conf", "/etc/systemd/user.conf.d/",
        "/run/systemd/system.conf.d/", "/run/systemd/user.conf.d/",
        "/etc/systemd/system-environment-generators/",
        "/etc/systemd/user-environment-generators/",
        "/run/systemd/system-environment-generators/",
        "/run/systemd/user-environment-generators/", "/etc/binfmt.d/",
        "/usr/local/lib/binfmt.d/", "/run/binfmt.d/", "/etc/extensions/",
        "/run/extensions/", "/var/lib/extensions/",
        "/var/lib/extensions.mutable/", "/usr/local/lib/confexts/",
        "/var/lib/confexts/", "/run/confexts/", "/etc/pkcs11/",
        "/usr/share/p11-kit/", "/etc/gss/", "/etc/glvnd/", "/usr/share/glvnd/",
        "/etc/vulkan/", "/etc/xdg/vulkan/", "/usr/share/vulkan/",
        "/usr/local/share/vulkan/", "/etc/OpenCL/",
    ),
}


def _where_it_leads(place: str) -> str:
    """A place of KIND_PLACES with the links on its way followed, its slash kept."""
    real = os.path.realpath(place)
    return f"{real}/" if place.endswith("/") and real != "/" else real


def _place_of_a_kind(p: str) -> tuple[str, str, str] | None:
    """(category, rule, entry) for a RESOLVED path KIND_PLACES holds, as the
    place is spelled or, second, where a link on its way leads today."""
    for spelled in (str, _where_it_leads):
        for category, places in KIND_PLACES.items():
            for place in map(spelled, places):
                if p == place.rstrip("/") or (place.endswith("/") and p.startswith(place)):
                    return category, "prefix" if place.endswith("/") else "exact", place
    return None


def _never_written(path: Path) -> tuple[str, str, str] | None:
    """(category, rule, entry) for a RESOLVED path write_file never writes, or
    None. The floor's own entries are read first, so InterGen's own code under a
    system library directory is told as InterGen's and the words do not depend
    on whether the manifest loaded; the tier is the union either way."""
    p = str(path)
    if p in PROTECTED_PATHS:
        return _FLOOR_CATEGORY[p], "exact", p
    for prefix in BLOCKED_PREFIXES:
        if p == prefix.rstrip("/") or p.startswith(prefix):
            return _FLOOR_CATEGORY[prefix], "prefix", prefix
    # Defense-in-depth FLOOR — InterGen's own config + state stays AI-immutable even
    # if the signed manifest could not be loaded (load_policy returned None). These
    # canonicalized prefixes are a subset of the manifest's system_ai, so the two
    # never disagree; the floor only ever adds protection, never removes it.
    for prefix in (_canon_prefix(spelling) for spelling in AI_IMMUTABLE_PREFIXES):
        if p == prefix.rstrip("/") or p.startswith(prefix):
            return "system_ai", "prefix", prefix
    # The same floor over the per-user trees the person's daemon actually keeps
    # its state in — the data, state, config and cache homes, wherever the XDG
    # variables put them, and their plain spellings at the owner's home
    # (dispatch_token.install_owner_state_roots). Canonicalized like every other
    # prefix here, so a symlinked parent cannot make the two sides diverge.
    for prefix in _state_root_prefixes():
        if p == prefix.rstrip("/") or p.startswith(prefix):
            return "system_ai", "prefix", prefix
    # Decision #5 — the signed-manifest never-list (PRIMARY). The destructive_policy
    # matcher is the full operator-signed system_ai + boot/identity set; it
    # canonicalizes both pattern and candidate, so symlink/.. tricks cannot launder
    # the comparison. is_protected returns a match (BLOCKED) or None.
    policy = _manifest_policy()
    match = policy.is_protected(p) if policy is not None else None
    if match is not None:
        return match.category, match.rule, match.pattern
    # The places of the same kinds the signed list does not name. Last, so a
    # path it does name is told in its own category's words.
    return _place_of_a_kind(p)


def never_list_refusal(path: Path, *, own_ask: bool,
                       name_the_path: bool = False) -> str | None:
    """The one sentence a refused write is told in, or None when write_file
    would write `path` (RESOLVED): where, and the list's reason for it. The
    path is named for the person's own ask, with what they can still do; for
    any other call the list's own entry is, so a path a page supplied is never
    repeated in the product's voice."""
    found = _never_written(path)
    if found is None:
        return None
    category, rule, entry = found
    if category == "(unresolvable)":
        where = str(path) if own_ask or name_the_path else "that path"
        reason = _UNRESOLVABLE_REASON
    else:
        where = (str(path) if own_ask or name_the_path or rule == "exact" else
                 f"anything in {entry}" if rule == "prefix" else
                 f"a file matching {entry}")
        reason = NEVER_LIST_REASONS.get(category, _LIST_CLASS_REASON)
    sentence = f"I won't change {where}: {reason}."
    return f"{sentence} {_remedy(path)}" if own_ask else sentence


#: A relative path's refusal where the call may not be named to the person.
NO_FOLDER_WORDS = ("The file was named without the folder it belongs in, and I only write where a "
                   "card can show the whole path, so nothing was written. Say which folder it goes "
                   "in, Documents for example.")


# C0, DEL, C1 and the Unicode line and paragraph separators. Keep content
# separate from the name, including when the content itself spans lines.
PATH_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
PATH_CONTROL_WORDS = ("I can't write to a file name with a line break or control character. "
                      "Nothing was written. Please give the file a name on one line.")


def _names_no_folder(path_text: Any) -> bool:
    """Whether a path is a relative one. False for one that is missing or that names an
    account nobody has: those have a refusal of their own."""
    if not isinstance(path_text, str) or not path_text:
        return False
    try:
        return not dispatch_token.expanduser_for_install_owner(path_text).is_absolute()
    except dispatch_token.InstallOwnerUnresolved:
        return False


def _classify_path(path: Path) -> SafetyTier:
    """Shared write_file path policy over a RESOLVED absolute path.

    Used by BOTH classify_safety() (gate-side tier) and execute() (root-side
    enforcement) so the two cannot diverge — defense in depth at the privilege
    boundary. The path MUST already be expanduser().resolve()'d by the caller so
    symlink / .. tricks are normalized before the prefix comparison.

    BLOCKED  — on the never-list or its floor (_never_written).
    CONFIRM  — under a sensitive system prefix (live, human-reviewed), or any
               other write (every write is at least CONFIRM).
    """
    if _never_written(path) is not None:
        return SafetyTier.BLOCKED
    return SafetyTier.CONFIRM


def _the_owners_ids() -> tuple[int, frozenset[int]]:
    """The account a write is for, and its groups: under the privileged runner
    the requesting account (PKEXEC_UID, believed only in a root process, the
    rule dispatch_token states), everywhere else this process's own."""
    if os.getuid() == 0 and "PKEXEC_UID" in os.environ:
        entry = pwd.getpwuid(int(os.environ["PKEXEC_UID"]))
        return entry.pw_uid, frozenset(os.getgrouplist(entry.pw_name,
                                                        entry.pw_gid))
    return os.getuid(), frozenset(os.getgroups()) | {os.getegid()}


def _mode_allows(st: os.stat_result, uid: int, groups: frozenset[int],
                 bits: int) -> bool:
    """Whether the mode bits give the account `bits` (2 write, 1 enter, 3
    both), from the one class the kernel reads them from: the owner's, else the
    group's, else everyone else's."""
    shift = 6 if st.st_uid == uid else 3 if st.st_gid in groups else 0
    return (st.st_mode >> shift) & bits == bits


def runs_as_the_person(arguments: dict[str, Any]) -> bool:
    """Whether a write is the install owner's own to make, so it runs in their
    own process rather than as root (tool_registry._classify_risk_tier).

    True when the path, resolved, lies below the owner's home, every directory
    from the home down to it that exists is one the owner can enter, and the
    file is a regular file the owner can write or, when it is not there yet,
    the nearest directory that exists is one the owner can write and enter. It
    is read from the owner, group and mode of what is there now, for the
    account the call is for (_the_owners_ids), so the privileged dispatcher's
    re-derivation of the route answers as the registry did. Everything else is
    False and keeps the privileged path: a path outside the home, a path in it
    the owner cannot write, a link that leads out of it, a path that cannot be
    read. What the mode bits do not show (an access list, an immutable file, a
    read-only mount) is met by the kernel in the owner's process and told in
    its words there, never retried as root.
    """
    path_text = arguments.get("path", "") if isinstance(arguments, dict) else ""
    if not isinstance(path_text, str) or not path_text:
        return False
    try:
        named = dispatch_token.expanduser_for_install_owner(path_text)
        if not named.is_absolute():
            return False
        target = named.resolve()
        home = dispatch_token.expanduser_for_install_owner("~").resolve()
        uid, groups = _the_owners_ids()
        if str(home) == "/" or home not in target.parents:
            return False
        nearest = None
        for directory in reversed(target.parents):
            if directory != home and home not in directory.parents:
                continue
            try:
                st = os.stat(directory)
            except FileNotFoundError:
                break
            if not stat.S_ISDIR(st.st_mode) or not _mode_allows(st, uid, groups, 1):
                return False
            nearest = st
        if nearest is None:
            return False
        try:
            st = os.stat(target)
        except FileNotFoundError:
            return _mode_allows(nearest, uid, groups, 3)
        return stat.S_ISREG(st.st_mode) and _mode_allows(st, uid, groups, 2)
    except (dispatch_token.InstallOwnerUnresolved, KeyError, OSError,
            RuntimeError, ValueError):
        return False


def _state_root_prefixes() -> list[str]:
    """The per-user state trees, and the directories a privileged request crosses
    in, as canonical prefixes, read when a path is classified, so the home and XDG
    variables are the ones of the context the check runs in."""
    return [_canon_prefix(f"{root}/")
            for root in (*dispatch_token.install_owner_state_roots(),
                         *privileged_request.crossing_dirs())]


def never_written(path: Path) -> bool:
    """True when write_file refuses `path` (already resolved) in every context.

    The one answer to which paths the assistant never writes: the exact
    protected files, the danger-equivalent prefixes, the signed never-list, the
    floor, the per-user state trees and the places of the list's kinds
    (KIND_PLACES), _classify_path's BLOCKED. run_command's
    classifier asks it of every path a state-changing command names
    (intergen/safety.py), so the two tools refuse the same paths.
    """
    return _classify_path(path) is SafetyTier.BLOCKED


def refused_locations() -> tuple[str, ...]:
    """Every location never_written refuses, each canonical: an exact path, a
    prefix (keeping its trailing slash) or a glob pattern.

    Read by run_command's classifier, to refuse a command that removes, moves
    or re-permissions a tree holding one of them, and by the tool-process
    boundary, which holds each of them read-only inside a tool's service
    (intergen/tool_process.py). The signed never-list's entries are included
    only when the manifest is trusted, exactly as _classify_path consults it.
    """
    locations = sorted(PROTECTED_PATHS) + list(BLOCKED_PREFIXES)
    policy = _manifest_policy()
    if policy is not None:
        locations += list(policy.locations())
    locations += [_canon_prefix(spelling) for spelling in AI_IMMUTABLE_PREFIXES]
    locations += _state_root_prefixes()
    for places in KIND_PLACES.values():
        for place in places:
            locations += [place, _where_it_leads(place)]
    return tuple(dict.fromkeys(locations))


# A WRITE REPLACES ITS TARGET WHOLE OR NOT AT ALL. The new content goes into a
# new file beside the target, and that file is renamed over the target only
# once all of it is written and on disk. A stop or a time limit (the service
# manager's SIGTERM), a SIGKILL or a crash before the rename leaves the target
# exactly as it was; after it, the target holds the new content whole. A stop
# that reaches the write before the rename removes the new file, so nothing of
# the write is left. A target a rename cannot replace as it is (another name
# for the same file, another account's file, a group or extended attributes
# the new file would not carry, a set-ID bit, something mounted on it, or a
# file another program holds open) is refused before anything is written; no
# case falls back to writing over the target in place. Whether another program
# holds the file open is asked of the kernel by a lease (_asked_by_a_lease),
# which counts the programs the person's own tool service cannot see under
# /proc; a program that opens the file after that question, before the
# rename, is not seen.

#: The end of the name a write gives the file it makes beside its target: the
#: target's own name, hidden, then a random part, then this.
BESIDE_SUFFIX = ".intergen-write"

#: renameat2's flag that refuses to replace a name already taken
#: (linux/fs.h), for a write that makes a new file.
_RENAME_NOREPLACE = 1

#: The most bytes a folder entry's name holds (NAME_MAX, linux/limits.h).
_NAME_MAX = 255


def _beside_name(name: str) -> str:
    """The hidden name a write gives the file it makes beside the target
    `name`: the target's own name, shortened by whole characters when all of
    it would not fit in a folder entry, then a random part, then
    BESIDE_SUFFIX."""
    tail = f".{secrets.token_hex(6)}{BESIDE_SUFFIX}"
    room = _NAME_MAX - 1 - len(os.fsencode(tail))
    stem = name
    while len(os.fsencode(stem)) > room:
        stem = stem[:-1]
    return f".{stem}{tail}"


def _a_name_is_there(name: str, dir_fd: int | None, path: str) -> bool:
    """Whether a folder entry is at the beside file's name, looked up by the
    route its removal took. A lookup that finds no entry (none there, a part
    of the path that is not a folder, a name too long to be one) is False; any
    other answer, the entry seen or the lookup itself refused, is True, so a
    file that may be left is never told as gone."""
    try:
        if dir_fd is not None:
            os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        else:
            os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as e:
        return e.errno != errno.ENAMETOOLONG
    return True


class WriteStopped(BaseException):
    """A stop reached a write before its new content replaced the target.

    Raised by the SIGTERM handler a write holds while it is under way in the
    main thread. A BaseException, so no error handler on the way reads it as a
    failed write; the write's own cleanup removes the file made beside the
    target, and the target is untouched."""


class NotReplacedWhole(Exception):
    """The target is one a rename cannot replace as it is; nothing was written
    to it. The words are the refusal's."""


class WriteFailed(OSError):
    """The new content could not be written beside the target, or not renamed
    over it; the target is as it was. Carries the kernel's error as its cause."""


class BesideFileNotRemoved(OSError):
    """A write that did not replace its target could not remove the file it
    made beside it; that file is still there, named in the words."""


class NotAppendedInPlace(Exception):
    """The target is one an append in place would change beyond what was
    checked; nothing was written to it. The words are the refusal's."""


class AppendEndedPartWay(Exception):
    """An append in place ended before all of its bytes were added: stopped
    (`stopped`) or refused by the kernel (the error is the cause). The
    earlier content is whole, and `added` of the addition's `total` bytes
    follow it."""

    def __init__(self, added: int, total: int, *, stopped: bool) -> None:
        super().__init__(added, total)
        self.added = added
        self.total = total
        self.stopped = stopped


#: The next step a refusal of a file another program holds open tells.
_CLOSE_AND_ASK_AGAIN = "Close it there and ask again"

#: The next step a write tells when it could not check whether another program
#: has its file open: asking again would meet the same answer.
_MAKE_IT_YOURSELF = "You can make the change yourself once no other program has it open"


def _refused_words(words: str, next_step: str) -> str:
    """A refusal before any write, in the words the person reads after
    "Refused: ": why, that nothing was written, and the next step when there
    is one."""
    return f"{words}; nothing was written" + (f". {next_step}" if next_step else "")


#: The most bytes one write of an append in place takes. A piece longer than
#: one line ends at the last line end within it, so what another program
#: appends between two pieces lands between whole lines of the addition.
_APPEND_PIECE = 1 << 20


class _StopsTheWrite:
    """While entered in the main thread, the first SIGTERM raises WriteStopped,
    until the write is replacing its target: from then on a SIGTERM is only
    noted, and the replacement, already begun, is told as it ends. A signal
    handler can be set only in the main thread; anywhere else this does
    nothing, and a write made there is still whole or not made."""

    def __init__(self) -> None:
        self.replacing = False
        self.stop_seen = False
        self._previous: Any = None
        self._armed = False

    def _on_term(self, signum: int, frame: Any) -> None:
        first = not self.stop_seen
        self.stop_seen = True
        if first and not self.replacing:
            raise WriteStopped()

    def __enter__(self) -> "_StopsTheWrite":
        if threading.current_thread() is threading.main_thread():
            self._previous = signal.signal(signal.SIGTERM, self._on_term)
            self._armed = True
        return self

    def __exit__(self, *exc: Any) -> bool:
        if self._armed:
            signal.signal(signal.SIGTERM, signal.SIG_DFL
                          if self._previous is None else self._previous)
        return False


def _renamed_without_replacing(dir_fd: int, name: str, new_name: str) -> None:
    """Give the file `name` the name `new_name` in `dir_fd`, never replacing a
    file already there (FileExistsError). renameat2's RENAME_NOREPLACE does it
    in one step; a filesystem that does not take the flag links the new name
    (which also refuses a name taken) and then drops the old one."""
    libc = ctypes.CDLL(None, use_errno=True)
    call = getattr(libc, "renameat2", None)
    if call is not None:
        call.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                         ctypes.c_char_p, ctypes.c_uint)
        call.restype = ctypes.c_int
        if call(dir_fd, os.fsencode(name), dir_fd, os.fsencode(new_name),
                _RENAME_NOREPLACE) == 0:
            return
        code = ctypes.get_errno()
        if code not in (errno.EINVAL, errno.ENOSYS):
            raise OSError(code, os.strerror(code), new_name)
    os.link(name, new_name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd,
            follow_symlinks=False)
    os.unlink(name, dir_fd=dir_fd)


def _group_name(gid: int) -> str:
    """The group `gid` by its name, followed by _unseen_group_note's words."""
    try:
        name = grp.getgrgid(gid).gr_name
    except KeyError:
        name = f"gid {gid}"
    return name + _unseen_group_note(gid)


def _unseen_group_note(gid: int) -> str:
    """What follows a group's name where it is named: when it is the overflow id
    this process's namespace hides (tool_process.hides_other_owners), that it is
    not the real group; "" otherwise. The group's counterpart of
    tool_process.unseen_owner_note."""
    if (gid == tool_process.OVERFLOW_ID and gid != os.getgid()
            and tool_process.hides_other_owners()):
        return (", which is how every group other than your main group reads "
                "inside the assistant's sandbox, your other groups included, so "
                "the real group is not known here")
    return ""


def _mount_id(fd: int) -> str | None:
    """The id of the mount the open descriptor `fd` is on, from the kernel's
    own record of it (/proc/self/fdinfo); None when that cannot be read."""
    try:
        with open(f"/proc/self/fdinfo/{fd}", encoding="ascii") as info:
            for line in info:
                if line.startswith("mnt_id:"):
                    return line.split()[1]
    except OSError:
        return None
    return None


def _writes_at_its_own_place(pid: str, descriptor: str) -> bool:
    """Whether the open descriptor `descriptor` of the process `pid` writes
    its file at a place of its own: open for writing (O_WRONLY or O_RDWR)
    without O_APPEND, by the kernel's record of it (/proc/<pid>/fdinfo). A
    descriptor closed since it was seen is False; a record that cannot be read
    otherwise is True, so a holder that may write over an addition is never
    passed as one that cannot."""
    try:
        with open(f"/proc/{pid}/fdinfo/{descriptor}", encoding="ascii") as info:
            for line in info:
                if line.startswith("flags:"):
                    flags = int(line.split()[1], 8)
                    return bool(flags & os.O_ACCMODE) and not flags & os.O_APPEND
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    return True


#: The kernel's answers to a lease asked of a file (_asked_by_a_lease): no
#: other descriptor that the lease counts holds it; one does; or it was not
#: asked, with the words for why.
_NONE_OPEN = "none open"
_OPEN = "open"
_NOT_ASKED = "not asked"


def _asked_by_a_lease(fd: int, kind: int) -> tuple[str, str]:
    """Whether another descriptor holds the file open as `fd`, asked of the
    kernel by taking a lease of `kind` on `fd` and releasing it at once
    (fcntl F_SETLEASE). A read lease (F_RDLCK, on a read-only descriptor) is
    refused while any descriptor has the file open for writing, this
    process's own included; a write lease (F_WRLCK, on a write descriptor) is
    refused while any descriptor but `fd` has it open at all. The kernel
    counts the descriptors of every process, in every namespace, so the answer
    holds where this process cannot read another's descriptors under /proc:
    inside the person's own tool service, which the user manager runs in a
    user namespace of its own, the person's other programs are not shown.

    Returns (_NONE_OPEN, ""), (_OPEN, ""), or (_NOT_ASKED, why) where the
    kernel takes no lease on this file: only its owner may ask (EACCES), or
    its filesystem takes none (EINVAL). Another program's open while a lease
    is held signals this process (SIGIO), and that signal's default ends it:
    SIGIO is ignored for the lease's life, which only the main thread can
    set; elsewhere a lease is asked only where SIGIO is already ignored or
    handled from Python, and otherwise it is not asked. Between the lease's
    release and the write another program can still open the file: the
    answer is the kernel's at the moment it was asked."""
    before = signal.getsignal(signal.SIGIO)
    main = threading.current_thread() is threading.main_thread()
    if before is None or (before is signal.SIG_DFL and not main):
        return (_NOT_ASKED, "the check could not be made safely from here")
    if before is signal.SIG_DFL:
        signal.signal(signal.SIGIO, signal.SIG_IGN)
    try:
        try:
            fcntl.fcntl(fd, fcntl.F_SETLEASE, kind)
        except OSError as e:
            if e.errno == errno.EAGAIN:
                return (_OPEN, "")
            if e.errno == errno.EACCES:
                return (_NOT_ASKED, "only the file's owner can ask the system that")
            if e.errno == errno.EINVAL:
                return (_NOT_ASKED, "the filesystem it is on does not answer that")
            raise
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_UNLCK)
        return (_NONE_OPEN, "")
    finally:
        if before is signal.SIG_DFL:
            signal.signal(signal.SIGIO, signal.SIG_DFL)


def _asked_before_appending(path: Path) -> tuple[str, str, tuple[int, int]]:
    """Whether another descriptor holds `path` open for writing, asked by a
    read lease on a read-only descriptor of it before the append's own write
    descriptor exists (a read lease counts this process's writers too), with
    the identity (device, inode) of the file asked about, which the append's
    own open must find again. The install's secret files are refused by this
    open as every write's open refuses them, and its own error (a file this
    account may not read) is the write's."""
    fd = dispatch_token.opened_refusing_install_secrets(
        path, os.O_RDONLY | os.O_CLOEXEC)
    try:
        st = os.fstat(fd)
        answer, why = _asked_by_a_lease(fd, fcntl.F_RDLCK)
        return (answer, why, (st.st_dev, st.st_ino))
    finally:
        os.close(fd)


def _holders(st: os.stat_result, *,
             only_writing_at_their_own_place: bool = False
             ) -> tuple[list[str], bool]:
    """The other processes this account can see holding the file `st` open,
    each as its name and pid, read from their open descriptors (/proc); with
    `only_writing_at_their_own_place`, only those holding it open for writing
    without O_APPEND (_writes_at_its_own_place). Also whether every other
    process's descriptors were read: False when any could not be listed or
    looked at (another account's, or, inside the person's own tool service,
    every other program of the person's), whose holders are not seen; True
    only where this process reads them all (the privileged runner)."""
    found: list[str] = []
    every = True
    me = str(os.getpid())
    try:
        pids = [entry for entry in os.listdir("/proc") if entry.isdigit()]
    except OSError:
        return found, False
    for pid in pids:
        if pid == me:
            continue
        try:
            descriptors = os.listdir(f"/proc/{pid}/fd")
        except FileNotFoundError:
            continue
        except OSError:
            every = False
            continue
        for descriptor in descriptors:
            try:
                there = os.stat(f"/proc/{pid}/fd/{descriptor}")
            except FileNotFoundError:
                continue
            except OSError:
                every = False
                continue
            if (there.st_dev, there.st_ino) == (st.st_dev, st.st_ino):
                if (only_writing_at_their_own_place
                        and not _writes_at_its_own_place(pid, descriptor)):
                    continue
                try:
                    with open(f"/proc/{pid}/comm", encoding="utf-8",
                              errors="replace") as comm:
                        name = comm.read().strip() or "a program"
                except OSError:
                    name = "a program"
                found.append(f"{name} (pid {pid})")
                break
    return found, every


def _replace_refusal(path: Path, target_fd: int, st: os.stat_result,
                     dir_fd: int, name: str) -> tuple[str, str] | None:
    """Why the existing file `st` (open as `target_fd`, named `name` in the
    directory `dir_fd`) cannot be replaced whole by a new file renamed over it,
    with the next step the person can take ("" when the words name none), or
    None when it can. Asked before anything is written.

    A file another program holds open, for reading or writing, is refused:
    that program would go on holding the earlier file. The kernel is asked by
    a write lease on `target_fd`, the one descriptor of the file this process
    holds (_asked_by_a_lease); the holders /proc shows are named. Where the
    kernel takes no lease, /proc answers alone when it shows every process,
    and otherwise the write is declined in words that say what could not be
    checked."""
    shown = repr(str(path))
    if st.st_nlink > 1:
        return ((f"{shown} is one of {st.st_nlink} names for the same file (hard "
                 f"links); a replacement would leave the other names holding the "
                 f"earlier content"), "")
    if st.st_uid != os.geteuid() and os.geteuid() != 0:
        try:
            owner = pwd.getpwuid(st.st_uid).pw_name
        except KeyError:
            owner = f"uid {st.st_uid}"
        return ((f"{shown} belongs to {owner}"
                 f"{tool_process.unseen_owner_note(st.st_uid)}; a replacement "
                 f"made here would belong to this account instead"), "")
    if st.st_mode & (stat.S_ISUID | stat.S_ISGID):
        return ((f"{shown} carries a set-user-ID or set-group-ID bit, which a "
                 f"replacement made here would not keep"), "")
    try:
        attributes = os.listxattr(target_fd)
    except OSError as e:
        if e.errno != errno.ENOTSUP:
            raise
        attributes = []
    if attributes:
        return ((f"{shown} carries extended attributes "
                 f"({', '.join(sorted(attributes))}), which a replacement would "
                 f"not carry"), "")
    if _mount_id(target_fd) != _mount_id(dir_fd):
        return ((f"something is mounted on {shown}, and a mounted file cannot be "
                 f"replaced by a rename"), "")
    answer, why = _asked_by_a_lease(target_fd, fcntl.F_WRLCK)
    if answer == _NONE_OPEN:
        return None
    holders, every = _holders(st)
    if answer == _OPEN or holders:
        return ((f"{shown} is open in {', '.join(holders) or 'another program'}; "
                 f"a replacement would not reach the file that program holds"),
                _CLOSE_AND_ASK_AGAIN)
    if every:
        return None
    return ((f"this tool could not check whether another program has {shown} "
             f"open ({why})"), _MAKE_IT_YOURSELF)


def _append_refusal(path: Path, target_fd: int, st: os.stat_result,
                    dir_fd: int, asked: tuple[str, str]) -> tuple[str, str] | None:
    """Why the existing file `st` (open as `target_fd` in the directory
    `dir_fd`) is not appended to in place, with the next step the person can
    take ("" when the words name none), or None when it is. Asked before
    anything is written, each of it read from the open descriptor (fstat, its
    mount, and the holders' own descriptors), so the file asked about is the
    file written. Only what an append in place would change beyond the one
    file this name was checked as is refused: an append through this name
    keeps the file's owner, group, mode, attributes and access list, reaches
    every program holding it and needs no new file in the folder.

    A program holding the file open for writing at its own place (without
    O_APPEND) is refused: its next write would land over the addition.
    `asked` is the kernel's answer, by a read lease taken before the append's
    own descriptor was opened (_asked_before_appending), to whether any
    program had it open for writing. Where /proc shows every process (the
    privileged runner), its holders' own flags decide, and one that appends
    is no reason to refuse. Elsewhere a writer the kernel counts may be one
    /proc does not show, and an append, unable to tell an appending writer
    from one at its own place, is refused; where the kernel was not asked,
    the append is declined in words that say what could not be checked."""
    shown = repr(str(path))
    if st.st_nlink > 1:
        # The places never written (_never_written) are known by their
        # names: the same file under another name may be one of them.
        return ((f"{shown} is one of {st.st_nlink} names for the same file "
                 f"(hard links); an append through this name would change it "
                 f"under its other names too, and those were not checked "
                 f"against the places that are never written"), "")
    if _mount_id(target_fd) != _mount_id(dir_fd):
        return ((f"something is mounted on {shown}; an append would change "
                 f"the file mounted there, which was not checked by its own "
                 f"name"), "")
    if st.st_mode & (stat.S_ISUID | stat.S_ISGID):
        return ((f"{shown} carries a set-user-ID or set-group-ID bit, so it "
                 f"runs with the rights of its owner or group; an append would "
                 f"change what it runs"
                 + ("" if os.geteuid() == 0 else
                    ", and the kernel would clear the bit")), "")
    writers, every = _holders(st, only_writing_at_their_own_place=True)
    if writers:
        return ((f"{shown} is open for writing in {', '.join(writers)}, "
                 f"which writes at its own place in the file and could write "
                 f"over what an append adds"), _CLOSE_AND_ASK_AGAIN)
    answer, why = asked
    if every or answer == _NONE_OPEN:
        return None
    if answer == _OPEN:
        return ((f"{shown} is open for writing in another program, and this "
                 f"tool cannot tell whether that program writes at its own "
                 f"place in the file, where it could write over what an "
                 f"append adds"), _CLOSE_AND_ASK_AGAIN)
    return ((f"this tool could not check whether another program has {shown} "
             f"open for writing ({why})"), _MAKE_IT_YOURSELF)


def _piece_end(data: memoryview) -> int:
    """How many of `data`'s bytes the next write of an append takes: all of
    them up to _APPEND_PIECE, else up to and with the last line end within
    that many, else that many."""
    if len(data) <= _APPEND_PIECE:
        return len(data)
    cut = bytes(data[:_APPEND_PIECE]).rfind(b"\n")
    return cut + 1 if cut >= 0 else _APPEND_PIECE


def _appended_in_place(target_fd: int, addition: bytes,
                       stops: "_StopsTheWrite") -> None:
    """Add `addition` at the end of the file open as `target_fd` (O_APPEND),
    in pieces (_piece_end), each placed at the file's end by the kernel as it
    is written, so nothing another program appends meanwhile is lost. A stop
    from here on is noted and honoured between pieces; the earlier content is
    never written. Raises AppendEndedPartWay when a stop or the kernel's error
    ends it before every byte is added."""
    data = memoryview(addition)
    total = len(data)
    added = 0
    # From the first byte on, a SIGTERM only notes the stop (_StopsTheWrite),
    # so the count of bytes added is never lost to an exception mid-write.
    stops.replacing = True
    while added < total:
        if stops.stop_seen:
            raise AppendEndedPartWay(added, total, stopped=True)
        piece = data[added:added + _piece_end(data[added:])]
        while piece:
            try:
                written = os.write(target_fd, piece)
                if not written:
                    raise OSError(errno.EIO, "the kernel took none of the "
                                  "bytes it was given")
            except OSError as e:
                raise AppendEndedPartWay(added, total, stopped=False) from e
            added += written
            piece = piece[written:]


def _write_whole(path: Path, content: str, *, append: bool,
                 create_only: bool, made: Any) -> None:
    """Write `content` to a new file beside `path`, and rename that over
    `path` only once it is whole and on disk; see the section comment above.
    An append to a file that is there is made in place instead, at the
    file's end (O_APPEND), so nothing another program appends meanwhile is
    lost (_appended_in_place).

    An existing target is opened first, as every write opened it, so the
    install's secret files and, under the privileged runner, a path that no
    longer names what was checked are refused before anything else; that
    descriptor is the file's identity for every check after it. An append
    asks first, through a read-only open of its own, whether another program
    has the file open for writing (_asked_before_appending), and its write
    descriptor must then open that same file. A new target's
    name is asked the secret question of its canonical directory, and the new
    file is given it only if nothing has taken it meanwhile.

    Raises NotReplacedWhole or NotAppendedInPlace with the refusal's words,
    FileExistsError when a new file's name was taken meanwhile, WriteStopped
    when a stop came before the replacement or before an append's first byte,
    AppendEndedPartWay when an append in place ended part way, and the open's
    own errors (InstallSecretRefused, HeldOpenRefused, PathNotOpenedAsChecked,
    OSError). In every case but the last the target is as it was and the
    file made beside it is gone; an append ended part way leaves the earlier
    content whole with the part of the addition it names after it.
    """
    shown = repr(str(path))
    beside_name = _beside_name(path.name)
    target_fd = temp_fd = dir_fd = None
    beside_path = os.path.join(os.fspath(path.parent), beside_name)
    # Set just before the new file's open: from there on a stop can leave the
    # new file made with no descriptor returned, so it is looked for by name.
    # A write that ends before that open made nothing beside its target.
    beside_tried = False
    replaced = False
    with _StopsTheWrite() as stops:
        try:
            existing = True
            try:
                os.lstat(path)
            except FileNotFoundError:
                existing = False
            if existing and create_only:
                raise FileExistsError(errno.EEXIST, "a create never replaces a file",
                                      os.fspath(path))
            if existing:
                if made is not None:
                    made.close()
                    made = None
                if append:
                    # Asked before this process holds the file for writing:
                    # a read lease counts every writer, this process's own too.
                    answer, why, asked_about = _asked_before_appending(path)
                target_fd = dispatch_token.opened_refusing_install_secrets(
                    path, (os.O_WRONLY | os.O_APPEND if append else os.O_WRONLY)
                    | os.O_CLOEXEC)
                st = os.fstat(target_fd)
                if append and asked_about != (st.st_dev, st.st_ino):
                    raise NotAppendedInPlace(
                        f"{shown} was replaced while this write was being made; "
                        f"nothing was written")
                kernel_path = os.readlink(f"/proc/self/fd/{target_fd}")
                if kernel_path != os.fspath(path):
                    raise NotReplacedWhole(
                        f"{shown} names another file now ({kernel_path!r}); "
                        f"nothing was written")
                parent, name = os.path.split(kernel_path)
                dir_fd = held_directory(parent)
                here = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
                if (here.st_dev, here.st_ino) != (st.st_dev, st.st_ino):
                    raise NotReplacedWhole(
                        f"{shown} was replaced while this write was being made; "
                        f"nothing was written")
                if append:
                    refusal = _append_refusal(path, target_fd, st, dir_fd,
                                              (answer, why))
                    if refusal is not None:
                        raise NotAppendedInPlace(_refused_words(*refusal))
                    _appended_in_place(target_fd, content.encode(
                        "utf-8" if sys.flags.utf8_mode else locale.getencoding()),
                        stops)
                    return
                refusal = _replace_refusal(path, target_fd, st, dir_fd, name)
                if refusal is not None:
                    raise NotReplacedWhole(_refused_words(*refusal))
                beside_path = os.path.join(parent, beside_name)
            else:
                # Asked before the new file is made, as a create always asked,
                # and again below of the folder the new file is in.
                reason = dispatch_token.canonical_path_secret_reason(
                    os.path.join(os.path.realpath(path.parent), path.name))
                if reason is not None:
                    raise dispatch_token.InstallSecretRefused(reason)
            beside_tried = True
            try:
                temp_fd = dispatch_token.opened_refusing_install_secrets(
                    beside_path,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC,
                    0o600 if existing else 0o666, made=made)
            except PermissionError as e:
                raise NotReplacedWhole(
                    f"the folder holding {shown} does not let this account add "
                    f"a file ({e.strerror or e}), and a file is replaced whole "
                    f"only through a new file made beside it; nothing was "
                    f"written") from e
            made = None
            beside_kernel = os.readlink(f"/proc/self/fd/{temp_fd}")
            beside_parent = os.path.dirname(beside_kernel)
            if not existing:
                parent, name = beside_parent, path.name
                reason = dispatch_token.canonical_path_secret_reason(
                    os.path.join(parent, name))
                if reason is not None:
                    raise dispatch_token.InstallSecretRefused(reason)
                dir_fd = held_directory(parent)
            elif beside_parent != parent:
                raise NotReplacedWhole(
                    f"the folder holding {shown} changed while this write was "
                    f"being made; nothing was written")
            made_st = os.fstat(temp_fd)
            here = os.stat(beside_name, dir_fd=dir_fd, follow_symlinks=False)
            if (here.st_dev, here.st_ino) != (made_st.st_dev, made_st.st_ino):
                raise NotReplacedWhole(
                    f"the folder holding {shown} changed while this write was "
                    f"being made; nothing was written")
            if existing and os.geteuid() == 0:
                # Root (the privileged runner) gives the new file the earlier
                # file's owner and group, as an in-place write kept them. An
                # account that is not root cannot, and its tool service's
                # system call filter ends a process that tries (~@privileged
                # holds @chown), so there a different owner or group is refused.
                os.fchown(temp_fd, st.st_uid, st.st_gid)
                made_st = os.fstat(temp_fd)
            if existing and (made_st.st_uid, made_st.st_gid) != (st.st_uid,
                                                                  st.st_gid):
                raise NotReplacedWhole(
                    f"{shown} has the group {_group_name(st.st_gid)}, and a "
                    f"replacement made here would have the group "
                    f"{_group_name(made_st.st_gid)}; nothing was written")
            encoding = "utf-8" if sys.flags.utf8_mode else locale.getencoding()
            data = memoryview(content.encode(encoding))
            try:
                while data:
                    data = data[os.write(temp_fd, data[:1 << 20]):]
                if existing:
                    os.fchmod(temp_fd, stat.S_IMODE(st.st_mode))
                    if stat.S_IMODE(os.fstat(temp_fd).st_mode) != stat.S_IMODE(
                            st.st_mode):
                        raise NotReplacedWhole(
                            f"a replacement for {shown} could not keep its mode "
                            f"{oct(stat.S_IMODE(st.st_mode))}; nothing was "
                            f"written")
                os.fsync(temp_fd)
                stops.replacing = True
                if existing:
                    here = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
                    if (here.st_dev, here.st_ino) != (st.st_dev, st.st_ino):
                        raise NotReplacedWhole(
                            f"{shown} was replaced while this write was being "
                            f"made; nothing was written")
                    os.rename(beside_name, name, src_dir_fd=dir_fd,
                              dst_dir_fd=dir_fd)
                else:
                    _renamed_without_replacing(dir_fd, beside_name, name)
            except FileExistsError:
                raise
            except OSError as e:
                raise WriteFailed(e.errno, e.strerror or str(e),
                                  os.fspath(path)) from e
            replaced = True
            try:
                directory = os.open(".", os.O_RDONLY | os.O_DIRECTORY
                                    | os.O_CLOEXEC, dir_fd=dir_fd)
            except OSError as e:
                log.warning("The folder holding %s could not be opened to "
                            "record the replacement on disk: %s", path, e)
            else:
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        finally:
            if not replaced and beside_tried:
                # By the folder's descriptor once it is held, by name before:
                # a stop can land between the new file's making and its
                # descriptor's return, so this never waits on one.
                try:
                    if dir_fd is not None:
                        os.unlink(beside_name, dir_fd=dir_fd)
                    else:
                        os.unlink(beside_path)
                except FileNotFoundError:
                    pass
                except OSError as e:
                    # The removal's own error (a read-only mount answers it
                    # before the name is looked up) says nothing of whether
                    # the new file was made: it is told as left only when an
                    # entry is at its name.
                    if _a_name_is_there(beside_name, dir_fd, beside_path):
                        left = os.path.join(os.path.dirname(beside_path),
                                            beside_name)
                        raise BesideFileNotRemoved(
                            e.errno, f"the file made beside {shown} to hold the "
                            f"new content, {left!r}, could not be removed "
                            f"({e.strerror or e}); {shown} was not changed") from e
            for fd in (temp_fd, target_fd, dir_fd):
                if fd is not None:
                    os.close(fd)
            if made is not None:
                made.close()


class WriteFileTool(BaseTool):
    """Write or edit a file, showing a diff before confirming."""

    # It writes a file on this machine.
    leaves_the_machine = MachineReach.NEVER

    @property
    def name(self) -> str:
        return "write_file"

    @property
    def description(self) -> str:
        return (
            "Create a new file or change an existing file's CONTENTS. For an "
            "existing file a unified diff is shown for review before "
            "confirming. Use this only for writing file text — not for running "
            "shell commands (use run_command) or installing software (use "
            "manage_packages)."
        )

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": (
                            "The file's full path, or one starting with ~/. "
                            "A relative path is refused: it would resolve "
                            "against a working directory no review card can "
                            "show."),
                    },
                    "content": {
                        "type": "string",
                        "description": (
                            "The full content to write to the file, or with "
                            "append the text to add at its end."),
                    },
                    "create_dirs": {
                        "type": "boolean",
                        "description": "Create parent directories if they don't exist.",
                        "default": False,
                    },
                    "create_only": {
                        "type": "boolean",
                        "description": (
                            "Create a NEW file only: a path that is already "
                            "there is refused and left exactly as it is, "
                            "never replaced or emptied."),
                        "default": False,
                    },
                    "append": {
                        "type": "boolean",
                        "description": (
                            "Add the content after what the file already holds "
                            "instead of replacing it; a file not there is "
                            "created with the content."),
                        "default": False,
                    },
                },
                "required": ["path", "content"],
            },
            safety_tier=SafetyTier.CONFIRM,
        )

    def validate_arguments(self, arguments: dict[str, Any]) -> str | None:
        """The structural checks, then this tool's own refusal of a relative
        path, in every context.

        A relative path resolves against the working directory of whichever
        process opens it: the daemon's in the person's session, and under the
        privileged runner root's own home, where pkexec starts the dispatcher.
        No review card can show that directory, and the registry refuses such a
        call before any card (tool_registry.describe_call); the privileged
        dispatcher re-runs this validation, so the refusal holds on the root
        side too instead of resting on the caller's."""
        error = super().validate_arguments(arguments)
        if error:
            return error
        path_text = arguments.get("path", "")
        if PATH_CONTROL.search(path_text):
            return PATH_CONTROL_WORDS
        if not _names_no_folder(path_text):
            return None
        return (f"the path {path_text!r} is relative, and a relative path is "
                f"resolved against a working directory no card can show; "
                f"nothing was proposed — name the file by its full path, or "
                f"start it with ~/")

    def execute(self, arguments: dict[str, Any]) -> ToolResult:
        """Write the file and return a diff."""
        path_str = arguments.get("path", "")
        content = arguments.get("content", "")
        create_dirs = arguments.get("create_dirs", False)
        create_only = bool(arguments.get("create_only", False))
        append = bool(arguments.get("append", False))

        # A write refused before anything is written ran nothing: each refusal
        # below is told in its own words (`refusal`), or by its outcome, never
        # narrated as a write that errored. A path is named as the card names
        # one, quoted.
        if not path_str:
            return ToolResult(
                call_id="", name=self.name,
                content="Error: no path provided", success=False,
                executed=False, outcome="invalid_arguments",
                refusal="no file was named to write",
            )

        # A leading ~ is the install owner's home, which is not HOME when this
        # runs as root under the privileged runner. Under the runner the path is
        # resolved without following a link root does not own: the person
        # approved the request by its arguments, and the object written must be
        # the one they name (dispatch_token.resolved_for_a_write).
        try:
            path = dispatch_token.resolved_for_a_write(
                dispatch_token.expanduser_for_install_owner(path_str))
            tier = _classify_path(path)
        except dispatch_token.InstallOwnerUnresolved as exc:
            return ToolResult(
                call_id="", name=self.name,
                content=(
                    "Refused: the account that owns this install could not be "
                    f"established ({exc}), so this write cannot be checked "
                    "against the install's own files."
                ),
                success=False,
                executed=False, outcome="path_refused",
                refusal=(f"the account that owns this install could not be "
                         f"established ({exc}), so this write could not be "
                         f"checked against the install's own files"),
            )
        except dispatch_token.LinkOnTheRequestedPath as exc:
            return ToolResult(
                call_id="", name=self.name, content=str(exc), success=False,
                executed=False, outcome="path_refused", refusal=str(exc),
            )

        # AI-5 BLEND — gate-side policy, re-enforced root-side via the SHARED
        # _classify_path so the two layers cannot diverge. BLOCKED covers the
        # exact protected files AND the danger-equivalent prefixes
        # (/etc/sudoers.d/, /boot/); refused in EVERY context, root included.
        # resolve() above already collapsed symlinks / .. so a symlink into a
        # blocked path cannot launder the comparison.
        # The person approved a card naming this path, so the path is named.
        if tier == SafetyTier.BLOCKED:
            words = never_list_refusal(path, own_ask=True)
            return ToolResult(
                call_id="", name=self.name,
                content=words, success=False,
                executed=False, outcome="path_refused", refusal=words,
            )

        # AI-5 root-side euid backstop: a system-sensitive path must come through
        # the reviewed privileged path (human modal + dispatch token -> root via
        # privileged_dispatch). If we are asked to write a sensitive path but are
        # NOT root, this call did not traverse that path — refuse rather than
        # self-approve a system write in the user context.
        if _is_sensitive_prefix(path) and os.geteuid() != 0:
            log.warning(
                "Refusing unprivileged write to sensitive path %s "
                "(must go through the reviewed privileged dispatch path)", path,
            )
            return ToolResult(
                call_id="", name=self.name,
                content=(
                    f"Blocked: {path} is under a system-sensitive prefix and "
                    "can only be written through the reviewed privileged path "
                    "(human approval + dispatch token), not a direct write."
                ),
                success=False,
                executed=False, outcome="path_refused",
                refusal=(f"{str(path)!r} is under a system-sensitive prefix and "
                         f"can only be written through the reviewed privileged "
                         f"path (a person's approval and a dispatch token), not "
                         f"a direct write"),
            )

        # A create names a new file: whatever is already at the path is refused
        # here in its own words, and by the exclusive open below if it appeared
        # after this look. A create has no old content to diff.
        if create_only:
            there = _already_there(path)
            if there is not None:
                return self._refused_create(path, there)

        # An append of no words would change nothing; it is told so, and the
        # file is never opened (a write's open would empty it).
        if append and not content:
            return ToolResult(
                call_id="", name=self.name,
                content=f"No changes needed — there is nothing to append to {path}",
                success=True,
            )

        # Generate diff for existing files. An append's new content is what the
        # file holds now followed by the words added.
        diff_text = ""
        if not create_only and path.exists():
            try:
                # Reading the old bytes to build a diff is a read like any
                # other, and the diff is handed straight back to the model, so
                # the same boundary applies to it.
                old_content = dispatch_token.read_text_refusing_install_secrets(
                    path)
                if append and old_content and not old_content.endswith("\n"):
                    # The words added begin a line of their own.
                    content = "\n" + content
                new_content = old_content + content if append else content
                if old_content == new_content:
                    return ToolResult(
                        call_id="", name=self.name,
                        content=f"No changes needed — file already has this content: {path}",
                        success=True,
                    )
                diff_lines = difflib.unified_diff(
                    old_content.splitlines(keepends=True),
                    new_content.splitlines(keepends=True),
                    fromfile=f"a/{path.name}",
                    tofile=f"b/{path.name}",
                )
                diff_text = "".join(diff_lines)
            except dispatch_token.InstallSecretRefused as refused:
                return ToolResult(
                    call_id="", name=self.name,
                    content=dispatch_token.opened_file_refusal_text(
                        refused.reason),
                    success=False,
                    executed=False, outcome="secret_refused",
                )
            except HeldOpenRefused as refused:
                # A FIFO or a device at the path: its open answered at once
                # (held_open.open_regular), and nothing was read or written.
                return ToolResult(
                    call_id="", name=self.name,
                    content=f"Refused: {refused}", success=False,
                    executed=False, outcome="path_refused",
                    refusal=str(refused),
                )
            except OSError as e:
                return ToolResult(
                    call_id="", name=self.name,
                    content=f"Cannot read existing file for diff: {e}",
                    success=False,
                )

        # Create parent dirs if requested. The credential question is asked of
        # the resolved path first, because the directories are made before the
        # file is opened: a refused write must not leave a credential's
        # directories behind any more than the file itself. Under the
        # privileged runner the directories made in the requesting owner's home
        # are held by descriptor and handed to the owner once the file is in
        # them, by the open below.
        made = None
        if create_dirs:
            reason = dispatch_token.canonical_path_secret_reason(path)
            if reason is not None:
                return ToolResult(
                    call_id="", name=self.name,
                    content=dispatch_token.opened_file_refusal_text(reason),
                    success=False,
                    executed=False, outcome="secret_refused",
                )
            try:
                made = dispatch_token.made_parent_directories(path)
            except OSError as e:
                return ToolResult(
                    call_id="", name=self.name,
                    content=f"Cannot create directories: {e}",
                    success=False,
                )

        # Write the file whole or not at all (_write_whole): the new content
        # goes into a new file beside the target, renamed over it only once it
        # is whole and on disk. An existing target is opened first, as before,
        # and refused there if it is one of the install's credential files,
        # a FIFO or a device, or, under the privileged runner, not what was
        # checked; it is never emptied, and only an append writes it in place.
        # A create's new file takes its name only if nothing has taken it, so
        # a file that is there by now is refused and never replaced. An append
        # to a file that is there adds the words at its end in place
        # (O_APPEND), so what another program appends meanwhile is kept; a
        # stop or a full disk part way leaves the earlier content whole with
        # the part of the words added, and the answer says how much.
        try:
            _write_whole(path, content, append=append,
                         create_only=create_only, made=made)
        except WriteStopped:
            if append and diff_text:
                words = (f"the append to {str(path)!r} was stopped before "
                         f"anything was added, so the file keeps its earlier "
                         f"content and nothing of the append is in it")
            else:
                words = (f"the write to {str(path)!r} was stopped before its "
                         f"new content replaced the file, so the file "
                         f"{'keeps its earlier content' if diff_text else 'was not made'}"
                         f" and nothing of the write is left")
            return ToolResult(
                call_id="", name=self.name,
                content=f"Stopped: {words}.", success=False,
                executed=False, outcome="stopped", refusal=words,
            )
        except AppendEndedPartWay as ended:
            if not ended.added:
                # Nothing was added: the file is as it was.
                if ended.stopped:
                    words = (f"the append to {str(path)!r} was stopped before "
                             f"anything was added, so the file keeps its "
                             f"earlier content and nothing of the append is "
                             f"in it")
                    return ToolResult(
                        call_id="", name=self.name,
                        content=f"Stopped: {words}.", success=False,
                        executed=False, outcome="stopped", refusal=words,
                    )
                return ToolResult(
                    call_id="", name=self.name,
                    content=(f"Write failed: {ended.__cause__}; nothing was "
                             f"added to {str(path)!r}, which keeps its earlier "
                             f"content"),
                    success=False,
                    executed=False, outcome="path_refused",
                    refusal=(f"{str(path)!r} could not be appended to "
                             f"({getattr(ended.__cause__, 'strerror', None) or ended.__cause__}); "
                             f"nothing was written"),
                )
            # Part of the words is in the file: not a refusal, and said so
            # with the bytes added.
            part = (f"{ended.added} of the {ended.total} bytes of the addition "
                    f"were added after the earlier content of {str(path)!r}, "
                    f"which is whole; the rest was not added")
            if ended.stopped:
                return ToolResult(
                    call_id="", name=self.name,
                    content=f"Stopped part way: {part}.", success=False,
                    executed=True, outcome="stopped",
                )
            return ToolResult(
                call_id="", name=self.name,
                content=f"Append failed part way: {ended.__cause__}; {part}.",
                success=False, executed=True,
            )
        except NotAppendedInPlace as refused:
            return ToolResult(
                call_id="", name=self.name,
                content=f"Refused: {refused}.", success=False,
                executed=False, outcome="path_refused",
                refusal=str(refused),
            )
        except BesideFileNotRemoved as e:
            # Not a refusal: something of this write is still on disk.
            return ToolResult(
                call_id="", name=self.name,
                content=f"Write failed: {e.strerror}", success=False,
            )
        except WriteFailed as e:
            # Begun and not finished: the kernel's own words, and the file is
            # as it was (it is replaced only by the rename).
            return ToolResult(
                call_id="", name=self.name,
                content=(f"Write failed: {e.__cause__ or e}; {str(path)!r} was "
                         f"not changed"),
                success=False,
            )
        except NotReplacedWhole as refused:
            return ToolResult(
                call_id="", name=self.name,
                content=f"Refused: {refused}.", success=False,
                executed=False, outcome="path_refused",
                refusal=str(refused),
            )
        except FileExistsError as e:
            if create_only:
                return self._refused_create(path, "a file")
            words = (f"a file appeared at {str(path)!r} while this write was "
                     f"being made, and a new file never replaces one; nothing "
                     f"was written")
            return ToolResult(
                call_id="", name=self.name,
                content=f"Refused: {words}.", success=False,
                executed=False, outcome="path_refused", refusal=words,
            )
        except dispatch_token.InstallSecretRefused as refused:
            # The open refuses before any byte is written, and removes a file
            # it created for the refused write (opened_refusing_install_secrets).
            return ToolResult(
                call_id="", name=self.name,
                content=dispatch_token.opened_file_refusal_text(refused.reason),
                success=False,
                executed=False, outcome="secret_refused",
            )
        except HeldOpenRefused as refused:
            # What the path names now is a FIFO or a device: its open answered
            # at once and nothing was written (held_open.open_regular).
            return ToolResult(
                call_id="", name=self.name,
                content=f"Refused: {refused}", success=False,
                executed=False, outcome="path_refused",
                refusal=str(refused),
            )
        except OSError as e:
            # Nothing replaced the target, so nothing was written to it: the
            # kernel's own words, told as a write not made (in the person's own
            # process, a target they cannot write; it is never retried as root).
            return ToolResult(
                call_id="", name=self.name,
                content=f"Write failed: {e}",
                success=False,
                executed=False, outcome="path_refused",
                refusal=(f"{str(path)!r} could not be written "
                         f"({e.strerror or e}); nothing was written"),
            )

        if diff_text and append:
            size = len(arguments["content"])
            result_text = (f"Appended {size} character{'' if size == 1 else 's'} "
                           f"to {path}:\n{diff_text}")
        elif diff_text:
            result_text = f"Updated {path}:\n{diff_text}"
        else:
            line_count = content.count("\n") + (1 if content and not content.endswith("\n") else 0)
            result_text = f"Created {path} ({line_count} lines)"

        # PI-D hardening: if the signed never-list is PRESENT but UNTRUSTED
        # (tamper / corruption), this write proceeded under the degraded interim
        # floor only. Make that impossible to miss — prepend the loud banner so a
        # tamper-induced downgrade surfaces on the action itself.
        if _never_list_untrusted():
            result_text = _UNTRUSTED_BANNER + result_text

        log.info("Wrote %s", path)
        return ToolResult(
            call_id="", name=self.name,
            content=result_text,
            success=True,
        )

    def _refused_create(self, path: Path, there: str) -> ToolResult:
        """A create refused because `there` ("a directory" or "a file") is
        already at its path; nothing was opened or written."""
        words = (f"{str(path)!r} is a directory, not a new file"
                 if there == "a directory" else
                 f"{str(path)!r} already exists, and a create never replaces "
                 f"a file")
        return ToolResult(
            call_id="", name=self.name,
            content=f"Refused: {words}; nothing was written.",
            success=False,
            executed=False, outcome="path_refused",
            refusal=f"{words}; nothing was written",
        )

    def classify_safety(self, arguments: dict[str, Any]) -> SafetyTier:
        """Gate-side tier via the SHARED _classify_path policy.

        BLOCKED for the exact protected files + danger-equivalent prefixes
        (/etc/sudoers.d/, /boot/); CONFIRM for everything else — including the
        sensitive prefixes, which additionally get the root-side euid backstop
        in execute(). Sharing _classify_path keeps the gate-side tier and the
        root-side enforcement from diverging.
        """
        path_str = arguments.get("path", "")
        if not path_str:
            return SafetyTier.BLOCKED

        try:
            return _classify_path(
                dispatch_token.expanduser_for_install_owner(path_str).resolve())
        except dispatch_token.InstallOwnerUnresolved:
            return SafetyTier.BLOCKED

    def blocked_refusal(self, arguments: dict[str, Any],
                        provenance: str = "") -> str | None:
        """The never-list's sentence for a call classify_safety refuses
        outright, read from the same resolved path; None for any other block."""
        path_str = arguments.get("path", "")
        if not path_str:
            return None
        try:
            path = dispatch_token.expanduser_for_install_owner(path_str).resolve()
        except dispatch_token.InstallOwnerUnresolved:
            return None
        return never_list_refusal(path, own_ask=provenance == "user_direct")



#: The program a write that runs as the person starts in a service of their own
#: user manager (tool_registry, _dispatch_in_the_persons_process): this
#: package imported from the directory the daemon itself imported it from (its
#: one argument), so the service runs the daemon's own write path and no other.
PERSON_SIDE_LAUNCHER = (
    "import sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from intergen.tools.write_file import write_in_this_process\n"
    "sys.exit(write_in_this_process())\n")

#: The arguments a write's request carries to the person's own process, and the
#: result fields it answers with.
_REQUEST_FIELDS = {"path": str, "content": str, "create_dirs": bool,
                   "append": bool}
RESULT_FIELDS = ("content", "success", "executed", "outcome", "refusal")


def write_in_this_process(stdin=None, stdout=None) -> int:
    """The person's side of a write that runs as the person.

    One request, a JSON object of write_file's own arguments, is read from
    standard input, so the content is never on a command line or in a file;
    the write is made here by the same execute every other context runs, and
    its result is written to standard output as one JSON object. Returns 0 once
    the result is written, 2 when the request is not one this side reads, with
    nothing written and the reason on standard error.
    """
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    try:
        request = json.loads(stdin.read())
    except ValueError:
        request = None
    if (not isinstance(request, dict) or not {"path", "content"} <= set(request)
            or not set(request) <= set(_REQUEST_FIELDS)
            or any(type(request[name]) is not _REQUEST_FIELDS[name]
                   for name in request)):
        print("the write's request is not one this side reads; nothing was "
              "written", file=sys.stderr)
        return 2
    result = WriteFileTool().execute(request)
    stdout.write(json.dumps({name: getattr(result, name)
                             for name in RESULT_FIELDS}) + "\n")
    stdout.flush()
    return 0
