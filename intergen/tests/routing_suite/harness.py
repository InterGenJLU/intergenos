"""The routing suite's in-process harness: every phrasing through the ladder whole, and the ladder walked past every claim
(the generated routing suite, leg 2.3).

    python3 -I <lane>/intergen/tests/routing_suite/harness.py --tree <tree> --state <empty dir> --corpus <corpus.tsv> --out <rows.jsonl>
    python3 -m intergen.tests.routing_suite.harness --state <empty dir> --corpus <corpus.tsv> --out <rows.jsonl>

The route is asserted, never the reply. For every phrasing of the corpus, on each floor (``lock_dispatch`` True, the
locked 2B floor; False, the native floors), the harness writes ONE JSON row holding the corpus columns and two runs:

* the whole-ladder run (``whole``): ``route()`` as a person's turn takes it, with ``decide_only`` (the streaming surface's
  decision: no generation), and what it returned — the source, handled, used_llm, escalated, the query type, the answer's
  linkage, the tools it dispatched (captured, never run), the route trail, the ladder's own stage records (each
  ``glass.path_stage`` call observed and passed on) and the winning stage;
* the per-stage run (``walk``): the tree's own ``_route_impl``, rewritten in memory so that each ``return`` becomes a
  recorded claim and the ladder walks on, so every stage is reached with its own arguments and decided by the ladder's
  own gate on the same phrasing. Where the ladder is a table of steps (``LADDER_STEPS``), ``_route_impl`` is the walk
  over them: each step's answer is the claim, and each step is compiled again with its stage-method calls under the
  guard (its returns left alone). Each stage's verdict is one of a CLOSED vocabulary: CLAIMED (it answered; its source),
  DECLINED (it ran and did not), SKIPPED (its gate was false; the gate as the ladder names it) and ERROR (the stage
  method raised; its type and message — the walk goes on past it, the stage declining). A stage method's exception is
  caught at the call; any other exception ends the walk, and every stage after it is ERROR with that cause.

A follow-up's prior turn is routed first, whole (``decide_only`` False, so the turn completes), before each run of the
follow-up, and a handled prior turn with a text is then written back to the conversation through the router's own
writer, as the delivering services write every delivered turn (``_write_back``). Several routes answer without writing
their exchange (the identity answer; the model's text through the tools route), so without the write-back their
follow-ups reach the ladder as a first turn.

The tree rule. A tree where this file is absent (a tag, the base) is driven by running it AS A SCRIPT: ``python3 -I`` puts
nothing on the path, this file imports nothing of intergen before ``--tree`` is put first on ``sys.path``, the absence of
intergen from ``sys.modules`` is asserted before the insertion and the imported package is asserted to be the tree's
after it, and the corpus is read with ``csv``, never through the suite's own modules. Run as a module
(``python3 -m intergen.tests.routing_suite.harness``) the harness drives its own tree and refuses another.

The private home. HOME and every XDG directory are set into the private ``--state`` root and asserted before the first
intergen module beyond the package's own ``__init__`` files is imported; in process (the named test) the caller's
environment must already be private, and ``build()`` refuses it otherwise.

The stubs, named in every summary (``STUBS``): no network (every socket connect refused and counted), no dispatch (the
tool registry's ``execute`` captured), no model (the model client's three entry points answer a fixed string), the
semantic matcher without an embedder, no memory store and no state cache, the disk-usage
probe's budget lowered on the router instance and the service manager answered from a recorded inventory of unit
names (both through the router's own seams). The inventory's header names the machine, the time, the tree and the
command that recorded it, and its sha256 (``--service-inventory-sha256``) is asserted before every run and by every
shard and named in every summary, so every run of one corpus replays one file. Nothing here changes router.py.

Determinism: ``random.seed(348)`` before every route and every walk; the rows carry no wall times
(the summary does), no reply text (only whether one was given), no per-call identifiers, and the private root and the
tree's own path are written as <STATE> and <TREE>, so two runs of one corpus at one tree are byte-equal, and so are
the runs of two copies of one tree.
"""
from __future__ import annotations

import __future__
import argparse
import ast
import csv
import datetime
import hashlib
import inspect
import json
import os
import pwd
import random
import shlex
import socket
import subprocess
import sys
import textwrap
import time
import types
from pathlib import Path

SEED = 348
FLOORS = {"locked": True, "native": False}
VERDICTS = ("CLAIMED", "DECLINED", "ERROR", "SKIPPED")
OUTCOME_VERDICT = {"matched": "CLAIMED", "declined": "DECLINED", "skipped": "SKIPPED"}
CORPUS_COLUMNS = ("grammar_class", "kind", "label_class", "template_id", "choices", "text",
                  "prior_template_id", "prior_text")   # grammar.py's CORPUS_COLUMNS, read here with csv (the tree rule)
