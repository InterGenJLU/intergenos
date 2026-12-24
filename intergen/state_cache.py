# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""InterGen system state cache — proactive polling for instant responses.

Runs background threads that periodically execute system commands and
cache the results. When the user asks "how much disk space?", the
answer comes from cache (0ms) instead of live execution (50-200ms+).

Cache freshness:
  - Static tier (5 min): hostname, kernel, OS, CPU, GPU, packages
  - Dynamic tier (30s):  disk, memory, uptime, load, services
  - Never cached:        processes, connections, logs, file contents

The user gets data that's at most 30-60 seconds old. For system
monitoring queries, this is perfectly acceptable — they're asking
a question, not watching a real-time dashboard.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)

_STATIC_INTERVAL = 300    # 5 minutes
_DYNAMIC_INTERVAL = 30    # 30 seconds
# Floor between on-demand dynamic re-polls (refresh_dynamic). A burst of health
# asks must cost ONE scan, not one per ask.
_REFRESH_MIN_INTERVAL = 5.0


@dataclass
class CachedValue:
    value: str
    timestamp: float
    command: str
    stale_after: float


# Commands to cache, grouped by refresh interval.
#
# Each command is an argv PIPELINE: a list of argv STAGES executed shell=False,
# each stage's stdout piped to the next (a single-stage pipeline is a plain argv
# command). Dropping shell=True here (M8-1 leg 0) kills the classifier-vs-shell
# parse-divergence class at the executor: these strings are code-owned, static,
# and select by KEY only (no query/user interpolation), but the executor must
# not speak shell for ANY caller — so even a hypothetical future interpolation
# cannot pass a shell construct to a shell that no longer runs. The five
# pipelines that were shell pipes (`lscpu | head -20`, `lspci | grep -i vga`,
# `systemctl … | head -30`, `systemctl --failed … | head -8`,
# `ps … | head -5`) become explicit argv stages — same captured OUTPUT (see
# _run_pipeline for the SIGPIPE-vs-run-to-completion note).
_STATIC_COMMANDS: dict[str, list[list[str]]] = {
    "hostname": [["hostname"]],
    "kernel": [["uname", "-r"]],
    "os_release": [["cat", "/etc/os-release"]],
    "cpu_info": [["lscpu"], ["head", "-20"]],
    # gpu_info is NOT here: a display adapter's identity cannot change while
    # the machine runs, so a 300-second poll could only ever return the answer
    # it already had, and `lspci` reads PCI configuration space to get it. It
    # is read ONCE, from sysfs, by read_display_adapters() below.
    "block_devices": [["lsblk"]],
    # usb_devices ("lsusb") DROPPED: libusb opens the socket described below before
    # it lists anything, so in the daemon every poll failed; and a list of devices
    # is many lines, which this cache never serves. A question about them is read
    # when it is asked, from the kernel's own list (readings/usb.py).
    # network_interfaces ("ip -brief addr show") DROPPED: `ip` opens an
    # AF_NETLINK socket to talk to the kernel, which the daemon's hardened unit
    # denies via RestrictAddressFamilies (F-038). Each poll cycle the `ip` child
    # took SIGSYS and coredumped — the cascade seen at install #29. We do NOT
    # re-add AF_NETLINK (ratified F-038). A netlink-free interface diagnostic
    # (e.g. reading /sys/class/net) is a possible future grounding source.
}

_DYNAMIC_COMMANDS: dict[str, list[list[str]]] = {
    "disk_usage": [["df", "-h"]],
    "memory_usage": [["free", "-h"]],
    "uptime": [["uptime"]],
    "load_average": [["cat", "/proc/loadavg"]],
    "service_list": [
        ["systemctl", "list-units", "--type=service", "--state=running",
         "--no-pager", "--no-legend"],
        ["head", "-30"],
    ],
    # System Map facts (Goal-2 grounded retrieval).
    # All read-only literals selecting by KEY only (no query interpolation),
    # under the same load-guard + 5s timeout + in-memory invariant as above.
    # These are MULTI-LINE by nature, so lookup_for_query() never serves them
    # via the 0ms single-line template path — they flow through grounded LLM
    # synthesis (get_system_map_data + the router's system_map route), where the
    # model reads true data instead of fabricating it.
    # Kept SMALL on purpose: the grounded data is prefilled into the synthesis
    # prompt, and the A12 prefills at ~16 tok/s — a large blob (e.g. journalctl
    # -n20) wedges the single-slot model. -n5 / head -5 keeps the system-map
    # turn near the ~10s conversational floor instead of minutes.
    "failed_services": [
        ["systemctl", "--failed", "--no-legend", "--no-pager"],
        ["head", "-8"],
    ],
    # As JSON, for one message can span hundreds of lines and no other form says where it
    # ends (_a_line_a_message); --all, for without it a long message is left out as null.
    "recent_errors": [["journalctl", "-p", "err", "-n", "5", "--no-pager", "-o", "json",
                       "--output-fields=MESSAGE", "--all"]],
    "top_processes": [
        ["ps", "-eo", "pcpu,pmem,comm", "--sort=-pcpu", "--no-headers"],
        ["head", "-5"],
    ],
}


