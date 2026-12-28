"""The route of what is connected to this machine: monitors, USB devices,
drives and cards, cameras, sound and graphics cards, a scanner, a dock, and
what speaks over Bluetooth (intergen.readings.attached and bluetooth).

Where a thing is outside the reading, a wired headphone plug or a paired
device that is not connected, the answer says so and where to look.
"""

from __future__ import annotations

from pathlib import Path
import re

from intergen.class_routes import asked
from intergen.readings import attached, bluetooth, microphone
from intergen.state_cache import read_display_adapters

# What the reading answers of each of them: that it is there, which and how many.
_THERE = ("connected attached plugged inserted installed detected recognized recognised external "
          "second another other extra more than one what which what's into port ports")
_ONE = _THERE + " kind type model"  # and where it tells the model
_SUBJECTS = (
    ("dock", ("docked", "dock", "docking station", "undocked"), _THERE),
    ("fingerprint", ("fingerprint reader", "fingerprint sensor", "fingerprint scanner"), _THERE),
    ("bluetooth device", ("bluetooth device", "bluetooth keyboard", "bluetooth mouse", "bluetooth headphone",
                          "bluetooth headset", "bluetooth speaker", "bluetooth connected", "over bluetooth",
                          "by bluetooth", "via bluetooth", "to bluetooth", "paired"),
     _THERE + " wireless controller gamepad anything something"),
    ("bluetooth", ("bluetooth",), "on off enabled disabled turned switched active available support supported "
                                  "adapter radio status state what's"),
    ("headphone", ("headphone", "headset", "earphone", "earbud"), _THERE + " wireless usb"),
    ("monitor", ("monitor", "display", "screen"), _THERE),
    ("camera", ("webcam", "camera"), _ONE),
    ("scanner", ("scanner",), _ONE),
    ("card", ("sd card", "memory card", "microsd", "micro sd"), _THERE),
    ("drive", ("external hard drive", "external drive", "external disk", "external ssd",
               "usb drive", "usb stick", "thumb drive", "flash drive", "usb disk"), _ONE),
    ("sound card", ("sound card", "audio card", "sound device", "audio device"), _ONE),
    ("graphics card", ("graphics card", "video card", "graphics adapter", "gpu"), _ONE),
    # "Is my laptop plugged in?" asks for the power, which is not read here.
    ("usb", ("usb device", "usb", "devices are plugged in", "device is plugged in", "anything plugged in",
             "something plugged in", "have plugged in", "what's plugged in"), _THERE),
)
# The kernel lists an adapter, a camera and a sound card only where a driver runs it.
_NO_BLUETOOTH = "I see no Bluetooth adapter on this machine"
_WITHOUT_A_DRIVER = " An adapter without a driver would not show here."
_MAKERS = (("advanced micro devices", "AMD"), ("nvidia", "NVIDIA"), ("intel", "Intel"))


def _size(number: int) -> str:
    return f"{number / 1e12:.1f} TB" if number >= 1e12 else f"{number / 1e9:.0f} GB"


def _drive(row: dict) -> str:
    model = " ".join(row["model"].split())
    return f"{asked.plain(model) or 'a drive'} ({_size(row['size_bytes'])}, {row['name']})"


def _count(names: list[str], one: str, more: str) -> str:
    """One thing or several, each by its name."""
    return (f"One {one} is" if len(names) == 1 else f"{len(names)} {more} are")


def _adapter(line: str) -> str:
    """A graphics card's name out of its line: the maker as people call it, and
    the model in the last brackets."""
    whole = re.sub(r"\s*\(rev \w+\)$", "", line.split(": ", 1)[-1])
    maker = next((short for long, short in _MAKERS if whole.lower().startswith(long)), "")
    named = [part for part in re.findall(r"\[([^\]]+)\]", whole) if part != "AMD/ATI"]
    return f"{maker} {named[-1]}" if maker and named else whole


def _graphics(_rows: list[dict]) -> str | None:
    lines = [line for line in (read_display_adapters() or "").splitlines() if ": " in line]
    names = [_adapter(line) for line in lines]
    if not names:
        return None
    return (f"This machine has one graphics card: {names[0]}." if len(names) == 1 else
            f"This machine has {len(names)} graphics cards: {asked.listed(names)}.")