DISK_USAGE_BUDGET_S = 0.05
VOLATILE_KEYS = frozenset({"dur_ms", "t_ms", "trace_id"})   # timings and per-call identifiers never enter a row
STUBS = {
    "network": "every socket connect refused and counted",
    "dispatch": "ToolRegistry.execute captured: no tool runs; every call answers 'ok'",
    "model": "LLMRouter.chat, stream and stream_with_tools answer 'stub answer'",
    "semantic": "SemanticMatcher(embedder=None) with register_all_intents: no embeddings, so no intent clears its "
                "threshold and the semantic stage never claims",
    "memory": "no memory store: the memory stage skips and forget_in_compound never hands a request over",
    "state_cache": "no state cache: the state_cache and system_map stages skip",
    "disk_usage": f"the router instance's _DISK_USAGE_BUDGET_S lowered to {DISK_USAGE_BUDGET_S} s: the probe still "
                  "runs read-only; the route reads only whether it raised",
    "random": f"random.seed({SEED}) before every route and every walk",
    "service_manager": "the router instance's _read_service_unit (the router's own seam) answers from a recorded "
                       "inventory of unit names (--service-inventory, recorded once by --record-service-inventory "
                       "under a header naming the machine, the time, the tree and the command; its sha256, "
                       "--service-inventory-sha256, asserted before every run and by every shard): no systemctl "
                       "runs, so no answer depends on the machine replaying it or on a timeout; the live read and "
                       "its timeout path are not exercised",
}
SYSTEMCTL = "/usr/bin/systemctl"
INVENTORY_HEADER_KEYS = ("machine", "recorded", "tree", "command")   # the inventory's header, in this order
# The stage methods the walk calls under a guard, and what each answers when it declines (the ladder reads .handled
# on the first set, a pair from _try_explain, None from the rest).
_RESULT_METHODS = frozenset({"_try_memory", "_handle_compound", "_try_keyword_match", "_try_deterministic_fallback",
                             "_try_semantic_match", "_try_llm_tools", "_try_llm_freeform", "_try_system_map",
                             "_answer_ip_query"})
_OTHER_METHODS = frozenset({"_resolve_pending_action_offer", "_resolve_pending_ipv6_offer",
                            "_resolve_pending_search_offer", "_act_on_resolved", "_try_explain",
                            # the reading half of a stage method the tree has split into what it knows and what it does
                            "_pending_action_reply", "_pending_ipv6_reply", "_bare_reply",
                            "_pending_search_reply",
                            "_state_cache_reading", "_own_privilege_reading",
                            "_web_capability_reading", "_command_capability_reading",
                            "_tool_capability_reading", "_current_data_reading",
                            "_explicit_search_reading"})

HERE = Path(__file__).resolve().parent
OWN_TREE = HERE.parents[2]
_PACKAGE_MODULES = frozenset({"intergen", "intergen.tests", "intergen.tests.routing_suite",
                              "intergen.tests.routing_suite.harness"})


class HarnessError(RuntimeError):
    """The harness cannot run as asked (a refused environment, a foreign tree, an unreadable corpus)."""


# ----------------------------------------------------------------------------- the environment (the private home)

def account_home() -> Path:
    return Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()


def private_environment(state: Path) -> dict[str, str]:
    """Point HOME and every XDG directory into the empty private root ``state``, then assert them."""
    state = state.resolve()
    if state.exists() and any(state.iterdir()):
        raise HarnessError(f"the state directory {state} is not empty")
    paths = {"HOME": state / "home", "XDG_STATE_HOME": state / "state", "XDG_CONFIG_HOME": state / "config",
             "XDG_DATA_HOME": state / "data", "XDG_CACHE_HOME": state / "cache", "XDG_RUNTIME_DIR": state / "run"}
    for p in paths.values():
        p.mkdir(parents=True, exist_ok=True)
    os.chmod(paths["XDG_RUNTIME_DIR"], 0o700)
    for key, p in paths.items():
        os.environ[key] = str(p)
    assert_private_environment(state)
    return {key: str(p) for key, p in paths.items()}


def assert_private_environment(root: Path | None = None) -> None:
    """HOME and XDG_STATE_HOME are set, are not the account's own, and (given ``root``) lie inside it."""
    own = account_home()
    for key in ("HOME", "XDG_STATE_HOME"):
        value = os.environ.get(key, "")
        if not value:
            raise HarnessError(f"{key} is not set (the private home)")
        p = Path(value).resolve()
        if p in (own, own / ".local", own / ".local" / "state") or own.is_relative_to(p):
            raise HarnessError(f"{key}={value} is the account's own (the private home)")
        if root is not None and not p.is_relative_to(root.resolve()):
            raise HarnessError(f"{key}={value} is outside the private root {root}")
    if Path.home().resolve() == own:
        raise HarnessError("Path.home() is the account's own home (the private home)")


def intergen_modules() -> list[str]:
    return sorted(m for m in sys.modules if m == "intergen" or m.startswith("intergen."))


def put_tree_first(tree: Path) -> None:
    """The tree rule: nothing of intergen imported before the tree is first on sys.path."""
    loaded = intergen_modules()
    if loaded:
        raise HarnessError(f"intergen is imported before the tree is on the path: {loaded[:5]}")
    sys.path.insert(0, str(tree))


def assert_tree_imported(tree: Path) -> str:
    import intergen
    got = Path(intergen.__file__).resolve()
    if not got.is_relative_to(tree.resolve()):
        raise HarnessError(f"intergen was imported from {got}, not from the tree {tree}")
    return str(got)


# ----------------------------------------------------------------------------- the observers

_RECORDS: list[dict] = []        # every glass.path_stage call, in order
_READINGS: list[list[str]] = []  # every direct-answer decision the ladder emitted: [intent, verdict]
_CONNECTS: list[str] = []
_OBSERVED = {"installed": False, "path_stage": False}
# What _install_observers replaced, put back by _remove_observers when the last open harness closes, and the count of
# open harnesses. The refusal of the network is a harness's own run's: left in place, every case that ran after a
# harness in the same process had its own loopback server refused.
_REAL: dict = {}
_OPEN = {"harnesses": 0}
_SCRUB: list[tuple[str, str]] = []  # (path, placeholder): the private root and the tree never enter a row


def _scrub(text: str) -> str:
    for path, placeholder in _SCRUB:
        text = text.replace(path, placeholder)
    return text


