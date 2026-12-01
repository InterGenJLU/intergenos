# SPDX-License-Identifier: GPL-3.0-or-later
"""Read addresses, usable routes and resolver name servers from local files."""
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address
from pathlib import Path
import sys


def _ipv4_addresses(text):
    found = set()
    leaf = None
    for line in text.splitlines():
        words = line.split()
        if not words:
            continue
        if words in (["Main:"], ["Local:"]):
            leaf = None
        elif len(words) == 2 and words[0] == "Id" and words[1].endswith(":"):
            int(words[1][:-1])
            leaf = None
        elif words[0] == "+--" and len(words) >= 2:
            IPv4Network(words[1], strict=False)
            leaf = None
        elif words[0] == "|--" and len(words) == 2:
            leaf = IPv4Address(words[1])
        elif words[0].startswith("/") and len(words) in (3, 4) and leaf is not None:
            prefix = int(words[0][1:])
            if not 0 <= prefix <= 32:
                raise ValueError("invalid IPv4 prefix")
            if len(words) == 4:
                if not words[3].startswith("tos=") or not 0 <= int(words[3][4:]) <= 255:
                    raise ValueError("invalid IPv4 alias type of service")
            if words[:3] == ["/32", "host", "LOCAL"]:
                found.add(leaf)
        else:
            raise ValueError("unrecognized IPv4 address record")
    return [{"address": str(value)} for value in sorted(found)]


def _v6(word):
    return IPv6Address(bytes.fromhex(word))


def _ipv6_addresses(text):
    rows = []
    for line in text.splitlines():
        words = line.split()
        if not words:
            continue
        if len(words) != 6:
            raise ValueError("unrecognized IPv6 address record")
        address, prefix = _v6(words[0]), int(words[2], 16)
        IPv6Network((address, prefix), strict=False)
        rows.append({"address": str(address), "prefix": prefix, "interface": words[5]})
    return rows


def _ipv4_routes(text):
    lines = [line.split() for line in text.splitlines() if line.split()]
    if not lines:
        return []
    if lines[0] != "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT".split():
        raise ValueError("unrecognized IPv4 route header")
    rows = []
    for words in lines[1:]:
        if len(words) != 11:
            raise ValueError("unrecognized IPv4 route record")
        destination, gateway, mask = (IPv4Address(int(words[i], 16).to_bytes(4, sys.byteorder)) for i in (1, 2, 7))
        network = IPv4Network(f"{destination}/{mask}", strict=False)
        flags, metric = int(words[3], 16), int(words[6])
        if metric < 0:
            raise ValueError("invalid route metric")
        if flags & 1 and not flags & 512:
            rows.append({"destination": str(network), "gateway": str(gateway) if int(gateway) else None,
                         "interface": words[0], "metric": metric})
    return rows


def _ipv6_routes(text):
    rows = []
    for line in text.splitlines():
        words = line.split()
        if not words:
            continue
        if len(words) != 10:
            raise ValueError("unrecognized IPv6 route record")
        destination = IPv6Network((_v6(words[0]), int(words[1], 16)), strict=False)
        source = IPv6Network((_v6(words[2]), int(words[3], 16)), strict=False)
        gateway, metric, flags = _v6(words[4]), int(words[5], 16), int(words[8], 16)
        if metric < 0:
            raise ValueError("invalid route metric")
        if flags & 1 and not flags & 512:
            rows.append({"destination": str(destination), "source": str(source),
                         "gateway": str(gateway) if int(gateway) else None,
                         "interface": words[9], "metric": metric})
    return rows


def _name_servers(text):
    addresses = []
    for line in text.splitlines():
        words = line.split("#", 1)[0].split(";", 1)[0].split()
        if words and words[0] == "nameserver":
            if len(words) != 2:
                raise ValueError("unrecognized name-server record")
            address = str(ip_address(words[1]))
            if address not in addresses:
                addresses.append(address)
    return [{"address": address} for address in addresses]


def read(root: str | Path = "/") -> dict:
    """Return source-labelled readings, named absence or explicit read errors."""
    root = Path(root).resolve()
    readings, errors = [], []
    present = False
    for relative, label, parser in (
        ("proc/net/fib_trie", "IPv4 addresses", _ipv4_addresses),
        ("proc/net/if_inet6", "IPv6 addresses", _ipv6_addresses),
        ("proc/net/route", "Usable IPv4 routes", _ipv4_routes),
        ("proc/net/ipv6_route", "Usable IPv6 routes", _ipv6_routes),
        ("etc/resolv.conf", "Resolver name servers", _name_servers),
    ):
        path = root / relative
        try:
            target = path.resolve()
            if not target.is_relative_to(root):
                raise ValueError("path is outside the supplied root")
            rows = parser(target.read_text(encoding="utf-8"))
        except FileNotFoundError:
            rows = []
        except (OSError, ValueError, OverflowError) as error:
            errors.append({"path": relative, "error": str(error)})
            continue
        if rows:
            present = True
            readings.extend({"path": relative, "label": label, **row} for row in rows)
        else:
            readings.append({"path": relative, "label": label, "status": "not present"})
    status = "unavailable" if errors else "ok" if present else "not present"
    return {"status": status, "readings": readings, "errors": errors}
