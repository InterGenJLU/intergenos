# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Package installation for InterGenOS installer — wraps pkm."""

import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# Add project root so we can import pkm
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from pkm.archive_names import SUFFIX, parse_archive_filename
from pkm.database import PackageDB
from pkm.installer import PackageInstaller
from pkm.output import NORMAL, Reporter

from . import trace

LOG = logging.getLogger("forge.packages")


# ---------------------------------------------------------------------------
# Install-time hardware gate (GBC001 blocker fix, 2026-06-05).
#
# A package may declare `requires_pci_vendor: "<hex>"` in its package.yml. If
# it does, Forge installs it ONLY when the target has a display controller
# from that PCI vendor. The canonical case is `extra/nvidia`: NVIDIA's .run
# ships a non-glvnd libEGL.so.580 whose embedded SONAME is `libEGL.so.1`. On
# a machine with no NVIDIA GPU it still outranks glvnd's libEGL.so.1.1.0 in
# ldconfig, so EGL breaks on amdgpu/i915 -> gnome-shell fails -> GDM crash-
# loops on the *installed* system (the live ISO prunes nvidia, so the live
# desktop was unaffected; the first bare-metal install was not — it pulled
# nvidia onto an AMD box and crash-looped GDM).
#
# Detection is by display-class PCI vendor (lspci class 03xx), mirroring
# packages/extra/nvidia/hooks/check-hardware.sh (which is NOT on the ISO —
# the installer-hooks tree ships only build.sh + package.yml per package, so
# the detection is ported here rather than exec'd).
#
# FAIL-CLOSED: if the target's display vendors cannot be positively detected
# (lspci absent/fails), a gated package is SKIPPED. An unbootable desktop is
# far worse than a driver the user can add later via `pkm install nvidia`.
# Every skip is logged (no silent drop).
# ---------------------------------------------------------------------------

_PCI_VENDOR_CACHE = None


def _read_pci_inventory(runner=None):
    """Run `lspci -n` and return (lines, reason_it_could_not_be_read).

    The ONE place this installer asks the machine what PCI devices it has.
    Two questions are asked of the answer — which display vendors are present
    (the package hardware gate below) and whether one particular vendor:device
    pair is present (target_has_pci_device) — and sharing the call means one
    command to audit, one set of failure cases, and one wording for the log
    line that says a check could not be made.

    On success the reason is None. On failure the LINES are None, never an
    empty list: "the machine has no PCI devices" and "the machine could not be
    read" are different facts and a caller that cannot tell them apart will
    eventually treat the second as the first.

    runner: the callable used in place of subprocess.run, for tests. Nothing
    in the product passes it.
    """
    run = runner if runner is not None else subprocess.run
    try:
        proc = run(["lspci", "-n"], capture_output=True, text=True, timeout=10)
    except (FileNotFoundError, OSError, subprocess.SubprocessError) as exc:
        return None, "lspci unavailable (%s)" % (exc,)
    if proc.returncode != 0:
        return None, "lspci exited %d" % proc.returncode
    return proc.stdout.splitlines(), None


# The three fields of an `lspci -n` device line, each in the shape lspci
# prints it (pciutils 3.14.0, lspci.c show_slot_name, show_slot_path and
# show_terse), matched against the lowercased field so upper-case hex is
# accepted:
#   slot      "[dddd:]bb:dd.f" - a domain of at least four hexadecimal digits
#             and a colon, printed on every line once any device on the
#             machine has a non-zero domain, then bus and device as two
#             hexadecimal digits each and the function as one digit
#   class     "cccc:" - four hexadecimal digits and a colon
#   identity  "vvvv:dddd" - vendor and device, four hexadecimal digits each
_PCI_SLOT = re.compile(r"(?:[0-9a-f]{4,}:)?[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")
_PCI_CLASS = re.compile(r"[0-9a-f]{4}:")
_PCI_IDENTITY = re.compile(r"[0-9a-f]{4}:[0-9a-f]{4}")


def _pci_fields(line):
    """(class, identity) of one `lspci -n` device line, or None.

    None when the line is not a device line at all: its first field is not a
    PCI slot. Every line lspci prints for a device begins with the device's
    slot, so anything else in the output - a message, a stray word - is not a
    device, whatever its later fields hold. For a device line, the class
    ("0300", without its colon) and the identity ("10de:2484") are each
    returned only when the field has that shape, and None otherwise.

    Position alone is not identity, for any of the three fields. Taking the
    third field verbatim made any line with three or more fields name a
    device, whatever stood there - a permission error, one of lspci's own
    messages, or a device line whose identity is malformed - and a listing
    that named no device read like one that did (found by the independent
    read of an earlier form of this change, 2026-09-22). Taking the second
    field as the class by position made a line of prose such as
    "pcilib: 0300 cannot be read" count as a display-class line, and the
    install record then described it as one (found by the independent read
    of the form after it, the same day).
    """
    parts = line.lower().split()
    if not parts or not _PCI_SLOT.fullmatch(parts[0]):
        return None
    cls = parts[1][:-1] if len(parts) > 1 and _PCI_CLASS.fullmatch(parts[1]) else None
    ident = parts[2] if len(parts) > 2 and _PCI_IDENTITY.fullmatch(parts[2]) else None
    return cls, ident


def _unslotted_fields(line):
    """(class, identity) of a line that does NOT begin with a PCI slot but whose
    third field has the shape of a device identity, or None for any other line.

    Such a line names no device (see _pci_fields). It is still counted, because
    the reader before the slot rule took the third field as a device identity
    whatever the first field held, so these are exactly the lines that rule
    stopped reading. A line with no identity-shaped third field - prose, a
    message, a stray word - is not one of them and returns None. The class is
    returned only when the second field has the shape of one.
    """
    parts = line.lower().split()
    if not parts or _PCI_SLOT.fullmatch(parts[0]):
        return None
    if len(parts) < 3 or not _PCI_IDENTITY.fullmatch(parts[2]):
        return None
    cls = parts[1][:-1] if _PCI_CLASS.fullmatch(parts[1]) else None
    return cls, parts[2]