_COLOUR_RE = re.compile(r"\x1b\[[0-9;]*m")
_MESSAGE_LETTERS = 300


def _a_line_a_message(entries: str) -> str:
    """The journal's JSON entries as text: of each message its first line that says something.

    A core dump's message holds every module of the program and the stack of every thread.
    Two of them were 33,000 letters: the 35B phrased none of the answers it was handed
    those for, and the person got them raw (2026-12-22). The first line says what happened.
    """
    def text(field) -> str:
        # journalctl writes a text with control bytes as the list of its bytes, and a
        # field an entry holds twice as the list of its values.
        if isinstance(field, list):
            if all(isinstance(part, int) for part in field):
                return bytes(field).decode("utf-8", errors="replace")
            return text(field[0])
        return field or ""

    lines = []
    for entry in entries.splitlines():
        said = _COLOUR_RE.sub("", text(json.loads(entry).get("MESSAGE"))).splitlines()
        lines += [line.strip()[:_MESSAGE_LETTERS] for line in said if line.strip()][:1]
    return "\n".join(lines)


#: The readings whose command prints something else than what is kept, each with its reader.
_KEPT_AS = {"recent_errors": _a_line_a_message}


# A live-state HEALTH/FAILURE ask — the class whose answer must be fresh or
# carry its age. Identity/inventory asks (hostname, hardware model) are NOT here:
# those are ratified as cache-served, and a five-minute-old hostname is still the
# hostname.
_HEALTH_QUERY_MARKERS = (
    "fail", "wrong", "broken", "issue", "problem", "error", "crash",
    "everything ok", "everything okay", "everything alright", "health",
    "status", "down", "degraded", "slow",
)


def polls_for(query: str) -> bool:
    """Whether the system map reads the machine anew for ``query``: a health question."""
    lower = query.lower()
    return any(k in lower for k in _HEALTH_QUERY_MARKERS)


def _humanize_age(age: float) -> str:
    """A short, honest age phrase for a data block ('2 minutes ago')."""
    if age < 90:
        return f"{int(age)} seconds ago"
    if age < 5400:
        return f"{int(round(age / 60))} minutes ago"
    return f"{age / 3600:.1f} hours ago"


def _pipeline_display(pipeline: list[list[str]]) -> str:
    """Human-readable ' | '-joined form of an argv pipeline (metadata/logging)."""
    return " | ".join(" ".join(stage) for stage in pipeline)


# Query keyword → cache key. Module-level so both lookup_for_query() (which
# returns the cached VALUE) and matches_state_keyword() (which reports only that
# a query TARGETS system state, cold cache or not) read one source of truth.
_QUERY_TO_CACHE = {
    "hostname": ["hostname", "host name", "machine name", "box called"],
    "kernel": ["kernel", "uname"],
    "os_release": ["os version", "operating system", "os release", "what os"],
    "cpu_info": ["cpu", "processor", "lscpu"],
    "gpu_info": ["gpu", "graphics", "vga", "video card"],
    "disk_usage": ["disk", "storage", "space", "df", "full"],
    "memory_usage": ["memory", "ram", "free"],
    "uptime": ["uptime", "how long"],
    "load_average": ["load", "load average"],
    "block_devices": ["block device", "lsblk", "drives", "partitions"],
    # No value is held for it: the word still says that a clause asks about this
    # machine (matches_state_keyword).
    "usb_devices": ["usb"],
    # network_interfaces mapping removed with its poll (see _STATIC_COMMANDS):
    # the `ip` netlink poll was dropped under F-038, so there is no grounded
    # data to serve these queries; mapping them to a missing key would only
    # return None. Restore alongside a netlink-free interface source.
    "service_list": ["services", "running services", "systemctl"],
}

