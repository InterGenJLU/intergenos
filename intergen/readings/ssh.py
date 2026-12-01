# SPDX-License-Identifier: GPL-3.0-or-later
"""Read local TCP listening evidence without probing another machine."""
import ipaddress
from pathlib import Path
import re
import sys


def read(root: str | Path = "/") -> dict:
    """Report local listeners and mark the conventional SSH port explicitly.

    A listening port does not identify its service or prove remote reachability.
    All local TCP ports remain visible; configured SSH ports are not inferred.
    """
    listeners, sources, errors = [], [], []
    try:
        root = Path(root).resolve()
    except (OSError, ValueError) as error:
        return {"status": "unavailable", "readings": [],
                "errors": [{"path": ".", "error": str(error)}]}
    for relative, family, width in (("proc/net/tcp", "ipv4", 8), ("proc/net/tcp6", "ipv6", 32)):
        try:
            path = root / relative
            if not path.resolve().is_relative_to(root):
                raise ValueError("path is outside the supplied root")
            lines = path.read_text(encoding="ascii").splitlines()
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as error:
            errors.append({"path": relative, "error": str(error)})
            continue
        sources.append(relative)
        for number, line in enumerate(lines, 1):
            fields = line.split()
            if not fields:
                continue
            try:
                if fields[0] == "sl":
                    if len(fields) < 4 or fields[1] != "local_address" or fields[3] != "st":
                        raise ValueError("invalid TCP table header")
                    continue
                if (len(fields) < 4 or not re.fullmatch(r"[0-9]+:", fields[0])
                        or not re.fullmatch(r"[0-9A-Fa-f]{2}", fields[3])):
                    raise ValueError("invalid TCP table row")
                address, separator, port = fields[1].partition(":")
                if (not separator or len(address) != width
                        or not re.fullmatch(r"[0-9A-Fa-f]+", address)
                        or not re.fullmatch(r"[0-9A-Fa-f]{4}", port)):
                    raise ValueError("invalid local TCP address or port")
                packed = b"".join(int(address[i:i + 8], 16).to_bytes(4, sys.byteorder)
                                  for i in range(0, width, 8))
                decoded = str(ipaddress.ip_address(packed))
                if int(fields[3], 16) == 10:
                    listeners.append({"path": relative, "family": family,
                                      "address": decoded, "port": int(port, 16)})
            except ValueError as error:
                errors.append({"path": relative + ":" + str(number), "error": str(error)})
    readings = []
    if sources:
        default_present = any(row["port"] == 22 for row in listeners)
        readings.append({
            "sources": sources, "listeners": listeners, "default_ssh_port": 22,
            "default_ssh_port_listening": default_present if default_present or not errors else None,
            "configured_ssh_port": "not read", "ssh_service_identity": "not read",
            "reachability_from_another_machine": "not read",
        })
    status = "unavailable" if errors else "ok" if readings else "not present"
    return {"status": status, "readings": readings, "errors": errors}
