# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""Llama server manager — subprocess lifecycle for llama-server.

Manages the llama-server process (from llama.cpp) that serves the local
LLM via an OpenAI-compatible HTTP API. Handles startup, health checks,
auto-restart on crash, and graceful shutdown.

Default endpoint: http://127.0.0.1:8080/v1/chat/completions
Health check:     http://127.0.0.1:8080/health
"""

from __future__ import annotations

import ctypes
import ctypes.util
import json
import logging
import os
import re
import select
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from intergen import engine_key, glass
from intergen.interfaces.hardware import LlamaManagerInterface
from intergen.interfaces.types import ServerHealth, StartFailure

log = logging.getLogger(__name__)

MAX_RESTART_ATTEMPTS = 3

# The start failures that are the ENGINE BINARY'S OWN, and so are worth
# retrying on a different engine rather than on the same one.
#
# Deliberately narrow. Only failures where the server never came up at all
# qualify, because those are the ones a different build could plausibly survive:
# an absent or unlaunchable binary, and a server that never became healthy —
# which is where a HIP build segfaulting at model load on an unsupported GPU
# architecture lands.
#
# Everything else is left out on purpose. MODEL_FILE_ABSENT and PORT_IN_USE are
# not the engine's doing and no other engine would fare better. The integrity
# failures mean a capability the signed manifest declared was not honoured,
# which reads as tamper and must stay conspicuous rather than being retried
# past. OFFLOAD_FAILED already has its own ratified answer — fall to the 2B
# floor loudly — and adding a second, different response to it here would make
# which one happens depend on call order.
_ENGINE_LEVEL_FAILURES = frozenset({
    StartFailure.BINARY_ABSENT,
    StartFailure.SPAWN_ERROR,
    StartFailure.UNHEALTHY,
})

# The shipped llama_server.gpu_layers default. It is a word rather than a number
# so the config reads as an intent ("use what this box has") instead of a magic
# constant the user is expected to decode.
AUTO_GPU_LAYERS = "auto"
# llama.cpp's "put every layer on the accelerator" value.
OFFLOAD_ALL_LAYERS = 999


def resolve_gpu_layers(value, tier_level: int | None = None, *,
                       plan=None) -> int:
    """The effective ``--n-gpu-layers`` for a configured value.

    The contract (decided 2026-07-31; fit clause decided 2026-08-24):

    * an explicit ``int`` is honoured VERBATIM — ``0`` pins the processor, any
      other number is used as written. The user's pin is the last word, on every
      machine;
    * anything else, including the shipped ``"auto"``, takes the offload plan
      the caller measured: whether the RESOLVED MODEL FITS THE DETECTED VIDEO
      MEMORY decides how many layers go on the card
      (:func:`intergen.gpu_offload.plan_offload`);
    * with no plan — a caller that has not measured anything — every layer is
      offloaded. Unknown is not the same as absent, and serving on the processor
      because nothing was measured is the silent failure this contract replaced.

    A string of digits is accepted as the integer it plainly is, so a value
    quoted in YAML behaves the way it reads.

    ``tier_level`` no longer decides anything and is kept only because callers
    pass it. Until 2026-08-24 a tier-1 machine resolved to 0 layers here, which
    meant a discrete card between the 3072 MB discreteness floor and the 7168 MB
    second-tier floor was detected, reported, and then never used. The tier
    chooses which model is served; the card's measured capacity decides how much
    of it is offloaded.
    """
    pinned = _explicit_layer_count(value)
    if pinned is not None:
        return pinned
    if plan is not None:
        return int(plan.layers)
    return OFFLOAD_ALL_LAYERS


def _explicit_layer_count(value) -> int | None:
    """The layer count ``value`` pins, or None when it asks for the plan.

    The one reading of the contract above: an ``int`` is a pin, a string of
    digits is the integer it plainly is, and anything else (the shipped
    ``"auto"``, a bool, which is an int subclass but not a layer count) asks
    for the measured plan.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _configured_layer_pin() -> int | None:
    """The layer count the configuration pins for the chat engine, or None
    when it asks for the measured plan — the same key and default the launch
    path resolves. An unreadable configuration is read as the shipped default,
    which is what the launch path itself would have resolved."""
    try:
        from intergen.config import Config
        value = Config().get("llama_server.gpu_layers", AUTO_GPU_LAYERS)
    except Exception as e:                            # noqa: BLE001
        log.warning("could not read llama_server.gpu_layers (%s); reading it "
                    "as the shipped default %r", e, AUTO_GPU_LAYERS)
        return None
    return _explicit_layer_count(value)

HEALTH_CHECK_TIMEOUT = 5      # seconds per health check request
# Seconds for each request of the lock check. A locked engine answers it before it does any
# work; the room is for a machine still busy with the load, which must not read as unlocked.
LOCK_CHECK_TIMEOUT = 30
# Tokens held back from an embedding input's budget for whatever the model adds
# around it (a beginning-of-sequence marker and the like). Small on purpose: it
# costs a few tokens of a long document and removes an off-by-a-token refusal.
EMBED_TOKEN_MARGIN = 8
# How long embed() will wait for a server that is up but not yet ready. Short on
# purpose: this runs on the request path, and a caller that cannot have an
# embedding right now degrades to keyword matching in milliseconds rather than
# holding a user's turn. The LONG wait for a model to load belongs to the code
# that starts the server (start() already waits out the model-load budget), not
# to every caller that asks for a vector.
EMBED_READY_GRACE_S = 2.0
# Texts per HTTP request to the embedding server.
#
# MEASURED, not chosen for tidiness. A seat machine's journal shows the wiki
# index asking for 32 passages of about 140 words in ONE request and the client
# giving up at its 30-second timeout — on every daemon start, with the whole
# index falling back to keyword matching afterwards. The failure is expensive on
# both sides: the client stops waiting while the server keeps working through
# the batch, so the server's single slot is still busy when the first user turn
# arrives.
#
# Two rates bracket the number. On a desktop with the model warm, 2116 passages
# of ~123 tokens embed at 50 ms each, so 32 of them take about 1.6 s. On the
# laptop whose journal carries the failure, the same 32 did not finish in 30 s
# while the chat model was still loading beside them — at least 0.94 s per
# passage, roughly nineteen times slower. A request therefore has to be sized
# for the machine having its worst minute, not its best: at 8 texts the slow
# case lands near 7.5 s, four times inside the timeout, while the fast case
# pays four extra round trips of a few milliseconds each.
#
# Callers that ask for more are split across several requests; their own
# batching and budgets are untouched.
EMBED_TEXTS_PER_REQUEST = 8
STARTUP_TIMEOUT = 60           # seconds: the FLOOR of the model-load budget (startup_budget_seconds)
STARTUP_POLL_INTERVAL = 1.0    # seconds between health polls during startup

# How much of a dead child's stderr is recorded, and WHICH END of it.
#
# This used to be `[:500]`, and 500 characters is less than llama.cpp's startup
# banner: a device list, build_info and system_info run past it before the server
# has said anything about what went wrong. So the recorded error was always
# banner and the reason was always in the part that was thrown away. Measured on
# a dual-GPU workstation 2026-08-26: the journal line for a failed 35B start is
# exactly 500 characters and ends mid-token at "8 | CPU : SS", and a real failing
# launch (a bad --model path) prints 2165 bytes of which every line naming the
# cause sits in the 1665 that were dropped. Two and a half hours of a dead
# assistant could not be diagnosed from what was kept.
#
# The cap is not removed, because a runaway child must not be able to flood the
# journal; it is raised far above any real failure's size and taken from the END,
# because llama.cpp prints the banner first and the reason last. When the text is
# longer than the cap the elision is stated in the record itself rather than
# leaving a reader to wonder whether the beginning was ever there.
FAILURE_STDERR_MAX_CHARS = 16384


def _failure_tail(stderr: str) -> str:
    """The part of a failed launch's stderr worth recording — the END."""
    if len(stderr) <= FAILURE_STDERR_MAX_CHARS:
        return stderr
    dropped = len(stderr) - FAILURE_STDERR_MAX_CHARS
    return (f"[{dropped} earlier characters elided; the last "
            f"{FAILURE_STDERR_MAX_CHARS} follow]\n"
            + stderr[-FAILURE_STDERR_MAX_CHARS:])


def _exit_words(returncode) -> str:
    """How a child ended, in words: the signal that ended it, by number and
    name, or the status it exited with."""
    if not isinstance(returncode, int):
        return "ended"
    if returncode < 0:
        number = -returncode
        try:
            return (f"was killed by signal {number} "
                    f"({signal.Signals(number).name})")
        except ValueError:
            return f"was killed by signal {number}"
    return f"exited with status {returncode}"


def _engine_last_words(stderr: str) -> str:
    """The engine's own line on why it ended: the line naming exhausted
    device memory when there is one (the line the step-down reads), else the
    last line it printed."""
    line = device_memory_failure_line(stderr)
    if line is not None:
        return line
    for raw in reversed((stderr or "").splitlines()):
        if raw.strip():
            return raw.strip()
    return "it printed nothing"
SHUTDOWN_TIMEOUT = 10          # seconds to wait for graceful shutdown
REAP_GRACE = 3                 # seconds a stale/orphaned own-server gets on SIGTERM before SIGKILL

# How long a SIGKILLed model server can take to actually leave the machine.
#
# MEASURED, not estimated. A killed llama-server does NOT always die promptly:
# its exit runs the GPU driver's file-close path, and a driver stuck in an
# uninterruptible RPC wait holds the whole exit there — the process stays alive,
# and so does its listening socket. Two measurements bracket it, both on the
# same box (a laptop with a discrete NVIDIA card on the open-source driver):
#
#   * healthy case, reproduced three times on a quiet machine: the child was
#     gone and the port accepted a bind within 0.25s of the SIGKILL;
#   * the pathological case, from the incident this budget exists for: the port
#     was STILL refusing a bind on the probe 98 seconds after the kill, and had
#     released by a manual restart 4 minutes later. So the real teardown ran to
#     at least 98s, and the wait that was refusing it lasted 11.5s.
#
# The consequence of a wait shorter than the teardown is not a slow recovery,
# it is NO recovery: every restart attempt burned its budget, declared the port
# lost, and the machine sat with no language model until a person intervened.
# Refusal is the correct verdict for a port that is genuinely gone — but it is
# not a verdict any wait can honestly reach in a twentieth of the time the
# release actually takes. 150s covers the measured floor with room and still
# bounds the wait, so the caller always gets an answer.
GPU_TEARDOWN_BUDGET_S = 150.0

# Boot-path bind-race recovery — give chat-engine bring-up the recover-then-retry
# discipline the embedding server already gets from the watchdog. After a
# stale/orphaned server is reaped its LISTEN socket is gone, but TIME_WAIT
# sockets left by its served connections can linger on the port and make the
# kernel refuse a fresh bind() for a few seconds — invisible to the LISTEN-only
# _port_has_listener check. start() used to relaunch immediately, the child lost
# the bind() and exited, and (unlike the embed server, which the watchdog
# retries) nothing re-attempted the chat engine, so the model stayed SILENTLY
# unserved until a manual restart. Wait, bounded, for the port to actually
# accept a bind before launching; on exhaustion start() fails LOUD and the
# watchdog / next start retries — never a silent stall.
#
# The BUDGET is the number that matters here, not the attempt count: the wait
# has to outlast the teardown above, so the schedule is derived from
# GPU_TEARDOWN_BUDGET_S rather than a hand-picked number of tries. A free port
# still binds on the first probe with no delay at all — the budget only costs
# anything when the port is genuinely still held.
PORT_BIND_BASE_DELAY = 0.5     # seconds; exponential backoff between bind probes
PORT_BIND_MAX_DELAY = 10.0     # seconds; backoff cap


def _bind_backoff_schedule() -> list[float]:
    """The backoff delays whose sum covers GPU_TEARDOWN_BUDGET_S.

    Exponential from PORT_BIND_BASE_DELAY, capped at PORT_BIND_MAX_DELAY. The
    cap keeps the probe responsive early (a port that frees in a second is not
    waited on for ten) and keeps the log readable late (one line per probe).
    """
    delays: list[float] = []
    total = 0.0
    delay = PORT_BIND_BASE_DELAY
    while total < GPU_TEARDOWN_BUDGET_S:
        delays.append(delay)
        total += delay
        delay = min(delay * 2, PORT_BIND_MAX_DELAY)
    return delays


# Model-load budget. STARTUP_TIMEOUT was a flat 60 seconds for every model, and
# a flat number is a constant that a bigger model outgrows SILENTLY: the load
# simply fails to finish inside it, the server is killed as unhealthy, and
# nothing in the failure says "it needed more time".
#
# The floor stays 60s, so no model that fits today loses anything. On top of it
# the budget adds an allowance for the bytes actually being loaded — model plus
# vision projector. The 2B-with-projector pair on the box this was measured on
# (1.9 GB total) reached /health in 3.77-6.53s across three runs, which is
# roughly 3.4 s/GB with a warm page cache. The allowance is set an order of
# magnitude above that, at 30 s/GB, so it still holds when the cache is cold and
# the file is coming off a disk reading at ~40 MB/s. A 20 GB model therefore
# gets ~11 minutes rather than one flat minute.
STARTUP_SECONDS_PER_GB = 30.0
_BYTES_PER_GB = float(1024 ** 3)


def startup_budget_seconds(total_model_bytes: int | float) -> float:
    """Seconds to allow a model to load and answer /health.

    ``total_model_bytes`` is every byte the launch has to read — the model file
    plus the vision projector when there is one. Returns at least
    STARTUP_TIMEOUT, so this can only ever grant more time than the fixed budget
    it replaced, never less.
    """
    try:
        size = max(0.0, float(total_model_bytes))
    except (TypeError, ValueError):
        size = 0.0
    return STARTUP_TIMEOUT + STARTUP_SECONDS_PER_GB * (size / _BYTES_PER_GB)


def _file_size_or_zero(path: str | None) -> int:
    """Bytes at ``path``; 0 when it is unset or unreadable.

    A size that cannot be read must not raise on the launch path — it costs the
    budget its per-gigabyte term and falls back to the floor, which is exactly
    the behaviour that shipped before.
    """
    if not path:
        return 0
    try:
        return os.path.getsize(path)
    except OSError:
        return 0

# PI-Z27 facet (ii) — PREVENTION: make an orphaned llama-server impossible.
# subprocess.Popen's default leaves the child's survival to either the daemon's
# own stop() running or the unit's cgroup KillMode reaching it — and NEITHER
# holds on the abnormal teardown paths (daemon crash/SIGKILL, D-Bus deactivation
# racing the cgroup kill, or a GDM DynamicUser greeter session's user@<uid>
# slice tearing down). On those paths the child reparents to init and survives
# holding its port (the uid-60584 orphan observed on the Zephyrus, 2026-07-07).
# PR_SET_PDEATHSIG asks the KERNEL to signal the child the instant its parent
# dies — prevention that does not depend on any shutdown code running or on the
# unit's KillMode, complementing the unit-side lifecycle fix (r24).
_PR_SET_PDEATHSIG = 1  # linux/prctl.h


