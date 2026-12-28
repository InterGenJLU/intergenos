# SPDX-License-Identifier: GPL-3.0-or-later
"""What the sound driver can say about microphones without opening one."""

from pathlib import Path
import re

_MIC = re.compile(r"\b(?:d?mic(?:rophone)?s?)\b", re.I)
_CHECK = "check Settings → Sound → Input Device"


def microphone(root: Path, *, plugged: bool, internal: bool = False) -> str:
    """A capture channel alone could also be a line input or a loopback."""
    directory = root / "proc/asound"
    try:
        inputs = {}
        for line in (directory / "pcm").read_text(encoding="utf-8").splitlines():
            match = re.fullmatch(r"(\d+)-\d+: (.+)", line)
            if not match:
                raise ValueError("unreadable sound device")
            if re.search(r": capture [1-9]\d*\b", line):
                inputs.setdefault(int(match[1]), []).append(match[2])
        if not inputs:
            return f"The sound driver lists no recording input for a microphone, so {_CHECK}."
        cards = (directory / "cards").read_text(encoding="utf-8")
        named = built_in = False
        for card, devices in inputs.items():
            row = re.search(rf"^\s*{card} \[.*?\]: (.+)$", cards, re.MULTILINE)
            mic = any(_MIC.search(device) for device in devices)
            if not internal and row and row[1].startswith("USB-Audio ") and (mic or _MIC.search(row[1])):
                return "The sound driver lists a connected USB microphone input."
            named |= mic
            if not plugged:
                for codec in (directory / f"card{card}").glob("codec#*"):
                    pins = codec.read_text(encoding="utf-8")
                    if re.search(r"Pin Default 0x[\da-f]+: \[Fixed\] Mic at ", pins, re.I):
                        built_in = True
    except (OSError, ValueError):
        return f"I couldn't read the microphone inputs, so {_CHECK}."
    if not plugged:
        if built_in:
            return "The sound driver reports a built-in microphone."
        if internal:
            return f"I can't tell whether a microphone is built in, so {_CHECK}."
        if named:
            return "The sound driver lists a microphone input."
    return f"I see a recording input but can't tell whether a microphone is plugged in, so {_CHECK}."
