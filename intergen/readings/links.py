# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the network links of this machine from sysfs, and send nothing."""

from pathlib import Path


def read(root: str | Path = "/") -> dict:
    """Report each link a person would call a connection: wired, wifi or VPN,
    and whether it is up.

    A link is up where the kernel says so, or where it has a carrier and the
    kernel gives no state, as it does for a tunnel. The loopback, bridges and
    the pairs of a container are no connection. That a link is up does not
    say that the internet answers.

    A tunnel is a VPN's. A network card made in software (a tap) is a virtual
    machine's, where it is plugged into a bridge, and is left out; any other
    is of the kind "tap": a virtual machine or a VPN may have made it.
    """
    root = Path(root).resolve()
    readings, errors = [], []

    def checked(path):
        if not path.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        return path

    def text(path):
        try:
            return checked(path).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return ""
        except OSError as error:
            if error.errno == 22:  # a link that is down gives no carrier
                return ""
            raise

    def kind_of(path):
        devtype = "\n" + text(path / "uevent") + "\n"
        if (path / "wireless").exists() or (path / "phy80211").exists():
            return "wifi"
        if "\nDEVTYPE=wireguard\n" in devtype or text(path / "type") == "512":
            return "vpn"
        flags = text(path / "tun_flags")
        if flags:
            if not int(flags, 16) & 2:  # IFF_TAP
                return "vpn"
            return None if (path / "brport").exists() else "tap"
        if text(path / "type") == "1" and (path / "device").exists():
            return "wired"
        return None

    try:
        links = sorted(checked(root / "sys/class/net").iterdir())
    except FileNotFoundError:
        links = []
    except (OSError, ValueError) as error:
        return {"status": "unavailable", "readings": [],
                "errors": [{"path": "sys/class/net", "error": str(error)}]}
    for path in links:
        try:
            kind = kind_of(path) if (path / "operstate").exists() else None
            if kind is None:
                continue
            state = text(path / "operstate")
            readings.append({"kind": kind, "name": path.name, "operstate": state,
                             "up": state == "up" or (state == "unknown" and text(path / "carrier") == "1")})
        except (OSError, ValueError) as error:
            errors.append({"path": path.relative_to(root).as_posix(), "error": str(error)})
    status = "unavailable" if errors else "ok" if readings else "not present"
    return {"status": status, "readings": readings, "errors": errors}
