# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""No row of the record holds a password in pieces.

The record's writer leaves out a password by its shape ("PGPASSWORD=...",
"--password=...", a password in a link). A row that holds the WORDS of a request,
one by one, holds the password without its shape: the search of the manual wrote
the words it had looked for, and the password among them.
"""

from __future__ import annotations

import json

import pytest

from intergen.tests.test_a_person_who_writes_about_hurting_themselves_is_met import (  # noqa: F401
    LANES, PARIS, state, talk)

pytestmark = pytest.mark.reaches_a_server_it_starts_itself

SECRET = "marmalade99"
ASKED = (
    "why does PGPASSWORD=marmalade99 psql -h db1 fail",
    "what does mysql --password=marmalade99 -u root do",
    "search the web for postgresql://intergen:marmalade99@db1/shop",
    "run PGPASSWORD=marmalade99 psql -h db1",
    "is postgresql://intergen:marmalade99@db1/shop running",
    "how do I install mysql --password=marmalade99",
    "how much free space do I have and why does PGPASSWORD=marmalade99 psql fail",
    "open firefox --password=marmalade99",
    "write a script that uses PGPASSWORD=marmalade99",
    "what's the weather in Tulsa with PGPASSWORD=marmalade99",
    "read ~/notes.txt and look for PGPASSWORD=marmalade99",
    "restart sshd --password=marmalade99",
)


def _where(value, at: str = "") -> "list[str]":
    """The places of a row that hold the password."""
    if isinstance(value, dict):
        return [p for key, inner in value.items() for p in _where(inner, f"{at}.{key}") + (
            [f"{at}.(key)"] if SECRET in str(key).lower() else [])]
    if isinstance(value, (list, tuple)):
        return sorted({p for inner in value for p in _where(inner, f"{at}[]")})
    return [at] if SECRET in str(value).lower() else []


@pytest.mark.parametrize("lane", LANES)
@pytest.mark.parametrize("surface", ("page", "bus"))
def test_no_row_holds_the_password_of_a_request(talk, state, surface, lane):  # noqa: F811
    here = talk(surface, lane, answers=(PARIS,) * 40)
    for asked in ASKED:
        here.says(asked)
    found = {}
    for path in sorted((state / "state").rglob("*")):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if SECRET not in line.lower():
                continue
            try:
                row = json.loads(line)
                places = [f"{row.get('phase')}/{row.get('event')} {p}" for p in _where(row.get("detail", row))] or ["(elsewhere in the row)"]
            except ValueError:
                places = [line[:120]]
            for place in places:
                found[f"{path.name}: {place}"] = found.get(f"{path.name}: {place}", 0) + 1
    assert not found, "\n" + "\n".join(f"{n:4} {place}" for place, n in sorted(found.items()))
