"""What is connected to this machine, its connection and its printers: read from
local files, and told in a plain sentence by the routes of the kind read."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from intergen.class_routes import asked, attached_devices, connection, printers
from intergen.readings import attached, links

HOST = "sys/devices/pci0/usb1"


def _tree(root, files: dict[str, str]):  # noqa: ANN001, ANN202
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _rows(read, root):  # noqa: ANN001, ANN202
    result = read(root)
    assert result["errors"] == []
    return result["readings"]


def test_the_reader_tells_each_connected_thing_and_leaves_the_rest_out(tmp_path):
    _tree(tmp_path, {
        "sys/class/drm/card0-eDP-1/status": "connected\n",
        "sys/class/drm/card0-HDMI-A-1/status": "connected\n",
        "sys/class/drm/card0-DP-1/status": "disconnected\n",
        "sys/class/drm/card0-Writeback-1/status": "connected\n",
        "sys/bus/usb/devices/usb1/product": "xHCI Host Controller\n",
        "sys/bus/usb/devices/1-1/product": "USB2.0 Hub\n",
        "sys/bus/usb/devices/1-1/bDeviceClass": "09\n",
        "sys/bus/usb/devices/1-2/product": "LiDE 300\n",
        "sys/bus/usb/devices/1-2/manufacturer": "Canon\n",
        "sys/bus/usb/devices/1-2/1-2:1.0/bInterfaceClass": "06\n",
        "sys/bus/usb/devices/1-3/idVendor": "abcd\n",
        "sys/bus/usb/devices/1-3/idProduct": "0001\n",
        "sys/block/nvme0n1/size": "2000\n",
        "sys/block/zram0/size": "2000\n",
        "sys/block/mmcblk0/size": "62500000\n",
        "sys/block/mmcblk0/removable": "0\n",
        "sys/block/mmcblk0/device/type": "SD\n",
        "sys/block/mmcblk0/device/name": "SU32G\n",
        "sys/class/video4linux/video0/name": "HD Webcam: HD Webcam\n",
        "sys/class/video4linux/video0/index": "0\n",
        "sys/class/video4linux/video1/name": "HD Webcam: HD Webcam\n",
        "sys/class/video4linux/video1/index": "1\n",
        "sys/class/sound/card0/id": "PCH\n",
        "sys/class/sound/card1/id": "Other\n",
        "proc/asound/cards": " 0 [PCH            ]: HDA-Intel - HDA Intel PCH\n",
        "sys/class/input/input3/id/bustype": "0005\n",
        "sys/class/input/input3/name": "MX Master\n",
        "sys/class/input/input4/id/bustype": "0003\n",
        "sys/class/input/input4/name": "A cabled mouse\n",
        "sys/devices/platform/dock.0/type": "dock_station\n",
        "sys/devices/platform/dock.0/docked": "1\n",
    })
    (tmp_path / HOST / "sdb").mkdir(parents=True)
    _tree(tmp_path / HOST / "sdb", {"size": "1000\n", "removable": "1\n", "device/model": "Stick\n"})
    (tmp_path / "sys/block/sdb").symlink_to(tmp_path / HOST / "sdb")
    found = _rows(attached.read, tmp_path)
    assert [(row["kind"], row["name"]) for row in found] == [
        ("monitor", "HDMI-A-1"), ("monitor", "eDP-1"),
        ("usb", "Canon LiDE 300"), ("usb", "a device that gives no name (abcd:0001)"),
        ("drive", "mmcblk0"), ("drive", "nvme0n1"), ("drive", "sdb"),
        ("camera", "HD Webcam"),
        ("sound card", "HDA Intel PCH"), ("sound card", "Other"),
        ("bluetooth device", "MX Master"), ("dock", "dock.0")]
    assert [row["built_in"] for row in found[:2]] == [False, True]
    assert found[2]["interfaces"] == ["06"]
    assert [(row["by_usb"], row["removable"], row["card"], row["size_bytes"])
            for row in found[4:7]] == [
        (False, False, True, 32000000000), (False, False, False, 1024000),
        (True, True, False, 512000)]
    assert found[-1]["docked"] is True


def test_a_place_that_cannot_be_read_is_an_error_and_an_absent_one_is_nothing(tmp_path):
    assert attached.read(tmp_path) == {"status": "not present", "readings": [], "errors": []}
    assert links.read(tmp_path)["status"] == "not present"
    _tree(tmp_path, {"sys/block": "no folder"})
    result = attached.read(tmp_path)
    assert (result["status"], result["errors"][0]["path"]) == ("unavailable", "sys/block")


def test_the_links_a_person_calls_a_connection(tmp_path):
    net = "sys/class/net/"
    _tree(tmp_path, {
        net + "lo/operstate": "unknown", net + "lo/type": "772",
        net + "enp1s0/operstate": "up", net + "enp1s0/type": "1", net + "enp1s0/device/vendor": "x",
        net + "wlan0/operstate": "down", net + "wlan0/type": "1", net + "wlan0/wireless/x": "",
        net + "wg0/operstate": "unknown", net + "wg0/type": "65534", net + "wg0/carrier": "1",
        net + "wg0/uevent": "DEVTYPE=wireguard\nINTERFACE=wg0\n",
        net + "tun0/operstate": "down", net + "tun0/type": "65534", net + "tun0/tun_flags": "0x1001",
        net + "tap0/operstate": "up", net + "tap0/type": "1", net + "tap0/tun_flags": "0x1002",
        net + "vnet0/operstate": "up", net + "vnet0/type": "1", net + "vnet0/tun_flags": "0x1002",
        net + "vnet0/brport/state": "3",
        net + "docker0/operstate": "up", net + "docker0/type": "1",
        net + "bonding_masters": "",
    })
    assert [(row["kind"], row["name"], row["up"]) for row in _rows(links.read, tmp_path)] == [
        ("wired", "enp1s0", True), ("tap", "tap0", True), ("vpn", "tun0", False), ("vpn", "wg0", True),
        ("wifi", "wlan0", False)]


# ------------------------------------------------------------- the routes' words

class _Router:
    """Hands back what a route has the direct answer give."""

    def _direct_answer_result(self, _typed, text, *_named, **_fields):  # noqa: ANN001, ANN002, ANN003, ANN202
        return text


def _tell(route, typed):  # noqa: ANN001, ANN202
    return route.answer(_Router(), SimpleNamespace(user_input=typed, t0=0.0), typed)


def _gives(monkeypatch, reader, *rows, errors=()):  # noqa: ANN001, ANN002, ANN202
    monkeypatch.setattr(reader, "read", lambda _root: {
        "status": "ok", "readings": list(rows), "errors": list(errors)})


def _row(kind, name, **fields):  # noqa: ANN001, ANN003, ANN202
    return {"kind": kind, "name": name, **fields}


BUILT_IN, OUTSIDE = _row("monitor", "eDP-1", built_in=True), _row("monitor", "DP-1", built_in=False)
STICK = _row("drive", "sdb", model="Stick", size_bytes=64 * 10**9, by_usb=True, removable=True, card=False)
CARD = _row("drive", "mmcblk0", model="SU32G", size_bytes=32 * 10**9, by_usb=False, removable=False, card=True)
INSIDE = _row("drive", "nvme0n1", model="Disk", size_bytes=10**12, by_usb=False, removable=False, card=False)
SCANNER = _row("usb", "LiDE 300", interfaces=["06"])
MOUSE = _row("usb", "A mouse", interfaces=["03"])


@pytest.mark.parametrize("typed, rows, told", [
    ("Is a second monitor connected right now?", [BUILT_IN], "Only the built-in screen"),
    ("how many screens are connected", [BUILT_IN, OUTSIDE], "One external monitor is connected (DP-1), beside"),
    ("Is a second monitor connected right now?", [OUTSIDE], "One monitor is connected: DP-1. There is no second one."),
    ("are any monitors connected", [], "This machine has no monitor connected."),
    ("Is there an SD card inserted?", [CARD], "A memory card is inserted: SU32G (32 GB, mmcblk0)."),
    ("Is there an SD card inserted?", [STICK], "This machine has no SD card inserted. A card in a USB reader"),
    ("Is there an SD card inserted?", [INSIDE], "This machine has no SD card inserted."),
    ("Is an external hard drive connected?", [STICK, INSIDE], "One external drive is connected: Stick (64 GB, sdb)."),
    ("Is an external hard drive connected?", [CARD, INSIDE], "No external drive is connected by USB."),
    ("Do I have a scanner attached?", [SCANNER, MOUSE], "This machine has a scanner: LiDE 300."),
    ("Do I have a scanner attached?", [MOUSE], "None of this machine's USB devices calls itself a scanner: A mouse. A scanner on"),
    ("does this laptop have a fingerprint reader", [MOUSE], "None of this machine's USB devices calls itself a fingerprint reader: A mouse."),
    ("does this laptop have a fingerprint reader", [], "No USB device is connected, so I see no fingerprint reader."),
    ("do I have a webcam?", [], "I see no camera on this machine. One without a driver would not show here."),
    ("do I have a sound card", [], "I see no sound card on this machine. One without a driver would not show here."),
    ("do I have a webcam?", [_row("camera", "HD Webcam")], "One camera is connected: HD Webcam."),
    ("what usb devices are plugged in", [MOUSE, SCANNER], "2 USB devices are connected: A mouse and LiDE 300."),
    ("what usb devices are plugged in", [], "This machine has no USB device connected."),
    ("Am I docked right now?", [_row("dock", "dock.0", docked=True)], "This machine is docked."),
    ("Am I docked right now?", [_row("dock", "dock.0", docked=False)], "This machine reports no dock, and"),
    ("are my headphones connected", [_row("usb", "USB Headset", interfaces=[])], "By their name"),
    ("are my headphones connected", [MOUSE], "I see no USB device that calls itself headphones. Headphones over Bluetooth or on a plain"),
])
def test_what_is_connected_is_told_in_a_sentence(monkeypatch, typed, rows, told):
    _gives(monkeypatch, attached, *rows)
    assert _tell(attached_devices, typed).startswith(told)


@pytest.mark.parametrize("typed, rows, told", [
    ("Is bluetooth on?", [], "I see no Bluetooth adapter on this machine. An adapter without a driver would not show here."),
    ("Is my mouse connected over bluetooth?", [], "I see no Bluetooth adapter on this machine, so nothing can be connected over "
     "Bluetooth. An adapter without a driver would not show here."),
    ("Is bluetooth on?", [_row("controller", "hci0"), _row("radio", "hci0", soft_blocked=True, hard_blocked=False)],
     "This machine has Bluetooth, and it is switched off."),
    ("Is bluetooth on?", [_row("radio", "x", soft_blocked=False, hard_blocked=True)],
     "This machine has Bluetooth, and a hardware switch"),
    ("Is bluetooth on?", [_row("controller", "hci0"), _row("radio", "hci0", soft_blocked=False, hard_blocked=False)],
     "This machine has Bluetooth, and nothing blocks its radio."),
    ("what bluetooth devices are paired", [_row("controller", "hci0")],
     "One device is connected over Bluetooth: MX Master. Speakers, headsets and paired devices that are not connected are "
     "not read here: Settings, Bluetooth lists them, and so does `bluetoothctl devices Paired`."),
    ("is my bluetooth speaker connected?", [_row("controller", "hci0")],
     "One device is connected over Bluetooth: MX Master. Speakers, headsets and paired devices"),
])
def test_bluetooth_is_told_as_its_adapter_stands(monkeypatch, typed, rows, told):
    _gives(monkeypatch, attached, _row("bluetooth device", "MX Master"))
    _gives(monkeypatch, attached_devices.bluetooth, *rows)
    assert _tell(attached_devices, typed).startswith(told)


def test_every_graphics_card_is_named_by_its_maker_and_model(monkeypatch):
    monkeypatch.setattr(attached_devices, "read_display_adapters", lambda: (
        "06:00.0 VGA compatible controller: Advanced Micro Devices, Inc. [AMD/ATI] Navi 31 [Radeon RX 7900 XT] (rev cc)\n"
        "01:00.0 3D controller: NVIDIA Corporation AD107M [GeForce RTX 4060 Mobile] (rev a1)"))
    _gives(monkeypatch, attached)
    assert _tell(attached_devices, "What graphics card do I have installed?") == (
        "This machine has 2 graphics cards: AMD Radeon RX 7900 XT and NVIDIA GeForce RTX 4060 Mobile.")
    assert _tell(attached_devices, "is my gpu being used") is None


WIRED, WIFI = _row("wired", "enp1s0", up=True), _row("wifi", "wlan0", up=False)
WAY_OUT = {"destination": "0.0.0.0/0", "gateway": "192.0.2.1"}


@pytest.mark.parametrize("typed, rows, routes, told", [
    ("am I online?", [WIRED, WIFI], [WAY_OUT], "This machine is connected by a cable (enp1s0), with a way out to "
     "the internet through 192.0.2.1. I sent nothing out to test it."),
    ("am I online?", [WIRED], [], "This machine is connected by a cable (enp1s0), but it has no route to the internet."),
    ("am I online?", [_row("vpn", "ppp0", up=True)], [{"destination": "0.0.0.0/0", "gateway": None, "interface": "ppp0"}],
     "This machine is connected by a VPN (ppp0), with a way out to the internet through ppp0."),
    ("am I online?", [WIFI], [WAY_OUT], "This machine has no connection over Wi-Fi, a cable or a VPN at the moment."),
    ("Am I connected to wi-fi?", [WIFI], [], "Wi-Fi is not up. This machine has a Wi-Fi adapter (wlan0). Wi-Fi is switched off"),
    ("Do I have a wifi card in this machine?", [WIRED], [], "I see no Wi-Fi adapter on this machine. One without a driver would not "
     "show here."),
    ("Is my ethernet connected?", [WIFI], [], "I see no wired network port on this machine. One without a driver would"),
    ("Is my ethernet connected?", [WIRED], [], "The wired connection is up (enp1s0)."),
    ("Is my VPN connected?", [WIRED], [], "This machine has no VPN link that is up."),
    ("Is my VPN connected?", [_row("vpn", "wg0", up=True)], [], "A VPN is connected (wg0)."),
    ("Is my VPN connected?", [_row("tap", "tap0", up=True)], [], "This machine has no VPN link that is up. tap0 may be "
     "one: a virtual machine or a VPN makes such a link, and which of them made it is not read here."),
    ("am I online?", [_row("tap", "tap0", up=True)], [WAY_OUT], "This machine has no connection over Wi-Fi, a cable or a VPN at the moment."),
    ("what DNS server is this machine using?", [], [{"label": "Resolver name servers", "address": "192.0.2.53"}],
     "This machine asks 192.0.2.53 for names (DNS)."),
    ("without going online, is secure boot on", [WIRED], [WAY_OUT], None),
])
def test_the_connection_is_told_and_nothing_is_sent(monkeypatch, typed, rows, routes, told):
    _gives(monkeypatch, connection.links, *rows)
    _gives(monkeypatch, connection.network, *routes)
    _gives(monkeypatch, connection.wifi, _row("radio", "phy0", soft_blocked=True, hard_blocked=False))
    said = _tell(connection, typed)
    assert said is None if told is None else said.startswith(told)


def test_the_name_servers_behind_this_machines_own_resolver_are_told(tmp_path):
    held = tmp_path / "resolv.conf"
    held.write_text("# by hand\nnameserver 192.0.2.7\nsearch home\nnameserver 192.0.2.8\n", encoding="utf-8")
    assert connection._behind_the_resolver(str(held)) == ["192.0.2.7", "192.0.2.8"]
    assert connection._behind_the_resolver(str(tmp_path / "none")) == []


@pytest.mark.parametrize("rows, told", [
    ([{"label": "Default destination", "message": "none"}], "This machine has no printer set up."),
    ([{"label": "Print service", "message": "It is off."}], "It is off."),
    ([{"name": "Office", "state": "is idle.  enabled since today"}, {"label": "Default destination", "destination": "Office"}],
     "One printer is set up here: Office (idle). The default is Office."),
    ([{"name": "A", "state": "is idle."}, {"name": "B", "state": "disabled since now"}],
     "2 printers are set up here: A (idle) and B (disabled since now). None of them is the default."),
])
def test_the_printers_are_told_in_a_sentence(monkeypatch, rows, told):
    _gives(monkeypatch, printers.printer, *rows)
    assert _tell(printers, "do I have any printers set up?") == told
    assert _tell(printers, "is the print spooler running?") is None


@pytest.mark.parametrize("route, reader, typed", [
    (attached_devices, attached, "do I have a webcam?"), (connection, connection.links, "am I online?"),
    (printers, printers.printer, "list my printers")])
def test_a_reading_that_failed_gives_no_answer(monkeypatch, route, reader, typed):
    _gives(monkeypatch, reader, errors=[{"path": "x", "error": "denied"}])
    assert _tell(route, typed) is None


@pytest.mark.parametrize("typed", [
    "which printer should I buy", "why is my wifi so slow", "how do I connect a second monitor",
    "is there a printer on that server?", "what is a dns server", "what time is it"])
def test_what_no_reading_answers_goes_on(typed):
    assert [_tell(route, typed) for route in (attached_devices, connection, printers)] == [None] * 3


def test_names_are_listed_as_a_sentence_holds_them():
    assert [asked.listed(list("abcdefghij"[:n])) for n in (1, 2, 3, 10)] == [
        "a", "a and b", "a, b and c", "a, b, c, d, e, f, g, h and 2 more"]