def detect_display_pci_vendors():
    """Return the set of PCI vendor IDs (lowercase 4-hex, no 0x) for display
    controllers (lspci class 03xx) present on this machine. Empty set if
    lspci is unavailable or fails — callers treat that as fail-closed.

    Memoized for the process: get_group_packages is called once per group in
    the empty-group pre-flight plus once for the real install, and lspci does
    not change mid-install.
    """
    global _PCI_VENDOR_CACHE
    if _PCI_VENDOR_CACHE is not None:
        return _PCI_VENDOR_CACHE

    vendors = set()
    lines, why = _read_pci_inventory()
    if lines is None:
        LOG.warning("hardware-gate: %s; gated packages will be skipped "
                    "(fail-closed)", why)
        _PCI_VENDOR_CACHE = vendors
        return vendors

    identities = 0
    display_lines = 0
    display_lines_without_identity = 0
    device_lines_without_class = 0
    unslotted_lines = 0
    unslotted_display_lines = 0
    unslotted_lines_without_class = 0
    for line in lines:
        fields = _pci_fields(line)
        if fields is None:
            # Not a device line: its first field is not a PCI slot. It names no
            # device, but when it carries an identity-shaped field it is one of
            # the lines the reader before the slot rule took as a device, and
            # it is counted so the record can say so.
            unslotted = _unslotted_fields(line)
            if unslotted is not None:
                unslotted_lines += 1
                if unslotted[0] is None:
                    # Its class field is not a class, so whether it is a
                    # display line is not known - the same reading the record
                    # above gives a device line with an unreadable class.
                    unslotted_lines_without_class += 1
                elif unslotted[0].startswith("03"):
                    unslotted_display_lines += 1
            continue
        cls, ident = fields
        if cls is None:
            # A device line whose class is unreadable names no device, and
            # whether it is a display device is not known; it is counted so
            # the record can say so.
            device_lines_without_class += 1
            continue
        if ident is not None:
            identities += 1
        # A display-class line is a device line whose class field reads 03xx
        # (VGA / 3D / display controllers). The class is taken from a device
        # line only: taken by position from any line, a line of prose whose
        # second word began with 03 was counted as one.
        if not cls.startswith("03"):
            continue
        display_lines += 1
        if ident is None:
            display_lines_without_identity += 1
        # Read the vendor out of a field that is an identity, by the same rule
        # the predicate below uses. Splitting the third field on a colon and
        # keeping whatever came first accepted anything, and it decided what
        # was installed: measured on the previous form, a malformed display
        # line that began with a gated vendor's code — "10de:2484junk",
        # "10de:zzzz", or "10de:" alone — gave the vendor set {"10de"} and KEPT
        # that vendor's gated packages (nvidia and lib32-nvidia), an install
        # decision taken on a reading that names no device. Lines with no code
        # at all ("not-an-identity") gave a vendor nothing matches, and a
        # non-empty set, which every caller reads as "this machine was
        # examined". Both are refused now: a field that is not an identity
        # names no vendor.
        if ident is None:
            continue
        vendors.add(ident.split(":")[0])

    # Name the two readings that leave the vendor set empty although the
    # listing was read, the way the device predicate below names its own. The
    # answer does not change — an empty set, gated packages skipped,
    # fail-closed — but without these lines the install record of a machine
    # whose listing named no device, or whose display lines carried no
    # identity, is identical to the record of a machine that truly has no
    # display device, and only the last of the three is a true reading. The
    # two are independent and both are written when both hold, so a listing
    # whose only line is a malformed display line reads differently from one
    # that holds nothing at all.
    if identities == 0:
        LOG.info("hardware-gate: lspci exited 0 but listed no PCI devices "
                 "(%d line(s) read, none naming a device); gated packages "
                 "will be skipped", len(lines))
    if display_lines and not vendors:
        LOG.info("hardware-gate: %d display-class line(s) read and none "
                 "carries a device identity; gated packages will be skipped",
                 display_lines)
    elif display_lines_without_identity:
        # The partial reading: some display lines name a vendor and at least
        # one does not. The answer is the vendors that were read - a gated
        # package whose vendor is not among them is skipped, fail-closed, as
        # before - but without this line the install record of a hybrid
        # machine whose discrete card's line was unreadable says only that the
        # machine's display vendor is its integrated one, and a record that
        # presents part of a listing as the whole of it is the reading this
        # gate exists not to give. Found by the independent read of the
        # previous form of this change, 2026-09-22.
        LOG.info("hardware-gate: %d of %d display-class line(s) read carry "
                 "no device identity; the display vendors are taken from the "
                 "other %d (%s), and a gated package whose vendor is not "
                 "among them is skipped",
                 display_lines_without_identity, display_lines,
                 display_lines - display_lines_without_identity,
                 ", ".join(sorted(vendors)))
    # A device line whose class field is not a class cannot be counted as a
    # display device or ruled out as one. Taken by its first two characters,
    # "03zz" once counted as display-class and its vendor decided what was
    # installed; now such a line names no vendor, and the record says how
    # many there were, whether or not other lines were read.
    if device_lines_without_class:
        LOG.info("hardware-gate: %d device line(s) read carry no readable "
                 "class, so whether they are display devices is not known; "
                 "they name no display vendor, and a gated package whose "
                 "vendor is not read from a display-class line is skipped",
                 device_lines_without_class)
    # A line that does not begin with a PCI slot names no device, however its
    # later fields read. The reader before the slot rule took such a line's
    # third field as a device identity and its second as its class, so a
    # malformed slot on a discrete card's line ("1:00.0 0300: 10de:2484" beside
    # an Intel display line) gave that card's vendor and kept its gated
    # packages; now it gives nothing. Without this line such a listing, beside
    # valid lines, left the install record reading as a machine whose only
    # display device is the one that was read (found by the independent read
    # of the previous form of this change, 2026-09-22). Written beside valid
    # lines as well as alone; a line with no identity-shaped field is prose,
    # not a device line that could not be read, and is not counted.
    if unslotted_lines:
        # The breakdown says what was read AND what could not be. Counting
        # only the lines whose class reads 03xx put a line whose class field
        # is not a class among the lines WITHOUT a display class, although
        # the record for a device line with the same field says that whether
        # it is a display device is not known. One field, one rule: on this
        # lane's own hybrid shape - a discrete card's line with the slot and
        # the class both malformed, beside an Intel display line - the folded
        # count read as a machine with no unread display line, and pointed a
        # person away from the line that held the card whose packages were
        # skipped (found by the independent read of the previous form of this
        # change, 2026-09-22). Written only when there is such a line, as the
        # device-line record above is.
        unread_class = ""
        if unslotted_lines_without_class:
            unread_class = (", %d whose class cannot be read, so whether they "
                            "are display devices is not known"
                            % unslotted_lines_without_class)
        LOG.info("hardware-gate: %d line(s) read do not begin with a PCI slot "
                 "but carry a field with the shape of a device identity (%d "
                 "of them with a display class%s); they name no device and no "
                 "display vendor, and a gated package whose vendor appears "
                 "only on such a line is skipped",
                 unslotted_lines, unslotted_display_lines, unread_class)

    _PCI_VENDOR_CACHE = vendors
    return vendors


def target_has_pci_device(vendor, device, runner=None):
    """True when `lspci -n` lists this exact vendor:device pair.

    Both halves are required. A vendor alone is the wrong question for a
    device-specific workaround: the same vendor ships parts that do not have
    the defect being worked around, and applying a machine-wide setting to
    them would be a guess.

    FAIL-CLOSED, and deliberately not memoized. An unreadable inventory
    answers no with a log line naming why, so a machine that could not be
    examined is never given a setting on the strength of an assumption. The
    display gate above caches because it is asked the SAME question once per
    package group inside one install; this one is asked about whatever device
    a caller names, so a cache here would answer the second caller with the
    first caller's result.
    """
    want = "%s:%s" % (str(vendor).strip().lower(), str(device).strip().lower())
    lines, why = _read_pci_inventory(runner)
    if lines is None:
        LOG.warning("hardware-gate: %s; the check for PCI device %s is "
                    "answered no (fail-closed)", why, want)
        return False
    # Decide on the identities the output PARSES to, not on how many lines it
    # printed. An inventory that could be read and names no device at all is
    # not a fact about any machine this installer runs on: every one of them
    # has PCI devices. The answer stays no, but it is said out loud, because
    # the one reading that must never pass silently is the reading that cannot
    # be true. Counting lines instead of identities left that reading open:
    # standard output holding a single newline is one empty line, which is not
    # an empty list, so the branch was skipped and the answer was no in
    # silence (found by the second read of this change, 2026-09-22).
    device_lines = []
    unslotted = []
    for line in lines:
        fields = _pci_fields(line)
        if fields is None:
            extra = _unslotted_fields(line)
            if extra is not None:
                unslotted.append(extra[1])
            continue
        device_lines.append(fields)
    identities = [ident for cls, ident in device_lines
                  if cls is not None and ident is not None]
    without_class = sum(1 for cls, _ident in device_lines if cls is None)
    without_identity = sum(1 for cls, ident in device_lines
                           if cls is not None and ident is None)
    if not identities:
        LOG.info("hardware-gate: lspci exited 0 but listed no PCI devices "
                 "(%d line(s) read, none naming a device); the check for PCI "
                 "device %s is answered no", len(lines), want)
    # The partial reading: some lines name a device and at least one that
    # could have named one does not. The answer is taken from the ones that
    # do, so it can be no for a machine whose sought device sits on a line
    # that could not be read; the record says so, whatever the answer, and
    # alone as well as beside valid lines. Each kind of unreadable line is
    # named for the field that could not be read, the way the display gate
    # names its own: a line whose class cannot be read was once described
    # here as carrying no identity although its identity was well-formed, so
    # the record named the wrong field. Found by the independent read of the
    # previous form of this change, 2026-09-22.
    if without_class:
        LOG.info("hardware-gate: %d of %d device line(s) read carry no "
                 "readable class, so they name no device; the check for PCI "
                 "device %s is answered from the %d line(s) that name one",
                 without_class, len(device_lines), want, len(identities))
    if without_identity:
        LOG.info("hardware-gate: %d of %d device line(s) read carry no device "
                 "identity; the check for PCI device %s is answered from the "
                 "%d line(s) that name one", without_identity,
                 len(device_lines), want, len(identities))
    # A line that does not begin with a PCI slot names no device. The reader
    # before the slot rule took such a line's third field as the device
    # identity, so the card reader on a malformed slot ("2d:00.8 ...", a
    # function above 7) answered yes and now answers no; without this line the
    # boot parameter was left out and nothing in the record said why. A line
    # with no identity-shaped field is prose and is not counted.
    if unslotted:
        LOG.info("hardware-gate: %d line(s) read do not begin with a PCI slot "
                 "but carry a field with the shape of a device identity (%d "
                 "of them carry %s); they name no device, and the check for "
                 "PCI device %s is answered from the %d line(s) that name one",
                 len(unslotted), unslotted.count(want), want, want,
                 len(identities))
    return want in identities


