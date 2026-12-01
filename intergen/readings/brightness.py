# SPDX-License-Identifier: GPL-3.0-or-later
"""Read backlight settings and reported brightness without changing them."""

from pathlib import Path


def read(root: str | Path = "/") -> dict:
    """Return backlight counters and their reported fraction of the maximum."""
    root = Path(root).resolve()
    readings = []
    errors = []

    def checked(path):
        if not path.resolve().is_relative_to(root):
            raise ValueError("path is outside the supplied root")
        return path

    def number(path):
        value = int(checked(path).read_text(encoding="utf-8").strip())
        if value < 0:
            raise ValueError("brightness counter is negative")
        return value

    def failed(path, error):
        errors.append({"path": path.relative_to(root).as_posix(), "error": str(error)})

    directory = root / "sys/class/backlight"
    try:
        devices = sorted(checked(directory).iterdir())
    except FileNotFoundError:
        devices = []
    except (OSError, ValueError) as error:
        failed(directory, error)
        devices = []
    for device in devices:
        try:
            requested = number(device / "brightness")
            maximum = number(device / "max_brightness")
            if maximum == 0:
                raise ValueError("maximum brightness is zero")
            try:
                actual = number(device / "actual_brightness")
            except FileNotFoundError:
                actual = None
            source = "actual_brightness" if actual is not None else "brightness"
            value = actual if actual is not None else requested
            readings.append({"path": device.relative_to(root).as_posix(),
                             "name": device.name, "brightness": requested,
                             "max_brightness": maximum, "actual_brightness": actual,
                             "percent": value / maximum * 100, "percent_source": source})
        except (OSError, ValueError, OverflowError) as error:
            failed(device, error)

    status = "unavailable" if errors else "ok" if readings else "not present"
    return {"status": status, "readings": readings, "errors": errors}
