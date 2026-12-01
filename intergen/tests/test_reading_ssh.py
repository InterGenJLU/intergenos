# SPDX-License-Identifier: GPL-3.0-or-later
"""Local TCP evidence does not assert SSH identity or remote reachability."""
import importlib
import ipaddress
from pathlib import Path
import struct

import pytest


def reader():
    return importlib.import_module("intergen.readings.ssh").read


def row(address, port, state="0A"):
    packed = ipaddress.ip_address(address).packed
    encoded = "".join(f"{struct.unpack('=I', packed[i:i + 4])[0]:08X}"
                      for i in range(0, len(packed), 4))
    return f"0: {encoded}:{port:04X} {('0' * len(encoded))}:0000 {state} 00000000:00000000 00:00000000 00000000 1000 0 1\n"


def put(root, relative, body):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("  sl  local_address rem_address st tx_queue\n" + body)
    return path


@pytest.mark.parametrize("address,family,source", [
    ("127.0.0.1", "ipv4", "proc/net/tcp"), ("0.0.0.0", "ipv4", "proc/net/tcp"),
    ("::1", "ipv6", "proc/net/tcp6"), ("::", "ipv6", "proc/net/tcp6"),
    ("::ffff:127.0.0.1", "ipv6", "proc/net/tcp6"),
])
def test_listener_address_forms_and_default_port_are_read(tmp_path, address, family, source):
    put(tmp_path, source, row(address, 22))
    result = reader()(tmp_path)
    assert result["status"] == "ok" and not result["errors"]
    facts = result["readings"][0]
    assert facts["listeners"] == [{"path": source, "family": family,
                                    "address": str(ipaddress.ip_address(address)), "port": 22}]
    assert facts["default_ssh_port"] == 22 and facts["default_ssh_port_listening"] is True
    assert facts["reachability_from_another_machine"] == "not read"
    assert facts["ssh_service_identity"] == facts["configured_ssh_port"] == "not read"


def test_nondefault_listeners_are_kept_and_nonlisteners_are_excluded(tmp_path):
    put(tmp_path, "proc/net/tcp", row("127.0.0.1", 2222) + row("127.0.0.1", 22, "01"))
    facts = reader()(tmp_path)["readings"][0]
    assert [r["port"] for r in facts["listeners"]] == [2222]
    assert facts["default_ssh_port_listening"] is False


def test_both_families_and_both_kernel_header_spellings_work(tmp_path):
    put(tmp_path, "proc/net/tcp", row("0.0.0.0", 22))
    path = put(tmp_path, "proc/net/tcp6", row("::", 2222))
    path.write_text(path.read_text().replace("rem_address", "remote_address"))
    facts = reader()(tmp_path)["readings"][0]
    assert facts["sources"] == ["proc/net/tcp", "proc/net/tcp6"]
    assert [r["family"] for r in facts["listeners"]] == ["ipv4", "ipv6"]


def test_missing_sources_and_empty_available_sources_are_distinct(tmp_path):
    assert reader()(tmp_path) == {"status": "not present", "readings": [], "errors": []}
    put(tmp_path, "proc/net/tcp", "")
    result = reader()(tmp_path)
    assert result["status"] == "ok" and result["readings"][0]["listeners"] == []


@pytest.mark.parametrize("bad", ["broken\n", "0: 00:0016 00000000:0000 0A\n",
                                   "0: 0100007F:XYZ1 00000000:0000 0A\n",
                                   "0: 0100007F:0016 00000000:0000 ZZ\n"])
def test_bad_rows_are_errors_and_good_rows_are_retained(tmp_path, bad):
    put(tmp_path, "proc/net/tcp", row("127.0.0.1", 2222) + bad)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable" and result["errors"]
    assert [r["port"] for r in result["readings"][0]["listeners"]] == [2222]
    assert result["readings"][0]["default_ssh_port_listening"] is None


def test_denied_family_does_not_produce_a_false_negative(tmp_path, monkeypatch):
    put(tmp_path, "proc/net/tcp", "")
    denied = put(tmp_path, "proc/net/tcp6", row("::", 22))
    original = Path.read_text
    def read_text(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("table denied")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", read_text)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert result["readings"][0]["default_ssh_port_listening"] is None


def test_a_table_cannot_escape_the_root(tmp_path):
    outside = put(tmp_path / "outside", "proc/net/tcp", row("127.0.0.1", 22))
    root = tmp_path / "root"
    path = put(root, "proc/net/tcp", "")
    path.unlink()
    path.symlink_to(outside)
    result = reader()(root)
    assert result["status"] == "unavailable" and "outside" in result["errors"][0]["error"]