def _read_required_pci_vendor(pkg_yaml_path):
    """Read `requires_pci_vendor` from a package.yml. Returns the lowercase
    hex vendor string, or None if absent / unreadable / yaml missing. Never
    raises — a malformed manifest must not abort package selection."""
    try:
        import yaml
    except ImportError:
        return None
    try:
        with open(pkg_yaml_path) as fh:
            data = yaml.safe_load(fh)
    except Exception:  # noqa: BLE001 — yaml.YAMLError + IO; never fatal to selection
        return None
    if not isinstance(data, dict):
        return None
    vendor = data.get("requires_pci_vendor")
    if vendor is None:
        return None
    return str(vendor).strip().lower()


def _read_eula_helper(pkg_yaml_path):
    """Read `eula_helper` from a package.yml. Returns the helper name string,
    or None if absent / unreadable / yaml missing. Never raises — a malformed
    manifest must not abort package selection."""
    try:
        import yaml
    except ImportError:
        return None
    try:
        with open(pkg_yaml_path) as fh:
            data = yaml.safe_load(fh)
    except Exception:  # noqa: BLE001 — yaml.YAMLError + IO; never fatal to selection
        return None
    if not isinstance(data, dict):
        return None
    helper = data.get("eula_helper")
    if helper is None:
        return None
    return str(helper).strip()


def _read_runtime_deps(pkg_yaml_path):
    """Return the list of runtime dependency names from a package.yml (the
    `dependencies.runtime` list), or [] if absent/unreadable. Never raises —
    a malformed manifest must not abort package selection."""
    if pkg_yaml_path is None:
        return []
    try:
        import yaml
    except ImportError:
        return []
    try:
        with open(pkg_yaml_path) as fh:
            data = yaml.safe_load(fh)
    except Exception:  # noqa: BLE001 — yaml.YAMLError + IO; never fatal
        return []
    if not isinstance(data, dict):
        return []
    deps = data.get("dependencies")
    if not isinstance(deps, dict):
        return []
    runtime = deps.get("runtime")
    if not isinstance(runtime, list):
        return []
    return [str(d).strip() for d in runtime if d]


def _read_pkg_name(pkg_yaml_path):
    """Return the authoritative package `name:` from a package.yml — the field
    the build uses to name the archive
    `<name>-<version>-<release>.igos.tar.gz`
    (igos-build/tracker.py pkg_archive). Returns None if absent/unreadable.
    Never raises — a malformed manifest must not abort package selection."""
    if pkg_yaml_path is None:
        return None
    try:
        import yaml
    except ImportError:
        return None
    try:
        with open(pkg_yaml_path) as fh:
            data = yaml.safe_load(fh)
    except Exception:  # noqa: BLE001 — yaml.YAMLError + IO; never fatal
        return None
    if not isinstance(data, dict):
        return None
    name = data.get("name")
    return str(name).strip() if name else None


# Package groups for installation
GROUPS = {
    "core": {
        "description": "Essential system (kernel, shell, coreutils, systemd, SSH)",
        "tiers": ["core"],
        "required": True,
    },
    "base": {
        "description": "CLI tools (htop, rsync, strace, screen)",
        "tiers": ["base"],
        "required": False,
        "default": True,
    },
    "desktop-gnome": {
        "description": ("GNOME desktop on Wayland, with the basic applications "
                        "(Firefox, Thunderbird, Celluloid)"),
        "tiers": ["desktop"],
        # Decided 2026-05-26: GNOME is required for now. The
        # user-facing choice of other DEs (or none) is a planned future
        # feature; until that lands, InterGenOS without GNOME isn't a
        # supported install — the security + UX posture is built around
        # the GNOME-on-Wayland stack. Locking here cascades to both
        # Forge (renders the toggle locked-on) and the TUI installer.
        "required": True,
        "default": True,
    },
    # Descriptions state what the tier's ISO-shipped set ACTUALLY installs
    # (updated 2026-07-22 against the live iso_include:true membership —
    # the prior text advertised download-helpers that are mirror-only now
    # and labeled the AI runtime "text-only", both stale). Groups resolve
    # dynamically against the archives staged on the ISO, so the honest
    # description is the tier's shipped membership, not its full tree. The
    # desktop tier carries the basic set (packages/desktop/intergenos-basic-set),
    # which pulls Firefox, Thunderbird, the video players and the command-line
    # set from this tier into every installation, so this group names only
    # what it adds beyond them.
    "extra": {
        "description": (
            "More applications & virtualization (LibreOffice, GIMP, "
            "Inkscape, Rhythmbox, QEMU/libvirt)"
        ),
        "tiers": ["extra"],
        "required": False,
        "default": False,
    },
    # C-007: "ai" was selectable in TUI PACKAGE_GROUP_CHOICES (frontend/tui.py:221)
    # but had no entry here, so get_group_packages did GROUPS.get("ai") → None →
    # tiers stayed empty → user-checked AI group installed zero packages silently.
    # packages/ai/ ships intergen + llama-cpp on the ISO (the multimodal
    # assistant + its serving engine); the training apparatus is mirror-only.
    "ai": {
        "description": "Local AI runtime (the InterGen assistant + llama.cpp serving)",
        "tiers": ["ai"],
        "required": False,
        "default": False,
    },
}

#: What an EFI install's boot chain is built from, by package, with what each
#: one provides. The installer builds, signs and checks the boot image and
#: composes the boot menu after the disk is written (bootloader.build_final_uki,
#: bootloader.compose_boot_menu), and refuses there without any of these.
EFI_BOOT_CHAIN_PACKAGES = {
    "systemd-pass2": "ukify, which builds the boot image",
    "sbsigntool": "sbsign and sbverify, which sign the boot image and check it",
    "intergenos-grub-theme": ("/etc/grub.d/06_uki, which gives the boot menu "
                              "its boot image entry"),
}


def efi_boot_chain_gap(groups, archive_dir, package_dir, detected_vendors=None):
    """Return [(name, what it provides), ...] for each package in
    EFI_BOOT_CHAIN_PACKAGES that the resolved install set for ``groups`` lacks.

    Read from the same resolution the package phase installs
    (get_group_packages), so a group left out, an archive the media lacks and
    a recipe moved between tiers all give the same answer.
    """
    names = {name for (name, _ver, _path) in get_group_packages(
        groups, archive_dir, package_dir, detected_vendors)}
    return [(name, what) for name, what in EFI_BOOT_CHAIN_PACKAGES.items()
            if name not in names]


