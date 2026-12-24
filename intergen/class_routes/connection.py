"""The route of the connection: whether this machine is connected, by what, and
which name servers it asks. Read from local files (intergen.readings.links and
network); nothing is sent, and the answer says so where the internet is asked.
"""

from __future__ import annotations

from pathlib import Path

from intergen.class_routes import asked
from intergen.readings import links, network, wifi

# What the reading answers of a link: that it is there, and whether it is up.
# "What" and "which" ask for the name of a network, which is not read here.
_UP = ("connected connection up down on off enabled disabled turned switched active status state "
       "card adapter network installed using")
_SUBJECTS = (
    ("dns", ("dns", "dns server", "name server", "nameserver", "resolver"), "what which what's address using set"),
    ("vpn", ("vpn", "wireguard", "tunnel"), _UP + " running"),
    ("wifi", ("wifi", "wireless card", "wireless adapter", "wireless network"), _UP),
    ("wired", ("ethernet", "wired connection", "network cable", "wired network", "lan"), _UP + " plugged port cable"),
    ("online", ("connected to anything",), ""),
    ("online", ("online", "internet", "network connection", "network up", "network"), _UP + " access"),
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
        made = [row["name"] for row in found if row["kind"] == "tap" and row["up"]]
        return (f"A VPN is connected ({asked.listed(up)})." if up else
                "This machine has no VPN link that is up." + (
                    f" {asked.listed(made)} may be one: a virtual machine or a VPN makes such a link, and which of "
                    "them made it is not read here." if made else ""))
    thing = "Wi-Fi adapter" if kind == "wifi" else "wired network port"
    if not here:  # the kernel lists a link only where a driver runs it
        return f"I see no {thing} on this machine. One without a driver would not show here."
    names = asked.listed([row["name"] for row in here])
    if up:
        return f"{'Wi-Fi' if kind == 'wifi' else 'The wired connection'} is up ({asked.listed(up)})."
    return (f"{'Wi-Fi' if kind == 'wifi' else 'The wired connection'} is not up. "
            f"This machine has a {thing} ({names})."
            + (_blocked() if kind == "wifi" else ""))


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    about = asked.subject(typed, _SUBJECTS)
    if about is None or " networks " in asked.said(typed):  # which there are is not read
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
    up = [f"{_NAMES[row['kind']]} ({row['name']})" for row in found if row["up"] and row["kind"] in _NAMES]
    if not up:
        return asked.answered(router, turn, "This machine has no connection over Wi-Fi, a cable or a VPN "
                              "at the moment.", "connection")
    # A way out needs no gateway where the link itself leads to one other end.
    route = min((row for row in network.read("/")["readings"] if row.get("destination") in ("0.0.0.0/0", "::/0")),
                key=lambda row: not row.get("gateway"), default=None)
    told = f"This machine is connected by {asked.listed(up)}"
    told += (f", with a way out to the internet through {route.get('gateway') or route['interface']}." if route
             else ", but it has no route to the internet.")
    return asked.answered(router, turn, told + _NOT_SENT, "connection")
