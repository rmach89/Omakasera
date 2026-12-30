import os
import struct
import subprocess
import sys
from pathlib import Path

import core
import pads
import pytest
import steamhelper
from conftest import put

RELEASED = os.environ.get("BATOCERA_SOURCE")                  # a copy of batocera.linux, to check against the real thing


def device(name, vendor, product, version, keys, axes, bus=3):
    number, words = sum(1 << k for k in keys), []
    while number:
        words.insert(0, f"{number & (1 << 64) - 1:x}")
        number >>= 64
    return (f"I: Bus={bus:04x} Vendor={vendor:04x} Product={product:04x} Version={version:04x}\nN: Name=\"{name}\"\n"
            f"B: EV=1b\nB: KEY={' '.join(words)}\nB: ABS={sum(1 << a for a in axes):x}\n")


PAD = [*range(0x130, 0x140)]
N64 = device("raphnet technologies Dual N64 to USB v3.6", 0x289B, 0x64, 0x101, PAD, range(6))
BOTH = device("raphnet technologies GC/N64 to USB v3.6", 0x289B, 0x60, 0x101, PAD, range(6))
SNES = device("raphnet.net 4nes4snes v1.5", 0x289B, 0x03, 0x101, range(0x120, 0x128), (0, 1))
BASE = [0x121, 0x122, *(k for k in range(0x130, 0x13F) if k not in (0x132, 0x135)), *range(0x220, 0x224)]
STICKS = (0, 1, 2, 3, 4, 5, 0x10, 0x11)
OLD_ON = {"42": device("Wireless Steam Controller", 0x28DE, 0x1142, 0x111, BASE + [0x150, 0x151], STICKS),     # Linux 6.12 to 6.17
          "44": device("Wireless Steam Controller", 0x28DE, 0x1142, 0x111, BASE + [0x224, 0x225], STICKS)}     # 6.18 and newer
NEW = device("Wireless Steam Controller", 0x28DE, 0x1304, 0x101, BASE + [0x126, *range(0x224, 0x228)], STICKS + (0x12, 0x13))
MOUSE = 'I: Bus=0003 Vendor=28de Product=1304 Version=0101\nN: Name="Valve Mouse"\nB: KEY=70000 0 0 0 0\nB: REL=903\n'
THEIRS = """<inputList><inputConfig type="joystick" deviceName="Wireless Steam Controller" deviceGUID="03000000de2800004211000011010000">
<input name="up" type="button" id="17" value="-1"/><input name="down" type="button" id="18" value="1"/><input name="l2" type="button" id="8" value="4"/>
</inputConfig></inputList>"""


@pytest.fixture
def plug(box, monkeypatch):
    monkeypatch.setattr(pads, "DEVICES", box / "inputs")
    monkeypatch.setattr(pads, "USB", box / "usb")
    monkeypatch.setenv("OMK_MODULES", str(box / "modules"))
    put(pads.THEIRS, THEIRS)

    def go(*devices):
        put(box / "inputs", "\n".join(devices))
        return pads.scan()
    return go


def mine():
    return {c.get("deviceName"): pads.numbers(c) for c in pads.read_list(pads.MINE).iter("inputConfig")}


def test_n64(plug):
    (p,) = plug(N64, N64, MOUSE)
    assert (p["state"], p["count"], p["family"]) == ("new", 2, "N64")
    assert pads.guid(p["device"]) == "030000009b2800006400000001010000"          # as in SDL's list
    put(pads.MINE, '<inputList><inputConfig type="joystick" deviceName="Mine" deviceGUID="x"><input name="a" type="button" id="4" value="1"/></inputConfig></inputList>')
    before = pads.MINE.read_text()
    pads.set_up(p, "N64", "pageup", 2)
    got = mine()
    pad = got["raphnet technologies Dual N64 to USB v3.6"]
    assert got["Mine"] == {"a": ("button", 4, 1)}
    # A, B, Z, Start, L, R, C-up, C-down, C-left, C-right: the order in raphnet's firmware
    assert [pad[n][1] for n in ("b", "a", "select", "start", "pageup", "pagedown", "x", "l2", "y", "r2")] == list(range(10))
    assert [pad[n][1] for n in ("up", "down", "left", "right")] == [10, 11, 12, 13] and pad["hotkey"] == pad["pageup"]
    assert pad["joystick1left"] == ("axis", 0, -1) and pad["joystick1up"] == ("axis", 1, -1)
    assert core.conf_all()["n64.mupen64plus-controller2"] == "n64" and "n64.mupen64plus-controller3" not in core.conf_all()
    assert plug(N64)[0]["state"] == "ours"
    core.undo(core.history()[0]["file"])
    assert set(mine()) == {"Mine"} and "n64.mupen64plus-controller1" not in core.conf_all() and before