def _radio(_rows: list[dict]) -> str | None:
    result = bluetooth.read("/")
    if result["errors"]:
        return None
    held = [row for row in result["readings"] if row["kind"] == "controller"]
    radios = [row for row in result["readings"] if row["kind"] == "radio"]
    if not held and not radios:
        return f"{_NO_BLUETOOTH}.{_WITHOUT_A_DRIVER}"
    if any(row["hard_blocked"] for row in radios):
        return "This machine has Bluetooth, and a hardware switch keeps it off."
    if any(row["soft_blocked"] for row in radios) or not held:
        return "This machine has Bluetooth, and it is switched off."
    return ("This machine has Bluetooth, and nothing blocks its radio. Whether the desktop has it "
            "switched on stands under Settings, Bluetooth.")


def _over_bluetooth(rows: list[dict]) -> str | None:
    radio = _radio(rows)
    if radio is None or radio.startswith(_NO_BLUETOOTH):
        return radio and f"{_NO_BLUETOOTH}, so nothing can be connected over Bluetooth.{_WITHOUT_A_DRIVER}"
    names = _names(rows, "bluetooth device")
    told = (f"{_count(names, 'device', 'devices')} connected over Bluetooth: {asked.listed(names)}."
            if names else "This machine has no keyboard, mouse or other input device connected over Bluetooth.")
    return told + (" Speakers, headsets and paired devices that are not connected are not read here: "
                   "Settings, Bluetooth lists them, and so does `bluetoothctl devices Paired`.")


def _names(rows: list[dict], kind: str) -> list[str]:
    return [row["name"] for row in rows if row["kind"] == kind]


def _monitors(rows: list[dict]) -> str:
    outside = [row["name"] for row in rows if row["kind"] == "monitor" and not row["built_in"]]
    inside = any(row["kind"] == "monitor" and row["built_in"] for row in rows)
    if inside:
        return ("Only the built-in screen is connected; no external monitor is." if not outside else
                f"{_count(outside, 'external monitor', 'external monitors')} connected "
                f"({asked.listed(outside)}), beside the built-in screen.")
    if not outside:
        return "This machine has no monitor connected."
    second = " There is no second one." if len(outside) == 1 else ""
    return f"{_count(outside, 'monitor', 'monitors')} connected: {asked.listed(outside)}.{second}"


def _cards(rows: list[dict]) -> str:
    drives = [row for row in rows if row["kind"] == "drive" and row["size_bytes"]]
    cards = [_drive(row) for row in drives if row["card"]]
    if cards:
        return f"A memory card is inserted: {asked.listed(cards)}."
    maybe = [_drive(row) for row in drives if row["removable"] and row["by_usb"]]
    return "This machine has no SD card inserted." + (
        f" A card in a USB reader shows as a drive, and there is {asked.listed(maybe)}." if maybe else "")


def _drives(rows: list[dict]) -> str:
    found = [_drive(row) for row in rows if row["kind"] == "drive" and row["size_bytes"]
             and (row["by_usb"] or row["removable"]) and not row["card"]]
    return (f"{_count(found, 'external drive', 'external drives')} connected: {asked.listed(found)}."
            if found else "No external drive is connected by USB.")


def _dock(rows: list[dict]) -> str:
    if any(row["kind"] == "dock" and row["docked"] for row in rows):
        return "This machine is docked."
    named = [name for name in _names(rows, "usb") if "dock" in name.lower()]
    return (f"A dock is connected by USB: {asked.listed(named)}." if named else
            "This machine reports no dock, and no USB device calls itself one.")


def _usb_by_name(thing: str, wanted: str, interface: str | None = None):  # noqa: ANN202
    def said(rows: list[dict]) -> str:
        usb = [row for row in rows if row["kind"] == "usb"]
        found = [row["name"] for row in usb
                 if wanted in row["name"].lower() or interface in row["interfaces"]]
        if found:
            return f"This machine has a {thing}: {asked.listed(found)}."
        return ((f"None of this machine's USB devices calls itself a {thing}: {asked.listed([row['name'] for row in usb])}." if usb
                 else f"No USB device is connected, so I see no {thing}.")
                + (" A scanner on the network is not read here." if thing == "scanner" else ""))
    return said


def _headphones(rows: list[dict]) -> str:
    found = [name for kind in ("usb", "bluetooth device") for name in _names(rows, kind)
             if re.search(r"head(?:phone|set)|ear(?:phone|bud)|airpod", name.lower())]
    if found:
        return f"By their name these are connected: {asked.listed(found)}."
    return ("I see no USB device that calls itself headphones. Headphones over Bluetooth or on a plain plug are "
            "not read here: Settings, Sound shows the output in use.")