def _load_prctl():
    """Pre-resolve libc.prctl at import (never inside the post-fork child, which
    must do no dlopen/symbol lookup). Returns the callable, or None off Linux /
    if libc is unavailable — in which case the preexec is a no-op and the reap
    path is the sole (still-correct) orphan defense."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6",
                           use_errno=True)
        libc.prctl.restype = ctypes.c_int
        libc.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong,
                               ctypes.c_ulong, ctypes.c_ulong]
        return libc.prctl
    except (OSError, AttributeError):
        return None


_PRCTL = _load_prctl()


def _die_with_parent() -> None:
    """preexec_fn (runs in the child between fork and exec): ask the kernel to
    SIGKILL this child the instant its parent — the InterGen daemon — dies, so a
    daemon crash / SIGKILL / greeter-session teardown can never leave an
    orphaned llama-server holding its port (PI-Z27 facet ii). Kept minimal — a
    single pre-resolved libc.prctl call, no allocation-heavy or lock-taking work
    — because preexec_fn runs post-fork in the multithreaded daemon. PDEATHSIG is
    delivered on the death of the parent THREAD that spawned us, so every engine is
    spawned by _ENGINES_PARENT; the verified-ownership reap recovers any orphan this
    does not prevent."""
    if _PRCTL is not None:
        _PRCTL(_PR_SET_PDEATHSIG, int(signal.SIGKILL), 0, 0, 0)


# The one thread every engine is spawned from, whichever thread asked for the start. It
# lives as long as the daemon, so an engine does too; an engine spawned by the content
# check's own short-lived start thread was killed the moment its start was done.
_ENGINES_PARENT = ThreadPoolExecutor(max_workers=1, thread_name_prefix="intergen-engines-parent")

# llama.cpp prints the offload summary to stderr during model load, e.g.
# "load_tensors: offloaded 33/33 layers to GPU". The count is the authoritative
# signal that GPU acceleration actually engaged (a card too small to hold the
# model, or a CPU-only fallback, reports 0/N or emits no such line at all). The
# final match wins (llama.cpp may print per-device lines before the summary).
_OFFLOAD_RE = re.compile(
    r"offloaded\s+(\d+)\s*/\s*(\d+)\s+layers?\s+to\s+GPU", re.IGNORECASE
)

# The lines an engine prints when the CARD ran out of memory, as distinct from
# the host. Each is the engine's own wording:
#   Vulkan  "ggml_vulkan: Device memory allocation of size 636080128 failed."
#           "ggml_vulkan: vk::Device::allocateMemory: ErrorOutOfDeviceMemory"
#           (measured on a 4 GB card, the 2B model with every layer planned on
#           it, 2026-10-08);
#   any     "alloc_tensor_range: failed to allocate Vulkan0 buffer of size N" —
#           a device's buffer is named by its backend and index, the host's
#           ("CPU", "Vulkan_Host", "CUDA_Host") never is, so it does not match;
#   CUDA    "CUDA error: out of memory", "cudaMalloc failed: out of memory"
#           (the HIP build prints the same through the same code, or "ROCm").
# Deliberately NOT a match: the CUDA build's "the provided PTX was compiled
# with an unsupported toolchain" (measured on the same machine) — a build the
# driver cannot load, which no smaller plan would fix.
_DEVICE_MEMORY_FAILURE_RE = re.compile(
    r"ErrorOutOfDeviceMemory"
    r"|Device memory allocation of size \d+ failed"
    r"|failed to allocate [A-Za-z]+\d+ buffer of size"
    r"|(?:CUDA|HIP|ROCm) error: out of memory"
    r"|(?:cuda|hip)Malloc(?:Async)? failed: out of memory"
)


def device_memory_failure_line(stderr: str | None) -> str | None:
    """The first line of a dead engine's output that says the CARD ran out of
    memory, or None when no line does (see _DEVICE_MEMORY_FAILURE_RE)."""
    for line in (stderr or "").splitlines():
        if _DEVICE_MEMORY_FAILURE_RE.search(line):
            return line.strip()
    return None


@dataclass
class ServerConfig:
    """Configuration snapshot for restart."""
    model_path: str
    port: int
    context_size: int
    gpu_layers: int
    parallel: int
    jinja: bool
    reasoning: str
    embedding: bool = False  # AI-12: serve /embedding (embedding-only instance)
    cache_reuse: int = 256   # llama-server --cache-reuse: min chunk for prefix KV reuse
    cacheable: bool = False  # backbone supports prefix-cache (declared capability)
    mmproj_path: str | None = None  # vision projector → --mmproj (declared has_vision)
    chat_template_file: str | None = None  # tool-capable template → --chat-template-file
    has_vision: bool = False  # model declares vision → mmproj REQUIRED + /props vision asserted
    expect_tools: bool = False  # chat server → assert /props advertises tool support
    expect_offload: bool = False  # discrete/GPU tier → assert the model actually offloaded to the GPU, else OFFLOAD_FAILED (fall to the 2B floor); FALSE for the CPU-pinned embedder and the 2B floor
    device: str | None = None  # ggml device pin (e.g. "Vulkan1") — multi-GPU boxes pin the serving model to ONE card so the other stays free (judge/eval co-residency); None = llama.cpp default (all devices)
    device_pci: str | None = None  # PCI address of the card `device` names (select_serving_device_pci) — the card whose runtime power is held ON while a model is on it; None = no hold
    server_path: str | None = None  # the engine's server binary (from select_serving_engine) — the binary that ENUMERATED devices must be the binary that LAUNCHES (device names are backend-local); None = engine-aware _find_server()


def planned_teardown_of(manager) -> str | None:
    """Words for the planned teardown a request to ``manager``'s server died
    in, or None when nothing says that server was asked to stop.

    ONE MEASUREMENT, SHARED BY EVERY PATH THAT TALKS TO A SERVED ENGINE — the
    embedding path in this module and the chat path in ``intergen.llm``. It is
    a module-level function, not a method, precisely so the chat path can ask
    it about the engine it was handed without growing a second copy that could
    drift from this one.

    WHAT THIS EXISTS FOR. Measured on an installed machine 2026-09-19 and
    reproduced 2026-09-20: stopping the assistant while a request was in flight
    wrote that request's failure at ERROR. Nothing had failed. An ERROR line
    that is routine teardown noise teaches a reader to skim ERROR lines, and in
    the chat path it does more than mislead a reader — it makes the assistant
    record the endpoint as unreachable and then tell the person their model
    server is not running, about a stop they asked for.

    TWO FACTS ARE READ, and neither is a guess:

    * ``_stopping`` — that manager has begun stopping the server itself (its
      own stop(), a restart, or a pause). It is set before the child is
      signalled, so a request already in flight sees it.
    * the child's EXIT STATUS. Stopping or restarting the service does not
      reach this code first: the service manager signals every process in the
      group, so the server is gone while the daemon's own shutdown path has not
      run — reproduced 2026-09-20, where a request's client timeout expired
      373 ms BEFORE the daemon serviced its own shutdown signal, and no flag
      inside the process could have been true. What IS true, and measurable, is
      that the child had already exited ON SIGTERM, which is a process that was
      ASKED to stop. Any other exit — a crash, a SIGKILL, a non-zero status —
      is NOT a planned teardown, because a server that died on its own is
      exactly what an error level is for.

    A child still running (``poll()`` is None) means there was a server meant
    to answer, so the failure is a failure. An unreadable status, an object
    that is not a manager at all, and ``None`` are all treated the same way:
    unknown is never read as planned.
    """
    if getattr(manager, "_stopping", False):
        return ("this manager had already begun stopping the server on "
                "purpose — its own shutdown, restart or pause")
    proc = getattr(manager, "_process", None)
    if proc is None:
        return None
    try:
        status = proc.poll()
    except Exception:  # noqa: BLE001 — an unreadable status is not evidence
        return None
    if status == -signal.SIGTERM:
        return ("the server had already exited on SIGTERM, so it had been "
                "asked to stop — which is what stopping or restarting the "
                "service does to every process in its group")
    return None


class LlamaManager(LlamaManagerInterface):
    """Manages the llama-server subprocess lifecycle."""

    # THE KEY OF THIS LAUNCH (engine_key): made at every start, forgotten at every stop,
    # and given to a caller (headers_for) only once this engine has refused work without
    # it and taken it. _key_file is where the engine reads it, while that is still there.
    _key: str | None = None
    _key_file: str | None = None
    _key_shown: bool = False

    def __init__(self) -> None:
        self._process: subprocess.Popen | None = None
        self._config: ServerConfig | None = None
        self._start_time: float = 0.0
        self._restart_count: int = 0
        self._requests_served: int = 0
        self._last_error: str | None = None
        self._last_failure: StartFailure = StartFailure.NONE
        # The engines tried in the current start sequence (restart drops down
        # the ladder over engine-level failures); cleared on a successful
        # start so a later, unrelated restart starts the ladder afresh.
        self._engines_tried: set[str] = set()
        self._startup_stderr: str = ""  # child's captured model-load banner (drained once after /health)
        # A child that died before answering /health: what it printed. Kept
        # apart from _last_error, which carries one line of it, because the
        # step-down below reads the engine's own words for why it died.
        self._exit_stderr: str = ""
        # Whether this launch's dead child has been recorded (_record_exit),
        # so its output is read and its exit worded once.
        self._exit_recorded: bool = False
        # Seconds this launch may take to load and answer /health. start()
        # re-derives it from the model bytes; the floor is what a caller gets
        # if it never launched anything.
        self._startup_budget: float = float(STARTUP_TIMEOUT)
        self._stderr_thread: threading.Thread | None = None  # runtime-stderr -> journal pump
        # PI-Z26 requested-vs-actual offload gate: the last start's serving reality,
        # surfaced in Status so a silent CPU fallback is impossible to miss.
        self._offload_requested: int = 0        # gpu_layers asked for (999 = all)
        self._offloaded_layers: int | None = None   # what llama-server actually put on GPU
        self._total_layers: int | None = None       # the model's layer count
        self._serving_backend: str = "unknown"       # Vulkan / CUDA / CPU / …
        # embed()-while-down is logged ONCE per down-episode (reset on a
        # successful start): before first start it is the by-design
        # first-boot/onboarding window (server deliberately held down), and
        # repeating it at ERROR each call was pure alarm fatigue.
        self._embed_notrunning_logged: bool = False
        # A STOP THIS MANAGER ASKED FOR. Set by stop() before the child is
        # signalled, cleared by _mark_ready() when a launch is serving again.
        # An embedding request already in flight when the stop begins dies with
        # the server, and that is a planned teardown, not a failure — this is
        # the fact _embed_one_request needs to tell the two apart. False is the
        # fail-safe: a manager that cannot say it was stopping reports a
        # transport failure at ERROR, exactly as before.
        self._stopping: bool = False
        self._init_embed_slot()
        # READY is not RUNNING. Popen returns the instant the child exists, and
        # is_running() has been true from that moment — so embed() used to post
        # into a server that had not finished loading its model and sat for the
        # whole request timeout. An installed machine showed three of those, 30
        # seconds each, at every daemon start. This event is set only when
        # /health has answered ok for OUR child, and cleared on every launch and
        # every stop.
        self._ready: threading.Event = threading.Event()
        # One line per not-ready episode, like the not-running one above.
        self._embed_notready_logged: bool = False
        # RUNTIME POWER OF THE CARD THAT SERVES. While a model is held on a
        # discrete card, that card's power/control is held at "on" so the
        # kernel never runtime-suspends it and the engine never has to wake it
        # — a wake announces a hotplug on every connector and the compositor
        # rebuilds the desktop under the person using it. _held_card_prior is
        # the value found before the hold, and it is what release puts back;
        # None in either field means nothing is held and nothing is owed.
        # _sysfs_root is injectable so the whole path is provable against a
        # temporary directory.
        self._sysfs_root: str = "/sys"
        self._held_card_pci: str | None = None
        self._held_card_prior: str | None = None

    def start(self, model_path: str, *,
              port: int = 8080,
              context_size: int = 16384,
              gpu_layers: int = 999,
              parallel: int = 1,
              jinja: bool = True,
              reasoning: str = "off",
              embedding: bool = False,
              cache_reuse: int = 256,
              cacheable: bool = False,
              mmproj_path: str | None = None,
              chat_template_file: str | None = None,
              has_vision: bool = False,
              expect_tools: bool = False,
              expect_offload: bool = False,
              device: str | None = None,
              device_pci: str | None = None,
              server_path: str | None = None) -> bool:
        """Start llama-server with the given model.

        device: a ggml device name (e.g. "Vulkan1" from --list-devices) pins
        the instance to ONE accelerator — on a multi-GPU box the serving model
        takes its assigned card and leaves the other free (judge/eval
        co-residency). Ignored for CPU-pinned instances (gpu_layers=0 always
        wins with --device none). None = llama.cpp's default device set.

        device_pci: the PCI address of the very card `device` names, from
        select_serving_device_pci — ONE selection read two ways, so the name
        and the address can never describe different cards. While this launch
        holds a model, that card's power/control is held at "on" and restored
        to whatever was there when the server stops. None (the default) holds
        nothing and is today's behaviour exactly.

        server_path: the engine's server binary, when the caller already
        resolved the engine (select_serving_engine) — required whenever a
        device pin came from that engine's own --list-devices, because device
        names are backend-local ("CUDA0" is not "Vulkan0") and the enumerating
        binary must be the launching binary. Set-but-absent REFUSES to start
        (BINARY_ABSENT) — a resolved engine choice is never silently
        substituted with a different engine. None = engine-aware
        _find_server().

        AI-12: pass embedding=True for an embedding-only instance — adds
        --embedding so the server exposes POST /embedding. Pair with
        gpu_layers=0 to pin it to CPU (the small nomic-embed model is
        ~80-140MB) and a distinct port so it runs alongside the chat server.

        cacheable / mmproj_path are DECLARED model capabilities (sourced from
        the signed models-manifest, a single capability descriptor): the launch
        builder asserts what the model declares instead of guessing per-flag.
          - cacheable=True emits --cache-reuse; FALSE (default) omits it, so a
            non-cacheable backbone (e.g. Qwen3.5 Gated DeltaNet, which llama.cpp
            cannot prefix-cache) can never get the flag and can never be bricked
            by an upstream llama.cpp that turns the current soft-ignore into a
            hard-fail-at-load. Standard-attention (GQA) backbones declare True.
          - mmproj_path set emits --mmproj <path> for native vision/OCR.
          - chat_template_file set emits --chat-template-file <path> (a
            tool-capable template); fails loud if set-but-absent so a missing
            template can never silently fall back to a toolless one.

        has_vision / expect_tools are launch-time INTEGRITY assertions (the
        launch-integrity layer):
          - has_vision=True REQUIRES a verified mmproj_path — a declared vision
            model whose projector is unset/absent is a partially-provisioned
            model that would serve SILENTLY text-only; refuse it rather than lie
            about being able to see. After health it also asserts /props
            advertises modalities.vision (the projector really loaded).
          - expect_tools=True asserts /props advertises
            chat_template_caps.supports_tools after the server is healthy — a
            toolless template leaves /health green but reopens the 0/33
            fabrication hole; this turns that silent regression into a loud boot
            failure.
        Each failure records a STRUCTURAL StartFailure reason-code (see
        last_failure) so the daemon classifies a declared-but-unhonored
        capability as a conspicuous integrity failure, not the benign no-model
        degrade — never by string-matching the error text.
        """
        self._last_failure = StartFailure.NONE
        self._exit_stderr = ""
        self._exit_recorded = False
        # Verify the model file exists
        if not Path(model_path).exists():
            self._last_error = f"Model file not found: {model_path}"
            self._last_failure = StartFailure.MODEL_FILE_ABSENT
            log.error(self._last_error)
            return False

        # Find llama-server binary. An explicit server_path is a resolved
        # engine choice: honoured verbatim, and refused loudly when absent —
        # falling back to a DIFFERENT engine's binary would launch a server
        # whose device namespace does not match the device pin computed
        # against this one.
        if server_path is not None:
            # NO `import os` HERE. os is imported at module level; repeating it
            # inside this function made os a LOCAL name for the whole body, so
            # on the path where server_path is None the import never ran and
            # every later use of os in start() raised UnboundLocalError. Until
            # this change nothing reached such a use — the only one was behind
            # a filter that is derived solely for callers that pass
            # server_path — and a CPU-served instance now builds an
            # environment, which does. Found by the full suite, 2026-09-20.
            if not (os.path.isfile(server_path) and os.access(server_path, os.X_OK)):
                self._last_error = (
                    f"resolved engine server binary absent: {server_path!r}")
                self._last_failure = StartFailure.BINARY_ABSENT
                log.error(self._last_error)
                return False
        else:
            # gpu_layers == 0 IS "this start takes no card": it is what makes
            # the launch builder below pass --device none, and that elif makes
            # --device none supreme over any `device` argument. So the
            # classification here and the argv built later can never disagree.
            server_path = self._find_server(device_pin=device,
                                            cpu_pinned=(gpu_layers == 0),
                                            embedding=embedding)
            if server_path is None:
                self._last_error = "llama-server binary not found"
                self._last_failure = StartFailure.BINARY_ABSENT
                log.error(self._last_error)
                return False

        # Stop existing server if running
        if self.is_running():
            log.info("Stopping existing llama-server before starting new one")
            self.stop()

        # THE PINNED CARD IS THE ONLY CARD THIS ENGINE SEES.
        #
        # --device puts LAYERS on one card; it does not stop the ROCm runtime
        # from opening every other card and putting allocations the layer pin
        # does not cover — the vision projector among them — on whichever card
        # the runtime calls device 0. Measured on the two-card AMD machine on
        # 2026-09-20: device 0 is the card driving the desktop, so the
        # projector landed on the display card while the offload plan charged
        # it to the pinned card. Filtering at the runtime leaves no other card
        # for a default allocation to reach.
        #
        # The device NAME is re-derived under the filter, because the pinned
        # card becomes device 0 there: on this machine the 7900 XT is ROCm1
        # unfiltered and ROCm0 filtered, and passing the unfiltered name under
        # the filter would name a device that does not exist. The filter is
        # used only when re-enumerating under it has been seen to leave
        # exactly one device carrying the pinned card's PCI address; anything
        # else launches exactly as before and says so in the log.
        #
        # Only the ROCm backend is filtered, and the ggml device name is what
        # says which backend this is — ROCR_VISIBLE_DEVICES means nothing to
        # the Vulkan or CUDA builds.
        # THREE CASES, and none of them leaves this engine seeing a card it
        # was not given. Only the ROCm backend is filtered: the environment
        # these variables live in means nothing to the Vulkan or CUDA builds,
        # and the engine BINARY is what says which backend this is — a launch
        # with no pin has no device name to read a backend out of.
        #
        #   pinned      : hide every card but the pinned one, which the
        #                 previous release already did.
        #   not pinned  : hide every card but the largest display-free one.
        #                 An unpinned GPU launch splits the model across every
        #                 visible card, and a context-checkpoint restore under
        #                 a split model faults the GPU and aborts the engine —
        #                 reproduced 3 of 3 on the two-card AMD machine on
        #                 2026-09-20, absent 4 of 4 with one card visible.
        #   no card     : a CPU-served instance (--n-gpu-layers 0, which also
        #                 passes --device none) opens NO card. It was still
        #                 initialising the runtime across every card and
        #                 holding an allocation on each.
        #
        # In every case the filter is applied only where re-enumerating the
        # engine under it has been SEEN to leave exactly the intended card, and
        # an unverified filter leaves the launch byte-for-byte as it was, with
        # the reason in the log, so an unfiltered serve is never silent.
        visibility_env: dict[str, str] = {}
        from intergen.serving_device import (
            ENGINE_SERVER_PATHS, NO_CARD_AT_ALL, ROCR_VISIBLE_DEVICES,
            engine_that_opens_no_card,
            visibility_filter_for_an_unpinned_launch,
            visibility_filter_for_pinned_card)
        hip_engine = (server_path == ENGINE_SERVER_PATHS.get("hip"))
        pinned_to_rocm = bool(device and str(device).startswith("ROCm"))

        if gpu_layers == 0:
            # A LAUNCH THAT PUTS NO LAYERS ON A CARD MUST HOLD NOTHING ON ONE.
            #
            # Hiding the cards from the engine was not enough. Measured on the
            # two-card AMD machine on 2026-09-20, on the running daemon: the
            # embedding instance, started with --n-gpu-layers 0, --device none
            # and an empty ROCR_VISIBLE_DEVICES exactly as the previous release
            # ships it, still held /dev/kfd and BOTH render nodes open, with
            # 28 KiB of video memory and 2088 KiB of system memory charged to
            # each card. The ROCm engine links its runtime as a direct library
            # dependency, so that runtime starts with the process — earlier
            # than any flag or variable can reach.
            #
            # So the engine itself changes for such a launch. The engine
            # preference this start may have been handed answers "which build
            # should put the layers on the card", and a start with zero layers
            # never asks that question: it passes --device none and uses no
            # device name, so the rule that the binary which enumerated the
            # devices must be the binary that launches has nothing to bind.
            # What matters instead is which build can be made to open no card,
            # and serving_device.engine_that_opens_no_card says which that is
            # and what to add to the environment.
            #
            # When no such engine is installed the launch stays exactly as it
            # was, keeps the ROCm filter it already had, and SAYS in the log
            # that the cards are still opened — the residue is never silent.
            try:
                choice = engine_that_opens_no_card(server_path)
            except Exception as exc:          # never fail a launch over this
                choice = ("the engine for a launch that takes no card could "
                          f"not be derived: {exc}")
            if isinstance(choice, str):
                if hip_engine:
                    visibility_env = {ROCR_VISIBLE_DEVICES: NO_CARD_AT_ALL}
                    log.warning(
                        "this instance serves on the processor, and %s — so it "
                        "keeps the engine it was given with no card visible to "
                        "it (%s empty). That engine still opens every card and "
                        "holds a small allocation on each, which this release "
                        "cannot prevent for that build.",
                        choice, ROCR_VISIBLE_DEVICES)
                else:
                    log.warning(
                        "this instance serves on the processor, and %s; the "
                        "launch is unchanged and the engine may open cards it "
                        "puts no layers on", choice)
            else:
                chosen_path, chosen_env, reason = choice
                if chosen_path != server_path:
                    log.info(
                        "engine for a processor-served instance: %s instead of "
                        "%s — %s", chosen_path, server_path, reason)
                else:
                    log.info("processor-served instance: %s", reason)
                server_path = chosen_path
                visibility_env = dict(chosen_env)
        elif gpu_layers > 0 and pinned_to_rocm:
            try:
                verdict = visibility_filter_for_pinned_card(
                    device_pci, server_path)
            except Exception as exc:          # never fail a launch over this
                verdict = f"the visibility filter could not be derived: {exc}"
            if isinstance(verdict, str):
                log.warning(
                    "serving on %s WITHOUT a device-visibility filter: %s — "
                    "other cards stay visible to the engine and an allocation "
                    "the layer pin does not cover can land on one of them",
                    device, verdict)
            else:
                log.info("device-visibility filter: %s", verdict.reason)
                if verdict.device != device:
                    log.info(
                        "the pinned card is %s unfiltered and %s under the "
                        "filter; --device follows the filtered listing",
                        device, verdict.device)
                visibility_env = dict(verdict.env)
                device = verdict.device
        elif gpu_layers > 0 and hip_engine:
            try:
                verdict = visibility_filter_for_an_unpinned_launch(server_path)
            except Exception as exc:          # never fail a launch over this
                verdict = ("the filter for an unpinned launch could not be "
                           f"derived: {exc}")
            if isinstance(verdict, str):
                log.warning(
                    "serving WITHOUT a pinned card and WITHOUT a "
                    "device-visibility filter: %s — the engine will split the "
                    "model across every card it can see", verdict)
            else:
                log.info("device-visibility filter: %s", verdict.reason)
                visibility_env = dict(verdict.env)
                device = verdict.device

        # Build command.
        # WHY the chat-server flag defaults (M6 leg-3b — the conversational serving
        # profile for a SINGLE-USER embodiment box, not a multi-tenant endpoint):
        #   --n-gpu-layers 999 : offload EVERY layer to the dGPU. 999 is the
        #       "all layers" sentinel — the 9B Q4_K_M weights (~5.8 GB) + KV fit
        #       inside the 16 GB dGPU with headroom, so a partial offload would
        #       only add a PCIe hop per token for no memory reason. (The embedding
        #       instance overrides this to 0 at its call site to stay CPU-resident
        #       beside the GPU chat server.)
        #   --parallel 1       : ONE decode slot. A single-user box serves one
        #       conversation at a time, so the whole KV budget backs that one
        #       sequence (longest context, best cache-reuse) instead of being
        #       sliced across idle parallel slots.
        #   --reasoning off    : suppress chain-of-thought token emission. Chat
        #       turns want the answer, not a visible CoT preamble — off spends no
        #       decode budget on reasoning tokens, lowering TTFT and total latency
        #       (the fast-path/conversational budgets in latency_budgets.py assume
        #       this). Tool-call correctness comes from the tool template below,
        #       not from CoT.
        cmd = [
            server_path,
            "--model", model_path,
            "--port", str(port),
            "--ctx-size", str(context_size),
            "--n-gpu-layers", str(gpu_layers),
            "--parallel", str(parallel),
            "--reasoning", reasoning,
        ]
        if gpu_layers == 0:
            # F24 (2026-07-21): a CPU-resident instance must never initialize an
            # accelerator device. llama.cpp's Vulkan backend enumerates + touches
            # the device even at -ngl 0; on a broken/unstable ICD (NVK on GA104:
            # vk::DeviceLostError during init, the nouveau GSP fault class) the
            # server ABORTS -> health timeout -> engine down with a healthy model
            # on disk. --device none skips device init entirely; GPU instances
            # (gpu_layers > 0) are unaffected and stay under the earn-gate's
            # audition. Live-proven on the NVK box: crash -> healthy in 2s.
            cmd += ["--device", "none"]
        elif device:
            # Multi-GPU device pin: serve on exactly the assigned card (ggml
            # device name from --list-devices). Without it llama.cpp's Vulkan
            # backend splits layers across EVERY visible device — including the
            # card reserved for the judge/eval instance on dual-GPU boxes.
            # elif, not if: a CPU-pinned instance's --device none is supreme.
            cmd += ["--device", device]
        # THE SERVER'S IDLE-SLOT CLEARING IS OFF ON THIS LAUNCH, AND SAYING SO
        # IS THE WHOLE CHANGE. Its own startup line is
        #
        #   srv init: init: --clear-idle requires --kv-unified, disabling
        #
        # and it is easy to read as something being taken away: --clear-idle is
        # not on our command line at all, so that is the server switching off
        # one of its OWN defaults because --kv-unified is absent, which it is
        # because an explicit --parallel means the slot count is not "auto".
        #
        # MEASURED before deciding, rather than flipping a flag a log line
        # mentioned. Four arms of the SAME eight turns (same prompts,
        # temperature 0, fixed seed) were served on this project's development
        # laptop on 2026-09-16, two with the shipped launch and two with
        # --kv-unified added and nothing else changed:
        #
        #   wall total per arm   24.40s / 24.43s (shipped) vs 24.80s / 24.26s
        #   same-config spread   up to 0.40s, which is the noise floor
        #   shipped vs unified   0.25s apart — INSIDE that floor
        #   peak RSS             within 260 kB across all four arms
        #   answers              all 32 identical, word for word
        #
        # The mechanism explains the result: --clear-idle "saves and clears idle
        # slots on a new task", and a launch with ONE decode slot has no second
        # slot that can be idle. There is nothing for the feature to act on, so
        # its absence costs nothing — on this configuration.
        #
        # So the flag is not passed, and the launch states that rather than
        # leaving a reader to reconcile our argv with the server's later line.
        if parallel == 1:
            log.info(
                "--kv-unified NOT passed, so the server disables its own "
                "--clear-idle default and says so at startup. This launch has "
                "ONE decode slot, so no slot can be idle while another is "
                "serving and idle-slot clearing has nothing to act on. "
                "Measured 2026-09-16 over four arms of the same eight served "
                "turns: latency, peak memory and every answer were the same "
                "with the flag and without it, within a run-to-run spread of "
                "0.40s.")
        else:
            log.info(
                "--kv-unified NOT passed, so the server disables its own "
                "--clear-idle default and says so at startup. This launch has "
                "%d decode slots. The measurement behind that choice was taken "
                "at ONE slot and does not speak for this one, so the shipped "
                "behaviour is kept unchanged and named here rather than "
                "changed on an untested assumption.", parallel)
        if cacheable and cache_reuse > 0 and not mmproj_path:
            # Reuse the cached KV for the longest common prefix across requests
            # (via KV shifting) — the ~437-tok system prompt is identical every
            # turn, so without this each new user message re-prefills the whole
            # prefix (~6-10s cold TTFT on the 2B CPU floor = the per-turn
            # "fall asleep" latency). With it, a turn prefills only its new
            # tokens -> first-token toward the ~150ms warm floor. Gated on the
            # DECLARED cacheable capability: a non-cacheable (DeltaNet) backbone
            # never gets the flag (no-op today, brick-risk under a stricter
            # upstream llama.cpp).
            cmd += ["--cache-reuse", str(cache_reuse)]
        elif cacheable and cache_reuse > 0 and mmproj_path:
            # AND NOT ON A MULTIMODAL CONTEXT. `cacheable` is a property of the
            # BACKBONE, declared in the signed manifest; prefix reuse is a
            # property of the CONTEXT the server actually builds. Loading a
            # projector builds a multimodal context, which does not do it. The
            # flag was passed anyway, because nothing here asked what kind of
            # context this launch was creating, and the server answered after
            # the fact — on EVERY prompt-processing task, not once at load:
            #
            #   slot update_slots: id 0 | task 0 | cache reuse is not supported
            #                                     - ignoring n_cache_reuse = 256
            #
            # Measured on intergenos-192-r001-2, 2026-09-16, on the shipped
            # InternVL3.5-2B + projector configuration, and reproduced on four
            # separate daemons that evening (the installed release and three
            # trees). So the per-turn prefill saving this flag exists to provide
            # was never happening on the multimodal path, and the only record of
            # that was a line in the server's log that nobody reads.
            #
            # Decided HERE, where the context is known, and STATED — a launch
            # that does not get prefix reuse says so at launch, in its own log,
            # instead of leaving a reader to reconcile the argv with the
            # server's later complaint.
            log.info(
                "--cache-reuse NOT passed: the backbone declares cacheable, but "
                "this launch loads a projector (%s) and a multimodal context "
                "does not support prefix reuse; the server ignores the flag on "
                "every task. Each turn prefills its whole prefix.",
                mmproj_path)
        if has_vision and not mmproj_path:
            # The model DECLARES vision (signed manifest) but no projector path
            # was resolved — a partially-provisioned vision model (GGUF verified,
            # projector failed/absent). a8492d9b's fail-loud only fires when
            # mmproj_path is PASSED-but-absent; this closes the gap where
            # has_vision=True + mmproj_path=None would otherwise launch SILENTLY
            # text-only, the exact trust gap (the OS believes it can see the
            # screen and quietly cannot). has_vision is a LAUNCH-time assertion,
            # not only a download-time one — refuse.
            self._last_error = (
                "model declares vision (has_vision) but no mmproj projector "
                "was provided — refusing to launch silently text-only"
            )
            self._last_failure = StartFailure.MMPROJ_MISSING
            log.error(self._last_error)
            return False
        if mmproj_path:
            # Native vision/OCR: the paired projector (declared has_vision).
            # Fail loud if declared but absent — a silently-text-only server is
            # the same trust gap class as a missing model.
            if not Path(mmproj_path).exists():
                self._last_error = f"mmproj file not found: {mmproj_path}"
                self._last_failure = StartFailure.MMPROJ_MISSING
                log.error(self._last_error)
                return False
            cmd += ["--mmproj", mmproj_path]
        if chat_template_file:
            # Tool-capable chat template (e.g. the Qwen-Hermes template that
            # makes llama-server inject our tool schemas AND parse the model's
            # tool_calls back) — THE fix that flips InternVL from 0/33 toolless
            # fabrication to 122/122 dispatch. Fail loud if configured but
            # absent: a missing template silently falls back to the GGUF's
            # embedded (toolless) template, reopening the fabrication hole — the
            # same trust-gap class as a missing model. (The /props supports_tools
            # guard is the runtime backstop that asserts the served capability.)
            if not Path(chat_template_file).exists():
                self._last_error = (
                    f"chat template file not found: {chat_template_file}"
                )
                self._last_failure = StartFailure.CHAT_TEMPLATE_MISSING
                log.error(self._last_error)
                return False
            cmd += ["--chat-template-file", chat_template_file]
        if jinja:
            # --jinja selects llama-server's Jinja chat-template engine (over the
            # legacy built-in formatter). It is the PREREQUISITE for the tool
            # dialect: the tool-capable --chat-template-file above is a Jinja
            # template, and only the Jinja path renders our injected tool schemas
            # into the prompt and parses the model's tool_calls back out. Without
            # --jinja the tool template is inert and the model falls back to
            # toolless (fabricating) output — the same hole the template guards.
            cmd.append("--jinja")
        if embedding:
            # Embedding-only instance: expose POST /embedding. (Pair with
            # gpu_layers=0 at the call site to keep it CPU-resident.)
            cmd.append("--embedding")
            # An embedding request is not streamed: llama.cpp processes the
            # whole input in ONE physical batch and refuses anything longer
            # with "input (N tokens) is too large to process. increase the
            # physical batch size". The default physical batch is 512 while
            # this instance's context is larger, so every input between the two
            # failed with HTTP 500 — measured on an installed machine on four
            # ordinary questions in three days, and reproduced here against the
            # real engine binary. Size the physical batch to the context, which
            # is the largest input the server can hold at all.
            #
            # Both flags are passed on purpose. The engine clamps the LOGICAL
            # batch down to the physical one for an embedding server and says so
            # in its own startup log; passing both keeps the argv honest about
            # what the server will run with instead of leaving a 2048/512 pair
            # for a reader to reconcile.
            cmd += ["--batch-size", str(context_size),
                    "--ubatch-size", str(context_size)]

        # Save config for restart
        self._config = ServerConfig(
            model_path=model_path,
            port=port,
            context_size=context_size,
            gpu_layers=gpu_layers,
            parallel=parallel,
            jinja=jinja,
            reasoning=reasoning,
            embedding=embedding,
            cache_reuse=cache_reuse,
            cacheable=cacheable,
            mmproj_path=mmproj_path,
            chat_template_file=chat_template_file,
            has_vision=has_vision,
            expect_tools=expect_tools,
            expect_offload=expect_offload,
            device=device,
            device_pci=device_pci,
            server_path=server_path,
        )

        # Pre-launch bind-ownership check. If the target port is ALREADY held by
        # another process, our child cannot bind it and will exit — but the
        # foreign server answers GET /health, which _wait_for_healthy would
        # otherwise misread as OUR success (the mask-not-verify defect that hid
        # the embedding-down collision: the GDM greeter session runs its own
        # InterGen daemon, which binds 8080/8081 first at cold boot before the
        # real user logs in). Refuse loudly with a structural reason instead. The
        # watchdog retries start() later; once the greeter session tears down and
        # frees the port this check passes and the bind succeeds. _config is
        # already set above, so a watchdog restart() after this failure can retry.
        if self._port_has_listener(port):
            # The port is already held. Before refusing, try to recover it from
            # OUR OWN stale/orphaned llama-server (PI-Z27 facet i): a crash-looped
            # child we lost the handle to, or an orphan a prior daemon incarnation
            # left behind — the case that stranded the watchdog ("3 strikes ->
            # giving up -> manual restart"). _reap_stale_owner VERIFIES ownership
            # (exe + our model + our port — never assumed from the port) and
            # kill-reaps ONLY our own stale/orphaned child; a genuinely foreign
            # holder, or a LIVE peer daemon's server (the GDM-greeter cold-boot
            # collision), is refused and left untouched. If it frees the port we
            # fall through and bind; otherwise refuse as before.
            if not self._reap_stale_owner(port, model_path):
                self._last_error = (
                    f"port {port} is already held by another process; refusing "
                    f"to launch — a foreign server on the port must never count "
                    f"as ours"
                )
                self._last_failure = StartFailure.PORT_IN_USE
                log.error(self._last_error)
                return False
            log.info("recovered port %d from our own stale llama-server; "
                     "launching", port)

        # Confirm the port will actually accept a bind before launching. Even
        # once _reap_stale_owner has freed the LISTEN socket, TIME_WAIT sockets
        # from the reaped server's served connections can linger on the port and
        # make the kernel refuse a fresh bind() for a few seconds — the
        # LISTEN-only checks above cannot see them, which is the boot-path race
        # that relaunched the chat engine too early, lost the bind, and left the
        # model silently unserved with no retry. Wait, bounded, for the port to
        # bind; fail LOUD if it never does (never a silent unserved state).
        if not self._await_port_bindable(port):
            self._last_error = (
                f"port {port} did not become bindable within "
                f"{sum(_bind_backoff_schedule()):.1f}s — a prior socket has "
                f"not released; refusing to launch into a lost bind"
            )
            self._last_failure = StartFailure.PORT_IN_USE
            log.error(self._last_error)
            return False

        # The model-load budget for THIS launch, from the bytes this launch has
        # to read. Computed here, where the paths are known, so _wait_for_healthy
        # measures against what is actually loading instead of a fixed number
        # that a larger model would outgrow without saying so.
        self._startup_budget = startup_budget_seconds(
            _file_size_or_zero(model_path) + _file_size_or_zero(mmproj_path))
        log.info("model-load budget for this launch: %.0fs",
                 self._startup_budget)

        # What is sent to this engine goes to it, never to a proxy.
        engine_key.keep_off_the_proxy()

        # THE ENGINE ASKS FOR A KEY, a new one at every start. The command line names
        # the file it is read from and never the key itself.
        self._key = engine_key.new_key()
        try:
            self._key_file = engine_key.write_key_file(port, self._key)
        except engine_key.EngineKeyError as e:
            self._last_error = str(e)
            self._last_failure = StartFailure.SPAWN_ERROR
            log.error(self._last_error)
            self._forget_the_key()
            return False
        cmd += ["--api-key-file", self._key_file]
        log.info("Starting llama-server: %s", " ".join(cmd))

        # Not ready until /health says so for this launch.
        self._ready.clear()

        # Hold the serving card's runtime power BEFORE the engine opens it, so
        # a suspended card is never woken by this launch. Quiet when the write
        # is refused, which is every box until this package's udev rule has
        # been applied. Any earlier hold was already let go by the stop() above.
        #
        # NOT for a CPU-pinned instance: gpu_layers=0 launches with
        # --device none (above), so no card is touched by this server at all
        # and holding one awake would spend idle power on a card that is doing
        # nothing — the very cost this scoped hold exists to avoid.
        self._hold_serving_card(device_pci if gpu_layers > 0 else None)

        try:
            self._process = _ENGINES_PARENT.submit(
                subprocess.Popen,
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                # The child's environment is the daemon's PLUS the visibility
                # filter, when one was verified. env= is passed only in that
                # case: with no filter the child inherits exactly what it
                # inherited before, so a box where the filter cannot be proven
                # is byte-for-byte unchanged.
                env=({**os.environ, **visibility_env}
                     if visibility_env else None),
                # PI-Z27 facet (ii): the child dies with the daemon (kernel-
                # enforced), so it can never orphan and hold the port after an
                # abnormal daemon teardown.
                preexec_fn=_die_with_parent,
            ).result()
            self._start_time = time.time()

            # Wait for server to become healthy
            if self._wait_for_healthy(port):
                # Nothing uses an engine that would do anybody's work.
                if not self._show_the_lock(port, embedding):
                    self.stop()
                    return False
                # The server has loaded its model and answered /health as our
                # own child: callers waiting on readiness are released here,
                # and this manager is serving again (_mark_ready is the one
                # place that says so, so the stop marker and the ready event
                # can never disagree).
                self._mark_ready()
                self._embed_notready_logged = False
                # New up-episode: the next embed()-while-down deserves its own
                # single non-DEBUG line.
                self._embed_notrunning_logged = False
                # Capture the child's startup banner ONCE — the model-load lines
                # llama.cpp writes to stderr before /health answers, including the
                # GPU offload summary — and echo it to our logger so it reaches
                # the daemon journal. The child's stderr is a captured PIPE, so
                # without this the banner never lands in the journal: the item-5
                # live offload validation on the discrete card reads the layer
                # count from there, and a start that only speaks on stderr would
                # otherwise leave no journal trace. Drained once here;
                # _verify_gpu_offload reuses this capture (a second drain reads
                # an already-empty pipe).
                self._startup_stderr = self._read_startup_stderr()
                if self._startup_stderr.strip():
                    log.info("llama-server startup banner (port %d):\n%s",
                             port, self._startup_stderr.strip())
                # The drain above captured the PRE-health banner only. After
                # /health nothing reads the child's stderr pipe again, so RUNTIME
                # stderr — a crash-loop's death lines (e.g. a SIGSYS from a
                # seccomp-blocked sched_setaffinity, PI-Z10) — accumulates unread
                # and, under the unit's PrivateTmp, only ever reached a torn-down
                # /tmp capture, never the journal (this is what forced a GPU
                # diagnosis through /tmp logs). Start a pump that streams every
                # subsequent stderr line to the daemon logger, so runtime failures
                # land in `journalctl -u intergen`. It also drains the pipe so a
                # spewing child never blocks on a full stderr buffer.
                self._start_stderr_pump()
                # PI-Z26 requested-vs-actual offload gate. Record the SERVING
                # REALITY (backend + offloaded/total layers) from the load banner
                # for every start — GPU or CPU — and, when GPU acceleration was
                # requested (gpu_layers>0) but the model did NOT fully offload,
                # WARN loudly + glass-log the mismatch. This is independent of the
                # expect_offload fatal gate below (which only fires on the discrete
                # tier): two independent layers (a systemd sandbox hiding the DRM
                # nodes — PI-Z28 — and a VRAM shortfall) already produced silent
                # CPU serving, so the reality is now always surfaced, never inferred.
                self._record_offload(port, gpu_layers, expect_offload)
                # Served-capability guard: /health only proves the PROCESS is
                # up; it does NOT prove the tool-capable template or the vision
                # projector actually loaded. A toolless template (the 0/33
                # fabrication hole) or a dropped projector (silent text-only)
                # leaves /health green but /props missing the capability. Assert
                # the declared capabilities are actually advertised; fail-loud
                # (with a structural reason-code) if not.
                if not self._verify_served_capabilities(
                        port, expect_tools=expect_tools,
                        expect_vision=bool(mmproj_path)):
                    # _verify_served_capabilities set _last_error + _last_failure
                    self.stop()
                    return False
                # Offload checked-gate: /health + /props prove the server is up
                # and tool-capable, but NOT that the model reached the GPU. On a
                # discrete tier we launched the big model EXPECTING acceleration;
                # if it silently fell back to CPU (0 layers offloaded, or the
                # offload line is unreadable) the 9B/35B is unusably slow, so
                # fail LOUD with OFFLOAD_FAILED and let the daemon fall to the 2B
                # floor rather than serve an unusably-slow model. Only fires when
                # GPU acceleration was expected (expect_offload), so the 2B floor
                # and the CPU-pinned embedder are unaffected.
                if expect_offload and not self._verify_gpu_offload():
                    # _verify_gpu_offload set _last_error + _last_failure
                    self.stop()
                    return False
                # Reset the restart counter ONLY on a fully successful start —
                # healthy AND declared capabilities verified. Resetting right
                # after Popen (pre-health/pre-capability) would defeat restart()'s
                # MAX_RESTART_ATTEMPTS cap for post-spawn failures (UNHEALTHY /
                # TOOLS|VISION_NOT_ADVERTISED): a model that spawns then fails the
                # guard every cycle would reset to 0 each time and never
                # accumulate, so llama_manager's own cap could never fire — the
                # bound would rest solely on the watchdog's monotonic counter.
                self._note_successful_start()
                log.info("llama-server started successfully on port %d", port)
                return True

            # Server didn't become healthy — kill it. A child that EXITED is
            # recorded as what it was: its signal or status, how soon, and its
            # own last line. The timeout text is only for a child still alive at
            # the deadline; it used to be written over every exit, so a child
            # dead in seconds read as a timeout it never reached.
            if isinstance(self._process.poll(), int):
                self._record_exit()
            else:
                self._last_error = "Server failed to become healthy within timeout"
                log.error(self._last_error)
            self._last_failure = StartFailure.UNHEALTHY
            self.stop()
            return False

        except OSError as e:
            self._last_error = f"Failed to start llama-server: {e}"
            self._last_failure = StartFailure.SPAWN_ERROR
            log.error(self._last_error)
            # Nothing was ever launched onto the card, and stop() returns at
            # once when there is no child, so the hold is let go here — a card
            # held on for a model that does not exist would never be released.
            self._release_serving_card()
            self._forget_the_key()
            return False

    def stop(self) -> None:
        """Stop the llama-server subprocess gracefully.

        This function ALWAYS RETURNS. It used to be able to raise, and that was
        the first failure of the incident this recovery work exists for: the
        child was wedged in an uninterruptible kernel teardown, the post-SIGKILL
        ``wait(timeout=5)`` raised subprocess.TimeoutExpired, and nothing caught
        it — the handler below catches OSError, which TimeoutExpired is not. The
        exception escaped stop(), escaped restart(), and reached the watchdog as
        "Restart action failed: Command '[...]' timed out after 5 seconds". The
        restart attempt was spent without a single launch being attempted, and
        the message pointed at a launch timeout that does not exist anywhere in
        this file.

        Two things follow from that, and both are load-bearing:
          * a child that will not die is a REPORTED condition, never an
            exception — the caller's job is to go on and start a server, and
            the next start()'s ownership-verified reap path is what deals with
            a survivor still holding the port;
          * the wait after the SIGKILL is sized against a real teardown
            (GPU_TEARDOWN_BUDGET_S), because a five-second wait against a
            98-second teardown never learned anything before declaring failure.
        """
        # FIRST, before the early return and before any signal: from this
        # moment every stop is one this manager asked for, and an embedding
        # request already in flight is entitled to know that when its socket
        # closes under it. Marking after the SIGTERM would leave exactly the
        # request this exists for still reading "not stopping".
        self._stopping = True
        # And no caller is given this engine's key from here on.
        self._key_shown = False

        if self._process is None:
            self._forget_the_key()
            # No child to stop. A hold can still be outstanding if a launch
            # failed before Popen returned, so let the card go here too.
            self._release_serving_card()
            return

        self._ready.clear()
        log.info("Stopping llama-server (PID %d)", self._process.pid)
        pid = self._process.pid

        # Try SIGTERM first (graceful)
        try:
            self._process.send_signal(signal.SIGTERM)
            try:
                try:
                    self._process.wait(timeout=SHUTDOWN_TIMEOUT / 2)
                    log.info("llama-server stopped gracefully")
                except subprocess.TimeoutExpired:
                    # The server handles a further interrupt itself. Give that
                    # path the remaining half of the existing graceful budget
                    # before resorting to a kill; a single unanswered request
                    # does not establish that both graceful signals will fail.
                    log.info("llama-server has not exited after SIGTERM; "
                             "requesting SIGINT within the stop budget")
                    self._process.send_signal(signal.SIGINT)
                    status = self._process.wait(timeout=SHUTDOWN_TIMEOUT / 2)
                    log.info("llama-server (PID %d) exited after the SIGINT "
                             "request (status %s)", pid, status)
            except subprocess.TimeoutExpired:
                # Force kill
                log.warning("Graceful shutdown timed out, sending SIGKILL")
                self._process.kill()
                try:
                    self._process.wait(timeout=GPU_TEARDOWN_BUDGET_S)
                    log.info("llama-server (PID %d) exited after SIGKILL", pid)
                except subprocess.TimeoutExpired:
                    # SIGKILL cannot be refused by a process, so reaching here
                    # means the KERNEL is still tearing the process down — the
                    # GPU-driver close path is the case measured on this
                    # hardware. Say so, name the pid, and return: the port it
                    # still holds is recovered by the next start()'s
                    # ownership-verified reap, and a restart that never happens
                    # is a worse outcome than a restart that has to reap.
                    log.error(
                        "llama-server (PID %d) did not exit within %.0fs of "
                        "SIGKILL — the kernel is still tearing it down (a GPU "
                        "driver close path does this). Releasing our handle; "
                        "the next start verifies ownership and reaps it.",
                        pid, GPU_TEARDOWN_BUDGET_S)
        except OSError as e:
            log.warning("Error stopping llama-server: %s", e)
        finally:
            # Join the stderr pump: the child is dead, so its stderr is at EOF and
            # the pump returns promptly (bounded so a wedged pipe can't hang stop()).
            if self._stderr_thread is not None:
                self._stderr_thread.join(timeout=SHUTDOWN_TIMEOUT)
                self._stderr_thread = None
            # Close stdout/stderr pipes to avoid ResourceWarning
            if self._process is not None:
                if self._process.stdout:
                    self._process.stdout.close()
                if self._process.stderr:
                    self._process.stderr.close()
            self._process = None
            self._forget_the_key()
            # The child is gone, so nothing is holding the card open any more:
            # put power/control back exactly as it was found. Released AFTER
            # the teardown and never before — the teardown itself touches the
            # card, and releasing first would hand it back to the kernel in
            # the middle of the close path this whole hold exists to avoid.
            self._release_serving_card()

    def headers_for(self, url: str) -> dict[str, str]:
        """The key's header for a request to the engine this manager started.

        Nothing for any other address, whoever asks. For this engine's own address,
        EngineNotReady while no engine of this manager runs with its lock shown: another
        program may hold the port, and what a person said must not reach it.
        """
        # A manager that never came to a launch knows no port of its own: every one is.
        own = f"http://{engine_key.ENGINE_HOST}:" + (
            f"{self._config.port}/" if self._config else "")
        if not url.startswith(own):
            return {}
        key, process = self._key, self._process
        if not (key and self._key_shown) or process is None or isinstance(process.poll(), int):
            raise engine_key.EngineNotReady()
        return engine_key.bearer(key)

    def _show_the_lock(self, port: int, embedding: bool) -> bool:
        """Show that the engine refuses work without its key, and then that it takes it.

        An engine whose key file held no key does everybody's work and says nothing of it,
        and a request that carries the key cannot tell it from a locked one. So the first
        request carries none: one piece of the work this engine is for, which it must
        answer 401. Then the key is tried, its file removed, and the key given out
        (headers_for). An engine that answers anything else is not left running: the
        caller stops it.
        """
        address = f"http://{engine_key.ENGINE_HOST}:{port}"
        path, work = ("/v1/embeddings", {"input": ["."]}) if embedding else (
            "/v1/chat/completions",
            {"messages": [{"role": "user", "content": "."}], "max_tokens": 1})
        answer = self._answer_to(urllib.request.Request(
            address + path, data=json.dumps(work).encode(),
            headers={"Content-Type": "application/json"}))
        locked = answer == 401
        if locked:
            answer = self._answer_to(urllib.request.Request(
                address + "/props", headers=engine_key.bearer(self._key)))
            if answer == 200:
                self._drop_the_key_file()
                self._key_shown = True
                return True
        if isinstance(self._process.poll(), int):
            self._record_exit()
            self._last_failure = StartFailure.UNHEALTHY
            return False
        if isinstance(answer, str):
            self._last_error = f"the engine did not answer the check of its lock: {answer}"
            self._last_failure = StartFailure.UNHEALTHY
        else:
            self._last_error = (
                f"{engine_key.REFUSED} The engine answered {answer} to the key it was "
                f"started with." if locked else
                f"the engine did not refuse work asked of it without a key (it answered "
                f"{answer}), so any page open in a browser could use it; it was stopped")
            self._last_failure = StartFailure.KEY_NOT_HONORED
        log.error(self._last_error)
        return False

    @staticmethod
    def _answer_to(request: urllib.request.Request) -> int | str:
        """The status a request was answered with, or why it got no answer."""
        try:
            with urllib.request.urlopen(request, timeout=LOCK_CHECK_TIMEOUT) as reply:
                return reply.status
        except urllib.error.HTTPError as error:
            with error:
                return error.code
        except Exception as error:  # noqa: BLE001 — said by the caller, never raised at a start
            return f"{type(error).__name__}: {error}"

    def _drop_the_key_file(self) -> None:
        """Remove the file the key crossed in; a failure is said and stops nothing."""
        path, self._key_file = self._key_file, None
        if path is None:
            return
        try:
            engine_key.remove_key_file(path)
        except OSError as e:
            log.error("the engine's key file %s could not be removed: %s", path, e)

    def _forget_the_key(self) -> None:
        """This launch is over: its key is given to nobody and its file is gone."""
        self._key_shown = False
        self._drop_the_key_file()
        self._key = None

    def _hold_serving_card(self, pci_id: str | None) -> None:
        """Hold the named card's runtime power ON until _release_serving_card.

        `pci_id` of None means no card was resolved — a single-GPU box, an
        engine build whose --list-devices carries no PCI address, or a
        CPU-pinned instance — and then nothing at all is touched.

        A refused write is an ORDINARY outcome, not a failure: power/control
        ships mode 0644 owned by root, so until this package's udev rule has
        been applied the daemon cannot write it, and that is the state of every
        box between installs. It is recorded at debug level and the launch goes
        on exactly as it does today.
        """
        self._release_serving_card()
        if not pci_id:
            return
        from intergen.serving_device import hold_runtime_pm_on
        prior = hold_runtime_pm_on(pci_id, sysfs_root=self._sysfs_root)
        if prior is None:
            log.debug(
                "runtime power of the serving card %s was not held (the "
                "control file is absent or not writable by this user; the "
                "udev rule this package installs grants it) — the launch is "
                "unaffected", pci_id)
            return
        self._held_card_pci = pci_id
        self._held_card_prior = prior
        log.info("holding runtime power of the serving card %s at \"on\" "
                 "(was %r) for as long as a model is on it", pci_id, prior)

    def _release_serving_card(self) -> None:
        """Put the held card's power/control back exactly as it was found.

        Does nothing at all when nothing is held, so calling it twice — stop()
        can be reached more than once — writes nothing the second time.
        """
        pci_id, prior = self._held_card_pci, self._held_card_prior
        self._held_card_pci = None
        self._held_card_prior = None
        if pci_id is None or prior is None:
            return
        from intergen.serving_device import release_runtime_pm
        if release_runtime_pm(pci_id, prior, sysfs_root=self._sysfs_root):
            log.info("released runtime power of the serving card %s back to "
                     "%r", pci_id, prior)
        else:
            log.debug("runtime power of the serving card %s could not be put "
                      "back to %r (the control file is no longer writable)",
                      pci_id, prior)

    def start_saved_config(self) -> bool:
        """Launch again with the configuration the last successful start used.

        This is the ONE place a stored ServerConfig is mapped back onto start()
        keyword arguments. restart() calls it, and so does any caller that
        deliberately stopped the server and now wants the SAME server back — the
        pause/resume path, where the stop was a user-requested handover of the
        accelerator to another program rather than a fault.

        It does NOT stop anything first (the caller owns that) and it does NOT
        spend the restart budget: the budget exists to stop a genuinely broken
        server from being relaunched forever, and a deliberate pause is not a
        failure. Without this separation a user who launched a few games in one
        session would exhaust MAX_RESTART_ATTEMPTS and InterGen would refuse to
        come back for the rest of the session.

        A single mapping site is also what keeps a newly added start() argument
        from being silently dropped on the relaunch path — the exact defect
        recorded on expect_offload, which a second hand-maintained argument list
        had omitted so the offload gate never fired on a watchdog restart.
        """
        if self._config is None:
            self._last_error = "No previous configuration to start with"
            log.error(self._last_error)
            return False

        return self.start(
            self._config.model_path,
            port=self._config.port,
            context_size=self._config.context_size,
            gpu_layers=self._config.gpu_layers,
            parallel=self._config.parallel,
            jinja=self._config.jinja,
            reasoning=self._config.reasoning,
            embedding=self._config.embedding,
            cache_reuse=self._config.cache_reuse,
            cacheable=self._config.cacheable,
            mmproj_path=self._config.mmproj_path,
            chat_template_file=self._config.chat_template_file,
            has_vision=self._config.has_vision,
            expect_tools=self._config.expect_tools,
            # PI-Z26: a restart must re-verify GPU offload too — a server that
            # silently CPU-falls-back after a restart is the same defect as at
            # first start (previously expect_offload was dropped on restart, so
            # the fatal offload gate never fired on the watchdog's restarts).
            expect_offload=self._config.expect_offload,
            device=self._config.device,
            # The card the pin names is the card whose runtime power is held,
            # so a relaunch re-takes the hold the stop released.
            device_pci=self._config.device_pci,
            # The device pin was computed against THIS engine binary's device
            # namespace — a restart must relaunch the same binary.
            server_path=self._config.server_path,
        )

    def allow_one_restart(self) -> None:
        """Let the next restart() launch once even though this manager's own
        restart budget is spent.

        The chat watchdog's recovery hold grants one attempt per interval once
        its budget of restarts is spent, and says so in the log. This count is
        reset only by a healthy start, so without the grant every one of those
        attempts was refused here before any launch, while the log promised a
        retry. The daemon passes the hold's grant on through this; a caller
        restarting in a loop is still refused after MAX_RESTART_ATTEMPTS.
        """
        self._restart_count = min(self._restart_count,
                                  MAX_RESTART_ATTEMPTS - 1)

    def _note_successful_start(self) -> None:
        """A healthy start ends the restart budget's count and the engine
        sequence: the next failure, if any, is a new episode."""
        self._restart_count = 0
        self._engines_tried.clear()

    def _advance_engine(self) -> bool:
        """Move to the next engine on the preference ladder. True if it moved.

        WHY THIS EXISTS. A restart relaunches the SAME binary, because the
        device pin was computed in that binary's device namespace. That is
        right when the server died for a reason the binary is not responsible
        for. It is exactly wrong when the binary itself is what cannot run
        here: the HIP build carries device code only for the architectures it
        was compiled for and SEGFAULTS at model load on anything else, so
        relaunching it three times spends the whole restart budget on an engine
        that was never going to start, the watchdog gives up, and the assistant
        goes silent on a machine that had a working Vulkan engine installed the
        entire time.

        So a start failure that looks like the engine's own failure drops to
        the next rung instead. Returns False when there is no next rung, and
        the caller then fails loudly — a ladder with nothing below it is the end
        of the line, not a reason to loop.
        """
        if self._config is None:
            return False
        try:
            from intergen.serving_device import (next_engine_after,
                                                 select_serving_engine)
        except Exception as e:                        # pragma: no cover
            log.warning("engine ladder unavailable (%s)", e)
            return False

        # A saved configuration that carries no server path names no rung, so
        # there is nothing to advance from. Reached on the start path, which
        # asks the ladder for configurations restart() never saw.
        current = getattr(self._config, "server_path", None)
        if current is None:
            return False
        current_engine = None
        try:
            from intergen.serving_device import ENGINE_SERVER_PATHS
            for engine, path in ENGINE_SERVER_PATHS.items():
                if current and path == current:
                    current_engine = engine
                    break
        except Exception:                             # pragma: no cover
            pass

        if current_engine:
            self._engines_tried.add(current_engine)
        # The pin currently in force is what the gate must be asked about: on
        # the first drop that is the operator's configured card, and after a
        # drop it is None because the pin was cleared below and the new engine
        # selects for itself. Asking without it let the ladder judge a
        # DIFFERENT card than the one that would serve, and offer back an
        # engine the per-card gate had just declined (measured 2026-09-19).
        nxt = next_engine_after(current_engine, tried=self._engines_tried,
                                device_pin=getattr(self._config, "device",
                                                   None))
        if nxt is None:
            log.error("no engine left below %s — the preference ladder is "
                      "exhausted", current_engine or current or "the current "
                      "engine")
            return False
        engine, path = nxt
        if path == current:
            return False
        log.warning("engine %s failed to start; dropping to %s (%s)",
                    current_engine or current or "unknown", engine, path)
        # The device pin belongs to the OLD binary's device namespace — device
        # names are backend-local, so carrying "Vulkan1" onto a different
        # engine would pin to whatever that name happens to mean there, or to
        # nothing. It is re-resolved BY ADDRESS into the new engine's own
        # namespace, which keeps the operator on the card they named; when the
        # card cannot be matched there the pin is dropped and the reason is
        # logged, and the new engine selects for itself. Carrying the raw name
        # across was measured on 2026-09-19: llama-server exited 1 with
        # "invalid device: ROCm0" on every attempt.
        new_device = None
        new_device_pci = None
        if getattr(self._config, "device", None):
            try:
                from intergen.serving_device import (
                    resolve_device_pin_for_engine)
                resolved = resolve_device_pin_for_engine(
                    self._config.device, path)
                new_device = resolved.name
                new_device_pci = resolved.pci_id
                log.info("device pin on the new engine: %s", resolved.reason)
            except Exception as e:                    # pragma: no cover
                log.warning("could not re-resolve the device pin for %s (%s); "
                            "the new engine will select for itself", engine, e)
        self._config = replace(self._config, server_path=path,
                               device=new_device, device_pci=new_device_pci)
        return True

    def _step_down_after_device_memory_failure(self) -> bool:
        """Plan fewer layers after a start that died because the CARD ran out
        of memory. True if the saved plan changed.

        WHY THIS EXISTS. The plan is a calculation, and a calculation can be
        wrong about a card: other programs hold some of its memory, a driver
        keeps more than it says. When the engine then dies allocating on the
        card, starting it again with the SAME layers dies the same way, every
        attempt and every watchdog restart, until the restart budget is spent
        and the assistant never serves. Measured on a 4 GB card: seven such
        deaths per daemon start, each the same allocation failing.

        THE STEP. A plan that put every layer on the card is started again with
        half of the model's layers (the count the dying engine printed, else
        the model's own header); a plan that already put only some there is
        started on the processor. Two steps at most, each a smaller plan, so it
        always ends. The step is logged with the engine's own line, and the
        stepped plan is saved, so later restarts relaunch the plan that came up.

        NOT STEPPED DOWN: a failure that is not device memory (no smaller plan
        fixes it); a start already on the processor; and a layer count the
        configuration pins, which is honoured as written (resolve_gpu_layers).
        """
        cfg = self._config
        if cfg is None or self._last_failure is not StartFailure.UNHEALTHY:
            return False
        evidence = device_memory_failure_line(self._exit_stderr)
        if evidence is None or cfg.gpu_layers <= 0:
            return False
        pinned = _configured_layer_pin()
        if pinned is not None:
            log.warning("the engine ran out of device memory with %d layers "
                        "asked for on the card (%s); llama_server.gpu_layers=%d "
                        "is the configured count and is honoured as written, so "
                        "the plan is not stepped down", cfg.gpu_layers,
                        evidence, pinned)
            return False
        units = self._units_of_the_failed_load()
        if units and cfg.gpu_layers >= units and units // 2 > 0:
            fewer = units // 2
        else:
            fewer = 0
        asked = ("every layer" if units is None or cfg.gpu_layers >= units
                 else f"{cfg.gpu_layers} of {units} layers")
        now = (f"with {fewer} of {units} layers on the card" if fewer
               else "on the processor")
        log.warning("the engine ran out of device memory with %s planned on "
                    "the card (%s); starting it again %s", asked, evidence,
                    now)
        self._config = replace(cfg, gpu_layers=fewer)
        self._exit_stderr = ""
        return True

    def _units_of_the_failed_load(self) -> int | None:
        """What --n-gpu-layers counts for the model that just failed to load:
        the dying engine's own "offloaded N/M layers" figure, else the model's
        header (gpu_offload.offloadable_units), else None."""
        _offloaded, total = self._parse_offload(self._exit_stderr)
        if total:
            return total
        try:
            from intergen.gguf import block_count
            from intergen.gpu_offload import offloadable_units
            blocks = block_count(self._config.model_path)
        except Exception:                             # noqa: BLE001
            return None
        return offloadable_units(blocks) if blocks else None

    # The gaps between the attempts retry_transient_start makes, in seconds.
    # Short enough that a daemon start is not visibly held open, long enough for
    # the case this exists for: a device released by the process that just
    # stopped, which is free within a couple of seconds. Two gaps for three
    # attempts, seven seconds in total.
    TRANSIENT_RETRY_BACKOFF_S = (2.0, 5.0, 10.0)

    def retry_transient_start(self, *, attempts: int = 3,
                              sleep=time.sleep) -> bool:
        """Start from the saved configuration, retrying a TRANSIENT failure.

        WHY THIS EXISTS. A chat model server that failed once used to be down for
        the life of the daemon: the caller dropped the manager, which also removed
        the watchdog that could have recovered it, and nothing tried again.
        Measured on a dual-GPU workstation 2026-08-26 — a start eleven seconds
        after a model re-drive released the same card recorded UNHEALTHY and the
        assistant answered nothing for two and a half hours, while the identical
        command run by hand later loaded and served normally.

        Only a failure the taxonomy calls transient is retried (StartFailure.
        is_transient); anything else returns immediately so an absent model file
        or an integrity failure degrades honestly instead of spending the budget.
        `sleep` is injected so a test can assert the back-off without waiting it
        out.

        WHEN ONE ENGINE IS SPENT, THE LADDER IS ASKED. A binary that cannot run
        on this machine fails identically on every attempt, so spending the whole
        budget on it and then giving up leaves the assistant silent beside an
        engine that would have served. _advance_engine() already knew how to drop
        a rung, but only restart() asked it — and a server that never started has
        nothing for the watchdog to restart until two health checks have failed.
        Measured 2026-09-17 on an installed 4 GB NVIDIA laptop whose CUDA engine
        aborts at model load: 105 seconds of silence on every boot, ended by the
        watchdog rather than by the start. The start now asks for itself, so the
        next rung costs the attempts on one engine instead of a watchdog cycle.

        A START THAT DIED FOR DEVICE MEMORY IS NOT REPEATED ON THE SAME PLAN —
        the caller's own start included, which is how the daemon arrives here
        (_step_down_after_device_memory_failure).
        """
        self._step_down_after_device_memory_failure()
        while True:
            if self._attempt_start_on_this_engine(attempts, sleep):
                return True
            # This engine did not come up. If that was the engine's own failure
            # and the ladder has a rung below, the attempts start again there;
            # _engines_tried makes the walk finite.
            if (self._last_failure in _ENGINE_LEVEL_FAILURES
                    and self._advance_engine()):
                log.info("starting on the next engine")
                continue
            log.error("llama-server did not start after %d attempts; last "
                      "failure %s: %s", attempts, self._last_failure.name,
                      self._last_error)
            return False

    def _attempt_start_on_this_engine(self, attempts, sleep) -> bool:
        """The attempt budget for ONE engine. True if the server came up.

        Split out of retry_transient_start so the ladder walk above reads as
        what it is; the retry rules inside are unchanged, except that a start
        that died for device memory is followed by a smaller plan rather than
        a repeat of the same one.
        """
        attempts = max(1, attempts)
        attempt = 1
        while True:
            if self.start_saved_config():
                if attempt > 1:
                    log.info("llama-server started on attempt %d/%d — the first "
                             "failure was transient", attempt, attempts)
                return True
            failure = self._last_failure
            # A smaller plan is a different start, not a repeat of this one: it
            # spends no attempt and waits out no back-off. It is bounded by
            # itself (each step plans fewer layers, down to the processor).
            if self._step_down_after_device_memory_failure():
                continue
            if not failure.is_transient:
                log.info("start failed with %s, which a retry cannot fix — "
                         "not retrying", failure.name)
                return False
            if attempt >= attempts:
                return False
            gap = self.TRANSIENT_RETRY_BACKOFF_S[
                min(attempt - 1, len(self.TRANSIENT_RETRY_BACKOFF_S) - 1)]
            log.warning("llama-server start attempt %d/%d failed with %s (%s); "
                        "retrying in %.0fs", attempt, attempts, failure.name,
                        self._last_error, gap)
            sleep(gap)
            attempt += 1

    def restart(self) -> bool:
        """Stop and restart with the same configuration."""
        if self._config is None:
            self._last_error = "No previous configuration to restart with"
            log.error(self._last_error)
            return False

        self._restart_count += 1
        if self._restart_count > MAX_RESTART_ATTEMPTS:
            self._last_error = (
                f"Max restart attempts ({MAX_RESTART_ATTEMPTS}) exceeded"
            )
            log.error(self._last_error)
            return False

        log.info("Restarting llama-server (attempt %d/%d)",
                 self._restart_count, MAX_RESTART_ATTEMPTS)
        self.stop()

        # The relaunch, first on the engine this restart began with and then,
        # once, on the next engine. On EITHER engine a relaunch that died
        # because the card ran out of memory is followed by fewer layers inside
        # this one restart, so the watchdog's budget is not spent relaunching a
        # plan the card cannot hold; the next engine used to be started once
        # and left at the plan that had just died.
        for on_the_next_engine in (False, True):
            if on_the_next_engine:
                # The relaunch failed. If the failure is the engine's own — it
                # never came up at all — try the next engine rather than
                # spending the rest of the budget on a binary that cannot run
                # here.
                if not (self._last_failure in _ENGINE_LEVEL_FAILURES
                        and self._advance_engine()):
                    return False
                log.info("retrying the restart on the next engine")
            if self.start_saved_config():
                return True
            while self._step_down_after_device_memory_failure():
                if self.start_saved_config():
                    return True
        return False

    def health(self) -> ServerHealth:
        """Check server health via GET /health endpoint."""
        if not self.is_running():
            return ServerHealth(
                running=False,
                model_loaded=False,
                last_error=self._last_error,
            )

        port = self._config.port if self._config else 8080

        try:
            req = urllib.request.Request(f"http://{engine_key.ENGINE_HOST}:{port}/health")
            with urllib.request.urlopen(req, timeout=HEALTH_CHECK_TIMEOUT) as resp:
                data = json.loads(resp.read())

            uptime = time.time() - self._start_time if self._start_time else 0.0
            status = data.get("status", "")

            return ServerHealth(
                running=True,
                model_loaded=status == "ok",
                uptime_seconds=round(uptime, 1),
                requests_served=self._requests_served,
                last_error=None if status == "ok" else f"status: {status}",
            )
        except Exception as e:
            return ServerHealth(
                running=True,  # process is alive, but health check failed
                model_loaded=False,
                uptime_seconds=time.time() - self._start_time if self._start_time else 0.0,
                last_error=f"Health check failed: {e}",
            )

    @property
    def last_failure(self) -> StartFailure:
        """Structured reason the most recent start() failed (StartFailure.NONE
        when it succeeded or has not run). The daemon classifies an integrity
        failure on this rather than by string-matching last_error."""
        return self._last_failure

    @property
    def last_error(self) -> str | None:
        """Human-readable detail of the most recent failure (pairs with
        last_failure for the daemon's conspicuous integrity-failure message)."""
        return self._last_error

    @property
    def pid(self) -> int | None:
        """OS PID of the running llama-server subprocess, or None if stopped."""
        return self._process.pid if self._process else None

    @property
    def context_size(self) -> int:
        """Configured context window in tokens, or 0 if never started."""
        return self._config.context_size if self._config else 0

    @property
    def model_name(self) -> str:
        """Friendly model name derived from the served GGUF path."""
        if self._config and self._config.model_path:
            return Path(self._config.model_path).stem
        return "—"

    def get_endpoint(self) -> str:
        """Return the server's chat completions endpoint URL."""
        port = self._config.port if self._config else 8080
        return f"http://{engine_key.ENGINE_HOST}:{port}/v1/chat/completions"

    def get_embedding_endpoint(self) -> str:
        """Return the server's OpenAI-compatible embeddings endpoint URL."""
        port = self._config.port if self._config else 8080
        return f"http://{engine_key.ENGINE_HOST}:{port}/v1/embeddings"

    def is_ready(self) -> bool:
        """True when this launch has answered /health as our own child.

        RUNNING means a process exists; READY means it has loaded its model and
        will answer. The two are minutes apart for a cold model file, and the
        gap is where the blind request timeouts lived.
        """
        return self._ready.is_set()

    def _mark_ready(self) -> None:
        """Declare that this manager is serving: ready, and no longer stopping.

        Used by the health wait at the end of a successful launch, and by
        callers and tests that drive embed() with a transport of their own.
        Clearing the stop marker HERE, in the one place readiness is declared,
        is what keeps a single deliberate stop from lowering the level of every
        later failure for the rest of the process's life.
        """
        self._ready.set()
        self._stopping = False

    def _await_ready(self, budget: float) -> bool:
        """Wait up to ``budget`` seconds for readiness. Never longer."""
        from intergen import turn_wait
        turn_wait.check("Embedding readiness")
        if self._ready.is_set():
            return True
        if budget <= 0:
            return False
        return turn_wait.wait_event(self._ready, budget, label="Embedding readiness")

    def wait_until_ready(self, timeout: float | None = None) -> bool:
        """Block until this server is ready, or the timeout passes.

        For a caller that legitimately has to wait out a model load — the
        daemon's own startup and self-heal paths, which start the server and
        then want its vectors — as opposed to embed(), which is on the request
        path and degrades in milliseconds instead.
        """
        budget = self._startup_budget if timeout is None else timeout
        return self._await_ready(budget)

    def _post_json(self, path: str, obj: dict, timeout: float):
        """POST a JSON body to one of this server's endpoints; None on failure."""
        port = self._config.port if self._config else 8080
        url = f"http://{engine_key.ENGINE_HOST}:{port}{path}"
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(obj).encode(),
                headers={"Content-Type": "application/json", **self.headers_for(url)},
            )
            from intergen import turn_wait
            with turn_wait.open_http(req, timeout=timeout,
                                     label="Embedding " + path) as resp:
                return json.loads(resp.read())
        except Exception as e:  # noqa: BLE001 — degrade, never crash a caller
            log.debug("%s request failed: %s", path, e)
            return None

    def _fit_to_context(self, texts: list[str], timeout: float) -> list[str]:
        """Shorten any input this server cannot process, and say so.

        The server refuses an input longer than its physical batch, which this
        manager sizes to the context. Anything longer has to be shortened by
        SOMEONE: doing it here, deliberately and in the log, is the difference
        between a shortened answer and an HTTP 500 that drops retrieval to
        keyword-only without telling the user anything.

        The cheap pre-filter is exact rather than a guess: a token is at least
        one character, so a text shorter than the context IN CHARACTERS cannot
        exceed it in tokens and is sent untouched. Only a text at or above that
        length pays for a /tokenize round trip, and the server's own tokenizer —
        not an estimate — decides. A small margin is left for whatever special
        tokens the model adds.
        """
        limit = self._config.context_size if self._config else 0
        if limit <= 0:
            return texts
        budget = max(1, limit - EMBED_TOKEN_MARGIN)
        out: list[str] = []
        for text in texts:
            if len(text) < limit:
                out.append(text)
                continue
            tok = self._post_json("/tokenize", {"content": text}, timeout)
            tokens = tok.get("tokens") if isinstance(tok, dict) else None
            if not isinstance(tokens, list) or len(tokens) <= budget:
                # Either it fits, or the server would not tell us — send it as
                # the author wrote it and let the server answer for itself.
                out.append(text)
                continue
            back = self._post_json("/detokenize", {"tokens": tokens[:budget]},
                                   timeout)
            shortened = back.get("content") if isinstance(back, dict) else None
            if not isinstance(shortened, str) or not shortened:
                # Cannot shorten on token boundaries; fall back to a character
                # cut at the budget, which is under the limit by construction.
                shortened = text[:budget]
            log.warning(
                "embed(): an input of %d tokens is longer than this embedding "
                "server's %d-token context — shortened to %d tokens (the tail "
                "was dropped) so the request is answered instead of refused",
                len(tokens), limit, budget)
            out.append(shortened)
        return out

    def embed(self, texts: list[str], *,
              timeout: float = 30.0,
              ready_timeout: float | None = None) -> list[list[float]] | None:
        """Embed a batch of texts via the local llama-server /v1/embeddings.

        AI-12: replaces the sentence-transformers/torch/huggingface stack — the
        same nomic-embed-text-v1.5 model, served as GGUF by an --embedding
        llama-server instance, reached over stdlib urllib (no PyPI/SDK, the
        same transport llm.py + health() already use). Returns one vector per
        input text (order preserved), or None on failure so the caller can
        degrade rather than crash.
        """
        if not texts:
            return []
        if not self.is_running():
            # By-design state, not an anomaly: callers degrade on None and the
            # semantic layer retains pending intents for recovery. One line per
            # down-episode; INFO before the first start (the deliberate
            # first-boot/onboarding hold), WARNING when a previously-started
            # server is down; repeats at DEBUG.
            if not self._embed_notrunning_logged:
                self._embed_notrunning_logged = True
                if not self._start_time:
                    log.info(
                        "embed() called before the embedding server has "
                        "started (expected during the first-boot/onboarding "
                        "window) — embeddings degrade until it is up; "
                        "repeats logged at DEBUG")
                else:
                    log.warning(
                        "embed() called but the embedding server is not "
                        "running — embeddings degrade; repeats logged at "
                        "DEBUG")
            else:
                log.debug("embed() called but embedding server is not running")
            return None

        # A running server that has not finished loading answers nothing: the
        # request simply sits until it times out. Wait on readiness instead,
        # bounded by this launch's own model-load budget, and degrade with one
        # line if it does not arrive.
        budget = EMBED_READY_GRACE_S if ready_timeout is None else ready_timeout
        if not self._await_ready(budget):
            if not self._embed_notready_logged:
                self._embed_notready_logged = True
                log.warning(
                    "embed() skipped: the embedding server process is up but "
                    "has not answered /health yet (waited %.1fs) — embeddings "
                    "degrade until it is ready; repeats logged at DEBUG",
                    budget)
            else:
                log.debug("embed() skipped: embedding server not ready yet")
            return None

        texts = self._fit_to_context(texts, timeout)

        # One request per bounded slice, so no single request can outlive the
        # timeout while the server is still working on it.
        if len(texts) > EMBED_TEXTS_PER_REQUEST:
            log.info("embed(): %d texts sent as %d requests of at most %d, so "
                     "no single request outruns its %.0fs timeout",
                     len(texts),
                     -(-len(texts) // EMBED_TEXTS_PER_REQUEST),
                     EMBED_TEXTS_PER_REQUEST, timeout)
            out: list[list[float]] = []
            for i in range(0, len(texts), EMBED_TEXTS_PER_REQUEST):
                part = self._embed_one_request_tracked(
                    texts[i:i + EMBED_TEXTS_PER_REQUEST], timeout)
                if part is None:
                    # Partial results are not returned: a caller that asked for
                    # N vectors and gets fewer cannot line them up with its own
                    # inputs. Degrade whole, as before.
                    return None
                out.extend(part)
            return out
        return self._embed_one_request_tracked(texts, timeout)

    # ---- the one embedding slot, made observable ---------------------------
    #
    # WHY THIS EXISTS. The embedding server ships started with ``--parallel 1``
    # (see the ServerConfig comment above): it serves exactly one request at a
    # time. A second consumer that posts while the first request is in flight
    # is not served concurrently — it sits in the server's queue and spends its
    # own client timeout waiting, and if that timeout expires first the client
    # walks away while the server keeps working, leaving the slot busy for
    # whatever is asked next. That is the failure this module already documents
    # at the startup-batching comment, and it is the reason a BACKGROUND
    # consumer must be able to ask "is anything using the slot right now?"
    # before it starts.
    #
    # WHAT THIS IS NOT. It is not a serializer. Live callers are never made to
    # wait on it: they mark the slot as occupied if they can and post
    # regardless, so no user-facing path gains a lock it did not have before.
    # It is an honest occupancy MARKER for callers whose work is optional and
    # deferrable — today, the wiki index catching up between turns.
    #
    # WHAT IT CANNOT DO, stated rather than implied: a pass that has already
    # started can still overlap a live request that begins a moment later. The
    # check removes the case a background pass can control (do not START on a
    # busy slot); it cannot reserve the future. Background passes are bounded
    # in size and time for exactly that reason.
    def _init_embed_slot(self) -> None:
        """Create the embedding-slot occupancy marker.

        Separate from __init__ so a partially constructed manager — the shape
        several tests and recovery paths build with object.__new__ — can obtain
        this state without running full construction.
        """
        self._embed_slot = threading.Lock()

    @property
    def embedding_slot_free(self) -> bool:
        """True when no embedding request of ours is in flight.

        Answers False while a request is being made. A manager that never had
        its slot state initialised answers True: an unknown slot must not
        permanently block a deferrable caller, and the marker is created in
        __init__ for every manager the daemon builds.
        """
        slot = getattr(self, "_embed_slot", None)
        if slot is None:
            return True
        return not slot.locked()

    def _embed_one_request_tracked(self, texts: list[str],
                                   timeout: float) -> list[list[float]] | None:
        """``_embed_one_request`` with the slot marked occupied for its duration.

        Every request this manager makes goes through here, so
        ``embedding_slot_free`` reports on all of them and not merely on the
        ones a particular caller remembered to mark.
        """
        slot = getattr(self, "_embed_slot", None)
        if slot is None:
            return self._embed_one_request(texts, timeout)
        # Non-blocking on purpose: a live caller is never delayed by this
        # marker. If the slot is already marked, post anyway — the server, not
        # this lock, is the thing that serialises.
        marked = slot.acquire(blocking=False)
        try:
            return self._embed_one_request(texts, timeout)
        finally:
            if marked:
                slot.release()

    def _planned_teardown_this_request_died_in(self) -> str | None:
        """This manager's own reading of :func:`planned_teardown_of`."""
        return planned_teardown_of(self)

    def _embed_one_request(self, texts: list[str],
                           timeout: float) -> list[list[float]] | None:
        """One POST to /v1/embeddings. Vectors in input order, or None."""
        payload = json.dumps({"input": texts, "model": "embedding"}).encode()
        url = self.get_embedding_endpoint()
        try:
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json", **self.headers_for(url)},
            )
            from intergen import turn_wait
            with turn_wait.open_http(req, timeout=timeout, label="Embedding request") as resp:
                data = json.loads(resp.read())
        except Exception as e:  # noqa: BLE001 — network/parse; degrade, don't crash
            # A request that died inside a planned teardown is reported at
            # INFO and says which teardown; a request that died while there
            # was a server meant to answer it keeps its ERROR.
            planned = self._planned_teardown_this_request_died_in()
            if planned is None:
                log.error("embed() request failed: %s", e)
            else:
                log.info("embed() request did not complete: %s — %s; this "
                         "batch is left unembedded and the caller degrades",
                         e, planned)
            return None

        # OpenAI-compatible shape: {"data": [{"embedding": [...], "index": i}, ...]}.
        rows = data.get("data")
        if not isinstance(rows, list) or len(rows) != len(texts):
            log.error("embed() got %d rows for %d inputs",
                      len(rows) if isinstance(rows, list) else -1, len(texts))
            return None
        # Sort by index so vector order matches input order regardless of
        # server-side reordering, then extract the embedding vectors.
        try:
            ordered = sorted(rows, key=lambda r: r.get("index", 0))
            return [r["embedding"] for r in ordered]
        except Exception as e:  # noqa: BLE001 — untrusted response shape; degrade, don't crash
            # The response shape is not trusted (version mismatch / error envelope
            # / proxy), so any malformed row — a missing key (KeyError), a non-dict
            # row whose .get/.__getitem__ is absent (AttributeError/TypeError), etc.
            # — degrades to None rather than crashing the caller, matching the
            # network handler above. The row-count guard already caught the gross
            # shape errors; this is the per-row net.
            log.error("embed() malformed embedding rows: %s", e)
            return None

    def is_running(self) -> bool:
        """Return True if the server process is alive."""
        if self._process is None:
            return False
        return self._process.poll() is None

    def _find_server(self, device_pin: str | None = None,
                     cpu_pinned: bool = False,
                     embedding: bool = False) -> str | None:
        """Find the llama-server binary — engine-aware.

        The engine selector's choice (the per-vendor preference table over the
        engine builds actually present: CUDA /opt/llama-cpp-cuda, HIP
        /opt/rocm, Vulkan /usr/bin) is consulted first, so a box that carries
        a preferred engine variant launches THAT server rather than whichever
        binary the PATH finds. A caller that resolved the engine itself passes
        ``server_path`` to :meth:`start` instead and never reaches this
        fallback chain.

        ``device_pin`` is the ggml device name this start is pinning, and it is
        passed straight through to the selector, because the HIP architecture
        gate asks about the card that will be served on. Without it this call
        asked the AUTOMATIC selector while the launch used the pinned card — so
        on a machine where the pinned card is covered and the automatic one is
        not, this fallback declined an engine that would have worked, and logged
        a decision the launch then contradicted. Measured on a two-card
        workstation on 2026-09-18: with the pin on the covered card, the
        daemon's own resolution chose HIP and this call logged Vulkan in the
        same start.

        ``cpu_pinned`` says this start takes NO CARD: it runs with zero GPU
        layers, which is what makes the launch builder pass ``--device none``.
        It changes NOTHING about which engine is chosen — no device pin travels
        for such a start, which is already what happened, and the per-card
        architecture gate is asked in the ordinary no-pin way. What it changes
        is the log: one line is written BEFORE the selection saying what this
        start is, so the decline line that may follow is read as an answer
        about the machine rather than as a decision about a card this start
        uses. Without it, a shortened architecture record on a two-card
        workstation made the embedding server's start look like a refusal of an
        engine over a card that was never in question (measured 2026-09-18 and
        2026-09-19).

        Decided 2026-09-19: the gate STAYS consulted here. The engine binary
        enumerates every visible card when it starts, whatever ``--device none``
        then does about loading a model onto one, so "can this build cope with
        the cards in this machine" is a real question even for a start that
        pins none. Skipping it would trade a measured refusal for an
        expectation about how an uncovered card behaves during enumeration,
        which no machine in this project can currently test.

        ``embedding`` only names the start in that line, so a reader does not
        have to infer which of the two servers it is about.
        """
        import os
        import shutil
        if cpu_pinned:
            log.info(
                "engine selection for %s: CPU-pinned (--device none), no card "
                "is pinned; the per-card architecture gate is still asked "
                "about the card the automatic selection would take, because "
                "the engine binary enumerates every visible card at start",
                "the embedding server" if embedding else "a CPU-resident server")
        try:
            from intergen.serving_device import select_serving_engine
            engine, path = select_serving_engine(
                device_pin=None if cpu_pinned else device_pin)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                log.info("engine selector chose %s (%s)", engine, path)
                return path
        except Exception as e:
            log.warning("engine selection unavailable (%s); falling back to "
                        "path search", e)

        # Generic lookup — the pre-engine-selection behavior, kept as the
        # fail-safe floor.
        path = shutil.which("llama-server")
        if path:
            return path

        # Check common build locations
        candidates = [
            "/usr/local/bin/llama-server",
            "/usr/bin/llama-server",
            Path.home() / "llama.cpp" / "build" / "bin" / "llama-server",
            Path.home() / "builds" / "llama.cpp" / "build" / "bin" / "llama-server",
        ]
        for candidate in candidates:
            p = Path(candidate)
            if p.exists() and p.is_file():
                return str(p)

        return None

    @staticmethod
    def _listening_socket_inodes(port: int) -> set[str]:
        """Socket inodes in LISTEN state bound to ``port`` (IPv4 + IPv6).

        Read from /proc/net/tcp{,6} — stdlib + procfs only, no privilege and no
        psutil. The local-address column is hex ``IP:PORT``; LISTEN state is
        ``0A``. Used to detect a foreign holder (pre-launch) and to prove
        bind-ownership (post-health) so a stranger answering on the port can
        never be mistaken for our own child.
        """
        inodes: set[str] = set()
        hexport = f"{port:04X}"
        for path in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                with open(path) as f:
                    next(f, None)  # skip header
                    for line in f:
                        parts = line.split()
                        if len(parts) < 10 or parts[3] != "0A":  # 0A == LISTEN
                            continue
                        if parts[1].rsplit(":", 1)[-1].upper() == hexport:
                            inodes.add(parts[9])
            except OSError:
                continue
        return inodes

    @staticmethod
    def _pid_socket_inodes(pid: int) -> set[str]:
        """Socket inodes held by ``pid`` (from /proc/<pid>/fd symlinks)."""
        inodes: set[str] = set()
        fd_dir = f"/proc/{pid}/fd"
        try:
            for fd in os.listdir(fd_dir):
                try:
                    target = os.readlink(f"{fd_dir}/{fd}")
                except OSError:
                    continue
                if target.startswith("socket:["):
                    inodes.add(target[len("socket:["):-1])
        except OSError:
            pass
        return inodes

    def _port_has_listener(self, port: int) -> bool:
        """True if ANY process already listens on ``port`` (pre-launch guard)."""
        return bool(self._listening_socket_inodes(port))

    def _pid_owns_port(self, pid: int, port: int) -> bool:
        """True if the LISTEN socket on ``port`` is held by ``pid`` — proves the
        server answering on the port is OUR child, not a foreign holder."""
        return bool(
            self._listening_socket_inodes(port) & self._pid_socket_inodes(pid)
        )

    def owns_port(self) -> bool:
        """True if OUR running child owns the LISTEN socket on its configured port.

        The periodic-probe analogue of the startup bind-ownership gate in
        _wait_for_healthy: GET /health proves SOMETHING answers on the port, not
        that it is our child. A foreign holder (the GDM greeter session's own
        InterGen daemon, on the fixed-port cold-boot collision) answers /health
        green — without this the watchdog's PERIODIC health probe would read that
        foreign green as healthy and never rebind our server, leaving the startup
        check ownership-aware but the periodic check not. Fails closed (procfs
        unreadable → not owned); the watchdog's 2-consecutive-failure requirement
        de-bounces a one-off /proc read race so a genuinely-healthy child is not
        needlessly restarted.
        """
        if not self.is_running():
            return False
        pid = self._process.pid if self._process else None
        port = self._config.port if self._config else 8080
        return pid is not None and self._pid_owns_port(pid, port)

    # --- PI-Z27 facet (i): verified-ownership reap of our own stale server -----
    #
    # The pre-launch guard above refuses ANY port listener. That is right for a
    # foreign holder but strands us when the holder is OUR OWN llama-server whose
    # handle we lost — a crash-looped child, or (after a daemon restart, when
    # self._process is None) an orphan the prior incarnation left behind. Without
    # a reap path, start() refuses forever and the watchdog exhausts its 3
    # restarts. These helpers identify a holder as ours by VERIFIED ownership
    # (kernel-resolved exe + our exact model + our exact port — the security
    # posture: verify, never assume from the port) and reap ONLY our own; a foreign
    # holder, or a LIVE peer daemon's in-use server, is refused and never killed.
    # A different-uid holder (a DynamicUser greeter orphan) is unreadable AND
    # unkillable from an unprivileged daemon, so it correctly reads as foreign
    # here and is handled by PREVENTION (_die_with_parent), not by this reap.

    def _pids_listening_on_port(self, port: int) -> set[int]:
        """PIDs (readable by us — our own uid) holding a LISTEN socket on
        ``port``. Inverts the port->socket-inode map against each process's held
        socket inodes; a cross-uid holder's /proc/<pid>/fd is unreadable so it
        does not appear (correct — we could neither inspect nor kill it)."""
        target = self._listening_socket_inodes(port)
        if not target:
            return set()
        pids: set[int] = set()
        try:
            entries = os.listdir("/proc")
        except OSError:
            return pids
        for entry in entries:
            if not entry.isdigit():
                continue
            pid = int(entry)
            if self._pid_socket_inodes(pid) & target:
                pids.add(pid)
        return pids

    @staticmethod
    def _proc_cmdline(pid: int) -> list[str]:
        """argv of ``pid`` from /proc/<pid>/cmdline (NUL-separated), or []."""
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                raw = f.read()
        except OSError:
            return []
        return [a.decode(errors="replace") for a in raw.split(b"\0") if a]

    @staticmethod
    def _proc_exe_name(pid: int) -> str | None:
        """basename of the kernel-resolved /proc/<pid>/exe (cannot be spoofed by
        argv rewriting), or None if unreadable (different uid / process gone)."""
        try:
            return os.path.basename(os.readlink(f"/proc/{pid}/exe"))
        except OSError:
            return None

    @staticmethod
    def _proc_ppid(pid: int) -> int | None:
        """Parent PID from /proc/<pid>/status (PPid:), or None if unreadable."""
        try:
            with open(f"/proc/{pid}/status") as f:
                for line in f:
                    if line.startswith("PPid:"):
                        return int(line.split()[1])
        except (OSError, ValueError, IndexError):
            return None
        return None

    @staticmethod
    def _argv_has_opt(argv: list[str], opt: str, val: str) -> bool:
        """True if argv contains ``opt`` immediately followed by ``val`` — the
        space-separated form the launch builder emits (['--port', '8080'])."""
        for i in range(len(argv) - 1):
            if argv[i] == opt and argv[i + 1] == val:
                return True
        return False

    def _is_our_llama_server(self, pid: int, port: int,
                             model_path: str) -> bool:
        """VERIFY (never assume from the port) that ``pid`` is one of OUR own
        llama-server processes serving ``model_path`` on ``port``.

        Identity signal: the kernel-resolved exe basename is ``llama-server``
        (unspoofable) OR argv[0]'s basename is ``llama-server`` (covers an
        unreadable exe; an impostor rewriting argv to our binary is, at worst,
        killed — never an information exposure, and it is squatting our port
        under our name). AND argv must carry ``--port <port>`` and
        ``--model <model_path>``, so we only ever reap the holder of THIS port
        serving OUR model — never some other llama-server. A genuinely foreign
        holder (nginx, a stranger) matches none of this and is refused, never
        killed (the fail-safe: an unverifiable holder is treated as foreign)."""
        cmd = self._proc_cmdline(pid)
        if not cmd:
            return False
        exe = self._proc_exe_name(pid)
        argv0 = os.path.basename(cmd[0])
        if exe != "llama-server" and argv0 != "llama-server":
            return False
        return (self._argv_has_opt(cmd, "--port", str(port))
                and self._argv_has_opt(cmd, "--model", model_path))

    def _has_live_peer_daemon_parent(self, pid: int) -> bool:
        """True iff ``pid``'s parent is a LIVE InterGen daemon that is NOT us —
        i.e. the holder is another daemon's in-use server (the cold-boot GDM
        greeter collision: the greeter session's own daemon holds 8080 and is
        still up). Such a holder is REFUSED and waited out, never reaped — killing
        a live peer's server would start a port fight (the behavior the existing
        pre-launch refusal was built to preserve). Everything else — parent is us
        (our own lost-handle child), or init / systemd / dead (an orphan whose
        managing daemon is gone) — is reapable."""
        ppid = self._proc_ppid(pid)
        if ppid is None or ppid <= 1:
            return False                      # reparented to init -> orphan
        if ppid == os.getpid():
            return False                      # OUR own child (lost handle) -> reap
        pcmd = self._proc_cmdline(ppid)
        if not pcmd:
            return False                      # parent already dead -> orphan
        joined = " ".join(pcmd)
        return ("intergen" in joined
                and ("python" in joined or "/usr/bin/intergen" in joined))

    def _await_port_bindable(self, port: int) -> bool:
        """Poll until (127.0.0.1, ``port``) actually accepts a bind, or the
        bounded retry budget is spent.

        The probe MUST predict the child's bind, which means it must use the
        child's socket options. It sets SO_REUSEADDR because **llama-server sets
        it** (its HTTP server does so when it creates the listening socket), and
        the probe is only useful insofar as it is faithful to that.

        This was measured, not assumed. The probe previously omitted SO_REUSEADDR
        on the stated premise that a bare bind was "exactly llama-server's own
        bind". That premise was wrong, and it inverted the probe's purpose: a
        just-stopped server leaves its served connections in TIME_WAIT on the
        serving port for the kernel's 60s timeout, a bare bind() refuses while
        any of them remain, and llama-server itself binds straight over them in
        ~0.1s. So the probe was refusing to start a child that would have started
        fine — burning the whole retry budget and reporting the port unusable on
        a restart the child could have served immediately.

        SO_REUSEADDR narrows this to exactly the lingering-TIME_WAIT case and
        does NOT weaken the gate: it never permits a bind while another socket is
        actively LISTENING on the same address and port (that would require
        SO_REUSEPORT, which is deliberately not set). A genuine port owner is
        still refused here, and _port_has_listener / _reap_stale_owner still own
        that case.

        THE WAIT IS SIZED AGAINST A REAL TEARDOWN. It began as ~11.5s, chosen
        against a settle window of about 12 seconds. That is the right size for
        a TIME_WAIT drain and far too small for the other thing that holds this
        port: a SIGKILLed server whose exit is stuck in the GPU driver's close
        path, measured on this hardware still holding the port 98 seconds after
        the kill. The schedule now covers GPU_TEARDOWN_BUDGET_S. It costs a
        healthy start nothing — a free port binds on the first probe, with no
        sleep at all — and it is still BOUNDED, so the caller always gets an
        answer and the watchdog thread always reaches its next health check.

        True as soon as the port binds; False once the budget is spent (the
        caller fails LOUD)."""
        schedule = _bind_backoff_schedule()
        attempts = len(schedule) + 1
        for attempt in range(1, attempts + 1):
            probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            # Match the child's bind semantics; see the docstring for why this
            # is required for the probe to predict anything at all.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", port))
            except OSError as e:
                if attempt == attempts:
                    log.error("port %d still not bindable after %d attempts "
                              "spanning %.1fs (%s) — a prior socket has not "
                              "released", port, attempt, sum(schedule), e)
                    return False
                delay = schedule[attempt - 1]
                log.warning("port %d not yet bindable (attempt %d/%d: %s) — "
                            "waiting %.1fs for the socket to release", port,
                            attempt, attempts, e, delay)
                time.sleep(delay)
                continue
            finally:
                probe.close()
            if attempt > 1:
                log.info("port %d became bindable on attempt %d", port, attempt)
            return True
        return False

    def _reap_stale_owner(self, port: int, model_path: str) -> bool:
        """Recover ``port`` from OUR OWN stale/orphaned llama-server (PI-Z27
        facet i). Returns True iff the port is now free to bind; False iff a
        holder must be REFUSED (a genuinely foreign process, or a live peer
        daemon's server — neither is ever killed). Called only when
        _port_has_listener(port) is already True."""
        holders = self._pids_listening_on_port(port)
        if not holders:
            return True                       # raced free between check and here
        ours: list[int] = []
        for pid in holders:
            if self._is_our_llama_server(pid, port, model_path):
                ours.append(pid)
            else:
                log.error(
                    "port %d is held by a process that is NOT our llama-server "
                    "(pid %d, exe=%s) — refusing to launch and refusing to kill "
                    "a foreign holder", port, pid, self._proc_exe_name(pid))
                return False
        for pid in ours:
            if self._has_live_peer_daemon_parent(pid):
                log.warning(
                    "port %d is held by a LIVE peer InterGen daemon's "
                    "llama-server (pid %d) — refusing; the watchdog retries once "
                    "the peer (e.g. a GDM greeter session) frees it", port, pid)
                return False
            log.warning(
                "reaping our own STALE/ORPHANED llama-server (pid %d) holding "
                "port %d — its managing daemon is gone (or we lost its handle); "
                "killing it and taking over the port", pid, port)
            self._kill_pid(pid)
        if self._port_has_listener(port):
            log.error("reaped our stale server(s) on port %d but the port is "
                      "still held — refusing", port)
            return False
        return True

    def _kill_pid(self, pid: int) -> None:
        """SIGTERM then (after REAP_GRACE) SIGKILL a pid we hold no Popen handle
        for (a lost-handle own child or an orphan). Best-effort: a permission /
        already-gone race just ends the attempt (the caller re-checks the port).
        Reaps the zombie if it turns out to be our direct child."""
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            return                            # already gone / not permitted
        deadline = time.time() + REAP_GRACE
        while time.time() < deadline:
            if not self._pid_alive(pid):
                break
            time.sleep(0.1)
        if self._pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        try:
            os.waitpid(pid, os.WNOHANG)       # reap if it was our child
        except OSError:
            pass                              # ChildProcessError etc.: not ours

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        """True if ``pid`` exists and is not a zombie (state != 'Z'). The state
        is the first field after the closing ')' in /proc/<pid>/stat, so the
        rsplit is robust to a comm containing spaces or parentheses."""
        try:
            with open(f"/proc/{pid}/stat") as f:
                fields = f.read().rsplit(")", 1)[-1].split()
        except OSError:
            return False
        return bool(fields) and fields[0] != "Z"

    def _verify_served_capabilities(self, port: int, *,
                                    expect_tools: bool,
                                    expect_vision: bool) -> bool:
        """Assert the running server actually ADVERTISES the declared capabilities.

        /health proves the process is up; it does NOT prove the tool-capable
        chat template or the vision projector loaded. GET /props and check the
        served capability flags (shape confirmed on the running InternVL server):
          - chat_template_caps.supports_tools — false means a toolless template
            loaded (the 0/33 fabrication hole the chat-template-file fix closes);
          - modalities.vision — false means the projector did not load, so the
            model would answer image turns blind.
        A miss fails the start with a structural integrity reason-code. If /props
        itself cannot be read we FAIL rather than assume served (fail-loud: an
        unverifiable capability is treated as absent, never as present).
        """
        if not (expect_tools or expect_vision):
            return True
        try:
            url = f"http://{engine_key.ENGINE_HOST}:{port}/props"
            req = urllib.request.Request(url, headers=self.headers_for(url))
            with urllib.request.urlopen(req, timeout=HEALTH_CHECK_TIMEOUT) as resp:
                data = json.loads(resp.read())
        except Exception as e:  # noqa: BLE001 — any /props read failure = can't confirm → fail-loud
            self._last_error = (
                f"could not read /props to verify served capabilities: {e}"
            )
            # Attribute the reason to the primary expectation; tools take
            # precedence (the chat server's core contract).
            self._last_failure = (
                StartFailure.TOOLS_NOT_ADVERTISED if expect_tools
                else StartFailure.VISION_NOT_ADVERTISED
            )
            log.error(self._last_error)
            return False

        if expect_tools:
            caps = data.get("chat_template_caps") or {}
            if not caps.get("supports_tools"):
                self._last_error = (
                    "served chat template does not advertise tool support "
                    "(/props chat_template_caps.supports_tools is false) — a "
                    "toolless template loaded; tool dispatch would silently "
                    "fabricate"
                )
                self._last_failure = StartFailure.TOOLS_NOT_ADVERTISED
                log.error(self._last_error)
                return False
        if expect_vision:
            mods = data.get("modalities") or {}
            if not mods.get("vision"):
                self._last_error = (
                    "served model does not advertise vision (/props "
                    "modalities.vision is false) — the projector did not load; "
                    "image turns would answer blind"
                )
                self._last_failure = StartFailure.VISION_NOT_ADVERTISED
                log.error(self._last_error)
                return False
        return True

    @staticmethod
    def _parse_offload(load_text: str) -> tuple[int | None, int | None]:
        """Extract (offloaded, total) layers from the final llama.cpp
        ``offloaded N/M layers to GPU`` summary line, or (None, None) if absent
        (a pure-CPU run prints none). Pure/text-only — unit-testable without a GPU.
        """
        if not load_text:
            return (None, None)
        last = None
        for last in _OFFLOAD_RE.finditer(load_text):
            pass
        if last is None:
            return (None, None)
        return (int(last.group(1)), int(last.group(2)))

    @staticmethod
    def _parse_offloaded_layers(load_text: str) -> int | None:
        """The N in the final ``offloaded N/M layers to GPU`` line, or None.
        Retained for the fatal offload gate; delegates to _parse_offload."""
        return LlamaManager._parse_offload(load_text)[0]

    # The backend name each engine serves under. The HIP build reuses the CUDA
    # code path, so its banner says "ggml_cuda_init: found N ROCm devices";
    # the name comes from the ENGINE, never from which word the banner prints
    # first.
    _ENGINE_BACKEND_NAMES = {"hip": "HIP/ROCm", "cuda": "CUDA",
                             "vulkan": "Vulkan"}

    @staticmethod
    def _engine_for_server_path(server_path: str | None) -> str | None:
        """The engine ("hip" / "cuda" / "vulkan") whose fixed server path is
        ``server_path``, or None for a path that is not one of the shipped
        engine binaries (a custom path)."""
        if not server_path:
            return None
        try:
            from intergen.serving_device import ENGINE_SERVER_PATHS
        except Exception:                             # pragma: no cover
            return None
        for engine, path in ENGINE_SERVER_PATHS.items():
            if path == server_path:
                return engine
        return None

    @staticmethod
    def _banner_backend(load_text: str) -> str | None:
        """The backend the load banner names, or None when it names none. The
        ROCm/HIP words are tested BEFORE the CUDA word they sit beside on the
        HIP build's own banner line."""
        low = (load_text or "").lower()
        for name, keys in (("HIP/ROCm", ("rocm", "hip")), ("Vulkan", ("vulkan",)),
                           ("CUDA", ("cuda",)), ("Metal", ("metal",)),
                           ("SYCL", ("sycl",))):
            if any(k in low for k in keys):
                return name
        return None

    @staticmethod
    def _parse_backend(load_text: str, offloaded: int | None,
                       engine: str | None = None) -> str:
        """Name the serving backend. The AUTHORITATIVE signals, in order:

        1. the offloaded count — a banner may report a device was FOUND yet
           still fall back to CPU (0 layers), so 0/None offload => 'CPU'
           whatever engine was launched;
        2. the SELECTED ENGINE (``engine``: the ladder's rung, resolved from
           the server binary that was launched) — hip => HIP/ROCm, cuda =>
           CUDA, vulkan => Vulkan;
        3. with no engine known (a custom server path), the accelerator the
           banner names, ROCm/HIP tested before CUDA.

        Status printed CUDA on a machine serving on the HIP engine (measured
        2026-09-04) because the HIP build's banner carries both words and the
        old parser walked a fixed list with CUDA first; the audit trail
        recorded the same wrong backend."""
        if not offloaded:  # None or 0 => nothing reached the GPU
            return "CPU"
        if engine in LlamaManager._ENGINE_BACKEND_NAMES:
            return LlamaManager._ENGINE_BACKEND_NAMES[engine]
        return LlamaManager._banner_backend(load_text) or "GPU"

    def _record_offload(self, port: int, gpu_layers: int,
                        expect_offload: bool) -> None:
        """PI-Z26: capture the serving reality (backend + offloaded/total) from the
        load banner and, when GPU acceleration was requested but not fully
        delivered, WARN loudly + glass-log the mismatch. Runs on every start so a
        silent CPU fallback is always conspicuous — independent of the fatal
        expect_offload gate (which only fires on the discrete tier)."""
        off, tot = self._parse_offload(self._startup_stderr)
        self._offload_requested = gpu_layers
        self._offloaded_layers = off
        self._total_layers = tot
        engine = self._engine_for_server_path(
            getattr(self._config, "server_path", None) if self._config else None)
        self._serving_backend = self._parse_backend(self._startup_stderr, off,
                                                    engine=engine)
        # The banner is the cross-check on the engine-derived name: a banner
        # that names a different accelerator than the engine launched is
        # reported, never hidden behind the engine's word.
        if off and engine in self._ENGINE_BACKEND_NAMES:
            named = self._banner_backend(self._startup_stderr)
            if named is not None and named != self._serving_backend:
                log.warning(
                    "serving backend cross-check: the %s engine was launched "
                    "(%s) but its load banner names %s — reporting the engine",
                    engine, self._serving_backend, named)
        fully = self._fully_offloaded(gpu_layers, off, tot)
        # The warning answers ONE question: did the card get what this launch
        # asked it for? It used to compare against EVERY layer instead, so a
        # launch that asked for 20 of 29 and got exactly 20 was reported as a
        # mismatch — in a sentence that also called 20 "all layers", called a
        # Vulkan backend not GPU-accelerated, and said the model would run on
        # the processor while twenty of its layers were on the card (measured
        # 2026-09-17 on an installed 4 GB NVIDIA laptop under the shipped
        # interim cap). A warning that contradicts the machine trains a reader
        # to skip the real ones.
        if gpu_layers > 0 and off is None:
            # An unreadable banner is not a clean start. Saying nothing here
            # would let "we could not tell" pass for "the card got the layers".
            log.warning(
                "GPU OFFLOAD UNVERIFIED (port %d): asked for %d layer(s) but "
                "the load banner did not say how many reached the card, so the "
                "offload could not be checked. Serving backend reported as %s.",
                port, gpu_layers, self._serving_backend)
        elif gpu_layers > 0 and self._offload_fell_short(gpu_layers, off, tot):
            asked = ("every layer" if tot and gpu_layers >= tot
                     else f"{gpu_layers} layer(s)")
            if off:
                log.warning(
                    "GPU OFFLOAD MISMATCH (port %d): asked for %s "
                    "(--n-gpu-layers %d) but llama-server offloaded %s/%s — "
                    "serving backend is %s, so some layers are on the card and "
                    "the rest are not. Likely VRAM is short for the context and "
                    "any vision projector this launch loads.",
                    port, asked, gpu_layers, off, tot, self._serving_backend)
            else:
                log.warning(
                    "GPU OFFLOAD MISMATCH (port %d): asked for %s "
                    "(--n-gpu-layers %d) but llama-server offloaded %s/%s — "
                    "nothing reached the card, serving backend is %s. Likely "
                    "the daemon cannot see the DRM nodes (PI-Z28 sandbox) or "
                    "VRAM is short. The model will run on CPU (unusably slow "
                    "for the big tiers).",
                    port, asked, gpu_layers, off, tot, self._serving_backend)
        detail = self.describe_offload(requested_layers=gpu_layers, offloaded=off,
                                       total=tot,
                                       backend=self._serving_backend)
        detail.update({"port": port, "expect_offload": expect_offload})
        glass.emit("engine", "offload_check", detail=detail)

    @staticmethod
    def _offload_fell_short(gpu_layers: int, offloaded: int | None,
                            total: int | None) -> bool:
        """True when FEWER layers reached the card than this launch asked for.

        Distinct from _fully_offloaded, which answers whether EVERY layer got
        there. A capped launch that was honoured exactly is not fully offloaded
        and is not a mismatch either; only the second question belongs in a
        warning. A request above the model's layer count (999 means "all") is
        satisfied by the whole model, and an unreadable banner (offloaded or
        total unknown) is not evidence of a shortfall.
        """
        if offloaded is None:
            return False
        wanted = min(gpu_layers, total) if total else gpu_layers
        return offloaded < wanted

    @staticmethod
    def _fully_offloaded(gpu_layers: int, offloaded: int | None,
                         total: int | None) -> bool:
        """True only when EVERY layer actually reached the graphics card.

        Corrected 2026-08-24. This used to answer True whenever zero layers were
        requested, on the reasoning that processor-only serving had got what it
        asked for. The field it feeds is read by a person diagnosing a slow
        machine, and it told them the card was in use while nothing was on it —
        the observability half of the offload defect. A deliberate
        processor-only configuration now has its OWN field
        (``cpu_only_by_request``) and no longer borrows this one.
        """
        return (offloaded is not None and total is not None
                and total > 0 and offloaded > 0 and offloaded >= total)

    @staticmethod
    def describe_offload(*, requested_layers: int, offloaded: int | None,
                         total: int | None, backend: str | None) -> dict:
        """The offload half of the health surface, as one record.

        One function builds it so the live report, the start-time record and any
        gate all read the same fields decided the same way.
        """
        requested = int(requested_layers or 0)
        return {
            "backend": backend,
            "requested_layers": requested_layers,
            "offloaded_layers": offloaded,
            "total_layers": total,
            "fully_offloaded": LlamaManager._fully_offloaded(
                requested, offloaded, total),
            "cpu_only_by_request": requested <= 0,
        }

    def offload_report(self) -> dict:
        """PI-Z26: the serving backend + requested/actual GPU offload, for Status.
        Makes a silent CPU fallback queryable (D-Bus Status) as well as logged."""
        return self.describe_offload(
            requested_layers=self._offload_requested,
            offloaded=self._offloaded_layers,
            total=self._total_layers,
            backend=self._serving_backend)

    @staticmethod
    def _offload_satisfied(offloaded_layers: int | None) -> bool:
        """Whether real GPU offload was confirmed.

        None (no offload line / unreadable) => NOT satisfied: an unverifiable
        claim is treated as unmet, the same fail-loud posture as the served-
        capability guard. 0 layers => pure CPU fallback => not satisfied. Any
        positive offload => GPU acceleration engaged.
        """
        return offloaded_layers is not None and offloaded_layers > 0

    def _read_startup_stderr(self) -> str:
        """Best-effort read (zero-timeout; never blocks the running server) of
        the child's buffered startup stderr.

        llama.cpp writes the model-load banner (including the offload summary) to
        stderr before the server answers /health, so by the time we get here the
        banner is sitting in the pipe buffer. Read what is available with a
        zero-timeout select so the running server is never stalled; never raise —
        an unreadable pipe returns "" so the offload check fails safe to the
        floor rather than crashing the launch. The live read is validated on the
        RTX 3070 at lane item 5.
        """
        proc = self._process
        if proc is None or proc.stderr is None:
            return ""
        try:
            fd = proc.stderr.fileno()
            chunks: list[bytes] = []
            # Drain whatever is buffered; stop as soon as no data is ready.
            while True:
                ready, _, _ = select.select([fd], [], [], 0)
                if not ready:
                    break
                data = os.read(fd, 65536)
                if not data:
                    break
                chunks.append(data)
            return engine_key.left_out(
                b"".join(chunks).decode(errors="replace"), self._key)
        except (OSError, ValueError, TypeError):
            # TypeError: a stderr object whose fileno() yields a non-integer
            # (seen with test doubles; conceivable with exotic file-likes).
            # The documented contract is NEVER raise — fail safe to "".
            return ""

    def _start_stderr_pump(self) -> None:
        """Start the runtime-stderr -> journal pump for the running child.

        Called once, on the healthy-start path, AFTER the startup banner is
        drained. From here the pump owns the child's stderr: it streams every
        subsequent line to the daemon logger (so runtime failures reach the
        journal, not just a PrivateTmp /tmp capture) and keeps the pipe drained
        so a spewing child cannot block on a full stderr buffer. The thread is a
        daemon and ends on EOF when the child exits; stop() joins it.
        """
        proc = self._process
        if proc is None or proc.stderr is None:
            return
        t = threading.Thread(target=self._pump_stderr, args=(proc,),
                              name="llama-stderr-pump", daemon=True)
        self._stderr_thread = t
        t.start()

    def _pump_stderr(self, proc: subprocess.Popen) -> None:
        """Read the child's stderr to EOF, echoing each line at INFO.

        Uses os.read on the raw fd (consistent with the startup drain, which
        already consumed the buffered banner via os.read — mixing that with a
        buffered readline would strand bytes). Splits on newlines so each llama
        line is one journal record. NEVER raises: a closed pipe on shutdown, or a
        test double whose fileno() is not a real fd, just ends the pump — the
        child lifecycle must not depend on the log pump surviving.
        """
        try:
            fd = proc.stderr.fileno()
        except (OSError, ValueError, TypeError, AttributeError):
            return
        key = self._key                     # this child's, whatever starts after it
        buf = b""
        while True:
            try:
                data = os.read(fd, 65536)
            except (OSError, ValueError):
                break                      # pipe closed (shutdown) — normal exit
            if not data:
                break                      # EOF: the child exited
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                text = engine_key.left_out(line.decode(errors="replace").rstrip(), key)
                if text:
                    log.info("llama-server[%s] %s", proc.pid, text)
        tail = engine_key.left_out(buf.decode(errors="replace").rstrip(), key)
        if tail:                            # a final unterminated line at exit
            log.info("llama-server[%s] %s", proc.pid, tail)

    def _verify_gpu_offload(self) -> bool:
        """Assert the model actually offloaded to the GPU (discrete tier only).

        Reads the llama.cpp load banner and confirms a positive offloaded-layer
        count. On failure records OFFLOAD_FAILED + a loud error so the daemon can
        fall to the 2B floor instead of serving an unusably-slow CPU-bound big
        model. Fails safe: an unreadable/absent offload line counts as NOT
        offloaded.
        """
        offloaded = self._parse_offloaded_layers(self._startup_stderr)
        if not self._offload_satisfied(offloaded):
            self._last_error = (
                f"GPU offload not confirmed (offloaded={offloaded}) — the "
                f"discrete tier expected GPU acceleration but the model did not "
                f"offload to the GPU; falling to the 2B floor rather than serve "
                f"an unusably-slow CPU-bound model"
            )
            self._last_failure = StartFailure.OFFLOAD_FAILED
            log.error(self._last_error)
            return False
        log.info("GPU offload confirmed: %d layers offloaded", offloaded)
        return True

    def _record_exit(self) -> None:
        """Record, once per launch, how the launched child ended: the signal
        or the status, how long after its start, and the engine's own last
        line, followed by its output from the end (FAILURE_STDERR_MAX_CHARS),
        which is where the engine states why. The dying output is kept whole
        for the step-down."""
        if self._exit_recorded or self._process is None:
            return
        self._exit_recorded = True
        stderr = ""
        if self._process.stderr:
            try:
                stderr = engine_key.left_out(
                    self._process.stderr.read().decode(errors="replace"), self._key)
            except (OSError, ValueError) as e:
                stderr = f"(its output could not be read: {e})"
        self._exit_stderr = stderr
        after = (f" {time.time() - self._start_time:.1f} s after it was started"
                 if self._start_time else "")
        self._last_error = (
            f"the engine {_exit_words(self._process.returncode)}{after}, "
            f"before it answered: {_engine_last_words(stderr)}. Its output "
            f"ends:\n{_failure_tail(stderr)}")
        log.error(self._last_error)

    def _wait_for_healthy(self, port: int) -> bool:
        """Poll the health endpoint until the server is ready.

        The deadline is the budget start() derived from the model being loaded,
        not a fixed constant — see startup_budget_seconds. It falls back to the
        floor for any caller that reaches here without a launch of its own.
        """
        deadline = time.time() + (self._startup_budget or STARTUP_TIMEOUT)

        while time.time() < deadline:
            # Check if process died
            if self._process and self._process.poll() is not None:
                self._record_exit()
                return False

            try:
                req = urllib.request.Request(f"http://{engine_key.ENGINE_HOST}:{port}/health")
                with urllib.request.urlopen(req, timeout=HEALTH_CHECK_TIMEOUT) as resp:
                    data = json.loads(resp.read())
                    if data.get("status") == "ok":
                        # Bind-ownership: a healthy /health answer proves SOMETHING
                        # on the port is up, NOT that it is OUR child. A foreign
                        # holder (the GDM greeter's daemon) answers ok in the
                        # window before our child's bind-failure-exit is observed —
                        # that race is the false-positive. Confirm our own child
                        # owns the listening socket before declaring ready. If not,
                        # keep polling: our child exits on its bind failure and the
                        # process-death check at the top of the loop returns False.
                        pid = self._process.pid if self._process else None
                        if pid is not None and self._pid_owns_port(pid, port):
                            return True
                        log.debug("port %d answers /health but is not owned by "
                                  "our child (pid %s) — not ready", port, pid)
            except Exception:
                pass  # Server not ready yet

            time.sleep(STARTUP_POLL_INTERVAL)

        return False