def _name_version_from_pkginfo(archive_path):
    """Authoritative (pkgname, pkgver) read from an archive's .PKGINFO.

    The builder stamps .PKGINFO into every archive and the mirror index is built
    from the very same fields (pkm/repo.py), so .PKGINFO — not the filename — is
    the single source of truth for a package's name/version. Returns (None, None)
    if absent/unreadable (legacy archives predating the .PKGINFO ratification),
    and the caller then refuses the archive rather than guess its name.

    NOTE: .PKGINFO is the LAST member in our archives, so reading it decompresses
    the whole tar. get_archives() therefore consults this ONLY for an archive
    whose name no recipe's declared version accounts for, never for the
    archives the recipes name.
    """
    import tarfile
    try:
        with tarfile.open(archive_path, "r:gz") as tf:
            for member in tf:
                if member.name in (".PKGINFO", "./.PKGINFO"):
                    fobj = tf.extractfile(member)
                    if fobj is None:
                        return (None, None)
                    name = ver = None
                    for line in fobj.read().decode("utf-8", "replace").splitlines():
                        if line.startswith("pkgname="):
                            name = line.split("=", 1)[1].strip()
                        elif line.startswith("pkgver="):
                            ver = line.split("=", 1)[1].strip()
                    return (name or None, ver or None)
    except (tarfile.TarError, OSError) as e:
        LOG.warning("get_archives: could not read .PKGINFO from %r (%s)",
                    archive_path.name, e)
    return (None, None)


def _build_of(archive_path):
    """The (version, release) an archive's sealed header states, or None."""
    from pkm.repo import _read_package_meta, ArchiveReadError
    try:
        meta = _read_package_meta(archive_path) or {}
    except ArchiveReadError as e:
        LOG.warning("get_archives: could not read the header of %r (%s)",
                    Path(archive_path).name, e)
        return None
    if not meta.get("version"):
        return None
    return (str(meta["version"]), meta.get("release"))


def _newer_of_two_builds(new_path, new_version, old_path, old_version):
    """(True if the archive at new_path is the newer build, the reason).

    Both builds are read from their sealed headers and ordered by pkm's own
    (version, release) comparison. When either header cannot be read the two
    cannot be ordered by what they hold, and the one read later is kept, as
    before -- said in the reason, so the warning carries it.
    """
    from pkm.version import compare, VersionParseError
    new_build = _build_of(new_path)
    old_build = _build_of(old_path)
    if new_build is None or old_build is None:
        return True, ("the builds could not both be read from their headers, "
                      "so the later filename was kept")
    try:
        order = compare(new_build, old_build)
    except VersionParseError as e:
        return True, f"the builds could not be ordered ({e}); the later filename was kept"
    if order > 0:
        return True, (f"{new_build[0]}-{new_build[1]} is newer than "
                      f"{old_build[0]}-{old_build[1]}")
    if order < 0:
        return False, (f"{old_build[0]}-{old_build[1]} is newer than "
                       f"{new_build[0]}-{new_build[1]}")
    return False, f"both hold {new_build[0]}-{new_build[1]}; the first was kept"


def _declared_versions(package_dir):
    """Package name -> the version its recipe declares, for every package.yml
    under package_dir.

    A version is declared once, in package.yml, and derived everywhere else.
    The build composes an archive's name from the recipe's name: and version:
    (igos-build/parser.py reads the version as str() of the yaml value), so
    those two fields are what settle where an archive's name ends. The
    ships_as name is keyed too, as scripts/check-corpus-correspondence.py keys
    it. Discovery is the build's own: every package.yml at any depth. A
    recipe that cannot be read contributes nothing; its archives are then
    read from their own .PKGINFO.
    """
    if not package_dir:
        return {}
    package_dir = Path(package_dir)
    if not package_dir.is_dir():
        return {}
    try:
        import yaml
    except ImportError:
        return {}
    declared = {}
    for yml in sorted(package_dir.rglob("package.yml")):
        try:
            with open(yml) as fh:
                data = yaml.safe_load(fh)
        except Exception:  # noqa: BLE001 — yaml.YAMLError + IO; never fatal
            continue
        if not isinstance(data, dict) or data.get("version") is None:
            continue
        version = str(data["version"])
        for key in (data.get("name"), data.get("ships_as")):
            if key:
                declared.setdefault(str(key).strip(), version)
    return declared


def _read_archive_name(archive_path, declared):
    """(name, version) of the package one archive holds, or None.

    Where an archive's name ends cannot be read from the text alone: split at
    the first hyphen followed by a digit, llama-cpp-cuda-b8796-8 reads as a
    package llama-cpp-cuda-b8796 at version 8, and ntfs-3g-2026.2.25 as ntfs.
    So the name is read by a recipe's declared version
    (pkm/archive_names.parse_archive_filename with `declared`): a declared
    name and version that compose the stem, alone or followed by a release.
    A name no recipe accounts for (an earlier build's version left in the
    store, or a recipe this tree does not carry) is read from the archive's
    own .PKGINFO. With neither, the name could only be guessed, and None is
    returned for the caller to refuse the archive by name.
    """
    parsed = parse_archive_filename(archive_path.name, declared)
    # Without a declared version that composes the stem, parse_archive_filename
    # falls back to the same first-digit split; only a result whose version is
    # the one declared for its name came from a recipe.
    if parsed is not None and declared.get(parsed.name) == parsed.version:
        return parsed.name, parsed.version
    pkgname, pkgver = _name_version_from_pkginfo(archive_path)
    if pkgname and pkgver:
        return pkgname, pkgver
    return None


def get_archives(archive_dir, package_dir=None):
    """Scan archive directory and return dict of {name: (version, path)}.

    Archives are named <name>-<version>-<release>.igos.tar.gz, or
    <name>-<version>.igos.tar.gz when the build stated no release (and for
    every archive built before the name carried it). Each name is read by
    _read_archive_name: by the versions the recipes under package_dir
    declare, else by the archive's own .PKGINFO. An archive neither accounts
    for is never installed under a guessed name: it is reported at ERROR, by
    name, and left out, and the install-set audit
    (scripts/preflight-install-set.py, which reads through this function)
    refuses an image that carries one.
    """
    archive_dir = Path(archive_dir)
    archives = {}

    if not archive_dir.exists():
        return archives

    declared = _declared_versions(package_dir)
    for f in sorted(archive_dir.iterdir()):
        if not f.name.endswith(SUFFIX):
            continue
        # The name was once split at the first '-<digit>': that dropped
        # llama-cpp's 'b5545' (GBC002.4), mis-split ntfs-3g (GBC003.4) and,
        # once names carried the release, read both GPU engines'
        # 'llama-cpp-<gpu>-b8796-<release>' as packages no tier names, so
        # Forge could never select them.
        read = _read_archive_name(f, declared)
        if read is None:
            LOG.error("get_archives: %r names no package this installer can "
                      "identify — no recipe declares a version that composes "
                      "it and it carries no readable .PKGINFO; it will NOT "
                      "install", f.name)
            continue
        name, version = read
        # A second archive resolving to the same package name would SILENTLY
        # clobber the first in this dict — the same silent-drop class as the
        # llama-cpp version-parse miss (one of the two packages then never
        # installs, unlogged). Surface every collision loudly; a clean staged
        # archive set has exactly one archive per name, so a collision is a
        # staging/naming bug the install-set audit must catch.
        #
        # Which of the two installs is decided by the build each holds, not by
        # the order the filenames sort in (decided 2026-09-22). Since archive
        # names carry their release, "the later name in sorted order" put
        # release 9 above release 10 (a second reader measured it). The two
        # are ordered by the (version, release) pair each sealed header
        # states, with pkm's own comparison; the collision is still reported,
        # now naming the one that installs and why.
        if name in archives:
            prev_ver, prev_f = archives[name]
            keep_new, why = _newer_of_two_builds(f, version, prev_f, prev_ver)
            kept, dropped = (f, prev_f) if keep_new else (prev_f, f)
            LOG.warning("get_archives: DUPLICATE package name %r — %r and %r "
                        "both resolve to it; %r installs (%s) and %r does not. "
                        "Staging/naming collision.",
                        name, prev_f.name, f.name, kept.name, why, dropped.name)
            if not keep_new:
                continue
        archives[name] = (version, f)

    return archives