def test_adapter_for_two_kinds(plug):
    (p,) = plug(BOTH)
    assert p["family"] == "GC and N64"
    pads.set_up(p, "GC", "pagedown")
    pad = mine()["raphnet technologies GC/N64 to USB v3.6"]
    # A, B, X, Y, Z in raphnet's firmware. Batocera's Dolphin settings go by the letters
    assert [pad[n][1] for n in ("a", "b", "x", "y", "pagedown", "hotkey")] == [0, 1, 7, 8, 2, 2]
    assert pad["joystick2left"] == ("axis", 3, -1) and pad["joystick2up"] == ("axis", 4, -1)
    assert "hotkey" not in {i[0] for i in pads.profile(p["device"], "GC", "none")}


@pytest.mark.parametrize("product", [0x32, 0x60, 0x62, 0x63, 0x65])
def test_gamecube_letters(plug, product):
    text = BOTH.replace("Product=0060", f"Product={product:04x}")
    (p,) = plug(text)
    pads.set_up(p, "GC", "pagedown")
    good = pads.MINE.read_text()
    assert [mine()[p["device"]["name"]][n][1] for n in ("a", "b", "x", "y")] == [0, 1, 7, 8]
    assert plug(text)[0]["state"] == "ours"
    # what 2.7.2 and older wrote is offered as a fix, and a player's own profile isn't
    old = good
    for name, was, now in (("a", 0, 7), ("b", 1, 0), ("x", 7, 8), ("y", 8, 1)):
        assert f'name="{name}" type="button" id="{was}"' in good
        old = old.replace(f'name="{name}" type="button" id="{was}"', f'name="{name}" type="button" id="{now}"')
    put(pads.MINE, old)
    (p,) = plug(text)
    assert p["state"] == "wrong" and "mixed up" in p["why"]
    pads.set_up(p, "GC", "pagedown")
    assert plug(text)[0]["state"] == "ours"
    put(pads.MINE, old.replace(f' by="{core.SLUG}"', ""))
    assert plug(text)[0]["state"] == "yours"


def test_n64_on_the_same_adapter_is_left_alone(plug):
    pads.set_up(plug(BOTH)[0], "N64", "pageup")
    assert plug(BOTH)[0]["state"] == "ours" and mine()["raphnet technologies GC/N64 to USB v3.6"]["a"][1] == 1


def test_snes_dpad(plug):
    (p,) = plug(SNES)
    pads.set_up(p)
    pad = mine()["raphnet.net 4nes4snes v1.5"]
    assert pad["up"] == ("axis", 1, -1) and pad["right"] == ("axis", 0, 1) and "joystick1up" not in pad
    assert (pad["b"][1], pad["y"][1], pad["select"][1], pad["start"][1], pad["a"][1], pad["x"][1], pad["pageup"][1], pad["pagedown"][1]) == tuple(range(8))
    assert pad["hotkey"] == pad["select"]


def test_every_adapter_has_a_profile():
    for product, entry in pads.raphnet_table().items():
        d = {"name": "x", "bus": 3, "vendor": 0x289B, "product": product, "version": 0x101, "keys": set(range(0x120, 0x130)), "axes": set(range(6))}
        got = {i[0] for i in pads.profile(d) or ()}
        assert {"a", "b", "start"} <= got | ({"start"} if "Vectrex" in entry["name"] else set()), entry
        assert {"up", "down", "left", "right"} <= got, entry


@pytest.mark.parametrize("version,up", [("42", 17), ("44", 15)])
def test_2015_steam_controller_follows_linux(plug, version, up):
    (p,) = plug(OLD_ON[version])
    number = {i[0]: i[2] for i in pads.profile(p["device"])}
    assert [number[n] for n in ("up", "down", "left", "right")] == [up, up + 1, up + 2, up + 3]
    assert (number["b"], number["a"], number["y"], number["x"]) == (2, 3, 4, 5) and number["joystick2left"] == 3
    assert p["state"] == "wrong" and ("D-pad" in p["why"]) == (version == "44" or "D-pad" in p["why"])
    pads.set_up(p)
    assert plug(OLD_ON[version])[0]["state"] == "ours"
    other = {"42": "44", "44": "42"}[version]
    assert plug(OLD_ON[other])[0]["state"] == "wrong"          # after a Batocera update that renumbers it


def test_own_profile_is_noticed(plug):
    (p,) = plug(N64)
    put(pads.MINE, f'<inputList><inputConfig type="joystick" deviceName="{p["device"]["name"]}" deviceGUID="{pads.guid(p["device"])}"><input name="a" type="button" id="4" value="1"/></inputConfig></inputList>')
    (p,) = plug(N64)
    assert p["state"] == "yours"
    pads.set_up(p, "N64")
    core.undo(core.history()[0]["file"])
    assert mine()[p["device"]["name"]] == {"a": ("button", 4, 1)}