# Some aliases are ordinary words in unrelated questions. A whole word keeps
# ram/df/load out of program/PDF/download; these remaining aliases also need
# the machine subject that gives the word its reading. A bare command or
# subject remains a terse request.
_KEYWORD_SUBJECTS = {
    "how long": re.compile(
        r"\b(?:uptime|boot(?:ed)?|reboot(?:ed)?)\b"
        r"|\b(?:it|this|(?:this|the|my)\s+(?:machine|computer|system|box|pc|laptop))"
        r"\s+(?:has\s+)?been\s+(?:up|on|running)\b", re.I),
    "free": re.compile(r"^free(?:\s+--?[\w=-]+)*\s*[?.!]*$"
                       r"|\b(?:memory|ram)\b", re.I),
    "full": re.compile(r"\b(?:disk|storage|drive|partition|filesystem|ssd|nvme|hdd)\b", re.I),
    "df": re.compile(r"^df(?:\s+--?[\w=-]+)*\s*[?.!]*$"
                     r"|\b(?:show|check|display|read)\b[^?.!]*\bdf\s+output\b", re.I),
    "load": re.compile(r"^load\s*[?.!]*$|\bload\s+average\b"
                       r"|\b(?:my|system|cpu|current|processor)\s+load\b", re.I),
    "space": re.compile(
        r"^space\s*[?.!]*$|\b(?:disk|storage|drive|partition|filesystem|ssd|nvme|hdd)\b"
        r"|\b(?:free|used|available|remaining)\s+space\b"
        r"|\bspace\s+(?:left|remaining|available|usage)\b"
        r"|\bhow\s+much\s+space\s+(?:do\s+i\s+have|is\s+left)\b", re.I),
}


def _query_cache_keys(query: str):
    """The cache subjects named by this query, in lookup precedence order."""
    text = query.strip().lower()
    for key, keywords in _QUERY_TO_CACHE.items():
        for word in keywords:
            if not re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text):
                continue
            subject = _KEYWORD_SUBJECTS.get(word)
            if subject is None or subject.search(text):
                yield key
                break


# ── Display-adapter identity, read WITHOUT a configuration-space access ──────
#
# The static tier used to re-run `lspci | grep -i vga` every 300 seconds for
# the GPU's identity. Two things are wrong with that. The identity of a fixed
# adapter cannot change while the machine is running, so the poll can only ever
# return the answer it already has; and `lspci` reads PCI CONFIGURATION SPACE,
# which on a machine where the kernel does not serve the header from its own
# cache resumes a runtime-suspended device. (Measured on intergenos-192-r001-2,
# kernel 6.18.10-igos-21, 2026-09-16: an unprivileged read there does NOT
# resume the four suspended devices — their runtime_active_time did not move.
# That is one machine's behaviour under one kernel and one privilege posture,
# and it is not something to build on.)
#
# These attributes are kernel-side values in sysfs. Reading them touches no
# device. The vendor and device NAMES come from the same pci.ids database
# lspci itself uses, read as an ordinary file; when it is absent the numeric
# identifiers are reported, which is true and useful, rather than a name being
# guessed.
_PCI_DEVICES_DIR = "/sys/bus/pci/devices"
_PCI_IDS_PATHS = ("/usr/share/hwdata/pci.ids", "/usr/share/misc/pci.ids")
# PCI base class 0x03 is a display controller; the sub-class names are the ones
# the specification gives and the ones lspci prints.
_DISPLAY_SUBCLASS = {
    0x00: "VGA compatible controller",
    0x01: "XGA compatible controller",
    0x02: "3D controller",
    0x80: "Display controller",
}