def _archive_name_candidates(hook_name: str) -> list[str]:
    """Return every name the archive for a given installer-hook dir
    could legitimately be parsed as. Used by `get_group_packages` to
    bridge the LFS-staged-build naming convention where the source
    directory uses an `<X>-core` suffix (pass-1 minimal build) but
    the archive ships as `<X>` (final binary), plus a handful of
    other historical name variants where the dir name and archive
    name differ by a trailing version-major digit, a `-3g`-style
    suffix, or simply being absent altogether.

    Identity match (the hook name itself) is always FIRST so the
    happy path stays exact-string. Aliases are tried in order until
    one resolves to a real archive.

    This shouldn't be necessary going forward — the build pipeline
    at igos-build/tracker.py:175 names archives `<pkg.name>-<version>`
    where pkg.name comes straight from the YAML — so a new build
    should produce `glibc-core-2.43.igos.tar.gz` etc. But legacy
    archives on already-built live ISOs and the few dir/yaml/archive
    naming inconsistencies in the source tree (cairomm vs cairomm1,
    ntfs-3g vs ntfs, libsigcpp vs libsigcpp2) need this fallback so
    the install pipeline doesn't silently drop packages."""
    candidates = [hook_name]

    # LFS staged-build suffix: source dirs use `<X>-core` for pass-1
    # builds, archive is the final `<X>`. Affects ~20 packages in
    # tier:core (binutils, bison, coreutils, diffutils, findutils,
    # gawk, gcc, glibc, grep, gzip, m4, make, ncurses, patch, perl,
    # sed, tar, texinfo, util-linux, bison).
    if hook_name.endswith("-core"):
        candidates.append(hook_name[:-len("-core")])

    # Version-major-digit-in-name aliases. cairomm-1 / libsigcpp-2 etc.
    # are commonly versioned at the package-name level (so a future
    # cairomm-2 can coexist on disk). Source dirs use the unsuffixed
    # name; archives carry the major digit.
    _version_in_name_aliases = {
        "cairomm": "cairomm1",
        "libsigcpp": "libsigcpp2",
    }
    if hook_name in _version_in_name_aliases:
        candidates.append(_version_in_name_aliases[hook_name])

    # Legacy fallback only. `ntfs-3g` is the real package name (recipe + .PKGINFO
    # + mirror all agree). The bogus `ntfs` alias existed because get_archives()
    # used to mis-split the filename `ntfs-3g-2026.2.25` into name=`ntfs` — fixed
    # at the source (get_archives now reads every name by its recipe's declared
    # version or its own .PKGINFO; GBC003.4 2026-06-17). This remap is retained
    # ONLY so a legacy archive that still resolves to `ntfs` resolves.
    _name_remaps = {
        "ntfs-3g": "ntfs",
    }
    if hook_name in _name_remaps:
        candidates.append(_name_remaps[hook_name])

    return candidates


# Install-order essentials. These packages MUST install first, in this
# explicit order, BEFORE any alphabetical-tail packages. They are the
# tools every per-package post-install hook may invoke (sed, grep, stat,
# coreutils) plus the foundational chain that makes any binary exec'able
# at all (glibc-core's dynamic linker + UsrMerge dir symlinks + bash).
#
# Why this list exists: pre-2026-05-26-late, get_group_packages returned
# strict alphabetical order. linux-kernel ('l', pos ~496/790) installs
# BEFORE sed-core ('s', pos ~700+). The linux-kernel post-install hook
# is invoked by pkm RIGHT AFTER its package extracts (per pkm/installer.py
# _run_post_install_hook called from install()), and the hook's first
# action used a `sed`-bearing pipeline that exited 127 with sed absent +
# `set -uo pipefail` propagating. The script died silently before its
# first log() call -> UKI never built -> ESP missing /EFI/Linux/*.efi ->
# kernel panic on first boot.
#
# Surfaced 2026-05-26 install attempt #21 first-boot triage. Operator-
# direct fix during that session.
#
# Each entry is the ARCHIVE name (post-_archive_name_candidates resolution),
# not the source-dir name. "-core" suffixes are the LFS-pass-1 archives.
# Packages not present in the resolved archive set are silently skipped
# (lets the list double as documentation without requiring 1:1 presence).
INSTALL_ORDER_ESSENTIALS = [
    # Class 11 canonical owner of /etc baseline + FHS skeleton + systemd
    # preset policy + tmpfiles.d. Lands FIRST so /etc/{passwd,group,
    # shadow,gshadow} + /etc/profile + preset files exist BEFORE any
    # other package's post-install hook fires. Plan v2 (2026-05-27,
    # bilateral review APPROVE-clean at 06:41Z). Replaces the
    # d9911088 glibc-core /etc baseline (reverted same commit).
    "intergenos-base-files",
    # Foundation: dynamic linker + UsrMerge dir symlinks +
    # /etc/{nsswitch,ld.so}.conf land here (passwd/group/shadow/gshadow
    # baseline moved to intergenos-base-files above per plan v2).
    "glibc-core",
    "glibc",
    # Shell + shebang interpreter for every script-shaped post-install hook.
    "bash",
    # The minimum coreutils set hooks routinely call: ls, head, cat,
    # mkdir, dirname, date, stat, chmod, install, ln, cp, mv, rm, true.
    "coreutils-core",
    "coreutils",
    # Text-processing tools hooks routinely invoke in pipelines.
    "sed-core",
    "sed",
    "grep-core",
    "grep",
    "gzip-core",
    "gzip",
    # Archive + compression for any hook that extracts a sub-archive.
    "tar-core",
    "tar",
    "xz",
    # File-type detection — ukify (linux-kernel hook) uses libmagic at
    # runtime to identify the kernel ELF format.
    "file",
    # User/group management — useradd, groupadd, chpasswd are invoked by
    # several recipes' post_install hooks AND by installer.backend.users.
    "shadow",
    "shadow-pam",
]


# Packages that MUST install AFTER everything else (alphabetical default),
# in declared order. Used for packages whose pkm post-install hooks need
# OTHER packages' binaries to already be deployed on /mnt/target.
#
# Surfaced 2026-05-27 install #27: D-005 UKI primary path never produced
# a UKI on the ESP because the linux-kernel package's `/var/lib/pkm/
# hooks/linux-kernel/post-install` script (D-005 Phase A — runs `ukify
# build` + sign-with-user-MOK) fires DURING pkm install of linux-kernel
# (alphabetical 'l', archive index 502), BEFORE ukify (ships in systemd-
# pass2, index 694) and sbsign (ships in sbsigntool, index 652) exist
# on /mnt/target. The hook's `command -v ukify >/dev/null` check
# returned 1, the hook silently exited without producing a UKI, the
# system fell to grub-loads-vmlinuz — the OPPOSITE of D-005's ratified
# UKI-primary intent. Decided 2026-05-27 ratification: UKI
# primary is the directive; graceful-degrade-on-every-install is a
# defect, not a design.
#
# Safety analysis: linux-kernel is the ONLY package that fires the
# canonical depmod hook in the base install set (verified via install
# #27 trace + grep packages/*/*/build.sh for modprobe/insmod — only
# matches in comments, no runtime invocations). Moving linux-kernel
# to last in the install order does NOT affect any other package's
# install correctness.
INSTALL_ORDER_LATE = [
    "linux-kernel",
]