_ROOT = Path("/")
_MIC = asked.frames(
    r"(?:a |an |any )?(?:built[- ]in |internal )?mic(?:rophone)?",
    *asked.HAVE,
    r"(?:(?:do (?:i|we)|does {machine}) have|is there|does {machine} detect) "
    r"{thing}(?: (?:plugged in|connected|detected|attached))?{here}",
    r"is (?:the |my )?{thing} (?:plugged in|connected|detected|attached){here}",
    r"can {machine} hear (?:me|us)")

_AUDIO = r"(?:mic(?:rophone)?|speaker|audio|sound|volume|(?:audio )?(?:input|output))"
_LEVEL = re.compile(
    rf"(?:is (?:the |my |our )?{_AUDIO} (?:on|off|muted|unmuted|turned (?:on|off))"
    r"|are (?:the |my |our )?speakers (?:on|off|muted|unmuted)"
    r"|(?:what(?:'s| is)|show(?: me)?|check) (?:the |my |our )?"
    r"(?:(?:mic(?:rophone)?|speaker|input|output|sound|audio) )?volume(?: level| set to)?"
    r"|how loud is (?:my|this|the) (?:laptop|computer|pc|sound|audio))")
_DEVICE = re.compile(
    r"(?:(?:which|what) (?:speakers?|microphone|mic|(?:audio )?(?:input|output)(?: device)?) "
    r"(?:am i using|are we using|is selected|is active|is in use)"
    r"|what(?:'s| is) (?:my|the) (?:default )?(?:audio |sound )?(?:input|output)(?: device)?"
    r"|do (?:i|we) have (?:any )?speakers)")


def sound_settings(text: str) -> str | None:
    """A detected card cannot identify the desktop session's selected device or level."""
    words = re.sub(r" (?:right now|now|currently|at the moment)$", "", asked.in_short(text))
    level = _LEVEL.fullmatch(words)
    if not level and not _DEVICE.fullmatch(words):
        return None
    mic = re.search(r"\b(?:mic(?:rophone)?|input)\b", words)
    side = "Input" if mic else "Output"
    where = ("I can't read your desktop's sound settings from here. "
             f"Open Settings → Sound and check {side} Device.")
    if level:
        target = "@DEFAULT_AUDIO_SOURCE@" if mic else "@DEFAULT_AUDIO_SINK@"
        return (f"{where} For the current level, run `wpctl get-volume {target}` in a desktop terminal. "
                "1.00 means 100%. The [MUTED] label means the sound is off even if the level is above zero.")
    section = "Sources" if mic else "Sinks"
    return (f"{where} In a desktop terminal, `wpctl status` marks the default device "
            f"with a star under {section}.")


def _listing(kind: str, one: str, more: str):  # noqa: ANN202
    def said(rows: list[dict]) -> str:
        names = _names(rows, kind)
        return (f"{_count(names, one, more)} connected: {asked.listed(names)}." if names else
                "This machine has no USB device connected." if kind == "usb" else
                f"I see no {one} on this machine. One without a driver would not show here.")
    return said


_ANSWERS = {
    "dock": _dock, "bluetooth": _radio, "bluetooth device": _over_bluetooth,
    "headphone": _headphones, "monitor": _monitors, "card": _cards, "drive": _drives,
    "graphics card": _graphics,
    "fingerprint": _usb_by_name("fingerprint reader", "fingerprint"),
    "scanner": _usb_by_name("scanner", "scan", "06"),
    "camera": _listing("camera", "camera", "cameras"),
    "sound card": _listing("sound card", "sound card", "sound cards"),
    "usb": _listing("usb", "USB device", "USB devices"),
}


def answer(router, turn, typed):  # noqa: ANN001, ANN201
    words = asked.in_short(typed)
    if _MIC.fullmatch(words):
        told = asked.ran_nothing(router, "the microphone inputs")
        if not told:
            told = microphone.microphone(
                _ROOT, plugged=bool(re.search(r"\b(?:plugged|connected|attached)\b", words)),
                internal=bool(re.search(r"\b(?:internal|built[- ]in)\b", words)))
            if words.startswith("can ") and "Sound" not in told:
                told = (told.rstrip(".") + ", but I can't test what it picks up here, "
                        "so check the input level in Settings → Sound.")
        return asked.answered(router, turn, told, "attached_devices")
    about = asked.subject(typed, _SUBJECTS)
    if about is None:
        return None
    result = attached.read("/")
    if result["errors"]:
        return None
    told = _ANSWERS[about]([{**row, "name": asked.plain(row["name"])} if "name" in row else row for row in result["readings"]])
    return told and asked.answered(router, turn, told, "attached_devices")