def _jsonable(value):
    if isinstance(value, str):
        return _scrub(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, dict):
        return {str(k): ("set" if k == "call_id" and v else _jsonable(v))
                for k, v in value.items() if k not in VOLATILE_KEYS}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [_jsonable(v) for v in value]
        return sorted(items, key=repr) if isinstance(value, (set, frozenset)) else items
    return f"<{type(value).__name__}>"


def _install_observers(glass) -> None:
    if _OBSERVED["installed"]:
        return
    _REAL.update(connect=socket.socket.connect, connect_ex=socket.socket.connect_ex, glass=glass,
                 path_stage=getattr(glass, "path_stage", None), emit=glass.emit)
    real_connect = socket.socket.connect

    def refuse(self, address):  # noqa: ANN001
        _CONNECTS.append(repr(address))
        raise ConnectionRefusedError(f"routing-suite harness: no network ({address!r})")

    socket.socket.connect = refuse  # type: ignore[method-assign]
    socket.socket.connect_ex = lambda self, a: (_CONNECTS.append(repr(a)) or 111)  # type: ignore[method-assign]
    assert real_connect is not None

    real_stage = getattr(glass, "path_stage", None)
    if real_stage is not None:
        current = getattr(glass, "_current_path", None)

        def record_stage(stage, outcome, **why):  # noqa: ANN001
            noted = {}
            path = current.get() if current is not None else None
            if path is not None:
                noted = dict(getattr(path, "pending_why", {}) or {})
            _RECORDS.append(_jsonable({"stage": stage, "outcome": outcome, **noted, **why}))
            return real_stage(stage, outcome, **why)

        glass.path_stage = record_stage
        _OBSERVED["path_stage"] = True
    real_emit = glass.emit

    def record_emit(phase, event, *args, **kw):  # noqa: ANN001
        detail = kw.get("detail") if "detail" in kw else (args[0] if args else None)
        if phase == "decision" and event == "direct_answer" and isinstance(detail, dict):
            _READINGS.append([str(detail.get("intent")), str(detail.get("verdict"))])
        return real_emit(phase, event, *args, **kw)

    glass.emit = record_emit
    _OBSERVED["installed"] = True


def _clear_observers() -> None:
    del _RECORDS[:]
    del _READINGS[:]


def _remove_observers() -> None:
    """Put back what _install_observers replaced: the process's socket connect and connect_ex, and glass's path_stage
    and emit. The connects the harness refused stay on record (_CONNECTS) for the run's summary."""
    if not _OBSERVED["installed"]:
        return
    socket.socket.connect = _REAL["connect"]  # type: ignore[method-assign]
    socket.socket.connect_ex = _REAL["connect_ex"]  # type: ignore[method-assign]
    glass = _REAL["glass"]
    if _REAL["path_stage"] is not None:
        glass.path_stage = _REAL["path_stage"]
    glass.emit = _REAL["emit"]
    _REAL.clear()
    _OBSERVED.update(installed=False, path_stage=False)
    _clear_observers()


# ----------------------------------------------------------------------------- the router

def _tree_head(tree: Path) -> str:
    done = subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=60)
    head = done.stdout.strip()
    return head if done.returncode == 0 and head else f"unknown (git rev-parse exited {done.returncode})"