def _close_runtime_deps(in_tier, archives, yml_by_name):
    """Pull declared runtime deps that have a built archive but aren't yet in
    the install set, regardless of tier — closing the cross-tier silent-drop
    class. The canonical case: intergen lives in the `ai` tier but hard-depends
    on numpy, which ships only in the optional `extra` tier; without closure an
    AI-without-Extras install gets intergen but no numpy and the daemon crashes
    on `import numpy` at first launch. Transitive to a fixpoint; every pull is
    logged (never silent). The caller runs the hardware-gate pass AFTER this
    over the closed set, so a pulled package that is PCI-gated is still dropped
    when its vendor is absent.

    in_tier and archives are {name: (version, path)}; yml_by_name maps every
    archive-name candidate (across ALL tiers) to its package.yml path or None.
    Mutates and returns in_tier."""
    queue = list(in_tier.keys())
    while queue:
        name = queue.pop()
        yml_path = yml_by_name.get(name)
        if yml_path is None:
            # No package.yml known for this selected/pulled package: its
            # runtime deps are INVISIBLE to the closure — exactly how the
            # ge9b-04 dogfood install silently dropped plutosvg/plutovg
            # (sdl3-ttf was pulled by name from freerdp's yml, but its own
            # yml was missing from the installer-hooks tree, so its deps
            # were never read; PI-ge9b04-C). The hooks fold now ships every
            # package.yml, so this firing means the packages_dir is stale
            # or incomplete — say so LOUDLY, never skip silently.
            LOG.warning(
                "get_group_packages: no package.yml known for %r — its "
                "runtime dependencies CANNOT be closed over and may be "
                "silently missing from the install set (stale/incomplete "
                "installer-hooks tree?)", name)
            continue
        for dep in _read_runtime_deps(yml_path):
            resolved = None
            for cand in _archive_name_candidates(dep):
                if cand in archives:
                    resolved = cand
                    break
            if resolved is None or resolved in in_tier:
                # No built archive for this dep (the install-set preflight
                # surfaces that loudly) or it is already selected — skip.
                continue
            in_tier[resolved] = archives[resolved]
            LOG.info("get_group_packages: pulled %r as a runtime dependency "
                     "of %r (cross-tier closure)", resolved, name)
            queue.append(resolved)
    return in_tier


def _discover_tier_membership(package_dir, tiers):
    """Walk packages/ and return (tier_packages, gate_by_name, yml_by_name).

      tier_packages: archive names belonging to a SELECTED tier (`tiers` arg).
      gate_by_name:  archive name -> required PCI vendor (built across ALL
                     tiers so a cross-tier-pulled dep is still gated).
      yml_by_name:   archive name -> its package.yml path or None (ALL tiers),
                     for the cross-tier runtime-dependency closure.

    Discovery mirrors the BUILD system's own contract: igos-build/parser.py
    finds packages via `packages_dir.rglob("package.yml")` (ANY depth) and
    igos-build/tracker.py names each archive `<name>-<version>` from the yaml
    `name:` field. The installer historically keyed tier membership on the
    immediate-child DIRECTORY NAME at a fixed depth, so the two discoverers
    disagreed: a package nested deeper than packages/<tier>/<pkg>/ (or whose
    dir name != yaml name) was built and staged but never entered the install
    set — a SILENT drop. websockets at packages/extra/intergen-web-ui/
    websockets/ was the live case (G3-10): the build produced
    websockets-16.0.igos.tar.gz, get_archives() saw it, but it was filtered
    out because "websockets" was never in tier_packages.

    Two registration passes, both purely ADDITIVE (they can only ADD a name to
    the allowed set, never remove one — so this can fix silent drops, never
    cause one):

      (1) Every immediate child dir packages/<tier>/<pkg>/ registered by its
          DIRECTORY NAME (+ _archive_name_candidates aliases), package.yml
          present or not — preserves discovery for packages whose package.yml
          is absent on the ISO (the installer-hooks tree may ship build.sh
          only for some).

      (2) Every package.yml that rglob finds DEEPER than an immediate child
          registered by its authoritative yaml `name:` field (G3-10). Pass (1)
          never descends into it.
    """
    package_dir = Path(package_dir)
    tier_packages = set()
    gate_by_name = {}
    eula_by_name = {}
    yml_by_name = {}

    def _register(names, yml_path, in_selected):
        for cand in names:
            yml_by_name.setdefault(cand, yml_path)
            if in_selected:
                tier_packages.add(cand)
        if yml_path is not None:
            req = _read_required_pci_vendor(yml_path)
            if req:
                for cand in names:
                    gate_by_name[cand] = req
            helper = _read_eula_helper(yml_path)
            if helper:
                for cand in names:
                    eula_by_name[cand] = helper

    for tier_dir in sorted(package_dir.iterdir()):
        if not tier_dir.is_dir():
            continue
        in_selected = tier_dir.name in tiers
        # (1) immediate children — keyed by dir name (+ aliases) AND, when the
        #     package.yml is present, its authoritative yaml `name:` (retires
        #     the dir-name != archive-name silent-drop class the alias table
        #     only partially covered, e.g. cairomm -> cairomm1).
        for pkg_dir in sorted(tier_dir.iterdir()):
            if not pkg_dir.is_dir():
                continue
            yml = pkg_dir / "package.yml"
            yml_path = yml if yml.exists() else None
            names = set(_archive_name_candidates(pkg_dir.name))
            yaml_name = _read_pkg_name(yml_path)
            if yaml_name:
                names.add(yaml_name)
            _register(names, yml_path, in_selected)
        # (2) nested package.yml — keyed by authoritative yaml name (G3-10).
        for yml_path in sorted(tier_dir.rglob("package.yml")):
            if yml_path.parent.parent == tier_dir:
                continue  # immediate child, already handled by pass (1)
            names = set(_archive_name_candidates(yml_path.parent.name))
            yaml_name = _read_pkg_name(yml_path)
            if yaml_name:
                names.add(yaml_name)
            _register(names, yml_path, in_selected)

    return tier_packages, gate_by_name, eula_by_name, yml_by_name


def get_group_packages(groups, archive_dir, package_dir=None,
                       detected_vendors=None):
    """Get the list of archives to install for selected groups.

    Args:
        groups: list of group names (e.g., ["core", "base", "desktop-gnome"])
        archive_dir: path to archive directory
        package_dir: path to packages/ directory (for tier mapping)
        detected_vendors: set of display-controller PCI vendor IDs present on
            the target (lowercase hex). When None (production), it is detected
            via lspci. Injectable so the hardware-gate can be tested against a
            real archive set without depending on the test host's GPU.

    Returns:
        list of (name, version, archive_path) tuples in install order.
        INSTALL_ORDER_ESSENTIALS are emitted FIRST in declared order;
        all remaining packages follow in alphabetical order. This
        guarantees every per-package post-install hook fires AFTER the
        baseline tools it depends on are installed.

        Packages declaring `requires_pci_vendor` in their package.yml are
        omitted when no display controller from that vendor is present on the
        target (the GBC001 nvidia-on-AMD blocker fix). Each omission is
        logged; fail-closed when vendors can't be detected.
    """
    # Determine which tiers we need
    tiers = set()
    for group_name in groups:
        group = GROUPS.get(group_name)
        if group:
            tiers.update(group["tiers"])

    # Get available archives, each name read by its recipe's declared version
    archives = get_archives(archive_dir, package_dir)

    # If we have a packages directory, filter by tier. Build the
    # tier-allowed name set via _archive_name_candidates so the
    # source-dir naming convention (`<X>-core` for LFS pass-1
    # builds + a few minor aliases) maps correctly to the archive
    # name without silently dropping packages.
    if package_dir:
        tier_packages, gate_by_name, eula_by_name, yml_by_name = \
            _discover_tier_membership(Path(package_dir), tiers)

        # Filter archives to only include packages in requested tiers
        in_tier = {name: (ver, path) for name, (ver, path) in archives.items()
                   if name in tier_packages}

        # Cross-tier runtime-dependency closure: pull any declared runtime dep
        # that has a built archive but isn't in a selected tier (e.g. intergen
        # (ai) -> numpy (extra)). Without this a package installs while a hard
        # runtime dependency is silently absent — the same silent-drop class
        # that kept llama-cpp off every install.
        in_tier = _close_runtime_deps(in_tier, archives, yml_by_name)

        # Apply the install-time hardware gate (drop nvidia on non-NVIDIA HW).
        if gate_by_name:
            in_tier = _apply_hardware_gate(in_tier, gate_by_name,
                                           detected_vendors)

        # PI-Z6: EULA-gated packages are OMITTED from the non-interactive
        # install set wholesale. Their license gate requires an interactive
        # TTY accept/decline (pkm's helper exits 4 without one), so a Forge
        # install can never satisfy it — attempting one just manufactures a
        # spurious "package failed" line on an otherwise-clean install (the
        # Zephyrus first-NVIDIA install, 2026-07-06). The user installs them
        # post-boot with `pkm install <name>`, where the EULA pager can
        # actually run. Every omission is logged + traced (no silent drop).
        if eula_by_name:
            in_tier = _apply_eula_gate(in_tier, eula_by_name)
        # Dependency-derived install order (the L17kw fix): resolve each
        # in-set package's declared runtime deps to in-set archive names and
        # topologically sort. The prior order — essentials list + alphabetical
        # remainder — was a hand-curated stand-in for this derivation, and it
        # failed exactly where hand lists fail: intel-ucode's post-install
        # hook ran before readline was on the target ('i' < 'r'), rc=127,
        # because bash's own library was never on anyone's list.
        deps_by_name = {}
        for name in in_tier:
            resolved = []
            for dep in _read_runtime_deps(yml_by_name.get(name)):
                for cand in _archive_name_candidates(dep):
                    if cand in in_tier:
                        resolved.append(cand)
                        break
            deps_by_name[name] = resolved
        return _order_install_set(in_tier, deps_by_name)
    else:
        # No tier filtering — no package.yml tree, so no dependency data:
        # fall back to the essentials+alphabetical order and SAY SO. This
        # branch never runs on a real install (install.py always passes
        # packages_dir); it exists for bare archive-dir listings.
        LOG.warning("get_group_packages: no package_dir — install order is "
                    "NOT dependency-derived (essentials+alphabetical "
                    "fallback)")
        return _order_install_set(dict(archives), {})


