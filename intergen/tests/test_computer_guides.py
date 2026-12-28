# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep credentials out of command examples in the computer guides."""
import json
from pathlib import Path
import re

import pytest


DATA = Path(__file__).parents[1] / "data" / "howto"


@pytest.mark.parametrize("domain", ["files", "hardware", "media", "display", "networking", "system"])
def test_secrets_are_not_command_arguments(domain):
    rows = json.loads((DATA / f"{domain}.json").read_text(encoding="utf-8"))
    bad = []
    for row in rows:
        examples = re.findall(r"`([^`]+)`", row["answer"].replace("```", "`"))
        examples.append((row.get("action") or {}).get("command", ""))
        for example in examples:
            for line in example.splitlines():
                argv = line.partition("#")[0].strip()
                if re.search(r"\bnmcli\b.*\bwifi connect\b", argv):
                    if not re.fullmatch(r'nmcli --ask device wifi connect "NAME"', argv):
                        bad.append(row["id"])
                elif re.search(r"(?i)(?:^|\s)(?:--?(?:password|passphrase|token|api-key|secret)|"
                               r"(?:password|passphrase|token|psk|secret|api_key)=)(?:\S|\s+\S)", argv):
                    bad.append(row["id"])
    assert not bad, bad
