# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""pkm services — Q5 service-restart manifest scan + restart helpers.

Per the approved Q5 design: upgrades that ship updated daemon
binaries should NOT auto-restart the running services (PRIME DIRECTIVE
— user controls when their machine takes the downtime). Instead, pkm
scans the installed-file manifest for systemd / SysV service unit paths,
cross-references against currently-active services, and prints an
end-of-upgrade summary listing what needs user-driven restart. For
kernel / glibc / systemd-itself / initramfs packages, the message
escalates to REBOOT REQUIRED because no userspace restart can fix the
live-vs-on-disk divergence.

This module owns the implementation primitives:

  - scan_manifest_for_services(file_list) → list of unit paths the
    package installed (systemd .service files + /etc/init.d/* scripts)
  - query_active_services(unit_names) → subset of unit_names that are
    currently active under systemctl
  - classify_restart_requirement(package_name, file_list) → dict
    describing what the user should do (reboot, restart, relogin, none)
  - format_service_summary(classification) → multi-line summary for
    end-of-upgrade output
  - format_next_steps(classifications) → ONE consolidated, strongest-first
    end-of-transaction "Next steps" block across a whole install/upgrade
  - run_restart_services(unit_names) → dict {unit: success_bool}

The CLI subcommand pkm restart-services (which calls run_restart_services)
lives in pkm/cli.py and is wired separately by the upgrade orchestration.

Reboot-required packages are the packages whose deploy fundamentally
diverges userspace from on-disk in ways no service restart can resolve:
kernel image (running kernel still loaded in memory), glibc (loaded by
every running process), systemd itself (PID 1 cannot exec a new binary
in-place), and initramfs-related packages (changes only take effect on
next boot's early boot path).
"""

import os
import re
import subprocess
import sys
from pathlib import Path

# Forensic-trace shim — defensive import.
try:
    from . import _trace
    _TRACE_AVAILABLE = True
except ImportError:
    _trace = None
    _TRACE_AVAILABLE = False


SYSTEMCTL = "/usr/bin/systemctl"


# Packages whose upgrade always requires a reboot to take effect on the
# live system. Userspace restart cannot resolve the on-disk-vs-in-memory
# divergence for these. Names match the package-name field in the
# installed table.
REBOOT_TRIGGER_PACKAGES = frozenset({
    "linux-kernel",      # running kernel image stays loaded until reboot
    "linux-firmware",    # firmware blobs loaded at boot
    "glibc", "glibc-core",  # loaded by every running process; cannot live-swap
    "systemd",           # PID 1 cannot in-place exec
    "systemd-pass2",     # the second-pass systemd build IS systemd (PID 1) —
                         # same in-place-exec constraint as `systemd` above
    "intel-ucode", "amd-ucode",  # microcode applied at early boot
    "shim", "shim-signed",  # bootloader; relevant on next firmware boot
    "grub", "grub2",     # bootloader; relevant on next firmware boot
    "gnome-shell",       # the login greeter's compiled gresource is read at
                         # display-manager start; a running session keeps the
                         # old shell/greeter until the machine reboots
})


# Units that carry the person's login session. A live restart of any of them
# ends or breaks the session everything else runs in: the system bus every
# desktop process talks to, the login manager that owns the seat, the journal
# every unit logs to, the display manager that owns the screen. `pkm
# restart-services --all` NEVER restarts these; an upgraded package whose
# only running units are in this set is reported as REBOOT REQUIRED instead,
# because that is the only honest way its new code activates. Measured
# 2026-09-11 on a developer workstation: `--all` restarted dbus, gdm, logind,
# sshd, NetworkManager and polkit among 23 units and ended the desktop
# session (R001.3 gating row 41). Named explicitly on the command line a
# unit in this set is still restarted — the person asked for it by name and
# is told what it costs first.
SESSION_CRITICAL_UNITS = frozenset({
    "dbus.service", "dbus-broker.service",
    "systemd-logind.service",
    "systemd-journald.service",
    "gdm.service", "display-manager.service",
})


def unit_canonical_name(unit):
    """`nginx` -> `nginx.service`; a name that already carries a unit
    suffix (.service, .socket, .timer, ...) is returned unchanged."""
    tail = unit.rsplit("/", 1)[-1]
    return unit if "." in tail else unit + ".service"


def is_session_critical(unit):
    """True when restarting this unit live would end the login session."""
    return unit_canonical_name(unit) in SESSION_CRITICAL_UNITS


def boot_time_epoch(proc_stat="/proc/stat"):
    """The running kernel's boot time as epoch seconds (the `btime` row of
    /proc/stat), or None when it cannot be read — a caller that bounds
    itself to "since this boot" must refuse rather than guess."""
    try:
        with open(proc_stat) as fh:
            for line in fh:
                if line.startswith("btime "):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return None


def precise_boot_epoch(proc_uptime="/proc/uptime", now=None):
    """The boot instant as epoch seconds with sub-second precision: the
    current time minus the kernel's uptime (/proc/uptime, centiseconds).
    /proc/stat's `btime` is an integer second, truncated — comparing a unit's
    active-since instant derived from it against an upgrade's microsecond
    history stamp misjudged a unit restarted within the same second as its
    upgrade as still stale (measured on the loaner, 2026-09-15). None when
    /proc/uptime cannot be read; the caller falls back to `btime`."""
    try:
        with open(proc_uptime) as fh:
            uptime = float(fh.read().split()[0])
    except (OSError, ValueError, IndexError):
        return None
    import time as _time
    return (now if now is not None else _time.time()) - uptime


def unit_active_since_epoch(unit, boot_epoch):
    """Epoch seconds at which `unit` last entered the active state, derived
    from systemd's monotonic stamp (ActiveEnterTimestampMonotonic, usec since
    boot) and the boot instant (precise_boot_epoch, falling back to the
    integer `boot_epoch` from /proc/stat); None when systemd cannot say (unit
    unknown, never active, systemctl absent or slow). A None is reported to
    the person as "state unknown" and the unit is restarted, never skipped."""
    if boot_epoch is None:
        return None
    precise = precise_boot_epoch()
    if precise is not None and abs(precise - boot_epoch) < 2.0:
        boot_epoch = precise
    argv = [SYSTEMCTL, "show", "-p", "ActiveEnterTimestampMonotonic",
            "--value", unit]
    try:
        if _TRACE_AVAILABLE:
            result = _trace.traced_run(
                argv, timeout=10, phase="pkm_service_query",
                intent=f"active-since query for {unit}",
            )
        else:
            result = subprocess.run(  # trace-coverage: allow — _trace shim unavailable fallback
                argv, capture_output=True, text=True, timeout=10,
            )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode != 0:
        return None
    raw = (result.stdout or "")
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    raw = raw.strip()
    if not raw.isdigit() or int(raw) == 0:
        return None
    return boot_epoch + int(raw) / 1_000_000


# Path patterns the manifest may contain for service-unit files.
_SYSTEMD_UNIT_RE = re.compile(
    r"^(usr/lib|etc)/systemd/system/([^/]+\.service)$"
)
_SYSVINIT_RE = re.compile(r"^etc/init\.d/([^/]+)$")

# A UNIT DEFINITION, in either manager's scope. Wider than _SYSTEMD_UNIT_RE
# above, which looks only for .service files a package might need RESTARTED:
# a timer, a socket, a path unit, a target and a drop-in under <unit>.d/ all
# change what a manager has parsed, and all of them ship in this tree. The
# suffix list is the set systemd defines; a file whose suffix is not a unit
# type is not a unit.
_UNIT_DEFINITION_RE = re.compile(
    r"^(?:usr/lib|etc)/systemd/(system|user)/"
    r"(?:[^/]+\.(?:service|socket|timer|path|mount|automount"
    r"|target|slice|scope|swap|device)"
    r"|[^/]+\.d/[^/]+\.conf)$"
)


def unit_definitions(file_list):
    """The unit definitions this file list replaces, as (scope, unit) pairs.

    `scope` is "system" or "user"; `unit` is the unit's own name, so a
    drop-in at <unit>.d/<something>.conf is reported as the unit it
    configures. Empty for a package that ships no unit definition, which is
    the common case and the one that must cost nothing.
    """
    found = set()
    for path in file_list:
        if path.endswith("/"):
            continue
        m = _UNIT_DEFINITION_RE.match(path)
        if not m:
            continue
        scope, parts = m.group(1), path.rsplit("/", 2)
        if path.endswith(".conf"):
            found.add((scope, parts[-2][:-2]))  # "<unit>.d" -> "<unit>"
        else:
            found.add((scope, parts[-1]))
    return found


def unit_definition_scopes(file_list):
    """Just the manager scopes touched — a subset of {"system", "user"}."""
    return {scope for scope, _unit in unit_definitions(file_list)}


def daemon_reload_needed(unit, scope="system"):
    """Ask systemd whether `unit` in `scope`'s manager needs daemon-reload.

    Returns True, False, or None for "could not be established".

    READ, NEVER COMPUTED. A reload requirement cannot be derived from what a
    package wrote: measured against a live user manager 2026-09-22, a
    LOADED unit whose file was merely touched — contents byte-identical,
    sha256 equal before and after — answered yes. The same was measured on
    an installed machine 2026-09-19 across a real upgrade. Anything computed
    here would be a guess.

    WHAT THE PROPERTY IS, measured rather than assumed. It belongs to a
    UNIT, not to the manager: `systemctl show --property=NeedDaemonReload`
    with no unit named returns an EMPTY value and exit 0, which is why this
    asks per unit. A unit the manager has never heard of, and a unit whose
    file exists but which the manager has not loaded, both answer "no" with
    exit 0 — so a "no" does not prove the unit was seen, and this function
    can only ever support saying a reload IS owed. A template name
    (`foo@.service`) is refused by systemd outright ("neither a valid
    invocation ID nor unit name") and comes back as not established.

    None covers every outcome that is not a plain yes or no: no systemctl (a
    chroot or a container), a manager that cannot be reached (`--user` with
    no session bus), a non-zero exit, a timeout, an empty value. It is
    deliberately not folded into False — reporting an unestablished state as
    "nothing is owed" is the unchecked-answer class.
    """
    argv = [SYSTEMCTL]
    if scope == "user":
        argv.append("--user")
    argv += ["show", "-p", "NeedDaemonReload", "--value", "--", unit]
    try:
        result = subprocess.run(  # trace-coverage: allow — read-only property query
            argv, capture_output=True, text=True, timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode != 0:
        return None
    answer = (result.stdout or "").strip().lower()
    if answer == "yes":
        return True
    if answer == "no":
        return False
    return None


def is_template_unit(unit):
    """True for a template name: an empty instance between the "@" and the
    type suffix (`getty@.service`), the one shape systemd refuses to answer
    for (daemon_reload_needed, above). An instance (`getty@tty1.service`)
    and a plain unit are not templates."""
    stem, dot, unit_type = unit.rpartition(".")
    return bool(dot and unit_type) and stem.endswith("@") and len(stem) > 1


def loaded_units(scope="system"):
    """The names of every unit `scope`'s manager has loaded, or None.

    `systemctl list-units --all --plain --no-legend --full`: --all keeps the
    loaded units that are not active, --plain leaves out the status bullet
    so the first field is the name, --full keeps a long name whole. No
    pattern is handed to systemd; callers match names exactly in Python, so
    no glob or escaping rule stands between a template and its instances.

    None covers every outcome that is not a real listing: no systemctl, a
    manager that cannot be reached, a non-zero exit, a timeout, and an EMPTY
    listing, which no running manager gives (its root slice is always
    loaded). It is never folded into "nothing is loaded": that would turn a
    question systemd did not answer into "nothing is owed".
    """
    argv = [SYSTEMCTL]
    if scope == "user":
        argv.append("--user")
    argv += ["list-units", "--all", "--plain", "--no-legend", "--full",
             "--no-pager"]
    try:
        result = subprocess.run(  # trace-coverage: allow — read-only unit listing
            argv, capture_output=True, text=True, timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode != 0:
        return None
    names = {line.split()[0] for line in (result.stdout or "").splitlines()
             if line.split()}
    return names or None


def template_instances(template, loaded):
    """The instances of `template` among the `loaded` unit names, sorted:
    every name with the template's own prefix (up to and including "@"), its
    own type suffix, and a non-empty instance between them."""
    stem, _dot, unit_type = template.rpartition(".")
    suffix = "." + unit_type
    return sorted(
        name for name in loaded
        if name.startswith(stem) and name.endswith(suffix)
        and len(name) > len(stem) + len(suffix)
    )


def reload_owed(units, scope="system"):
    """Which of `units`, replaced in `scope`, systemd says are stale, and
    which it gave no answer for: (owed, unknown), each sorted, each name
    asked once.

    A unit is asked in its own name (daemon_reload_needed). A TEMPLATE is
    refused by systemd outright, so asking it in its own name can only come
    back unanswered: every template a transaction replaced was listed as
    "systemd did not answer", whatever the machine's state. A template is
    asked instead through what systemd CAN answer for it, its loaded
    instances: each instance the manager lists is asked in its own name and
    reported by its own answer.

    A template with NO loaded instance is left out, and this is the reason:
    the manager holds no definition taken from it, so there is nothing to be
    stale, and the next instance started reads the file as it is now (the
    measured fact for any unit whose file exists but which the manager has
    not loaded; see daemon_reload_needed). The listing answered, so it is
    not "unknown".

    When the listing itself gives no answer (loaded_units returns None),
    nothing is known about the template's instances and the template stays
    on the unknown line: a real non-answer is still said.
    """
    owed, unknown, asked = [], [], set()
    loaded, listed = None, False

    def ask(name):
        if name in asked:
            return
        asked.add(name)
        answer = daemon_reload_needed(name, scope)
        if answer is True:
            owed.append(name)
        elif answer is None:
            unknown.append(name)

    for unit in sorted(set(units)):
        if not is_template_unit(unit):
            ask(unit)
            continue
        if not listed:
            loaded, listed = loaded_units(scope), True
        if loaded is None:
            unknown.append(unit)
            continue
        for instance in template_instances(unit, loaded):
            ask(instance)
    return sorted(owed), sorted(unknown)

# Boot / kernel artifacts whose upgrade takes effect only on the next boot —
# the manifest-inference fallback for reboot when a package is not in the
# structural REBOOT_TRIGGER_PACKAGES name set (e.g. an out-of-tree module pkg
# that did not declare reboot_required).
_BOOT_ARTIFACT_RE = re.compile(
    r"^boot/"                      # kernel image / initramfs / bootloader files
    r"|^usr/lib/modules/[^/]+/"    # kernel modules for a specific kernel version
    r"|(^|/)vmlinuz"
    r"|(^|/)initramfs"
)

# Desktop-shell payloads the running GNOME session compiles/loads once at
# session start: a new shell EXTENSION, icon THEME, or GTK/shell THEME is only
# picked up after logging out and back in. Anchored to theme roots (an
# index.theme marks a real theme dir) so an ordinary app shipping a stray
# hicolor icon under usr/share/icons does NOT get mis-flagged as relogin.
_RELOGIN_RE = re.compile(
    r"^usr/share/gnome-shell/extensions/[^/]+/"   # a shell extension
    r"|^usr/share/icons/[^/]+/index\.theme$"      # an icon theme (not stray app icons)
    r"|^usr/share/themes/[^/]+/index\.theme$"     # a GTK / shell theme
)


def scan_manifest_for_services(file_list):
    """Return list of service unit names installed by a package.

    Args:
        file_list: list of relative paths (no leading slash; dirs end in "/")
            matching installer.py's manifest shape.

    Returns:
        list[str] — unit names (e.g. "postgresql.service", "nginx").
        Systemd unit basenames are returned with their .service suffix;
        SysV init scripts are returned without prefix. Order matches
        appearance in file_list.
    """
    units = []
    for p in file_list:
        if p.endswith("/"):
            continue
        m = _SYSTEMD_UNIT_RE.match(p)
        if m:
            units.append(m.group(2))
            continue
        m = _SYSVINIT_RE.match(p)
        if m:
            units.append(m.group(1))
    return units


def query_active_services(unit_names):
    """Return the subset of unit_names that systemd currently reports active.

    Runs `systemctl is-active <unit>` per unit; on systems without systemd
    (chroot, container, non-systemd init) returns empty list silently —
    nothing to restart if nothing is running.

    Args:
        unit_names: list of unit names (with or without .service suffix).

    Returns:
        list[str] — unit names that are currently active. Each returned
        name matches its input form (no normalization), except that a
        TEMPLATE is answered by its running instances, each in its own name.

    A template (`openvpn-server@.service`) is never active itself; its
    instances are. Asked in its own name it could never be named here, so a
    running instance of an upgraded templated service was never flagged for
    restart. It is asked instead through the instances the manager has
    loaded, the rule reload_owed follows. When that listing gives no answer
    the template is skipped with a warning, like any unit whose state could
    not be read, unless systemctl is absent altogether.
    """
    if not unit_names:
        return []
    active = []
    loaded, listed = None, False
    for unit in unit_names:
        names = [unit]
        if is_template_unit(unit):
            if not listed:
                loaded, listed = loaded_units("system"), True
            if loaded is None:
                if not _systemctl_present():
                    return []
                sys.stderr.write(
                    f"  WARNING: could not list the loaded instances of "
                    f"{unit}; skipping it (a running instance may still "
                    f"need a restart).\n"
                )
                continue
            names = template_instances(unit, loaded)
        for name in names:
            try:
                if _TRACE_AVAILABLE:
                    result = _trace.traced_run(
                        [SYSTEMCTL, "is-active", "--quiet", name],
                        timeout=10, phase="pkm_service_query",
                        intent=f"is-active check for {name}",
                    )
                else:
                    result = subprocess.run(  # trace-coverage: allow — _trace shim unavailable fallback
                        [SYSTEMCTL, "is-active", "--quiet", name],
                        capture_output=True, timeout=10,
                    )
                if result.returncode == 0:
                    active.append(name)
            except FileNotFoundError:
                # systemctl genuinely absent (chroot / container / non-systemd
                # init) — nothing is running to flag for restart. This is the
                # ONLY condition that justifies abandoning the whole scan.
                return []
            except (subprocess.TimeoutExpired, OSError) as e:
                # PKM-A12: a single flaky/slow unit must NOT mask every other
                # active service. Returning [] here told the user "no restart
                # needed" while running daemons had been upgraded (stale
                # daemon code). Skip this one unit (state unknown) and keep
                # scanning.
                sys.stderr.write(
                    f"  WARNING: could not query service state for {name}: "
                    f"{e}; skipping it (it may still need a restart).\n"
                )
                continue
    return active


def _systemctl_present():
    """Whether systemctl exists at all (a chroot or a container has none)."""
    return os.path.exists(SYSTEMCTL)


def classify_restart_requirement(package_name, file_list,
                                 declared_reboot_required=False):
    """Classify what the user must do after installing/upgrading this package.

    Every verdict below also carries `unit_definitions`: the (scope, unit)
    pairs, if any, whose definitions this package replaced. They are
    recorded beside the verdict rather than folded into it because a reload
    is a DIFFERENT owed action from a restart — a manager can be running an
    older definition while no running service needs restarting, and both
    can be owed at once.
    """
    result = _classify_restart_requirement(
        package_name, file_list,
        declared_reboot_required=declared_reboot_required)
    result["unit_definitions"] = sorted(unit_definitions(file_list))
    return result


def _classify_restart_requirement(package_name, file_list,
                                  declared_reboot_required=False):
    """The verdict itself. See classify_restart_requirement.

    Args:
        package_name: name of the package being installed/upgraded.
        file_list: list of relative paths the package ships.
        declared_reboot_required: the package's OWN declaration (3.0-F28), read
            from the installed row's reboot_required column (sourced from the
            archive .PKGINFO `reboot_required=true`). This is the authoritative,
            per-package signal: an out-of-tree kernel module gated behind a
            blacklist (nvidia's .ko behind nouveau) activates only on reboot,
            and no hardcoded name-list can know that from the package name alone.
            REBOOT_TRIGGER_PACKAGES remains as a structural fallback for the OS
            core (kernel/glibc/systemd/microcode/bootloader), which is
            reboot-critical by nature rather than by shipped payload.

    Returns:
        dict with three fields:
          requirement: "reboot" | "restart" | "relogin" | "none"
          services: list[str] of running unit names needing restart
            (empty when requirement != "restart")
          reason: short human-readable string explaining the verdict

    Precedence, strongest first: reboot (forced-loud OR boot-path manifest
    artifact) > restart (a running service unit was upgraded) > relogin (a
    desktop-shell payload the session loads only at login) > none.
    """
    if declared_reboot_required or package_name in REBOOT_TRIGGER_PACKAGES:
        return {
            "requirement": "reboot",
            "services": [],
            "reason": (
                f"{package_name} ships a payload that activates only on the "
                f"next boot (kernel module behind a blacklist, kernel image, "
                f"or other boot-path component cannot be live-loaded)"
            ),
        }
    # Manifest-inference reboot fallback: a package NOT in the structural
    # REBOOT_TRIGGER_PACKAGES set (and not self-declaring reboot_required) may
    # still ship a boot-path payload — an out-of-tree kernel module, a new
    # vmlinuz, or an initramfs component — that only takes effect on next boot.
    if any(_BOOT_ARTIFACT_RE.search(p) for p in file_list):
        return {
            "requirement": "reboot",
            "services": [],
            "reason": (
                f"{package_name} ships a boot-path artifact (kernel image, "
                f"kernel module, or initramfs component) that takes effect "
                f"only on the next boot"
            ),
        }
    units = scan_manifest_for_services(file_list)
    active = query_active_services(units) if units else []
    critical = [u for u in active if is_session_critical(u)]
    restartable = [u for u in active if u not in critical]
    if restartable:
        reason = (f"{len(restartable)} running service(s) upgraded — "
                  f"restart to load new code")
        if critical:
            reason += (f"; {len(critical)} session-carrying unit(s) "
                       f"({', '.join(critical)}) are not restarted live and "
                       f"activate the new code on the next boot")
        return {
            "requirement": "restart",
            "services": restartable,
            "session_critical": critical,
            "reason": reason,
        }
    if critical:
        return {
            "requirement": "reboot",
            "services": [],
            "session_critical": critical,
            "reason": (
                f"{package_name} owns running unit(s) that carry the login "
                f"session ({', '.join(critical)}); a live restart would end "
                f"the session, so the new code activates on the next boot"
            ),
        }
    # No running service to restart. A desktop-shell payload (a GNOME shell
    # extension, an icon theme, or a GTK/shell theme) is compiled/loaded once
    # at session start, so it activates only after logging out and back in.
    if any(_RELOGIN_RE.search(p) for p in file_list):
        return {
            "requirement": "relogin",
            "services": [],
            "reason": (
                f"{package_name} ships a desktop-shell payload (shell "
                f"extension or theme) the running session loads only at "
                f"login — log out and back in to activate it"
            ),
        }
    if not units:
        return {
            "requirement": "none",
            "services": [],
            "reason": "no service units in package manifest",
        }
    return {
        "requirement": "none",
        "services": [],
        "reason": (
            "service units present in package but none are currently active"
        ),
    }


def format_service_summary(classification):
    """Render a multi-line summary suitable for end-of-upgrade output.

    Returns empty string when classification.requirement == "none" (no
    user action needed; nothing to print).
    """
    req = classification["requirement"]
    if req == "none":
        return ""
    lines = []
    if req == "reboot":
        lines.append(f"  REBOOT REQUIRED — {classification['reason']}")
        lines.append("  Run: sudo reboot")
        return "\n".join(lines)
    # restart
    services = classification["services"]
    lines.append(
        f"  The following running service(s) were upgraded and need restart: "
        f"{', '.join(services)}"
    )
    lines.append(f"  To restart all: pkm restart-services --all")
    lines.append(f"  To restart selectively: systemctl restart <name>")
    return "\n".join(lines)


# 3.0-F28: width of the loud post-transaction reboot banner rule. 72 keeps it
# inside an 80-col terminal with margin.
_REBOOT_BANNER_WIDTH = 72


# The packages whose payload is a kernel this machine has to boot. Used only to
# decide whether the unsigned-kernel question is worth asking at all: a
# transaction that installed a text editor gets no boot-image commentary.
_KERNEL_PACKAGE_NAMES = frozenset({"linux-kernel", "linux-kernel-pass2"})


def kernels_without_a_boot_image(boot_dir="/boot"):
    """Kernel releases on this machine with no signed boot image to start them.

    Read from the machine rather than from anything the kernel hook recorded. A
    marker file would go stale — removed by hand, left behind after a later
    successful signing, or never written because the hook died first — and the
    question that decides the next boot is simply whether the EFI system
    partition holds an image for this kernel.

    An empty list is returned for a machine with no EFI system partition at all:
    such a machine boots its kernel directly and there is nothing to say about
    boot images. Same for a /boot that cannot be read: an unreadable directory
    is not evidence that anything is missing, and a warning invented from a
    failed read is a warning nobody can act on.
    """
    from pathlib import Path as _Path
    boot = _Path(boot_dir)
    esp_uki_dir = boot / "efi" / "EFI" / "Linux"
    if not boot.is_dir() or not esp_uki_dir.is_dir():
        return []
    try:
        images = {path.name[len("intergenos-"):-len(".efi")]
                  for path in esp_uki_dir.glob("intergenos-*.efi")}
        kernels = sorted(path.name[len("vmlinuz-"):]
                         for path in boot.glob("vmlinuz-*") if path.is_file())
    except OSError:
        return []
    return [kver for kver in sorted(kernels, reverse=True)
            if kver not in images]


def format_reboot_banner(package_names, boot_dir="/boot"):
    """Render the LOUD, aggregated post-transaction reboot banner (3.0-F28).

    Args:
        package_names: iterable of just-installed/upgraded package names that
            require a reboot to activate. Aggregated across the WHOLE
            transaction — a single banner, printed once at the end, lists every
            reboot-gated package rather than one line lost per-package in the
            install scroll.

    Returns:
        Multi-line banner string, or "" when package_names is empty (nothing
        needs a reboot — print nothing). The caller prints this verbatim after
        the transaction completes.

    Prime Directive: a package whose payload cannot activate until reboot must
    never install silently. The live failure this closes: nvidia's kernel
    modules install behind the nouveau blacklist and stay inactive — the old
    driver keeps running — with no notice that a reboot is what makes the new
    driver take over.
    """
    names = sorted({n for n in package_names if n})
    if not names:
        return ""
    rule = "=" * _REBOOT_BANNER_WIDTH
    lines = [
        rule,
        "  REBOOT REQUIRED",
        rule,
        "  The following just-installed/upgraded package(s) ship a payload",
        "  that CANNOT activate on the running system until you reboot:",
        "",
    ]
    lines.extend(f"    - {name}" for name in names)
    lines.extend([
        "",
        "  Until you reboot, these components are on disk but NOT yet active",
        "  (for example, a newly installed GPU driver stays behind the driver",
        "  the running kernel already loaded).",
    ])

    # A kernel that was installed but not signed turns the sentence above into
    # a false promise: rebooting runs the PREVIOUS kernel, and nothing else on
    # this screen would tell the person that. The hook that refused to sign
    # already said so in its own output, but that scrolls past inside a package
    # transaction; this is the line that is still on the screen at the end.
    if any(name in _KERNEL_PACKAGE_NAMES for name in names):
        unsigned = kernels_without_a_boot_image(boot_dir)
        if unsigned:
            lines.extend([
                "",
                "  NOT BOOTABLE UNTIL SIGNED:",
            ])
            lines.extend(f"    - {kver}" for kver in unsigned)
            lines.extend([
                "",
                "  These kernels are on disk but have no signed boot image, so",
                "  rebooting now runs the PREVIOUS kernel, not the new one. The",
                "  signing step asks for your signing key's passphrase and was",
                "  not able to get it.",
                "",
                "  To finish it, at this machine's console:",
                "    sudo pkm reinstall linux-kernel",
            ])

    lines.extend([
        "",
        "  Run: sudo reboot",
        rule,
    ])
    return "\n".join(lines)


def reboot_required_names(db, candidate_names):
    """Return the subset of candidate_names that require a reboot to activate.

    A package qualifies if its installed row declares reboot_required (3.0-F28,
    the authoritative per-package signal) OR its name is in the structural
    REBOOT_TRIGGER_PACKAGES set (OS core: kernel/glibc/systemd/microcode/
    bootloader). Unions both so neither a declared out-of-tree driver nor a
    structural boot-path package is missed.

    Args:
        db: PackageDB — queried for each candidate's installed row.
        candidate_names: iterable of package names installed/upgraded in the
            just-completed transaction.

    Returns:
        list[str] of names needing a reboot (order not guaranteed; the banner
        sorts). Empty when none qualify.
    """
    out = []
    for name in dict.fromkeys(candidate_names):  # de-dupe, preserve order
        if name in REBOOT_TRIGGER_PACKAGES:
            out.append(name)
            continue
        row = db.get_installed(name)
        if row and row.get("reboot_required"):
            out.append(name)
    return out


def _loud(text):
    """Paint one line in the bold amber this project reserves for "act on me".

    Same escape sequences pkm/output.py uses for its error and warning
    prefixes, so a terminal that shows one shows the other. Applied ONLY to
    the reboot section: colour is a severity signal and spending it on the
    parts of the block that are not urgent is how it stops meaning anything.

    The reason this exists: the REBOOT REQUIRED block printed in the same
    monochrome as the thousands of lines of install output around it, and was
    read straight past. The project's model for a message a user must not
    miss is the coloured disk-unlock prompt.
    """
    from .output import _C_BOLD, _C_RESET, _C_YELLOW
    return f"{_C_BOLD}{_C_YELLOW}{text}{_C_RESET}"


def format_next_steps(classifications, estimate=False, color=False,
                      after_unfinished=False):
    """Render ONE consolidated "Next steps" block.

    Aggregates every package touched into a single, strongest-first advisory
    rather than a per-package line lost in the scroll. Sections, in precedence
    order: REBOOT (the machine must reboot), RESTART SERVICES (running daemons
    carry old code until restarted), LOG OUT AND BACK IN (a desktop-shell
    payload activates only at login), then a tally of packages that are already
    fully active and need nothing.

    Args:
        classifications: list of (package_name, classification_dict) pairs, one
            per package — each dict as returned by classify_restart_requirement.
        estimate: when True, render as a PRE-transaction ESTIMATE — a distinct
            banner + a note that the authoritative list prints after the
            transaction. cmd_upgrade's plan summary passes this (classified from
            the currently-installed manifests, since the new files are not on
            disk yet); the end-of-transaction block leaves it False and is
            authoritative. Same classifier + renderer either way, so the
            estimate and the final advisory read consistently — only the framing
            says which one you are looking at.

    Returns:
        Multi-line block string, or "" when NOTHING is actionable (no reboot /
        restart / relogin required). The "Active now" tally is shown only
        alongside a real action section — it never renders alone.

    Prime Directive: an upgrade that ships new code the running system is not
    yet using must say so plainly — the user decides when to take the reboot,
    restart, or re-login, but is never left to discover the divergence later.
    """
    reboot_names = []
    restart_services = []
    relogin_names = []
    none_count = 0
    replaced_units = {"system": [], "user": []}
    for name, c in classifications:
        req = c.get("requirement")
        if req == "reboot":
            reboot_names.append(name)
        elif req == "restart":
            restart_services.extend(c.get("services", []))
        elif req == "relogin":
            relogin_names.append(name)
        else:
            none_count += 1
        for scope, unit in c.get("unit_definitions", ()):
            if scope in replaced_units:
                replaced_units[scope].append(unit)

    # THE RELOAD THIS TRANSACTION LEAVES OWED.
    #
    # Asked only about units this transaction actually replaced, and only
    # AFTER it: a property read before the change describes the state
    # before the change, so the pre-transaction estimate carries no reload
    # line at all. Each answer is systemd's own — daemon_reload_needed says
    # why it is never computed, and why only a "yes" is ever acted on;
    # reload_owed says how a template is asked through its loaded instances.
    reload_sections = []
    if not estimate:
        for scope in ("system", "user"):
            owed, unknown = reload_owed(replaced_units[scope], scope)
            if owed or unknown:
                reload_sections.append((scope, owed, unknown))

    if not (reboot_names or restart_services or relogin_names
            or reload_sections):
        return ""

    rule = "=" * _REBOOT_BANNER_WIDTH
    if estimate:
        lines = [
            rule,
            "  NEXT STEPS (ESTIMATE — before upgrade)",
            rule,
            "",
            "  Estimated from the currently-installed files; the authoritative",
            "  list prints after the upgrade completes.",
        ]
    else:
        lines = [rule, "  NEXT STEPS", rule]

    if reboot_names:
        paint = _loud if color else (lambda text: text)
        lines.append("")
        lines.append(paint(
            "  REBOOT REQUIRED — these package(s) ship a payload that"))
        lines.append(paint(
            "  cannot activate on the running system until you reboot:"))
        lines.extend(f"    - {n}" for n in sorted(set(reboot_names)))
        lines.append(paint("  After that, run: sudo reboot" if after_unfinished
                           else "  Run: sudo reboot"))

    for scope, owed, unknown in reload_sections:
        command = ("sudo systemctl daemon-reload" if scope == "system"
                   else "systemctl --user daemon-reload")
        manager = ("the system manager" if scope == "system"
                   else "your own user manager")
        if scope == "user" and not owed:
            lines.append("")
            lines.append("  Your user manager could not be checked; after signing in, run: systemctl --user daemon-reload.")
            continue
        lines.append("")
        lines.append(f"  RELOAD SYSTEMD — {manager} is running an older")
        lines.append("  definition of unit(s) this transaction replaced:")
        lines.extend(f"    - {u}" for u in owed)
        if scope == "user" and unknown:
            lines.append("  Your user manager could not be checked for other units; reload it after signing in.")
        else:
            for u in unknown:
                lines.append(f"    - {u} (systemd did not answer; state unknown)")
        lines.append(f"  Run: {command}")
        if scope == "user":
            lines.append("  Each logged-in user reloads their own manager;")
            lines.append("  a system-wide reload does not reach it.")

    if restart_services:
        # De-dupe unit names preserving discovery order across packages.
        seen = set()
        units = [
            s for s in restart_services if not (s in seen or seen.add(s))
        ]
        lines.append("")
        lines.append("  RESTART SERVICES — running service(s) were upgraded and")
        lines.append("  keep the old code in memory until restarted:")
        lines.extend(f"    - {u}" for u in units)
        lines.append("  Run: pkm restart-services --all")

    if relogin_names:
        lines.append("")
        lines.append("  LOG OUT AND BACK IN — desktop-shell payload(s) the running")
        lines.append("  session loads only at login:")
        lines.extend(f"    - {n}" for n in sorted(set(relogin_names)))

    if none_count and not reload_sections:
        lines.append("")
        lines.append(f"  Active now (no action): {none_count} package(s)")

    lines.append(rule)
    return "\n".join(lines)


def run_restart_services(unit_names):
    """Invoke `systemctl restart <unit>` for each unit name.

    Args:
        unit_names: list of unit names to restart.

    Returns:
        dict[str, bool] — {unit_name: success_bool}. Per-unit failures
        do not abort the loop; the dict captures the full outcome so the
        caller can render a partial-success summary.
    """
    results = {}
    for unit in unit_names:
        try:
            if _TRACE_AVAILABLE:
                result = _trace.traced_run(
                    [SYSTEMCTL, "restart", unit],
                    timeout=60, phase="pkm_service_restart",
                    intent=f"systemctl restart {unit}",
                )
            else:
                result = subprocess.run(  # trace-coverage: allow — _trace shim unavailable fallback
                    [SYSTEMCTL, "restart", unit],
                    capture_output=True, text=True, timeout=60,
                )
            results[unit] = result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            results[unit] = False
    return results