def _apply_hardware_gate(in_tier, gate_by_name, detected_vendors):
    """Drop hardware-gated packages whose required PCI vendor is not present
    on the target. Returns the filtered {name: (ver, path)} dict. Every drop
    is logged (no silent omission); fail-closed when vendors can't be
    detected. `detected_vendors` may be injected for testing; None -> detect.
    """
    if detected_vendors is None:
        detected_vendors = detect_display_pci_vendors()

    kept = {}
    dropped = []
    for name, (ver, path) in in_tier.items():
        req = gate_by_name.get(name)
        if req and req not in detected_vendors:
            dropped.append((name, req))
            continue
        kept[name] = (ver, path)

    vendor_str = ",".join(sorted(detected_vendors)) or "none"
    for name, req in dropped:
        LOG.info("hardware-gate: skipping %r — requires PCI vendor %s, "
                 "but the target's display vendors are: %s",
                 name, req, vendor_str)
        trace.trace_event("hardware_gate_skip", package=name,
                          required_pci_vendor=req,
                          detected_display_vendors=sorted(detected_vendors))
    return kept


def _apply_eula_gate(in_tier, eula_by_name):
    """Omit packages whose recipe declares `eula_helper` from the
    non-interactive install set (PI-Z6). Returns the filtered dict; every
    omission is logged as an intentional policy decision with the
    post-install command the user runs to add the package interactively."""
    kept = {}
    for name, (ver, path) in in_tier.items():
        helper = eula_by_name.get(name)
        if helper:
            LOG.info("eula-gate: omitting %r from the non-interactive "
                     "install set — its license requires an interactive "
                     "accept (helper %r). Install it after first boot "
                     "with: pkm install %s", name, helper, name)
            trace.trace_event("eula_gate_omit", package=name,
                              eula_helper=helper,
                              post_install_command=f"pkm install {name}")
            continue
        kept[name] = (ver, path)
    return kept


def _order_install_set(archives, deps_by_name):
    """Order the install set by the runtime-dependency graph (pkm.deporder —
    the ONE sorter, shared with pkm's upgrade planner), so every package's
    in-set runtime deps are on the target before it installs and before its
    post-install hook fires. Ordering is DERIVED, never hand-listed.

    Within what the graph permits (the ready set at each rank),
    INSTALL_ORDER_ESSENTIALS are preferred first in declared order, then
    alphabetical — a PREFERENCE inside the graph's law, kept because the
    essentials closure (shell + coreutils + text tools) serves every
    script-shaped hook, not only its declared dependents. The graph outranks
    the list: an essential with an in-set dependency still waits for it.

    INSTALL_ORDER_LATE is forced last exactly as before (see its rationale
    above); any in-set package that runtime-depends on a late-forced package
    is loud-logged, never silently reordered under it.

    Dependency cycles (a corrupt/hand-edited graph) are appended as
    alphabetical groups after the acyclic prefix and loud-logged — the
    install proceeds; refusing to order would turn an index defect into an
    unbootable target. Missing essentials/lates are skipped silently — those
    lists are "preferred order if present" contracts."""
    from pkm.deporder import topological_order

    ess_rank = {n: i for i, n in enumerate(INSTALL_ORDER_ESSENTIALS)}

    # The preference tier is the essentials' transitive in-set dependency
    # CLOSURE, not the bare list: an essential's own libraries (readline and
    # ncurses under bash — the exact ge9b-10 failure) must be preferred just
    # as hard as the essential itself, or the alphabetical mass interleaves
    # ahead of them and the hook-interpreter environment assembles late.
    closure = set(n for n in ess_rank if n in archives)
    frontier = list(closure)
    while frontier:
        name = frontier.pop()
        for dep in (deps_by_name.get(name) or ()):
            if dep in archives and dep not in closure:
                closure.add(dep)
                frontier.append(dep)

    def ready_key(n):
        if n in closure:
            return (0, ess_rank.get(n, len(ess_rank)), n)
        return (1, 0, n)

    ordered_names, cycle_groups = topological_order(
        archives.keys(), deps_by_name, ready_sort_key=ready_key)
    for group in cycle_groups:
        LOG.warning("_order_install_set: dependency CYCLE among %r — group "
                    "appended after the acyclic prefix; the package graph "
                    "needs fixing", group)

    lates = [n for n in INSTALL_ORDER_LATE if n in archives]
    if lates:
        late_set = set(lates)
        for name in ordered_names:
            if name in late_set:
                continue
            blocked = late_set.intersection(deps_by_name.get(name) or ())
            if blocked:
                LOG.warning("_order_install_set: %r runtime-depends on "
                            "late-forced %r — it will install BEFORE its "
                            "dependency by the INSTALL_ORDER_LATE contract; "
                            "review that contract if this is load-bearing",
                            name, sorted(blocked))
        ordered_names = [n for n in ordered_names if n not in late_set]
        ordered_names.extend(lates)

    return [(n, archives[n][0], archives[n][1]) for n in ordered_names]


def compute_install_set_gap(groups, archive_dir, package_dir,
                            detected_vendors=None):
    """Return the sorted [(name, version), ...] of archives that are present on
    the media AND belong to a SELECTED tier, yet do NOT make it into the
    resolved install set for any reason OTHER than the hardware gate.

    A non-empty result is a silent-loss bug — a declared install-set package
    that would not install (the class that kept llama-cpp's engine off every
    early build and dropped websockets at G3-10). The preflight raises on it
    BEFORE any destructive write, so the operator sees a loud, named failure
    instead of a silently-incomplete system.

    Hardware-gated omissions (e.g. nvidia on non-NVIDIA HW) are LEGITIMATE and
    excluded — they are an intentional, logged policy decision, not a loss.
    """
    if not package_dir:
        return []
    tiers = set()
    for group_name in groups:
        group = GROUPS.get(group_name)
        if group:
            tiers.update(group["tiers"])
    if not tiers:
        return []

    archives = get_archives(archive_dir, package_dir)
    tier_packages, gate_by_name, eula_by_name, _ = \
        _discover_tier_membership(Path(package_dir), tiers)

    # Expected: every staged archive whose name maps to a selected tier.
    expected = {name for name in archives if name in tier_packages}

    # Actual: the names the resolver will actually install.
    actual = {n for (n, _v, _p) in get_group_packages(
        groups, archive_dir, package_dir, detected_vendors)}

    # Legitimate hardware-gate drops are not losses.
    if detected_vendors is None:
        detected_vendors = detect_display_pci_vendors()
    gated = {name for name in expected
             if gate_by_name.get(name)
             and gate_by_name[name] not in detected_vendors}

    # PI-Z6: EULA-gated omissions are likewise an intentional, logged
    # policy decision (interactive-only installs), not a silent loss.
    eula_omitted = {name for name in expected if eula_by_name.get(name)}

    missing = expected - actual - gated - eula_omitted
    return sorted((name, archives[name][0]) for name in missing)