def write_service_inventory(path: Path, names, **header: str) -> str:  # noqa: ANN001
    """An inventory file: the header (``# machine: ...``, ``# recorded: ...``, ``# tree: ...``, ``# command: ...``),
    then one unit name per line, sorted. Returns the file's sha256."""
    if tuple(header) != INVENTORY_HEADER_KEYS or not all(str(v).strip() and "\n" not in str(v) for v in header.values()):
        raise HarnessError(f"an inventory header names {INVENTORY_HEADER_KEYS} in order, each one line: {header}")
    bad = sorted(n for n in names if not n or n != n.strip() or len(n.split()) != 1 or n.startswith("#"))
    if bad or not names:
        raise HarnessError(f"an inventory holds one or more unit names, each one word: {bad[:5]}")
    data = "".join([*(f"# {k}: {header[k]}\n" for k in INVENTORY_HEADER_KEYS), *(f"{n}\n" for n in sorted(names))])
    path.write_bytes(data.encode("utf-8"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def record_service_inventory(path: Path) -> tuple[int, str]:
    """Record this machine's unit names once (unit files and loaded units, every type) under a header naming the
    machine, the time, the tree and the exact command that recorded it. Returns the count and the file's sha256."""
    names: set[str] = set()
    for args in (["list-unit-files", "--no-legend", "--no-pager"],
                 ["list-units", "--all", "--no-legend", "--no-pager", "--plain"]):
        done = subprocess.run([SYSTEMCTL, *args], capture_output=True, text=True, timeout=60, check=True)
        names.update(line.split()[0] for line in done.stdout.splitlines() if line.split())
    if not names:
        raise HarnessError("the service manager listed no unit")
    sha = write_service_inventory(path, names, machine=socket.gethostname(),
                                  recorded=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                                  tree=f"{OWN_TREE} HEAD {_tree_head(OWN_TREE)}", command=shlex.join(sys.orig_argv))
    return len(names), sha


def read_service_inventory(path: Path, sha256: str) -> tuple[frozenset[str], dict[str, str], str]:
    """The recorded inventory, refused unless its bytes hash to the asserted sha256 and its header names the machine,
    the time, the tree and the command that recorded it. Returns the names, the header and the sha256."""
    data = path.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != (sha256 or "").strip().lower():
        raise HarnessError(f"{path}: the service inventory hashes to {got}, not the asserted {sha256!r}")
    header: dict[str, str] = {}
    names: set[str] = set()
    for line in data.decode("utf-8").splitlines():
        if line.startswith("#"):
            key, sep, value = line[1:].partition(":")
            if sep and key.strip() in INVENTORY_HEADER_KEYS and value.strip():
                header[key.strip()] = value.strip()
        elif line.strip():
            names.add(line.strip())
    missing = [k for k in INVENTORY_HEADER_KEYS if k not in header]
    if missing:
        raise HarnessError(f"{path}: the service inventory's header names no {', '.join(missing)} "
                           "(--record-service-inventory writes it)")
    if not names:
        raise HarnessError(f"{path}: an empty service inventory")
    return frozenset(names), {k: header[k] for k in INVENTORY_HEADER_KEYS}, got


def inventory_service_reader(inventory: frozenset[str]):  # noqa: ANN201
    """read_service_unit's contract answered from the recorded inventory: (state, unit, words)."""
    def _harness_service_unit(name: str, *, user_mode: bool = False) -> tuple[str, str, str]:
        name = (name or "").strip()
        if not name:
            return "unknown", "", "no service was named"
        for candidate in (name, f"{name}.service"):
            if candidate in inventory:
                return "known", name, ""
        return "unknown", "", f"the recorded service inventory holds no unit named {name!r}"
    return _harness_service_unit


class Harness:
    """One router at one floor, with its captured dispatch and model calls and the walk built from its own ladder."""

    def __init__(self, tree: Path, floor: str, service_inventory: frozenset[str] | None = None):
        if service_inventory is None:
            raise HarnessError("a service inventory is required: no answer may depend on this machine's units")
        if floor not in FLOORS:
            raise HarnessError(f"floor {floor!r} is not one of {sorted(FLOORS)}")
        assert_private_environment()
        import intergen
        got = Path(intergen.__file__).resolve()
        if not got.is_relative_to(tree.resolve()):
            raise HarnessError(f"intergen in this process is {got}, not the tree {tree}: refusing a mismatched tree")
        from unittest import mock

        from intergen import glass
        from intergen import router as router_module
        from intergen.interfaces.types import HardwareTierLevel, LLMResponse, RouteResult, ToolResult
        from intergen.intents import register_all_intents
        from intergen.llm import LLMRouter
        from intergen.router import ConversationRouter
        from intergen.semantic import SemanticMatcher
        from intergen.tool_registry import ToolRegistry

        _install_observers(glass)
        _OPEN["harnesses"] += 1
        self._closed = False
        try:
            _SCRUB[:] = [(str(Path(os.environ["HOME"]).resolve().parent), "<STATE>"), (str(tree.resolve()), "<TREE>")]
            self.tree, self.floor = tree, floor
            self.router_module, self.RouteResult = router_module, RouteResult
            self.calls: list[list] = []
            self.model_calls = {"n": 0}
            registry = ToolRegistry()
            registry.discover_tools()

            def execute(call, **_kw):  # noqa: ANN001
                self.calls.append([call.name, _jsonable(dict(call.arguments))])
                return ToolResult(call_id=call.call_id, name=call.name, content="ok", success=True)

            registry.execute = mock.Mock(side_effect=execute)
            matcher = SemanticMatcher(embedder=None)
            register_all_intents(matcher)
            self.intents: dict[str, list] = {"keyword": [], "semantic": []}
            for kind, name in (("keyword", "_match_keywords"), ("semantic", "_match_embeddings")):
                real = getattr(matcher, name, None)
                if real is not None:   # observed, passed on: the intent each match call returned, in order
                    def observe(*a, _real=real, _kind=kind, **kw):  # noqa: ANN001
                        m = _real(*a, **kw)
                        self.intents[_kind].append(getattr(m, "intent_id", None))
                        return m
                    setattr(matcher, name, observe)
            llm = LLMRouter(config=None)

            def chat(messages, **_kw):  # noqa: ANN001
                self.model_calls["n"] += 1
                return LLMResponse(text="stub answer", model="stub")

            def stream(messages, **_kw):  # noqa: ANN001
                self.model_calls["n"] += 1
                yield "stub answer"

            llm.chat = mock.Mock(side_effect=chat)
            llm.stream = mock.Mock(side_effect=stream)
            llm.stream_with_tools = mock.Mock(side_effect=stream)
            self.router = ConversationRouter(tool_registry=registry, semantic_matcher=matcher, llm=llm,
                                             hardware_tier=HardwareTierLevel.TIER_2, lock_dispatch=FLOORS[floor])
            self.disk_budget_seam = hasattr(self.router, "_DISK_USAGE_BUDGET_S")
            self.router._DISK_USAGE_BUDGET_S = DISK_USAGE_BUDGET_S
            self.service_seam = hasattr(ConversationRouter, "_read_service_unit")
            self.router._read_service_unit = inventory_service_reader(service_inventory)
            self.stages = tuple(getattr(router_module, "LADDER_STAGES", ()))
            self.records_stages = _OBSERVED["path_stage"] and bool(self.stages)
            self._walk = _build_walk(router_module, ConversationRouter, RouteResult)
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        """End this harness's run: when no other harness is open, the process's network and glass are put back as
        _install_observers found them, so a case after the run reaches its own loopback server. Idempotent; a closed
        harness routes nothing (_fresh refuses it)."""
        if self._closed:
            return
        self._closed = True
        _OPEN["harnesses"] -= 1
        if _OPEN["harnesses"] == 0:
            _remove_observers()

    def __enter__(self) -> "Harness":
        return self

    def __exit__(self, *_exc) -> None:  # noqa: ANN002
        self.close()

    # -- one phrasing

    def _fresh(self, prior: str) -> None:
        if self._closed:
            raise HarnessError("this harness is closed: its run has ended, and nothing it routes now is kept from "
                               "the network")
        self.router.reset_conversation_state()
        if prior:
            random.seed(SEED)
            self._write_back(prior, self.router.route(prior, decide_only=False))
        del self.calls[:]
        self.model_calls["n"] = 0
        for v in self.intents.values():
            del v[:]
        _clear_observers()

    def _write_back(self, prior: str, said) -> None:  # noqa: ANN001
        """THE DELIVERING SERVICE'S WRITE-BACK, made here for a prior turn: a handled turn with a text is appended to
        the conversation through the router's own writer (``_append_history``), on the condition the bus service
        writes every delivered turn under (the browser server writes its delivered answers through the same writer).
        The writer's own guard makes the call a no-op where the route already wrote this exchange, so the
        conversation holds it once. The harness
        writes the route's own text; a service writes the text it delivered, past its identity guard and its repairs.
        A turn that was not handled, or that has no text, is not written, as in the service. A tree whose router has
        no such writer is refused, never routed on with the conversation left empty."""
        if not (getattr(said, "handled", False) and getattr(said, "text", "")):
            return
        append = getattr(self.router, "_append_history", None)
        if append is None:
            raise HarnessError("the tree's router has no _append_history: a handled prior turn cannot be written back "
                               "as the delivering service writes it")
        append(prior, said.text)

    def whole(self, text: str, prior: str = "") -> tuple[dict, float]:
        self._fresh(prior)
        random.seed(SEED)
        t0 = time.perf_counter()
        try:
            r = self.router.route(text, decide_only=True)
        except Exception as exc:  # a turn the ladder itself cannot route is a row, never a stop
            return {"error": _scrub(f"{type(exc).__name__}: {exc}")}, (time.perf_counter() - t0) * 1000.0
        wall_ms = (time.perf_counter() - t0) * 1000.0
        top = [e for e in _RECORDS if "scope" not in e]
        matched = [e["stage"] for e in top if e.get("outcome") == "matched"]
        link = getattr(r, "answer_linkage", None)
        row = {
            "source": r.source, "handled": bool(r.handled), "used_llm": bool(r.used_llm),
            "escalated": bool(r.escalated),
            "query_type": getattr(self.router, "_current_query_type", None),
            "linkage": _jsonable(link.as_detail()) if link is not None else None,
            "dispatched": list(self.calls),
            "tool_calls": [tc.name for tc in r.tool_calls],
            "model_calls": self.model_calls["n"],
            "has_text": bool(r.text),
            "trail": _jsonable(list(getattr(self.router, "_route_trail", []) or [])),
            "stages": [[e["stage"], e.get("outcome")] for e in top],
            "scoped_stage_records": len(_RECORDS) - len(top),
            "winner_stage": matched[-1] if matched else None,
            "matched_stages": matched,
            "readings": list(_READINGS),
            "intents": {k: list(v) for k, v in self.intents.items()},
        }
        if os.environ.get("INTERGEN_TRACE") == "1":   # the join to route()'s own span, in a traced run only
            row["trace_id"] = r.trace_id
        return row, wall_ms

    def walk(self, text: str, prior: str = "") -> tuple[dict, float]:
        self._fresh(prior)
        claims: list[dict] = []
        errors: list[dict] = []

        def claim(value):  # noqa: ANN001
            stage = None
            for e in reversed(_RECORDS):
                if "scope" in e:
                    continue
                if e.get("outcome") == "matched":
                    stage = e["stage"]
                break
            if value is None or not hasattr(value, "source"):
                claims.append({"stage": stage, "source": None, "handled": None, "at": len(_RECORDS)})
            else:
                claims.append({"stage": stage, "source": value.source, "handled": bool(value.handled),
                               "has_text": bool(value.text), "at": len(_RECORDS)})

        def guard(name, thunk):  # noqa: ANN001
            try:
                return thunk()
            except Exception as exc:
                errors.append({"method": name, "error": _scrub(f"{type(exc).__name__}: {exc}"), "at": len(_RECORDS)})
                if name == "_try_explain":
                    return (None, False)
                if name in _RESULT_METHODS:
                    return self.RouteResult(handled=False)
                return None

        random.seed(SEED)
        t0 = time.perf_counter()
        walk_error = None
        try:
            self._walk(self.router, text, claim, guard)
        except Exception as exc:
            walk_error = {"error": _scrub(f"{type(exc).__name__}: {exc}"), "at": len(_RECORDS)}
        wall_ms = (time.perf_counter() - t0) * 1000.0
        return _verdicts(self.stages, _RECORDS, claims, errors, walk_error), wall_ms


# ----------------------------------------------------------------------------- the walk

class _StageCallsGuarded(ast.NodeTransformer):
    """Every stage-method call of one function goes through the guard; its returns stay as they are (a step of the
    walk: the step's answer is the walk's to claim)."""

    def __init__(self, root: ast.AST):
        self.root = root

    def visit_FunctionDef(self, node):  # noqa: ANN001
        return self.generic_visit(node) if node is self.root else node

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node):  # noqa: ANN001
        return node

    def visit_Call(self, node):  # noqa: ANN001
        self.generic_visit(node)
        f = node.func
        if (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "self"
                and (f.attr.startswith("_try_") or f.attr in _RESULT_METHODS or f.attr in _OTHER_METHODS)):
            thunk = ast.Lambda(args=ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]),
                               body=node)
            return ast.copy_location(ast.Call(func=ast.Name("__harness_guard__", ast.Load()),
                                              args=[ast.Constant(f.attr), thunk], keywords=[]), node)
        return node


