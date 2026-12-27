"""The route of the connection: whether this machine is connected, by what, and
which name servers it asks. Read from local files (intergen.readings.links and
network); nothing is sent, and the answer says so where the internet is asked.
"""

from __future__ import annotations

import re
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
    return asked.answered(router, turn, _online(found), "connection")


def _online(found: list[dict], *, name: bool = False) -> str:
    up = [f"{_NAMES[row['kind']]} ({asked.plain(row['name'])})" for row in found if row["up"] and row["kind"] in _NAMES]
    if not up:
        return "This machine has no connection over Wi-Fi, a cable or a VPN at the moment."
    told = f"This machine is connected by {asked.listed(up)}"
    # A way out needs no gateway where the link itself leads to one other end.
    routes = network.read("/")
    route = min((row for row in routes["readings"] if row.get("destination") in ("0.0.0.0/0", "::/0")),
                key=lambda row: not row.get("gateway"), default=None)
    if route:
        via = asked.plain(route.get("gateway") or route["interface"])
        told += f", with a way out to the internet through {via}."
    elif routes.get("errors"):
        told += ", but I couldn't verify the default route."
    else:
        told += ", but it has no route to the internet."
    if name:
        return (told + " I can see the interface, but not the network name. The menu at the top right of the "
                "screen shows it; in a terminal, `nmcli connection show --active` does.")
    return told + _NOT_SENT


_LINK = re.compile(
    r"(?:(?:am i|are we|is (?:this|my) (?:computer|machine|laptop|pc)) (?:still )?connected"
    r"|do (?:i|we) have (?:an? )?(?:(?:internet|network) )?connection"
    r"|is (?:the |my |our )?(?:internet|web|network|connection|internet connection) "
    r"(?:working|up|down|connected|available|online))")
# The name of the network, in the words people use for it. It is not read here:
# the answer says what is, and where the name stands.
_THE_NETWORK = r"(?:my|our|the|this) (?:current )?(?:wi-?fi|wireless|network|(?:wi-?fi|wireless) network)"
_NETWORK_NAME = re.compile(
    r"(?:(?:what|which) (?:wi-?fi|network|(?:wi-?fi|wireless) network) (?:am i|are we|is (?:this|my) (?:computer|machine|laptop|pc)) "
    r"(?:on|using|connected to)"
    rf"|what(?:'?s| is) {_THE_NETWORK}(?:'s)? (?:name|called|ssid)"
    rf"|what(?:'?s| is) the name of {_THE_NETWORK}(?: (?:i'm|i am|we're|we are) (?:on|using|connected to))?"
    r"|what(?:'?s| is) (?:my|the) ssid)")
_CLOSING_NOW = re.compile(r" (?:right now|now|currently|at the moment)$")
# The words a person files the network's name under. "Wifi password" is none of them.
_NAME_KEPT = re.compile(
    r"(?:(?:my|your|our|the) )?(?:(?:home|house|office|work|guest|own) )?"
    r"(?:wi-?fi|wireless|network|ssid)(?: (?:network|name|ssid|network name))?(?: is called)?")


def told_name(text: str, facts) -> str | None:  # noqa: ANN001
    """The network's name as the person asked for it to be remembered, where the whole
    question asks for that name; None otherwise. ``facts`` are (key, value) pairs, the
    newest first. This machine's own reading holds no name (_online)."""
    if not _NETWORK_NAME.fullmatch(_CLOSING_NOW.sub("", asked.in_short(text))):
        return None
    return next((f"{key[:1].upper()}{key[1:]} is {value.strip()}." for key, value in facts
                 if _NAME_KEPT.fullmatch(" ".join(key.lower().split()))), None)


def question(text: str, *, behind_talk: bool) -> str | None:
    """A complete question about connectivity or the web itself, before a search offer."""
    words = asked.in_short(text)
    if re.fullmatch(r"what(?:'s| is) the internet", words):
        return ("The internet is a worldwide network of networks. It carries web pages, "
                "email and other traffic between computers.")
    if re.fullmatch(r"what(?:'s| is) the web", words):
        return "The web is the collection of linked pages and sites you open in a browser over the internet."
    if re.fullmatch(r"(?:what|which) (?:web )?browser do i use for the (?:web|internet)", words):
        return ("To see your default browser, open Settings → Apps → Default Apps and look beside Web. "
                "In a terminal, run `xdg-settings get default-web-browser`.")
    words = _CLOSING_NOW.sub("", words)
    name = bool(_NETWORK_NAME.fullmatch(words))
    if not name and not _LINK.fullmatch(words):
        return None
    if behind_talk and re.fullmatch(r"(?:am i|are we) (?:still )?connected", words):
        return None
    result = links.read("/")
    if result["errors"]:
        return "I couldn't read the network links. Check the network icon in the top bar." + _NOT_SENT
    return _online(result["readings"], name=name)