def reconcile_checksums(target, installed_names=None, progress=None, batch=None):
    """PKM-E: re-record installed file checksums from the live target filesystem
    after post-install hooks + signing have run, so `pkm verify` validates the
    true installed state (the MOK-signed kernel/UKI + hook-edited files) instead
    of false-flagging legitimate post-install mutations. Opens the target pkm.db
    the same way install_packages does. Returns the number of file rows updated
    (0 if the db is absent). Caller treats failure as non-fatal.

    installed_names: the resolved install-set names, as returned by
        install_packages. The reconcile is SCOPED to the union of those
        packages' owned file paths. This matters: an unscoped reconcile
        re-records every non-config file row on the target from disk, which
        re-blesses whatever is there as the recorded truth — and it runs
        immediately after the recipe post_install hooks have been sourced in a
        chroot of that target, so anything a hook wrote over another package's
        file is written in as that file's correct content. The scoped form
        covers exactly the same legitimate cases (signing and hook mutations
        both land on installed packages' own files) while leaving anything
        outside the install set to be judged by `pkm verify` on its merits.
        PackageDB.reconcile_checksums_from_live documents the same distinction
        and pkm's own installer already passes the scoped form.

        None keeps the whole-tree behaviour for callers that genuinely hold a
        known-good tree (fresh image assembly, tests); it is not what the
        installer passes.

    progress: optional callable(done, total). The check reads every file it
        covers — under half a minute on a fast disk, minutes on a slow one —
        so the installer shows a count while it runs. When it is given with
        installed_names, each distinct path is checked once, in batches of
        `batch` paths (default: about 1 % of the total, at least 2,000):
        progress(0, total) before the first batch, progress(done, total) after
        each, ending at (total, total). Every owning row of every path is
        updated exactly as by the single call, and the database is committed
        once, after the last batch."""
    db_path = Path(target) / "var" / "lib" / "igos" / "pkm.db"
    if not db_path.exists():
        return 0
    with PackageDB(str(db_path), root=target) as db:
        if installed_names is None:
            return db.reconcile_checksums_from_live()
        paths = []
        for name in installed_names:
            paths.extend(f["path"] for f in db.get_files(name)
                         if not f["is_dir"])
        if not paths:
            return 0
        if progress is None:
            return db.reconcile_checksums_from_live(paths=paths)
        unique = list(dict.fromkeys(paths))
        total = len(unique)
        step = batch or max(2000, -(-total // 100))
        progress(0, total)
        updated = 0
        for start in range(0, total, step):
            end = min(start + step, total)
            updated += db.reconcile_checksums_from_live(
                paths=unique[start:end], commit=(end == total))
            progress(end, total)
        return updated


def install_packages(target, archive_dir, groups, package_dir=None,
                     progress_callback=None):
    """Install packages to a target root filesystem.

    Args:
        target: target root path (e.g., /mnt/target)
        archive_dir: path to .igos.tar.gz archives
        groups: list of group names to install
        package_dir: path to packages/ for tier mapping
        progress_callback: fn(current, total, name) called per package

    Returns:
        (success_count, fail_count, failed_packages, installed_names)
        installed_names holds ONLY the names whose install() returned ok,
        in queue order, so the caller runs post-install hooks and the
        checksum reconcile for packages that are actually on the target. The
        full queue is still what every install() call receives for the
        supersede-order check; it is not what is returned (R001.3 row 27
        item 5: the whole queue was returned, and hooks ran for packages
        whose install had failed).
    """
    packages = get_group_packages(groups, archive_dir, package_dir)
    total = len(packages)

    if total == 0:
        return 0, 0, [], []

    # Create pkm database on the target. Context-manager use guarantees
    # close() runs even if an installer.install() call raises mid-loop —
    # otherwise an exception leaks the SQLite handle (FD + WAL state).
    db_path = Path(target) / "var" / "lib" / "igos" / "pkm.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)

    success = 0
    failed = []
    installed = []

    trace.trace_event("packages_install_begin",
                      target=str(target), archive_dir=str(archive_dir),
                      groups=list(groups), total_packages=total)

    with PackageDB(str(db_path), root=target) as db:
        installer = PackageInstaller(db, root=target)
        # pkm's own reporter, on this process's streams. A package that ships
        # a post-install script is installed between two walks of the target
        # (pkm/hookrecord.py); the reporter is what says what is walked and
        # shows each walk's count while it runs. Without one the walks printed
        # nothing, so the text installer's screen, and the backend's journal
        # that the graphical installer's live log pane follows, stood still
        # for as long as both walks took. The returned message is the same
        # with or without it, so the per-package trace below is unchanged.
        reporter = Reporter(level=NORMAL)

        # Build the install queue once so the per-package install() call can
        # enforce the supersede install-order invariant: a successor declaring
        # supersedes:[predecessor] must install AFTER its predecessor when both
        # are in the queue. Without this, ad-hoc ordering could let a successor
        # install first as a standard package, then the predecessor overwrites
        # the same paths, leaving pkm with a manifest inversion the user cannot
        # see. See pkm/installer.py install() and the Phase 4 RFC §4 design.
        queue_names = [pkg[0] for pkg in packages]

        for i, (name, version, archive_path) in enumerate(packages, 1):
            if progress_callback:
                progress_callback(i, total, name)

            t0 = time.monotonic()
            ok, msg = installer.install(
                name, archive_path=str(archive_path), queue=queue_names,
                reporter=reporter,
            )
            duration_ms = int((time.monotonic() - t0) * 1000)
            # Off a terminal this process's stdout is block-buffered (the
            # backend's is its journal), and a package without a post-install
            # script draws no walk line to flush it: its lines are handed over
            # here, before the next package starts, not when a buffer fills.
            reporter.stream.flush()
            reporter.err_stream.flush()
            trace.trace_event(
                "package_install",
                phase="packages",
                index=i, total=total,
                name=name, version=version,
                archive=str(archive_path),
                ok=ok, message=msg,
                duration_ms=duration_ms,
            )
            if ok:
                success += 1
                installed.append(name)
            else:
                failed.append((name, msg))

    # WHAT THE HOOKS SAID TWICE, SAID ONCE HERE. The per-package messages
    # above show a hook's NOTE output the first time and fold it afterwards;
    # this is where the install states what it folded, so a reader of the log
    # sees a count instead of silence. It goes into the trace as structured
    # fields as well as into the log line, and the unfiltered stderr of every
    # one of those hook runs is already in this same trace.
    note_fold_summary = installer.note_fold_summary()
    folded = installer.note_fold.folded()
    trace.trace_event("packages_note_fold",
                      phase="packages",
                      folded_line_count=installer.note_fold.folded_line_count(),
                      folded_blocks=[
                          {"hook": f.hook_id, "lines": f.lines,
                           "operations": f.count, "packages": f.packages}
                          for f in folded
                      ])
    if note_fold_summary:
        for line in note_fold_summary.splitlines():
            LOG.info("%s", line.strip())

    trace.trace_event("packages_install_end",
                      success_count=success, fail_count=len(failed),
                      failed=[name for name, _ in failed],
                      installed=list(installed))

    return success, len(failed), failed, installed
