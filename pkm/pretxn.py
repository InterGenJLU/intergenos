# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""pkm pre-transaction hook — fires BEFORE a package transaction mutates the
live filesystem, so an external agent can capture a restore point of exactly
the transaction's footprint first.

This is deliberately distinct from pkm/hooks.py. Every hook in that module —
the canonical content-triggered hooks and the archive `.scripts/` lifecycle
hooks alike — runs AFTER the package is deployed and the database transaction
commits. That is the correct time for depmod/ldconfig/daemon-reload, but it is
too late to record the pre-transaction state: pkm's tar deploy to the live root
happens before its own DB BEGIN/COMMIT, so a failed transaction can leave the
disk mutated while only the database rolls back. A restore-point-before-every-
transaction guarantee therefore needs a point that runs before the first byte
is written. pkm exposes it here and calls it from the top of the mutating
`cmd_install` / `cmd_upgrade` / `cmd_remove` verbs, before their per-package
loops.

Contract:

  - Handlers are executables placed in ``PRETXN_HANDLER_DIR``
    (``/usr/lib/pkm/pre-transaction.d/``). An ABSENT directory or one with NO
    executables is a NO-OP — pkm behaves exactly as it does today. Nothing in
    base pkm registers a handler; a backup engine (Chronicle) ships one.

  - Each handler is run once per transaction with a JSON document on stdin
    describing the footprint — the transaction verb, a human reason, the
    absolute paths whose CURRENT bytes the transaction will overwrite or
    delete, and the pkm database path — plus a stripped environment (the same
    ``HOOK_ENV_ALLOWLIST`` the lifecycle hooks use) carrying ``PKM_TXN_VERB``
    and ``PKM_TXN_REASON``.

  - Failure semantics (PRIME DIRECTIVE + the design's "never blocked" rule): a
    handler failure is LOUD but NON-FATAL. A backup safety net that cannot run
    must not stop the user from installing a security update, and the engine
    itself already degrades gracefully (it falls back to always-on local
    capture when the external target is absent). pkm names the failing handler
    loudly and proceeds. A hook that hard-blocks a transaction is not part of
    v1 by design — the engine falls back rather than refusing.

Only paths that currently EXIST have bytes to capture, so the footprint is the
outgoing side of the transaction: for an upgrade or a remove, the currently
installed files of the affected packages; for a fresh install, nothing but the
database (the reversal of a fresh install is the pkm.db diff, which the handler
reads from ``db_path``). A reinstall/forced install of an already-installed
package includes that package's current files, since those bytes are about to
be overwritten.
"""

import json
import os
import re
import select
import selectors
import signal
import subprocess
import sys
import time
from collections import namedtuple
from pathlib import Path

from . import progress, rootpaths
from .hooks import HOOK_ENV_ALLOWLIST

# Forensic-trace shim — defensive import (mirrors hooks.py).
try:
    from . import _trace
    _TRACE_AVAILABLE = True
except ImportError:
    _trace = None
    _TRACE_AVAILABLE = False


# Drop-in directory for pre-transaction handlers. Each executable here is run
# once, before the transaction, with the footprint JSON on stdin. Absent dir or
# no executables => no-op.
PRETXN_HANDLER_DIR = Path("/usr/lib/pkm/pre-transaction.d")

# The authoritative pkm database, relative to the install root. The restore
# point always includes it (see module docstring: it is what reverses a fresh
# install and anchors the transaction's before-state).
PKM_DB_RELPATH = "var/lib/igos/pkm.db"

# Only a valid progress record from the helper renews this silence limit.
# Earlier helpers send no such records and retain their original deadline.
PRETXN_TIMEOUT = 600


PreTxnResult = namedtuple(
    "PreTxnResult", ["ran", "handlers", "failures", "messages", "restore_points"],
    defaults=((),),
)


def transaction_footprint(db, verb, package_names, reason):
    """Compute the footprint document for a pending transaction.

    Args:
        db: PackageDB — queried for each package's currently-installed files.
        verb: "install" | "upgrade" | "remove".
        package_names: iterable of package names the transaction will touch.
        reason: human-readable reason string, embedded verbatim.

    Returns:
        dict with keys:
          verb, reason, packages: as passed (packages de-duped, order kept).
          paths: sorted, de-duped ABSOLUTE paths (under db.root) of the files
            the transaction will overwrite/delete — the outgoing side. Only
            currently-installed regular files are included; directories are
            excluded (they have no bytes to restore).
          db_path: absolute path to pkm.db under db.root.
    """
    root = getattr(db, "root", None) or Path("/")
    root = Path(root)
    packages = list(dict.fromkeys(package_names))
    paths = set()
    for name in packages:
        # Only an already-installed package has current bytes to capture. A
        # brand-new install contributes none; its reversal is the pkm.db diff.
        if not db.get_installed(name):
            continue
        for f in db.get_files(name):
            if f.get("is_dir"):
                continue
            paths.add(str(root / f["path"]))
    return {
        "verb": verb,
        "reason": reason,
        "packages": packages,
        "paths": sorted(paths),
        "db_path": str(root / PKM_DB_RELPATH),
    }


def handler_directory(root=None):
    """Resolve handlers for this call, with an optional environment override.

    ``PKM_PRETXN_HANDLER_DIR`` names an absolute directory. Reading it here
    keeps command tests isolated across module reloads and child processes.
    Without it, a selected install root retains its own registered handlers;
    callers without a root retain the configurable default directory.
    """
    override = os.environ.get("PKM_PRETXN_HANDLER_DIR")
    if override is not None:
        directory = Path(override)
        if not directory.is_absolute():
            raise ValueError("PKM_PRETXN_HANDLER_DIR must be an absolute path")
        return directory
    if root is not None:
        return rootpaths.pretxn_handler_dir(root)
    return PRETXN_HANDLER_DIR


def list_handlers(handler_dir=None):
    """Return the executable pre-transaction handlers, sorted by name.

    Args:
        handler_dir: explicit directory, taking precedence over the environment
            and default directory. Otherwise resolved by handler_directory().
            Commands pass the directory resolved for their install root.

    Returns:
        list[Path] of executable regular files. Empty when the directory is
        absent or holds nothing executable — the no-op path.
    """
    d = Path(handler_dir) if handler_dir is not None else handler_directory()
    if not d.is_dir():
        return []
    return [
        p for p in sorted(d.iterdir())
        if p.is_file() and os.access(str(p), os.X_OK)
    ]


def _emit(reporter, text, is_failure):
    """Surface a hook status line loudly and consistently.

    Uses the Reporter when the caller has one; falls back to stderr so a
    failure is never swallowed on a code path (e.g. cmd_upgrade) that emits
    through module-level helpers rather than a Reporter instance.
    """
    if reporter is not None:
        (reporter.warn if is_failure else reporter.note)(text)
    elif is_failure:
        sys.stderr.write(text + "\n")


_PROGRESS = re.compile(rb"chronicle: progress ([0-9]{1,18}) ([0-9]{1,18})\r?")


def _exchange(process, payload, display):
    """Feed a large footprint without ever blocking a helper writing back."""
    out, err = bytearray(), bytearray()
    offset = line_start = 0
    deadline = time.monotonic() + PRETXN_TIMEOUT
    with selectors.DefaultSelector() as pipes:
        pipes.register(process.stdin, selectors.EVENT_WRITE, None)
        pipes.register(process.stdout, selectors.EVENT_READ, out)
        pipes.register(process.stderr, selectors.EVENT_READ, err)
        while pipes.get_map() or process.poll() is None:
            display.beat()
            now = time.monotonic()
            if now >= deadline:
                raise subprocess.TimeoutExpired(process.args, PRETXN_TIMEOUT)
            delay = max(0, min(deadline, display.next_beat) - now)
            if not pipes.get_map():
                try:
                    process.wait(timeout=delay)
                except subprocess.TimeoutExpired:
                    continue
                break
            for key, _ in pipes.select(delay):
                if key.fileobj is process.stdin:
                    try:
                        offset += os.write(key.fd, payload[offset:offset + select.PIPE_BUF])
                    except BrokenPipeError:
                        offset = len(payload)
                    if offset == len(payload):
                        pipes.unregister(process.stdin)
                        process.stdin.close()
                    continue
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    pipes.unregister(key.fileobj)
                    continue
                key.data.extend(chunk)
                if key.data is err:
                    end = len(err) - len(chunk)
                    while (end := err.find(b"\n", end)) != -1:
                        match = _PROGRESS.fullmatch(err, line_start, end)
                        line_start = end = end + 1
                        if match:
                            done, total = map(int, match.groups())
                            if 0 <= done <= total and total:
                                deadline = time.monotonic() + PRETXN_TIMEOUT
                                display.reset(done, total)
    return subprocess.CompletedProcess(process.args, process.wait(), bytes(out), bytes(err))


def _traced_capture(handler, payload, env, display):
    """Trace both pipes with the shared redaction rules, without relaying raw output."""
    cmd = [str(handler)]
    start = time.monotonic()
    tracing = _TRACE_AVAILABLE and _trace.is_verbose()
    if tracing:
        shared = _trace.module
        hidden = shared._stdin_credential_reason(cmd, payload)
        fields = dict(cmd=cmd, phase="pkm_pretxn_hook", pkg=None,
                      intent="pre-transaction " + env["PKM_TXN_VERB"])
        _trace.trace_event(
            "subprocess_start", **fields, cwd=None, timeout=PRETXN_TIMEOUT,
            stdin_bytes=len(payload), stdin_redacted=hidden,
            stdin="<REDACTED>" if hidden else payload.decode(),
            env_extra=shared._redact_env({k: v for k, v in env.items() if k not in os.environ}))
    try:
        with subprocess.Popen(  # trace-coverage: allow — this wrapper traces the live exchange
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, start_new_session=True,
        ) as process:
            try:
                result = _exchange(process, payload, display)
            except BaseException:
                # Descendants can still be copying or holding a pipe open,
                # even after the leader exits. Never signal pkm's own group.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise
    except BaseException as exc:
        if tracing:
            _trace.trace_event("subprocess_exception", **fields, exception=repr(exc),
                               duration_ms=int((time.monotonic() - start) * 1000))
        raise
    if tracing:
        for name in ("stdout", "stderr"):
            data = getattr(result, name)
            text = data.decode(errors="replace")
            hidden = shared._output_credential_reason(cmd, text, name)
            fields[name] = "<REDACTED>" if hidden else text
            fields[name + "_bytes"] = len(data)
            fields[name + "_redacted"] = hidden
        _trace.trace_event("subprocess_end", **fields, rc=result.returncode,
                           duration_ms=int((time.monotonic() - start) * 1000))
    result.stderr = result.stderr.decode(errors="replace")
    return result


def run_pre_transaction_hook(db, verb, package_names, reason,
                             reporter=None, handler_dir=None):
    """Run the registered pre-transaction handlers for a pending transaction.

    Args:
        db: PackageDB (for footprint computation).
        verb: "install" | "upgrade" | "remove".
        package_names: package names the transaction will touch.
        reason: human reason embedded in the footprint + hook env.
        reporter: optional pkm Reporter; failures surface via .warn, OK lines
            via .note (verbose). Absent -> failures go loudly to stderr.
        handler_dir: override for the handler directory (tests).

    Returns:
        PreTxnResult(ran, handlers, failures, messages). ran is False and the
        rest empty when no handler is registered (the no-op path) — pkm then
        proceeds exactly as it does without any backup engine present.

    Never raises for a handler failure and never blocks the transaction on one:
        a failing backup safety net is loud, not fatal.
    """
    handlers = list_handlers(handler_dir)
    if not handlers:
        return PreTxnResult(ran=False, handlers=[], failures=[], messages=[])

    display = progress.RestoreProgress(reporter)
    footprint = transaction_footprint(db, verb, package_names, reason)
    payload = json.dumps(footprint).encode()

    env = {k: v for k, v in os.environ.items() if k in HOOK_ENV_ALLOWLIST}
    env.setdefault("PATH", "/usr/sbin:/usr/bin")
    env.setdefault("HOME", "/root")
    env["PKM_TXN_VERB"] = verb
    env["PKM_TXN_REASON"] = reason

    if _TRACE_AVAILABLE:
        try:
            _trace.trace_event(
                "pkm_pretxn_fire", verb=verb,
                handler_count=len(handlers), path_count=len(footprint["paths"]),
            )
        except Exception:
            pass

    failures = []
    messages = []
    restore_points = []
    for h in handlers:
        try:
            result = _traced_capture(h, payload, env, display)
            if result.returncode == 0:
                # Chronicle's existing handler reports this line on stderr.
                # Retain only an identity returned by a successful handler;
                # an unavailable identity must never become a recovery target.
                ids = re.findall(
                    r"^chronicle: restore point ([0-9]+-[0-9a-f]+) captured for "
                    + re.escape(verb) + r"$", result.stderr or "", re.MULTILINE)
                restore_points.extend(i for i in ids if i not in restore_points)
                msg = f"  pre-transaction[{h.name}] OK — restore point captured"
                if ids:
                    msg += ": " + ", ".join(ids)
                messages.append(msg)
            else:
                snip = (result.stderr or "").strip().replace("\n", " ")[:200]
                msg = (
                    f"  pre-transaction[{h.name}] WARNING: restore point NOT "
                    f"captured (exit {result.returncode}); {snip}. Proceeding "
                    f"with the transaction — this operation will not be "
                    f"backed-up-first."
                )
                messages.append(msg)
                failures.append(h.name)
                _emit(reporter, msg, is_failure=True)
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
            msg = (
                f"  pre-transaction[{h.name}] WARNING: restore point NOT "
                f"captured (handler did not run: {e}). Proceeding with the "
                f"transaction — this operation will not be backed-up-first."
            )
            messages.append(msg)
            failures.append(h.name)
            _emit(reporter, msg, is_failure=True)

    display.close("Restore point saved: " + ", ".join(restore_points)
                  if restore_points else None)
    if _TRACE_AVAILABLE:
        try:
            _trace.trace_event(
                "pkm_pretxn_done", verb=verb, failures=len(failures),
            )
        except Exception:
            pass

    return PreTxnResult(
        ran=True, handlers=[h.name for h in handlers],
        failures=failures, messages=messages, restore_points=tuple(restore_points),
    )