class _ClaimsWalkOn(_StageCallsGuarded):
    """Every return of _route_impl becomes a recorded claim; every stage-method call goes through the guard."""

    def visit_Return(self, node):  # noqa: ANN001
        self.generic_visit(node)
        call = ast.Call(func=ast.Name("__harness_claim__", ast.Load()),
                        args=[node.value if node.value is not None else ast.Constant(None)], keywords=[])
        return ast.copy_location(ast.Expr(call), node)


def _rewritten(router_class, name: str, transformer, alias: str, namespace: dict):  # noqa: ANN001, ANN201
    """The tree's own method ``name``, rewritten by ``transformer`` and compiled into ``namespace`` as ``alias``."""
    source = textwrap.dedent(inspect.getsource(getattr(router_class, name)))
    if "self.__" in source or "super(" in source:
        raise HarnessError(f"{name} uses a mangled name or super(): it cannot be compiled outside its class")
    tree = ast.parse(source)
    fn = tree.body[0]
    if not isinstance(fn, ast.FunctionDef) or fn.name != name:
        raise HarnessError(f"the tree's {name} source is not one function definition")
    fn.decorator_list = []
    fn.name = alias
    tree = ast.fix_missing_locations(transformer(fn).visit(tree))
    code = compile(tree, inspect.getsourcefile(router_class) or "router.py", "exec",
                   flags=__future__.annotations.compiler_flag, dont_inherit=True)
    exec(code, namespace)  # noqa: S102 - the tree's own method, rewritten in memory only
    return namespace[alias]


