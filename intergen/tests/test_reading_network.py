# SPDX-License-Identifier: GPL-3.0-or-later
"""Network readings use the supplied files and report incomplete observations."""
import importlib
from pathlib import Path
import sys

import pytest


def reader():
    assert (Path(__file__).parents[1] / "readings/network.py").is_file(), "network reader is absent"
    return importlib.import_module("intergen.readings.network").read


def put(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def present(result):
    return [row for row in result["readings"] if row.get("status") != "not present"]


def test_ipv4_local_hosts_are_deduplicated_and_prefix_routes_are_not_addresses(tmp_path):
    put(tmp_path, "proc/net/fib_trie", "Main:\n +-- 127.0.0.0/8 2 0 2\n"
        " |-- 127.0.0.0\n /8 host LOCAL\n |-- 127.0.0.1\n /32 host LOCAL\n"
        "Local:\n |-- 127.0.0.1\n /32 host LOCAL\n |-- 127.0.0.2\n /32 link BROADCAST\n")
    result = reader()(tmp_path)
    assert result["status"] == "ok" and not result["errors"]
    assert [row["address"] for row in present(result)] == ["127.0.0.1"]


def test_ipv6_address_retains_interface_and_prefix(tmp_path):
    put(tmp_path, "proc/net/if_inet6", "00000000000000000000000000000001 01 80 10 80 lo\n")
    row, = present(reader()(tmp_path))
    assert (row["address"], row["prefix"], row["interface"]) == ("::1", 128, "lo")


def test_ipv4_routes_decode_native_byte_order_and_skip_down_or_rejected_rows(tmp_path):
    gateway = int.from_bytes(bytes((127, 0, 0, 1)), sys.byteorder)
    header = "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
    put(tmp_path, "proc/net/route", header +
        f"lo 00000000 {gateway:08X} 0003 0 0 10 00000000 0 0 0\n" +
        f"lo 00000000 {gateway:08X} 0000 0 0 20 00000000 0 0 0\n" +
        f"lo 00000000 {gateway:08X} 0201 0 0 30 00000000 0 0 0\n")
    row, = present(reader()(tmp_path))
    assert (row["destination"], row["gateway"], row["metric"]) == ("0.0.0.0/0", "127.0.0.1", 10)


def test_ipv6_routes_decode_prefix_metric_and_direct_routes(tmp_path):
    zero = "0" * 32
    put(tmp_path, "proc/net/ipv6_route",
        f"{zero} 00 {zero} 00 {zero} 00000064 00000000 00000000 00000001 lo\n" +
        f"{zero} 00 {zero} 00 {zero} 00000000 00000000 00000000 00200200 lo\n")
    row, = present(reader()(tmp_path))
    assert (row["destination"], row["source"], row["gateway"], row["metric"]) == ("::/0", "::/0", None, 100)


def test_name_servers_keep_order_and_ignore_other_directives(tmp_path):
    put(tmp_path, "etc/resolv.conf", "# resolver\nsearch example.test\n"
        "nameserver ::1 # local\nnameserver 127.0.0.1\nnameserver ::1\noptions rotate\n")
    assert [row["address"] for row in present(reader()(tmp_path))] == ["::1", "127.0.0.1"]


def test_absent_sources_are_named_without_errors(tmp_path):
    result = reader()(str(tmp_path))
    assert set(result) == {"status", "readings", "errors"}
    assert result["status"] == "not present" and result["errors"] == []
    assert len(result["readings"]) == 5
    assert all(row["status"] == "not present" and row["path"] and row["label"] for row in result["readings"])


@pytest.mark.parametrize(("path", "text"), [
    ("proc/net/fib_trie", "unexpected format"),
    ("proc/net/if_inet6", "not an address record"),
    ("proc/net/route", "wrong header"),
    ("proc/net/ipv6_route", "not a route record"),
    ("etc/resolv.conf", "nameserver not-an-address"),
])
def test_invalid_data_is_unavailable_not_absent(tmp_path, path, text):
    put(tmp_path, path, text)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert len(result["errors"]) == 1 and result["errors"][0]["path"] == path


def test_read_failure_preserves_other_sources(tmp_path, monkeypatch):
    denied = put(tmp_path, "proc/net/fib_trie", "Main:\n")
    put(tmp_path, "etc/resolv.conf", "nameserver ::1\n")
    original = Path.read_text
    def read_text(path, *args, **kwargs):
        if path == denied:
            raise PermissionError("read denied")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", read_text)
    result = reader()(tmp_path)
    assert result["status"] == "unavailable"
    assert [row["address"] for row in present(result)] == ["::1"]
    assert result["errors"] == [{"path": "proc/net/fib_trie", "error": "read denied"}]


def test_resolver_links_inside_the_fixture_work(tmp_path):
    put(tmp_path, "run/resolver.conf", "nameserver ::1\n")
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc/resolv.conf").symlink_to("../run/resolver.conf")
    assert present(reader()(tmp_path))[0]["address"] == "::1"


def test_fixture_links_outside_the_root_are_reported(tmp_path):
    outside = put(tmp_path, "outside.conf", "nameserver ::1\n")
    root = tmp_path / "fixture"
    (root / "etc").mkdir(parents=True)
    (root / "etc/resolv.conf").symlink_to(outside)
    result = reader()(root)
    assert result["status"] == "unavailable" and not present(result)
    assert "outside the supplied root" in result["errors"][0]["error"]


def test_numbered_routing_table_headers_are_read_and_reset_the_previous_leaf(tmp_path):
    source = put(tmp_path, "proc/net/fib_trie", "Main:\n |-- 127.0.0.1\n /32 host LOCAL\n"
                 "Id 52:\n |-- 127.0.0.2\n /32 host LOCAL\n"
                 "Id -1:\n |-- 127.0.0.3\n /32 host LOCAL\n")
    result = reader()(tmp_path)
    assert result["status"] == "ok" and not result["errors"]
    assert [row["address"] for row in present(result)] == ["127.0.0.1", "127.0.0.2", "127.0.0.3"]
    source.write_text("Main:\n |-- 127.0.0.1\nId 52:\n /32 host LOCAL\n")
    assert reader()(tmp_path)["status"] == "unavailable"


def test_alias_with_optional_type_of_service_keeps_local_addresses(tmp_path):
    source = put(tmp_path, "proc/net/fib_trie", "Local:\n |-- 127.0.0.1\n /32 host LOCAL tos=16\n"
                 " |-- 127.0.0.0\n /8 link UNICAST tos=32\n")
    result = reader()(tmp_path)
    assert result["status"] == "ok" and not result["errors"]
    assert [row["address"] for row in present(result)] == ["127.0.0.1"]
    source.write_text("Local:\n |-- 127.0.0.1\n /32 host LOCAL other=16\n")
    assert reader()(tmp_path)["status"] == "unavailable"
