# SPDX-License-Identifier: GPL-3.0-or-later
"""Account readings preserve local records and report malformed sources."""
import importlib
from pathlib import Path

import pytest


def reader():
    return importlib.import_module("intergen.readings.accounts").read


def put(root, value):
    path = root / "etc/passwd"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")
    return path


def test_local_accounts_include_system_and_regular_records(tmp_path):
    put(tmp_path, "root:SECRET:0:0:UNNEEDED:/:/bin/sh\n"
                  "axuser:x:1000:1000::/home/axuser:/bin/bash\n"
                  "nobody:x:65534:65534::/:/bin/false\n")
    result = reader()(tmp_path)
    assert result == {"status": "ok", "readings": [
        {"path": "etc/passwd", "name": "root", "uid": 0, "gid": 0, "home": "/", "shell": "/bin/sh"},
        {"path": "etc/passwd", "name": "axuser", "uid": 1000, "gid": 1000,
         "home": "/home/axuser", "shell": "/bin/bash"},
        {"path": "etc/passwd", "name": "nobody", "uid": 65534, "gid": 65534,
         "home": "/", "shell": "/bin/false"},
    ], "errors": []}
    assert "SECRET" not in repr(result) and "UNNEEDED" not in repr(result)


def test_empty_optional_fields_shared_uids_and_comments_are_valid(tmp_path):
    put(tmp_path, "# local records\n\nalias:x:0001:0002:::\nother:x:1:2:::\n")
    result = reader()(tmp_path)
    assert result["status"] == "ok"
    assert [row["uid"] for row in result["readings"]] == [1, 1]
    assert all(row["home"] == row["shell"] == "" for row in result["readings"])


def test_machine_and_unicode_names_are_source_values(tmp_path):
    put(tmp_path, "machine$:x:1001:1001::/:/bin/sh\nélise:x:1002:1002::/:/bin/sh\n")
    assert [row["name"] for row in reader()(tmp_path)["readings"]] == ["machine$", "élise"]


def test_missing_or_empty_file_is_not_present(tmp_path):
    absent = {"status": "not present", "readings": [], "errors": []}
    assert reader()(tmp_path) == absent
    put(tmp_path, "")
    assert reader()(tmp_path) == absent


@pytest.mark.parametrize("bad", ["broken", "axuser:x:not-a-number:1::/:/bin/sh",
                                   "axuser:x:1:-1::/:/bin/sh", ":x:1:1::/:/bin/sh"])
def test_bad_rows_do_not_hide_good_rows(tmp_path, bad):
    put(tmp_path, "root:x:0:0::/:/bin/sh\n" + bad + "\n")
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert [row["name"] for row in result["readings"]] == ["root"]
    assert result["errors"][0]["path"] == "etc/passwd:2"


@pytest.mark.parametrize("directive", ["+::::::", "-hidden::::::", "+@group"])
def test_external_account_directives_are_explicitly_unresolved(tmp_path, directive):
    put(tmp_path, directive + "\n")
    result = reader()(tmp_path)
    assert result["status"] == "unavailable" and result["readings"] == []
    assert "external" in result["errors"][0]["error"]


def test_duplicate_names_are_kept_but_marked_unavailable(tmp_path):
    put(tmp_path, "axuser:x:1000:1000::/:/bin/sh\naxuser:x:1001:1001::/:/bin/sh\n")
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert [row["uid"] for row in result["readings"]] == [1000, 1001]
    assert "duplicate" in result["errors"][0]["error"]


def test_denied_read_is_unavailable(tmp_path, monkeypatch):
    put(tmp_path, "root:x:0:0::/:/bin/sh\n")
    def denied(*args, **kwargs):
        raise PermissionError("account source denied")
    monkeypatch.setattr(Path, "read_text", denied)
    result = reader()(tmp_path)
    assert result == {"status": "unavailable", "readings": [], "errors": [
        {"path": "etc/passwd", "error": "account source denied"},
    ]}


def test_fixture_link_cannot_read_accounts_outside_its_root(tmp_path):
    outside = put(tmp_path / "outside", "root:x:0:0::/:/bin/sh\n")
    root = tmp_path / "root"
    (root / "etc").mkdir(parents=True)
    (root / "etc/passwd").symlink_to(outside)
    result = reader()(root)
    assert result["status"] == "unavailable" and "outside" in result["errors"][0]["error"]
