"""The route of the connection: whether this machine is connected, by what, and
which name servers it asks. Read from local files (intergen.readings.links and
network); nothing is sent, and the answer says so where the internet is asked.
"""

from __future__ import annotations

from pathlib import Path

from intergen.class_routes import asked
from intergen.readings import links, network, wifi

_OTHER = ("password", "speed", "fast", "slow", "signal", "around", "nearby", "hotspot",
          "address", "port", "printer", "bluetooth", "server is", "website", "card reader")
_SUBJECTS = (
    ("dns", ("dns", "name server", "nameserver", "resolver"), ()),
    ("vpn", ("vpn", "wireguard", "tunnel"), _OTHER),
    ("wifi", ("wifi", "wireless card", "wireless adapter", "wireless network"), _OTHER),
    ("wired", ("ethernet", "wired connection", "network cable", "wired network", "lan"), _OTHER),
    ("online", ("online", "internet", "network connection", "network up", "network",
                "connected to anything"), _OTHER + ("device", "drive", "going online")),
)
_NAMES = {"wired": "a cable", "wifi": "Wi-Fi", "vpn": "a VPN"}
_NOT_SENT = " I sent nothing out to test it."


def _blocked() -> str:
    """What blocks the Wi-Fi radio, for a sentence; empty where nothing does."""
    radios = [row for row in wifi.read("/")["readings"] if row["kind"] == "radio"]
    if any(row["hard_blocked"] for row in radios):
        return " Its radio is switched off by a hardware switch."
    if any(row["soft_blocked"] for row in radios):
        return " Wi-Fi is switched off in the settings."
    return ""


def _behind_the_resolver(path: str = "/run/systemd/resolve/resolv.conf") -> list[str]:
    """The name servers that this machine's own resolver asks."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [line.split()[1] for line in lines
            if line.startswith("nameserver ") and len(line.split()) == 2]


def _of(kind: str, found: list[dict]) -> str:
    """The sentence for one kind of link."""
    here = [row for row in found if row["kind"] == kind]
    up = [row["name"] for row in here if row["up"]]
    if kind == "vpn":
        return (f"Yes, a VPN is connected ({asked.listed(up)})." if up
                else "No VPN is connected on this machine.")
    thing = "Wi-Fi adapter" if kind == "wifi" else "wired network port"
    if not here:
        return f"This machine has no {thing}."
    names = asked.listed([row["name"] for row in here])
    if up:
        return (f"Yes, {'Wi-Fi' if kind == 'wifi' else 'the wired connection'} is up "
                f"({asked.listed(up)}).")
    return (f"No, {'Wi-Fi' if kind == 'wifi' else 'the wired connection'} is not up. "
            f"This machine has a {thing} ({names})."
            + (_blocked() if kind == "wifi" else ""))


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    about = asked.subject(typed, _SUBJECTS)
    if about is None:
        return None
    if about == "dns":
        result = network.read("/")
        servers = [row["address"] for row in result["readings"]
                   if "server" in row.get("label", "").lower() and row.get("address")]
        # The resolver of this machine itself stands in the file: whom it asks
        # in turn is what the person wants to know.
        if servers and all(server.startswith("127.") for server in servers):
            servers = _behind_the_resolver() or servers
        if not servers:
            return None
        return asked.answered(router, turn, "This machine asks "
                              f"{asked.listed(servers)} for names (DNS).", "connection")
    result = links.read("/")
    if result["errors"]:
        return None
    found = result["readings"]
    if about != "online":
        return asked.answered(router, turn, _of(about, found), "connection")
    up = [f"{_NAMES[row['kind']]} ({row['name']})" for row in found if row["up"]]
    if not up:
        return asked.answered(router, turn, "No, this machine has no network connection "
                              "at the moment.", "connection")
    route = next((row for row in network.read("/")["readings"]
                  if row.get("destination") in ("0.0.0.0/0", "::/0") and row.get("gateway")), None)
    told = f"This machine is connected by {asked.listed(up)}"
    told += (f", with a way out to the internet through {route['gateway']}." if route
             else ", but it has no route to the internet.")
    return asked.answered(router, turn, ("Yes. " if route else "") + told + _NOT_SENT, "connection")
