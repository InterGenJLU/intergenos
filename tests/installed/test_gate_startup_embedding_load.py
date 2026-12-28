"""GATE 5 — maximum startup embedding load with an immediate user turn (§9 line 4).

The index may use a complete cache or finish in bounded passes. Counting
pages alone cannot show that the index has vectors. A service start needs
both a complete index and a listening web interface. An embedding failure
after the listener comes up can delay the first user turn on the shared slot.

WHAT THIS GATE READS. This machine's own service journal, one record per daemon start
MADE SINCE THE RELEASE UNDER TEST WAS INSTALLED. The bound is the install date the
package database records for the assistant — the same fact the run record reports and
the trace-integrity gate bounds by. Starts of an earlier release are that release's
behaviour: on 2026-08-27 fifteen starts of the previous release, back to its install
five days earlier, kept this gate red against a candidate whose own starts were clean.
A machine with no recorded start since the install is a FAILURE here, not a skip — an
unmeasured start-up must not read as a healthy one.

EXPECTED TO FAIL ON R001.1 AS SHIPPED.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime

import pytest


def installed_release_install_date() -> float:
    """The trace-integrity gate's bound, loaded from its file by path.

    This tier deliberately takes the source checkout off sys.path before any
    import (conftest: the checkout must never shadow the installed package),
    so a sibling gate cannot be imported by name; it is loaded from the file
    beside this one. One definition of the bound, shared, not copied.
    """
    import importlib.util
    from pathlib import Path

    src = Path(__file__).with_name("test_gate_glass_trace_integrity.py")
    spec = importlib.util.spec_from_file_location("_trace_integrity_gate", src)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.installed_release_install_date()

UNIT = "intergen.service"

INDEXED = re.compile(r"wiki-retrieval: indexed (\d+) passage\(s\) from (\d+) verified")
COMPLETE = re.compile(
    r"wiki-retrieval: index (?:loaded from the on-disk cache|cache written under .+?) "
    r"\((\d+) passages, key ")
RESUMED = "Wiki index finished embedding between turns"
FALLBACK = "returned nothing usable;"
EMBED_FAILED = "embed() request failed"
READY = "Web server listening on "
NO_MODEL_YET = "embedding model not present on disk yet"


def _journal() -> list[str]:
    proc = subprocess.run(
        ["journalctl", "--user", "-u", UNIT, "--no-pager", "-o", "json",
         "--output-fields=_SYSTEMD_INVOCATION_ID,_PID,MESSAGE"],
        capture_output=True, text=True, timeout=300,
    )
    if proc.returncode != 0:
        pytest.fail(
            "Could not read this machine's service journal, so nothing about its "
            f"start-up behaviour is known.\nexit={proc.returncode}\n"
            f"stderr:\n{proc.stderr}")
    return proc.stdout.splitlines()


@pytest.fixture(scope="module")
def startups() -> list[dict]:
    """Keep each start's evidence together, even when a PID is reused.

    journalctl includes __REALTIME_TIMESTAMP in JSON output. Within a start,
    journal order also distinguishes events logged in the same second.
    """
    since = installed_release_install_date()
    starts = []
    current = {}
    without_a_model = set()
    for line in _journal():
        row = json.loads(line)
        at = int(row["__REALTIME_TIMESTAMP"]) / 1_000_000
        if at < since:
            continue
        message = row.get("MESSAGE")
        if not isinstance(message, str):
            continue
        invocation, pid = row.get("_SYSTEMD_INVOCATION_ID"), row.get("_PID")
        key = (invocation, pid)
        if NO_MODEL_YET in message:
            without_a_model.add(key)
            continue
        indexed = INDEXED.search(message)
        if indexed or (READY in message and key not in current):
            if not invocation or not pid:
                pytest.fail("The journal does not identify the service start that indexed the manual.")
            # A listening daemon with no index is also an observed start.
            # Keep it in the report even when other starts were healthy.
            start = {
                "pid": pid, "at": datetime.fromtimestamp(at),
                "passages": int(indexed[1]) if indexed else 0,
                "pages": int(indexed[2]) if indexed else 0,
                "complete": False, "fallback": None, "listening": READY in message,
                "failures_after_ready": [], "before_setup": key in without_a_model,
            }
            current[key] = start
            starts.append(start)
            continue

        start = current.get(key)
        if start is None:
            continue
        if READY in message:
            start["listening"] = True
        if start["listening"] and EMBED_FAILED in message:
            start["failures_after_ready"].append(message)
        # Only a full load or write names the entire vector count. Partial
        # cache progress can finish later in this same daemon.
        complete = COMPLETE.search(message)
        if complete:
            start["complete"] = int(complete[1]) == start["passages"]
        elif RESUMED in message:
            start["complete"] = True
        elif (("wiki-retrieval: embedding request for passages" in message
               and FALLBACK in message) or "keyword fallback only" in message):
            start["fallback"] = message
            start["complete"] = False

    if not starts:
        pytest.fail(
            "This machine's journal records no daemon start that indexed the "
            f"documentation since the release under test was installed "
            f"({datetime.fromtimestamp(since)}). Start the daemon and re-run.")
    return starts


def test_the_documentation_index_is_populated_after_every_start(startups):
    incomplete = []
    complete = 0
    for start in startups:
        if start["complete"] and start["passages"] > 0 and start["pages"] > 0:
            complete += 1
            continue
        # A fresh install starts the assistant before its models are there, and
        # the daemon says so. That start has nothing to embed with; the first
        # one after the set-up is judged. Once a start was complete, the models
        # were there, and a later start without them is a fault.
        if start["before_setup"] and not complete:
            continue
        reason = start["fallback"] or "no matching completion recorded"
        incomplete.append(
            f"pid {start['pid']} at {start['at']}, {start['passages']} passages: {reason}")
    assert not incomplete, (
        "No complete documentation index for:\n" + "\n".join(incomplete)
        + f"\nWhere the index is still being made, wait for \"{RESUMED}\" in the "
        "journal and run this again.")
    assert complete, (
        "Every start since the install was made before the assistant's models were "
        "there. Set the assistant up, let its index finish and run this again.")


def test_the_interface_does_not_accept_turns_while_an_embedding_backlog_drains(startups):
    failures = []
    for start in startups:
        who = f"pid {start['pid']} at {start['at']}"
        if not start["listening"]:
            failures.append(f"{who}: no web listener recorded")
        for message in start["failures_after_ready"]:
            failures.append(f"{who}: embedding failed after the listener started: {message}")
    assert not failures, "\n".join(failures)


def test_the_startup_submission_is_not_one_request_for_the_whole_corpus():
    """The shape that makes the deadline unreachable, MEASURED on the shipped code.

    The defect is one request that carries the whole corpus. This used to match one
    source line, and then a shape in the syntax tree: any call whose first argument
    ran over all passages. That second reader called the page list and the word
    index a request, although both stay on this machine, and it would have missed a
    request put together a line earlier. Now the shipped index is built over 200
    passages with a counting embedder, and what arrives there is what is judged.
    The client can split each call again, so these counts measure index
    submissions at the client boundary, not the number of HTTP requests.
    """
    import importlib.util
    from pathlib import Path

    from intergen import wiki_retrieval

    spec = importlib.util.spec_from_file_location(
        "_igos_shape_detectors", Path(__file__).with_name("_shape_detectors.py"))
    shape = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shape)

    sizes = shape.embedding_request_sizes(wiki_retrieval)

    assert max(sizes) < sum(sizes), (
        f"\nThe start-up index submits every passage in a single embedding call: "
        f"{sizes} for {sum(sizes)} passages.\n"
        "The server has one decode slot and the client deadline is thirty seconds. "
        "Corpus size is a property of the installed documentation, so this request "
        "grows with the product while the deadline does not."
    )
    assert max(sizes) <= 64, (
        f"\nThe largest embedding call carries {max(sizes)} passages: {sizes}.\n"
        "A request has to finish within the client's thirty seconds on the slowest "
        "machine this release supports; the shipped size is 32."
    )