def _build_walk(router_module, router_class, route_result):  # noqa: ANN001
    """The tree's own _route_impl, compiled again with every return a claim: walk(router, text, claim, guard).

    A tree whose ladder is a table of steps (``LADDER_STEPS``: _route_impl calls one method per step and returns the
    first answer) has each step compiled again too, its stage-method calls under the guard and its returns left alone,
    and bound on the router for the length of the walk only — so a stage method that raises is one ERROR cell there as
    it is in a tree whose _route_impl holds the stages itself. A step the caller has replaced on the router is walked
    as the caller left it, and the router is handed back with no step of the harness's on it.

    A tree that separates an entry into what it knows and what it does (``LADDER_ACTS``: the step returns a claim and
    _route_impl runs the act the claim names, ``_act_<kind>``) has each act compiled again the same way. The reading a
    claim rests on is a stage method under the guard; an act that raises ends the walk, as any exception outside a
    stage method does."""
    namespace = dict(vars(router_module))
    walked = _rewritten(router_class, "_route_impl", _ClaimsWalkOn, "__harness_route_impl__", namespace)
    names = list(getattr(router_module, "LADDER_STEPS", ()))
    names += [f"_act_{kind}" for kind in getattr(router_module, "LADDER_ACTS", ())]
    steps = {name: _rewritten(router_class, name, _StageCallsGuarded, f"__harness{name}__", namespace)
             for name in names}

    def walk(router, text, claim, guard):  # noqa: ANN001
        namespace["__harness_claim__"] = claim
        namespace["__harness_guard__"] = guard
        bound = [name for name in steps if name not in vars(router)]
        for name in bound:
            setattr(router, name, types.MethodType(steps[name], router))
        try:
            return walked(router, text, decide_only=True)
        finally:
            for name in bound:
                delattr(router, name)

    return walk


def _verdicts(stages, records, claims, errors, walk_error) -> dict:  # noqa: ANN001
    top = [(i, e) for i, e in enumerate(records) if "scope" not in e]
    first: dict[str, tuple[int, dict]] = {}
    for i, e in top:
        first.setdefault(e["stage"], (i, e))
    out: dict[str, dict] = {}
    names = list(stages) + [s for s in first if s not in stages]
    for name in names:
        if name not in first:
            cause = walk_error["error"] if walk_error else "the ladder recorded no outcome for this stage"
            out[name] = {"verdict": "ERROR", "error": f"not reached: {cause}"}
            continue
        i, e = first[name]
        verdict = OUTCOME_VERDICT.get(e.get("outcome"), "ERROR")
        entry = {"verdict": verdict}
        reason = e.get("reason")
        if reason is not None:
            entry["reason"] = reason
        # A method error belongs to the first stage the ladder records after it. It is the stage's verdict when the
        # stage then declined or skipped; a stage that claimed through another of its methods keeps CLAIMED, noted.
        failed = [x for x in errors if x["at"] <= i and not any(x["at"] <= j < i for j, _ in top)]
        if failed and verdict != "CLAIMED":
            entry = {"verdict": "ERROR", "error": f"{failed[-1]['method']}: {failed[-1]['error']}"}
        elif failed:
            entry["error"] = f"{failed[-1]['method']}: {failed[-1]['error']}"
        if entry["verdict"] == "CLAIMED":
            mine = [c for c in claims if c["stage"] == name]
            entry["source"] = mine[0]["source"] if mine else e.get("source")
        out[name] = entry
    first_claim = claims[0] if claims else None
    return {
        "stages": out,
        "claims": [{k: v for k, v in c.items() if k != "at"} for c in claims],
        "first_claim": {k: v for k, v in first_claim.items() if k != "at"} if first_claim else None,
        "errors": [{k: v for k, v in x.items() if k != "at"} for x in errors],
        "walk_error": walk_error["error"] if walk_error else None,
    }


# ----------------------------------------------------------------------------- the corpus and the run

