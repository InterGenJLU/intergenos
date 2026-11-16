"""The routing suite's contract table (the generated routing suite, leg 2.1).

One row per class of the assistant's standard. Each row names, as the decision
trace spells them, the answerers a phrasing of that class may reach and the
ones it must never reach: route ``source`` values, ladder stage names, keyword
intents and tool names. The table is data: every property of the suite reads
it, nothing in the suite hard-codes a class. The vocabulary the table may use
is derived from the tree itself (``router.py``, ``intents.py``, the tool
modules), so a renamed stage or a retired source breaks the contract test
before it can silently hollow out a property.

The seed set is held out: nothing here reads it, and the table carries no
phrasing. The required and forbidden answerers were translated from the
standard's words to route names by hand.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
TREE = HERE.parents[2]
CONTRACT_TSV = HERE / "contract.tsv"
ROUTER_PY = TREE / "intergen" / "router.py"
INTENTS_PY = TREE / "intergen" / "intents.py"
TOOLS_DIR = TREE / "intergen" / "tools"
CURATED_TSV = TREE / "intergen" / "tests" / "curated_route_regressions.tsv"

COLUMNS = (
    "class", "name", "group",
    "allowed_sources", "forbidden_sources",
    "allowed_stages", "forbidden_stages",
    "allowed_intents", "forbidden_intents",
    "allowed_tools", "forbidden_tools",
    "required_argument", "near_miss_classes", "note",
)
GROUPS = ("deterministic", "acting")
STANDARD_CLASSES = frozenset(range(1, 11))


@dataclass(frozen=True)
class ClassContract:
    class_id: int
    name: str
    group: str
    allowed_sources: frozenset[str]
    forbidden_sources: frozenset[str]
    allowed_stages: frozenset[str]
    forbidden_stages: frozenset[str]
    allowed_intents: frozenset[str]
    forbidden_intents: frozenset[str]
    allowed_tools: frozenset[str]
    forbidden_tools: frozenset[str]
    required_argument: str
    near_miss_classes: frozenset[int]
    note: str


def _names(cell: str) -> frozenset[str]:
    parts = [p.strip() for p in cell.split(",")]
    return frozenset(p for p in parts if p and p != "-")


def _ints(cell: str) -> frozenset[int]:
    return frozenset(int(p) for p in _names(cell))


def load_contract(path: Path = CONTRACT_TSV) -> dict[int, ClassContract]:
    """Read the table; a malformed row raises rather than loading partially."""
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ValueError(f"{path.name}: columns {reader.fieldnames} != {COLUMNS}")
        rows: dict[int, ClassContract] = {}
        for raw in reader:
            row = ClassContract(
                class_id=int(raw["class"]),
                name=raw["name"].strip(),
                group=raw["group"].strip(),
                allowed_sources=_names(raw["allowed_sources"]),
                forbidden_sources=_names(raw["forbidden_sources"]),
                allowed_stages=_names(raw["allowed_stages"]),
                forbidden_stages=_names(raw["forbidden_stages"]),
                allowed_intents=_names(raw["allowed_intents"]),
                forbidden_intents=_names(raw["forbidden_intents"]),
                allowed_tools=_names(raw["allowed_tools"]),
                forbidden_tools=_names(raw["forbidden_tools"]),
                required_argument="" if raw["required_argument"].strip() == "-" else raw["required_argument"].strip(),
                near_miss_classes=_ints(raw["near_miss_classes"]),
                note=raw["note"].strip(),
            )
            if row.class_id in rows:
                raise ValueError(f"{path.name}: class {row.class_id} appears twice")
            rows[row.class_id] = row
    return rows


_SOURCE_RE = re.compile(r'source="([a-z_0-9]+)"')
# a record names its source after the turn's start time, which a step of the ladder reads from the turn (turn.t0)
_RECORD_RE = re.compile(r'_record\([^,()]+,\s*(?:turn\.)?t0,\s*"([a-z_0-9]+)"')
_STAGE_RE = re.compile(r'_stage\(\s*"([a-z_0-9]+)"')
_INTENT_RE = re.compile(r'register_[a-z_]+\(\s*"([a-z_0-9]+)"')
_TOOL_CLASS_RE = re.compile(r"^class \w+\(BaseTool\)", re.M)


def router_sources(text: str | None = None) -> frozenset[str]:
    """Every ``source`` value the router can put on a route result."""
    text = ROUTER_PY.read_text(encoding="utf-8") if text is None else text
    return frozenset(_SOURCE_RE.findall(text)) | frozenset(_RECORD_RE.findall(text))


def router_stages(text: str | None = None) -> frozenset[str]:
    """Every ladder stage name the router records in the trail."""
    text = ROUTER_PY.read_text(encoding="utf-8") if text is None else text
    return frozenset(_STAGE_RE.findall(text))


def intent_names(text: str | None = None) -> frozenset[str]:
    """Every keyword or semantic intent the matcher registers."""
    text = INTENTS_PY.read_text(encoding="utf-8") if text is None else text
    return frozenset(_INTENT_RE.findall(text))


def tool_names(tools_dir: Path = TOOLS_DIR) -> frozenset[str]:
    """Every tool module: a file under intergen/tools that defines a BaseTool."""
    found = set()
    for path in sorted(tools_dir.glob("*.py")):
        if path.stem == "__init__":
            continue
        if _TOOL_CLASS_RE.search(path.read_text(encoding="utf-8")):
            found.add(path.stem)
    return frozenset(found)


def curated_routes(path: Path = CURATED_TSV) -> frozenset[str]:
    """The ROUTE column of the curated regression set."""
    with path.open(newline="", encoding="utf-8") as handle:
        return frozenset(row["ROUTE"].strip() for row in csv.DictReader(handle, delimiter="\t"))