def _read_attr(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _pci_names(vendor: str, device: str) -> tuple[str, str]:
    """(vendor name, device name) from the pci.ids database, or ("", "").

    Reads the same file lspci reads, as a file. A database that is absent or
    unreadable yields empty names and the caller reports the numbers.
    """
    for path in _PCI_IDS_PATHS:
        try:
            fh = open(path, "r", encoding="utf-8", errors="replace")
        except OSError:
            continue
        vendor_name = device_name = ""
        with fh:
            in_vendor = False
            for line in fh:
                if not line.strip() or line.startswith("#"):
                    continue
                if not line.startswith("\t"):
                    if in_vendor:
                        break          # past our vendor's block
                    if line[:4].lower() == vendor:
                        in_vendor = True
                        vendor_name = line[4:].strip()
                    continue
                if in_vendor and not line.startswith("\t\t"):
                    if line[1:5].lower() == device:
                        device_name = line[5:].strip()
                        break
        return vendor_name, device_name
    return "", ""


def _slot_sort_key(slot: str) -> tuple:
    """Order a sysfs slot name the way lspci orders its listing.

    lspci sorts by domain, then bus, then device, then function, comparing
    them as NUMBERS (lspci.c compare_them). Sorting the sysfs names as text
    gives the same order for every domain that fits in four hex digits,
    because sysfs zero-pads to four — but not above that: as text "10000:…"
    sorts before "9999:…", as a number it comes after. Returning the numbers
    removes the question rather than leaving it to the widths.

    A name that does not parse sorts after every name that does, on its own
    text, so an unexpected entry is never silently reordered into the middle
    of the listing.
    """
    try:
        domain, bus, devfunc = slot.split(":")
        dev, func = devfunc.split(".")
        return (0, int(domain, 16), int(bus, 16), int(dev, 16), int(func, 16), "")
    except ValueError:
        return (1, 0, 0, 0, 0, slot)


def _listing_shows_domains(slots: list[str]) -> bool:
    """True when `lspci` prints the PCI domain on EVERY line of this machine.

    lspci decides this once for the whole listing, not per device. In
    pciutils 3.14.0 (the release this tree pins, sha256 e31c7972…) scan_device()
    sets its `opt_domains` flag as soon as it meets any device whose domain is
    not zero, and show_slot_name() then prints `%04x:` for every device it
    shows. Two consequences that an earlier reading of this code missed: the
    flag is set by devices that are NOT display adapters, and it is set before
    lspci's own slot filter runs, so a device that never reaches the output
    still turns the domain on for the lines that do.

    Measured 2026-09-18 on a laptop whose four Thunderbolt devices sit in
    domain 0x10000: `lspci | grep -i vga` there prints
    "0000:01:00.0 VGA compatible controller: …" — a zero domain, printed,
    because a different device's domain is not zero.

    Slots are sysfs names ("0000:01:00.0"), so the domain is the field before
    the first colon. A name that does not parse is skipped rather than being
    read as a nonzero domain.
    """
    for slot in slots:
        domain, sep, _ = slot.partition(":")
        if not sep:
            continue
        try:
            if int(domain, 16):
                return True
        except ValueError:
            continue
    return False


def read_display_adapters() -> str:
    """One line per display adapter, in the shape the old poll produced.

    Format: "00:02.0 VGA compatible controller: Intel Corporation Iris Plus
    Graphics G1 (Ice Lake) (rev 07)" — the same sentence `lspci | grep -i vga`
    produced, so every reader of this cache key is unaffected. Built from sysfs
    identity attributes and the pci.ids file; no configuration space is read and
    no subprocess is run. Returns "" when nothing can be read, which the caller
    treats exactly as it treats an empty command result.

    Whether the slot carries its domain follows the whole machine's device
    list, exactly as lspci decides it — see :func:`_listing_shows_domains`.
    """
    lines = []
    try:
        slots = sorted(os.listdir(_PCI_DEVICES_DIR), key=_slot_sort_key)
    except OSError:
        return ""
    show_domains = _listing_shows_domains(slots)
    for slot in slots:
        base = os.path.join(_PCI_DEVICES_DIR, slot)
        klass = _read_attr(os.path.join(base, "class"))
        if not klass.startswith("0x03"):
            continue
        try:
            subclass = int(klass[4:6], 16)
        except ValueError:
            continue
        vendor = _read_attr(os.path.join(base, "vendor")).lower().removeprefix("0x")
        device = _read_attr(os.path.join(base, "device")).lower().removeprefix("0x")
        revision = _read_attr(os.path.join(base, "revision")).lower().removeprefix("0x")
        vendor_name, device_name = _pci_names(vendor, device)
        described = (f"{vendor_name} {device_name}".strip()
                     if (vendor_name or device_name) else f"{vendor}:{device}")
        # The slot as lspci prints it: the domain is dropped only when no
        # device on this machine has a domain, which is the condition lspci
        # itself applies to the whole listing.
        short = slot
        if not show_domains and slot.startswith("0000:"):
            short = slot[5:]
        rev = f" (rev {revision})" if revision and revision != "00" else ""
        lines.append(f"{short} "
                     f"{_DISPLAY_SUBCLASS.get(subclass, 'Display controller')}: "
                     f"{described}{rev}")
    return "\n".join(lines)


# Values that are an IDENTITY, not a state: read once, never on a timer. Each
# maps its cache key to the reader that produces it.
_IDENTITY_READERS = {"gpu_info": read_display_adapters}


class StateCache:
    """Background system state cache with tiered refresh intervals."""

    def __init__(self):
        self._cache: dict[str, CachedValue] = {}
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._static_thread: threading.Thread | None = None
        self._dynamic_thread: threading.Thread | None = None
        # On-demand refresh rate limiter (refresh_dynamic). Separate from
        # _lock, which guards the cache dict itself and must never be held
        # across a subprocess poll.
        self._refresh_lock = threading.Lock()
        self._last_refresh = float("-inf")
        # Load-guard pause bookkeeping (see _poll_all). None = polling running.
        self._poll_paused_since: float | None = None
        self._poll_paused_load: tuple[float, int] | None = None

    def start(self) -> None:
        """Start background polling threads."""
        self._stop_event.clear()

        # Initial population (blocking — fills cache before daemon reports ready)
        self._poll_identities()
        self._poll_all(_STATIC_COMMANDS, _STATIC_INTERVAL)
        self._poll_all(_DYNAMIC_COMMANDS, _DYNAMIC_INTERVAL)
        logger.info("State cache populated: %d entries", len(self._cache))

        # Background threads for ongoing refresh
        self._static_thread = threading.Thread(
            target=self._poll_loop,
            args=(_STATIC_COMMANDS, _STATIC_INTERVAL),
            daemon=True, name="intergen-cache-static",
        )
        self._dynamic_thread = threading.Thread(
            target=self._poll_loop,
            args=(_DYNAMIC_COMMANDS, _DYNAMIC_INTERVAL),
            daemon=True, name="intergen-cache-dynamic",
        )
        self._static_thread.start()
        self._dynamic_thread.start()
        logger.info("State cache threads started (static=%ds, dynamic=%ds)",
                     _STATIC_INTERVAL, _DYNAMIC_INTERVAL)

    def _poll_identities(self) -> None:
        """Read each IDENTITY value once and cache it forever.

        An identity is not a state: it is read at start and never on a timer,
        because a timer on a constant is work that can only return the answer
        already held. `stale_after` is set past any session so nothing treats
        the value as expired and quietly re-reads it. A reader that returns
        nothing writes nothing — the key stays absent, which every consumer
        already handles as "not cached".
        """
        for key, reader in _IDENTITY_READERS.items():
            with self._lock:
                if key in self._cache:
                    continue
            try:
                value = reader()
            except Exception:  # noqa: BLE001 — an identity read never takes the daemon down
                logger.exception("identity read failed for %s", key)
                continue
            if not value:
                logger.warning("identity read for %s returned nothing; the key "
                               "stays absent rather than holding an empty value",
                               key)
                continue
            with self._lock:
                self._cache[key] = CachedValue(
                    value=value, timestamp=time.monotonic(),
                    command=f"{reader.__name__}() — sysfs identity read",
                    stale_after=float("inf"))
            logger.info("identity %s read once from sysfs", key)

    def stop(self) -> None:
        """Stop background polling."""
        self._stop_event.set()
        logger.info("State cache stopped")

    def get(self, key: str) -> str | None:
        """Get a cached value by key. Returns None if not cached."""
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            return entry.value

    def get_if_fresh(self, key: str) -> str | None:
        """Get cached value only if within its freshness window."""
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            age = time.monotonic() - entry.timestamp
            if age > entry.stale_after * 2:
                return None
            return entry.value

    def get_age(self, key: str) -> float | None:
        """Get the age in seconds of a cached value."""
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            return time.monotonic() - entry.timestamp

    def poll_pause_notice(self) -> str | None:
        """A line stating that background polling is PAUSED, or None when it is
        running. Surfaced into a health answer so a reading that stopped
        advancing says why."""
        with self._lock:
            since = self._poll_paused_since
            load = self._poll_paused_load
        if since is None:
            return None
        paused_for = time.monotonic() - since
        detail = (f" (load {load[0]:.1f} across {load[1]} cores)" if load else "")
        return ("NOTE — background state polling is PAUSED because the system is "
                f"under sustained load{detail}; it has been paused for "
                f"{_humanize_age(paused_for)[:-4].strip()}. The readings below "
                "have not advanced since then — say so rather than presenting "
                "them as a live check.")

    def get_dated(self, key: str) -> tuple[str | None, float | None, bool]:
        """(value, age_seconds, is_fresh) for one key — the freshness-aware read.

        `get()` is age-blind, so a caller that renders a health verdict from it
        states a PAST condition in the present tense with nothing to reveal that
        it did. This returns the age alongside the value so the caller can either
        refresh or say how old the data is. `is_fresh` uses the same window as
        get_if_fresh (stale_after * 2), so the two never disagree.
        """
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None, None, False
            age = time.monotonic() - entry.timestamp
            return entry.value, age, age <= entry.stale_after * 2

    def refresh_dynamic(self, *, min_interval: float = _REFRESH_MIN_INTERVAL
                        ) -> bool:
        """Re-poll the dynamic tier NOW, at most once per `min_interval`.

        The freshness contract for a live-state health ask is "fresh data, or
        say how old it is". This is the fresh-data half. Rate-limited and
        serialised so a burst of health asks produces ONE scan, not one per ask
        (no dispatch storm); a caller that loses the race proceeds with whatever
        the winner just wrote. Returns True if this call performed the poll.
        """
        now = time.monotonic()
        with self._refresh_lock:
            if now - self._last_refresh < min_interval:
                return False
            self._last_refresh = now
        self._poll_all(_DYNAMIC_COMMANDS, _DYNAMIC_INTERVAL)
        return True

    def get_all(self) -> dict[str, str]:
        """Get all cached values as a dict."""
        with self._lock:
            return {k: v.value for k, v in self._cache.items()}

    def lookup_for_query(self, query: str) -> str | None:
        """Try to answer a query from cache based on keywords.

        Returns cached output if the query matches a cached key,
        or None if no cache hit (caller should execute live).
        """
        for cache_key in _query_cache_keys(query):
            value = self.get(cache_key)
            if value is not None:
                return value

        return None

    @staticmethod
    def matches_state_keyword(query: str) -> bool:
        """True if the query TARGETS cached single-value system state — by
        keyword, independent of whether a value is currently cached.

        lookup_for_query() answers a query but returns None on a cold cache, so
        it cannot tell "not a system query" apart from "system query, value not
        polled yet." The compound handoff needs the former distinction: a clause
        like "what's my hostname" must count as fast-path-answerable even when the
        hostname poll has not run, or a mixed compound would be misread as pure
        knowledge and its system clause handed to an unground-able model turn."""
        return next(_query_cache_keys(query), None) is not None

    def _dated_block(self, key: str, label: str, empty_text: str) -> str:
        """One grounded block, carrying its age whenever the data is stale.

        A fresh value reads in the present tense, exactly as before. A STALE
        value is still shown — dropping it would answer a health question with
        less information than we hold — but it is labelled with how old it is,
        so the synthesis model cannot state a past condition as the current one
        and the user can see what they are being told. A key that was never
        populated says so rather than being rendered as a clean bill of health.
        """
        value, age, fresh = self.get_dated(key)
        if value is None:
            return f"{label}\n(no reading available yet — do not treat this as a clean result)"
        body = value if value else empty_text
        if fresh:
            return f"{label}\n{body}"
        return (f"{label} [STALE — this reading is from {_humanize_age(age)}; "
                f"say so rather than presenting it as the current state]\n{body}")

    def get_system_map_data(self, query: str) -> str | None:
        """Assemble grounded system-state data for a 'system map' query.

        Selects the relevant multi-line facts (failed services, recent errors,
        top processes — plus disk/memory/load for a broad health question) by
        keyword and returns them as labelled blocks of TRUE current data, or
        None if nothing relevant is cached. The caller feeds this to a
        constrained LLM synthesis prompt; the model phrases it for the user and
        is instructed never to add facts not present here (no fabrication).

        Goal-2 grounded retrieval. Read-only: query only selects
        which cached blocks to return — never interpolated into a command.
        """
        # Cold-cache guard (review finding): _poll_all only stores non-empty output,
        # so a MISSING failed_services/service_list is indistinguishable from a
        # genuinely-healthy one. Rendering "(none — healthy)" off a cold or
        # load-guard-skipped cache would assert health we cannot prove
        # (Commandment 4 — fail visibly, not fabricate). load_average is an
        # always-non-empty dynamic fact: if it is fresh the dynamic poll ran, so
        # an empty failed_services is TRUE; if it is absent/stale, return None and
        # let the caller's no-fabricate fallback say "I can't tell yet".
        if self.get_if_fresh("load_average") is None:
            return None

        lower = query.lower()

        # FRESHNESS CONTRACT for a live-state health/failure ask (ratified
        # 2026-07-25): a stale verdict presented as CURRENT is the defect. So a
        # health ask first tries to make the data fresh (one rate-limited scan
        # for the whole burst), and anything still stale afterwards is rendered
        # WITH ITS AGE by _dated_block below rather than in the present tense.
        # The load_average gate above stays: it is the cold-cache guard, and it
        # answers a different question (did the dynamic poll ever run) than the
        # per-key ages do.
        if polls_for(query):
            self.refresh_dynamic()

        want_failed = any(k in lower for k in (
            "fail", "wrong", "broken", "issue", "problem", "everything ok",
            "everything okay", "everything alright", "health", "status", "down",
        ))
        want_errors = any(k in lower for k in (
            "error", "crash", "log", "wrong", "fail", "broken",
        ))
        # "running" is intentionally NOT here — it routes to want_services
        # below (service membership), which is leaner than the top-procs dump.
        want_procs = any(k in lower for k in (
            "slow", "process", "cpu", "busy", "lag", "hog",
            "using", "consum", "eating", "memory", "load",
        ))
        # Service-status questions ("is sshd running", "what services are
        # running", "what's running") → feed the cached running-units list. The
        # service NAME is matched against the CACHED list by the synthesis model
        # — it is NEVER interpolated into a shell command (HG guardrail 1).
        want_services = any(k in lower for k in (
            "service", "services", "daemon", "daemons",
            "what's running", "whats running", "what is running",
        )) or (lower.split()[:1] in (["is"], ["are"], ["does"])
               and any(w in lower for w in (
                   "running", "active", "enabled", "started", "up")))

        # Broad health question ("is everything ok / how's the system / anything
        # wrong / system status") → a COMPACT health picture (failed units +
        # short error tail + load), NOT the full multi-fact dump — that blob's
        # prefill wedges the A12's single-slot model. Specific facets ("why
        # slow", "top processes") still pull procs/memory on demand.
        want_broad = any(k in lower for k in (
            "everything ok", "everything okay", "everything alright",
            "anything wrong", "system health", "system status",
            "how's the system", "hows the system", "how is the system",
            "how is my system", "is the system ok", "is my system ok",
        ))

        # No specific facet matched at all → treat as a broad health check.
        if not (want_failed or want_errors or want_procs or want_services
                or want_broad):
            want_broad = True

        blocks: list[str] = []
        if want_failed or want_broad:
            blocks.append(self._dated_block(
                "failed_services", "Failed systemd units (systemctl --failed):",
                "(none — all units are healthy)"))
        if want_errors or want_broad:
            # A journal message can span lines. Its blank lines go, because a blank
            # line is what ends a block here: a message carrying one and a copy of
            # a block's label would read as that block.
            blocks.append(re.sub(r"\n(?:[ \t\r]*\n)+", "\n", self._dated_block(
                "recent_errors", "Most recent system errors:",
                "(none recorded)")))
        if want_services:
            # Phrase honestly (guardrail 2): the list can be bounded, so a
            # service that is absent is "not among the running services I can
            # see", not a flat "not running".
            blocks.append(self._dated_block(
                "service_list",
                "Currently running services (a bounded list of visible "
                "running units):",
                "(none visible)"))
        if want_procs:
            v = self.get("top_processes")
            if v:
                blocks.append("Top processes by CPU (%CPU %MEM COMMAND):\n" + v)
            mem = self.get("memory_usage")
            if mem:
                blocks.append("Memory (free -h):\n" + mem)
        if want_procs or want_broad:
            load = self.get("load_average")
            if load:
                blocks.append("Load average (/proc/loadavg):\n" + load)

        if not blocks:
            return None
        # A paused polling cycle rides at the TOP of the grounded data, so the
        # synthesis model states it rather than answering as if it had just
        # looked.
        notice = self.poll_pause_notice()
        if notice:
            blocks.insert(0, notice)
        return "\n\n".join(blocks)

    @property
    def entry_count(self) -> int:
        with self._lock:
            return len(self._cache)

    # ── Internal ──

    @staticmethod
    def _run_pipeline(stages: list[list[str]], timeout: float) -> subprocess.CompletedProcess:
        """Execute an argv PIPELINE shell=False, stage by stage.

        Each stage is a full argv list; a stage's stdout is fed as the next
        stage's stdin. shell=False on every exec — the executor never speaks
        shell, so no command string (code-owned here, but the invariant is
        caller-agnostic) can carry a shell construct to a shell. Returns the
        final stage's CompletedProcess (its .stdout is the pipeline output), or
        the first stage that exited non-zero: a stage that failed ends the read.
        Reporting only the last stage's exit made `systemctl --failed` failing
        before `head -8` a successful empty read, printed as a clean bill of
        health; the caller treats a non-zero exit as a read that did not happen.

        Behaviour vs the prior `a | b` shell pipe: identical OUTPUT. The only
        internal difference is stage a runs to completion before stage b trims
        it, instead of a receiving SIGPIPE when b (e.g. `head`) closes early —
        for the bounded read-only commands polled here the captured stdout is
        the same bytes either way. First stage reads from DEVNULL (these
        commands ignore stdin); a per-stage timeout bounds each exec.
        """
        prev_stdout = None
        result: subprocess.CompletedProcess | None = None
        for i, argv in enumerate(stages):
            if i == 0:
                result = subprocess.run(
                    argv, stdin=subprocess.DEVNULL, capture_output=True,
                    text=True, timeout=timeout,
                )
            else:
                result = subprocess.run(
                    argv, input=prev_stdout, capture_output=True,
                    text=True, timeout=timeout,
                )
            if result.returncode != 0:
                return result
            prev_stdout = result.stdout
        return result

    def _poll_all(self, commands: dict[str, list[list[str]]],
                  stale_after: float) -> None:
        """Execute all command pipelines and update cache.

        CRITICAL: pollers must be invisible to system performance.
        - Each pipeline stage has a 5-second timeout
        - If system load is high (>80% of cores), skip this cycle
        - 100ms sleep between commands to prevent burst

        Commands run as argv PIPELINES via _run_pipeline (shell=False) — no
        shell, and no nice/ionice wrapping. The wrapping was cargo-culted
        boilerplate from a heavy-I/O pattern; for the sub-millisecond commands
        InterGen polls (hostname, uptime, etc.) it added quoting complexity, hid
        what was actually executing, and triggered SIGSYS under the F-038
        hardened seccomp filter (which correctly denies setpriority +
        ioprio_set per @resources). The load-guard above is the right
        invisibility primitive; wrapping every microsecond command in two
        priority-management binaries is not.
        """
        # Skip if system is under heavy load
        try:
            load_1min = os.getloadavg()[0]
            cpu_count = os.cpu_count() or 1
            if load_1min > cpu_count * 0.8:
                logger.debug("System load high (%.1f/%d), skipping cache poll",
                             load_1min, cpu_count)
                # RECORD THE PAUSE. Skipping is correct — the poller must stay
                # invisible under load — but a health answer served while the
                # cycle is paused was previously indistinguishable from one
                # served while it was running. The readings simply stopped
                # advancing and nothing said so. This lets the answer SAY that
                # polling is paused, instead of silently ageing out into a
                # decline (fails-safe stays; it just speaks).
                with self._lock:
                    self._poll_paused_since = self._poll_paused_since or time.monotonic()
                    self._poll_paused_load = (load_1min, cpu_count)
                return
            with self._lock:
                self._poll_paused_since = None
                self._poll_paused_load = None
        except (OSError, AttributeError):
            pass

        for key, pipeline in commands.items():
            if self._stop_event.is_set():
                break
            try:
                result = self._run_pipeline(pipeline, timeout=5)
                output = result.stdout.rstrip()
                # A SUCCESSFUL poll writes its result even when that result is
                # EMPTY. `if output:` skipped the write on empty stdout, which
                # made a cleared condition unrepresentable: `systemctl --failed`
                # prints nothing when nothing is failing, so a unit that failed
                # and was then FIXED left its failure text in the cache forever —
                # every later health answer reported the resolved failure as
                # current. Empty-on-success is a real observation (the true
                # negative); only a command that did not run — non-zero exit,
                # timeout, exception — leaves the previous value in place, and
                # that value then ages out through the freshness checks.
                if result.returncode == 0:
                    if key in _KEPT_AS:
                        output = _KEPT_AS[key](output)
                    with self._lock:
                        self._cache[key] = CachedValue(
                            value=output,
                            timestamp=time.monotonic(),
                            command=_pipeline_display(pipeline),
                            stale_after=stale_after,
                        )
                # Brief pause between commands — prevent burst
                time.sleep(0.1)
            except subprocess.TimeoutExpired:
                logger.debug("Cache command timed out: %s", _pipeline_display(pipeline))
            except Exception as e:
                logger.debug("Cache command failed (%s): %s",
                             _pipeline_display(pipeline), e)

    def _poll_loop(self, commands: dict[str, list[list[str]]],
                   interval: float) -> None:
        """Background polling loop."""
        while not self._stop_event.is_set():
            self._stop_event.wait(interval)
            if self._stop_event.is_set():
                break
            self._poll_all(commands, interval)