def read_corpus(path: Path) -> list[dict]:
    """The corpus rows with csv (the tree rule), each with its 1-based index."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE)
        header = next(reader, None)
        if tuple(header or ()) != CORPUS_COLUMNS:
            raise HarnessError(f"{path}: columns {header} != {CORPUS_COLUMNS}")
        rows = []
        for n, cells in enumerate(reader, start=1):
            if len(cells) != len(CORPUS_COLUMNS):
                raise HarnessError(f"{path}: row {n} has {len(cells)} cells")
            rows.append({"index": n, **dict(zip(CORPUS_COLUMNS, cells))})
    return rows


def run_rows(h: Harness, rows: list[dict]) -> tuple[list[dict], dict]:
    """One JSON row per corpus row at the harness's floor, and the run's wall times."""
    out, whole_ms, walk_ms = [], [], []
    for row in rows:
        prior = row.get("prior_text", "")
        whole, ms_whole = h.whole(row["text"], prior)
        walk, ms_walk = h.walk(row["text"], prior)
        whole_ms.append(ms_whole)
        walk_ms.append(ms_walk)
        out.append({**row, "floor": h.floor, "whole": whole, "walk": walk})
    return out, {"whole_ms_sum": round(sum(whole_ms), 1), "walk_ms_sum": round(sum(walk_ms), 1),
                 "whole_ms_max": round(max(whole_ms), 1) if whole_ms else 0.0,
                 "walk_ms_max": round(max(walk_ms), 1) if walk_ms else 0.0}


def dumps(row: dict) -> str:
    return json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def summarize(rows: list[dict], h: Harness | None, extra: dict) -> dict:
    sources: dict[str, int] = {}
    verdicts: dict[str, dict[str, int]] = {}
    errors = walk_errors = 0
    for r in rows:
        w = r["whole"]
        key = w.get("source") if "error" not in w else "ERROR"
        sources[key] = sources.get(key, 0) + 1
        errors += "error" in w
        walk_errors += r["walk"]["walk_error"] is not None
        for stage, entry in r["walk"]["stages"].items():
            verdicts.setdefault(stage, {}).setdefault(entry["verdict"], 0)
            verdicts[stage][entry["verdict"]] += 1
    return {"rows": len(rows), "whole_sources": dict(sorted(sources.items())), "whole_errors": errors,
            "walk_errors": walk_errors, "walk_verdicts": verdicts, "connect_attempts": len(_CONNECTS),
            "connects": _CONNECTS[:5], "stubs": STUBS,
            "tree_records_ladder_stages": h.records_stages if h else None,
            "tree_has_disk_budget_seam": h.disk_budget_seam if h else None,
            "tree_has_service_seam": h.service_seam if h else None, **extra}


def _shard(rows: list[dict], spec: str | None) -> list[dict]:
    if not spec:
        return rows
    k, n = (int(x) for x in spec.split("/"))
    if not 0 <= k < n:
        raise HarnessError(f"shard {spec} is not k/n with 0 <= k < n")
    return [r for i, r in enumerate(rows) if i % n == k]


def run_options(args, tree: Path, replay: dict) -> dict:  # noqa: ANN001
    """The run options a parent gives every shard, keyed as each shard's summary names them."""
    return {"tree": str(tree), "corpus": str(Path(args.corpus).resolve()),
            "floors": list(FLOORS) if args.floor == "both" else [args.floor], "trace": args.trace,
            "limit": args.limit, "service_inventory_sha256": replay["service_inventory_sha256"]}


def shard_command(args, tree: Path, replay: dict, k: int) -> list[str]:  # noqa: ANN001
    """Shard k's command: every run option of its parent, its own private root and its slice of the corpus."""
    return [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--tree", str(tree),
            "--state", str(Path(args.state).resolve() / f"shard-{k}"), "--corpus", str(Path(args.corpus).resolve()),
            "--floor", args.floor, "--trace", args.trace, "--limit", str(args.limit),
            "--service-inventory", replay["service_inventory"],
            "--service-inventory-sha256", replay["service_inventory_sha256"],
            "--shard", f"{k}/{args.jobs}", "--out", f"{Path(args.out).resolve()}.shard-{k}"]


def merge_shards(args, replay: dict, given: dict) -> int:  # noqa: ANN001
    """Merge the shards' rows in corpus order. Refused (2, nothing written) unless every shard's summary names the run
    options its parent was given (``run_options``)."""
    out = Path(args.out).resolve()
    merged, summaries = [], []
    for k in range(args.jobs):
        with open(f"{out}.shard-{k}", encoding="utf-8") as handle:
            merged.extend(json.loads(line) for line in handle)
        with open(f"{out}.shard-{k}.summary.json", encoding="utf-8") as handle:
            summaries.append(json.load(handle))
    for key, want in given.items():
        ran = sorted({json.dumps(s.get(key)) for s in summaries})
        if ran != [json.dumps(want)]:
            print(f"REFUSED: the shards ran with {key} {', '.join(ran)}, not {json.dumps(want)}, which their parent "
                  "was given", file=sys.stderr)
            return 2
    merged.sort(key=lambda r: (list(FLOORS).index(r["floor"]), r["index"]))
    with out.open("w", encoding="utf-8") as handle:
        for row in merged:
            handle.write(dumps(row) + "\n")
    summary = summarize(merged, None, {"jobs": args.jobs, "shards": summaries, **given, **replay})
    summary["connect_attempts"] = sum(s["connect_attempts"] for s in summaries)
    summary["tree_records_ladder_stages"] = sorted({s["tree_records_ladder_stages"] for s in summaries}, key=str)
    summary["tree_has_disk_budget_seam"] = sorted({s["tree_has_disk_budget_seam"] for s in summaries}, key=str)
    summary["tree_has_service_seam"] = sorted({s["tree_has_service_seam"] for s in summaries}, key=str)
    Path(f"{out}.summary.json").write_text(json.dumps(summary, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("rows", "whole_errors", "walk_errors", "connect_attempts",
                                              "service_inventory_sha256")}), file=sys.stderr)
    return 0