def test_unknown_and_damaged(plug):
    (p,) = plug(device("raphnet something new", 0x289B, 0x1FF, 1, PAD, range(2)))
    assert p["state"] == "unknown"
    put(pads.MINE, "<inputList><oops")
    with pytest.raises(core.Problem, match="damaged"):
        pads.set_up(plug(N64)[0], "N64")
    assert pads.MINE.read_text() == "<inputList><oops" and core.history() == []


def test_2026_without_a_driver(plug, box):
    put(box / "usb/1-1/idVendor", "28de\n"), put(box / "usb/1-1/idProduct", "1304\n")
    (p,) = plug(MOUSE)
    assert p["state"] == "helper"
    put(box / "modules/modules.alias", "alias hid:b0003g*v000028DEp00001304 hid_steam\n")
    assert plug(MOUSE)[0]["state"] == "asleep"
    assert plug(NEW)[0]["state"] == "new"


@pytest.mark.skipif(not RELEASED, reason="set BATOCERA_SOURCE to a copy of batocera.linux")
def test_against_batocera_itself(plug):
    """Our numbers for the 2026 controller must be the ones Batocera's developers measured on a real one."""
    source = Path(RELEASED) / "package/batocera/emulationstation/batocera-emulationstation/controllers/es_input.cfg"
    put(pads.THEIRS, source.read_bytes())
    if "de2800000413" in source.read_text():
        (p,) = plug(NEW.replace("Version=0101", "Version=0111"))
        assert (p["state"], p["why"]) == ("ready", "Works by itself")
        wired = plug(NEW.replace("Product=1304", "Product=1302").replace("Wireless ", ""))[0]
        assert wired["state"] == "new"
    old = plug(OLD_ON["44"])[0]
    assert old["state"] == "wrong" and "D-pad" in old["why"]


def report(buttons=0, lx=0, ly=0, rx=0, ry=0, lt=0, rt=0):
    return bytes([0x42, 1]) + struct.pack("<I", buttons) + struct.pack("<hhhhhh", lt, rt, lx, ly, rx, ry) + bytes(36)


def test_helper_reads_reports():
    assert len(report()) == 54
    keys, axes = steamhelper.read(report(0x1 | 0x2000 | 0x10000, lx=100, ly=-32768, rt=32767))    # A, D-pad up, Steam (SDL's names)
    assert {k for k, v in keys.items() if v} == {0x130, 0x220, 0x13C}
    assert axes == {0: 100, 1: 32767, 3: 0, 4: 0, 2: 0, 5: 32767}
    assert steamhelper.read(b"\x43" + bytes(14)) is None and steamhelper.read(b"") is None


def test_helper_makes_the_same_pad_as_linux(box, monkeypatch, plug):
    """With a stand-in for evdev: the virtual gamepad has the buttons Linux's own driver has, so profiles carry over."""
    made = []

    class UInput:
        def __init__(self, events, **ids):
            self.events, self.ids, self.sent, self.open = events, ids, [], True
            made.append(self)

        def write(self, *event):
            self.sent.append(event)

        def syn(self):
            self.sent.append("syn")

        def close(self):
            self.open = False
    fake = type(sys)("evdev")
    fake.UInput, fake.AbsInfo = UInput, lambda *a: a
    monkeypatch.setitem(sys.modules, "evdev", fake)
    monkeypatch.setattr(steamhelper, "RAW", box / "hidraw"), monkeypatch.setattr(steamhelper, "DEV", box / "dev")
    put(box / "hidraw/hidraw3/device/uevent", "DRIVER=hid-generic\nHID_ID=0003:000028DE:00001304\n")
    put(box / "hidraw/hidraw3/device/report_descriptor", b"\x06\x00\xff\x85\x42\x75\x08")
    put(box / "hidraw/hidraw2/device/uevent", "HID_ID=0003:000028DE:00001304\n"), put(box / "hidraw/hidraw2/device/report_descriptor", b"\x05\x01\x09\x02")
    (path, ids), = steamhelper.find().items()
    assert path.endswith("dev/hidraw3") and ids == (3, 0x1304, 1)
    put(path)
    c = steamhelper.Controller(path, ids)
    c.handle(report()), c.handle(report()), c.handle(report(1))
    (pad,) = made
    assert pad.sent[-2:] == [(1, 0x130, 1), "syn"] and pad.sent.count("syn") == 2
    virtual = device(pad.ids["name"], pad.ids["vendor"], pad.ids["product"], pad.ids["version"], pad.events[1], [a[0] for a in pad.events[3]])
    same = lambda text: pads.profile(plug(text)[0]["device"])
    assert same(virtual) == same(NEW)
    c.handle(bytes([0x79, 1]))
    assert not pad.open and c.pad is None
    c.close()


def test_service_and_helper_script():
    app = Path(pads.__file__).parent
    assert subprocess.run(["bash", "-n", app / "service.sh"]).returncode == 0