def _run_jobs(args, tree: Path, replay: dict) -> int:  # noqa: ANN001
    """Split the corpus over N child processes (each its own router and private root, each given every run option of
    its parent and asserting the one inventory's sha256), then merge them (``merge_shards``)."""
    children = []
    for k in range(args.jobs):
        cmd = shard_command(args, tree, replay, k)
        children.append((k, cmd, subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)))
    failed = 0
    for k, cmd, proc in children:
        _, err = proc.communicate()
        if proc.returncode != 0:
            failed += 1
            print(f"shard {k} exited {proc.returncode}: {' '.join(cmd)}\n{err}", file=sys.stderr)
    if failed:
        return 2
    return merge_shards(args, replay, run_options(args, tree, replay))


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tree", help="the tree to drive (script mode: required; module mode: its own tree only)")
    ap.add_argument("--record-service-inventory", help="record this machine's unit names to this file, then exit")
    ap.add_argument("--service-inventory", help="the recorded unit names the service-manager stub answers from")
    ap.add_argument("--service-inventory-sha256", help="the inventory's sha256, asserted before the run and by every "
                    "shard, and named in every summary")
    ap.add_argument("--state", help="an empty directory: the private root of HOME and XDG")
    ap.add_argument("--corpus", help="the corpus TSV (grammar.py's columns)")
    ap.add_argument("--out", help="the JSONL to write (one row per phrasing and floor)")
    ap.add_argument("--floor", choices=("locked", "native", "both"), default="both")
    ap.add_argument("--jobs", type=int, default=1, help="child processes, each a shard of the corpus")
    ap.add_argument("--shard", help="k/n: only every n-th row from row k (a child of --jobs)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N corpus rows (0 = all)")
    ap.add_argument("--trace", choices=("yes", "no"), default="no",
                    help="INTERGEN_TRACE on, for the far-side comparison of route()'s own fields")
    return ap


def inventory_replay(path: Path, sha256: str) -> tuple[frozenset[str], dict]:
    """The inventory's unit names, and the record of its replay every summary carries (path, sha256, header, count)."""
    path = path.resolve()
    names, header, sha = read_service_inventory(path, sha256)
    return names, {"service_inventory": str(path), "service_inventory_sha256": sha,
                   "service_inventory_header": header, "service_units": len(names)}


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.record_service_inventory:
        n, sha = record_service_inventory(Path(args.record_service_inventory))
        print(json.dumps({"service_inventory": args.record_service_inventory, "units": n, "sha256": sha}),
              file=sys.stderr)
        return 0
    if not (args.state and args.corpus and args.out and args.service_inventory and args.service_inventory_sha256):
        raise HarnessError("--state, --corpus, --out, --service-inventory and --service-inventory-sha256 are required "
                           "for a run")
    inventory, replay = inventory_replay(Path(args.service_inventory), args.service_inventory_sha256)
    print(json.dumps({k: replay[k] for k in ("service_inventory", "service_inventory_sha256", "service_units")}),
          file=sys.stderr)
    script = not __package__
    if script and not args.tree:
        raise HarnessError("--tree is required when this file runs as a script")
    tree = Path(args.tree).resolve() if args.tree else OWN_TREE
    if not script and tree != OWN_TREE:
        raise HarnessError(f"as a module the harness drives its own tree {OWN_TREE}, not {tree}")
    if not script:
        early = set(intergen_modules()) - _PACKAGE_MODULES
        if early:
            raise HarnessError(f"intergen modules imported before the environment was set: {sorted(early)[:5]}")
    os.environ["INTERGEN_TRACE"] = "1" if args.trace == "yes" else ""
    rows = read_corpus(Path(args.corpus))
    if args.limit:
        rows = rows[:args.limit]
    rows = _shard(rows, args.shard)
    if args.jobs > 1:
        if args.shard:
            raise HarnessError("--jobs and --shard together")
        Path(args.state).mkdir(parents=True, exist_ok=True)
        private_environment(Path(args.state) / "parent")
        return _run_jobs(args, tree, replay)
    private_environment(Path(args.state))
    if script:
        put_tree_first(tree)
    imported_from = assert_tree_imported(tree)
    floors = list(FLOORS) if args.floor == "both" else [args.floor]
    all_rows, timings, h = [], {}, None
    for floor in floors:
        with Harness(tree, floor, inventory) as h:
            out_rows, timings[floor] = run_rows(h, rows)
        all_rows.extend(out_rows)
    with open(args.out, "w", encoding="utf-8") as handle:
        for row in all_rows:
            handle.write(dumps(row) + "\n")
    summary = summarize(all_rows, h, {"tree": str(tree), "intergen": imported_from, "floors": floors,
                                      "timings_ms": timings, "trace": args.trace, "limit": args.limit, "seed": SEED,
                                      "corpus": str(Path(args.corpus).resolve()), "shard": args.shard, **replay})
    Path(f"{args.out}.summary.json").write_text(json.dumps(summary, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("rows", "whole_errors", "walk_errors", "connect_attempts",
                                              "service_inventory_sha256")}), file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except HarnessError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        sys.exit(64)
