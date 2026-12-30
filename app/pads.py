# SPDX-License-Identifier: GPL-2.0-or-later
"""Controllers Batocera has no profile for, or a wrong one: raphnet's adapters for old controllers, Steam Controllers,
and the GameCube controller for the Switch 2.

A profile says "D-pad up is button 15", counted the way SDL counts what Linux reports. Linux renumbers some of them now and
then, so nothing here has fixed numbers: they are worked out from the controller that's plugged in, on the Linux that's running.
"""
import contextlib
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import core
import switch2gc

DEVICES = Path(os.environ.get("OMK_INPUTS", "/proc/bus/input/devices"))
USB = Path(os.environ.get("OMK_USB", "/sys/bus/usb/devices"))
MINE = core.CONFIGS / "emulationstation/es_input.cfg"
THEIRS = core.SHARE / "es_input.cfg"
RAPHNET, VALVE, NINTENDO, GC2 = 0x289B, 0x28DE, switch2gc.NINTENDO, switch2gc.GC2    # the last is the GameCube controller for the Switch 2
STEAM_OLD = {0x1102: "Steam Controller (2015)", 0x1142: "Steam Controller (2015)", 0x1105: "Steam Controller (2015)", 0x1106: "Steam Controller (2015)"}
STEAM_NEW = {0x1302: "Steam Controller (2026)", 0x1303: "Steam Controller (2026)", 0x1304: "Steam Controller (2026)", 0x1305: "Steam Controller (2026)"}
HELPER = core.DATA / "steam-helper"                            # there when the helper for Batocera 42 and 43 is on
GC2_NAME = "GameCube controller (Switch 2)"
SWITCH2 = switch2gc.paired(core.SLUG)                          # the ones paired here. Its helper is on while it's there

# Linux's own names for the buttons and sticks (input-event-codes.h)
KEY = {"south": 0x130, "east": 0x131, "west": 0x133, "north": 0x134, "l1": 0x136, "r1": 0x137, "l2": 0x138, "r2": 0x139,
       "select": 0x13A, "start": 0x13B, "mode": 0x13C, "l3": 0x13D, "r3": 0x13E, "up": 0x220, "down": 0x221, "left": 0x222, "right": 0x223}
X, Y, Z, RX, RY, RZ, HAT0X = 0, 1, 2, 3, 4, 5, 0x10
# Batocera names the buttons by where they are on a Super Nintendo pad: "b" is the bottom one
FROM_SDL = {"a": "b", "b": "a", "x": "y", "y": "x", "back": "select", "start": "start", "leftshoulder": "pageup", "rightshoulder": "pagedown",
            "dpup": "up", "dpdown": "down", "dpleft": "left", "dpright": "right", "leftx": "joystick1left", "lefty": "joystick1up",
            "rightx": "joystick2left", "righty": "joystick2up", "lefttrigger": "l2", "righttrigger": "r2", "leftstick": "l3", "rightstick": "r3",
            "guide": "hotkey"}
# Except on a GameCube pad: Batocera hands those to Dolphin by their letters. SDL's "x" is its B button, and "b" its X
GC_LETTERS = {"a": "a", "x": "b", "b": "x", "y": "y"}
STICKS = {"joystick1left", "joystick1up", "joystick2left", "joystick2up"}
# An N64 pad the way Batocera's own N64 layout expects it. The button order is in raphnet's published firmware.
N64 = {"b": 0, "a": 1, "select": 2, "start": 3, "pageup": 4, "pagedown": 5, "x": 6, "l2": 7, "y": 8, "r2": 9, "up": 10, "down": 11, "left": 12, "right": 13}
N64_WORDS = {"b": "A", "a": "B", "select": "Z", "pageup": "L", "pagedown": "R", "x": "C-up", "l2": "C-down", "y": "C-left", "r2": "C-right"}
N64_OPTIONS = ("mupen64plus", "mupen64", "parallel-n64")
# With no Select button there's no hotkey, and without one a game can't be closed from the pad
HOTKEYS = {"N64": (("L", "pageup"), ("Z", "select")), "GC": (("Z", "pagedown"),), "Saturn": (("L", "pageup"), ("R", "pagedown"))}


def raphnet_table():
    table = {}
    for line in (core.HERE / "raphnet.txt").read_text().splitlines():
        if line and not line.startswith("#"):
            product, tried, name, buttons = (p.strip() for p in line.split("|"))
            table[int(product, 16)] = {"name": name, "linux": tried == "L", "buttons": buttons}
    return table


# ---------------------------------------------------------------- what's plugged in
def bits(text):
    """The numbers of the bits that are set in "B: KEY=7fdb0000 0 0". The words are as long as the processor's."""
    size = 64 if os.uname().machine.endswith("64") else 32
    value = 0
    for word in text.split():
        value = value << size | int(word, 16)
    return {i for i in range(value.bit_length()) if value >> i & 1}


def plugged_in():
    """Every input device: {"name", "bus", "vendor", "product", "version", "keys", "axes"}."""
    try:
        text = DEVICES.read_text(errors="replace")
    except OSError as e:
        core.log(f"inputs: {e!r}")
        return []
    found = []
    for part in text.split("\n\n"):
        ids = re.search(r"^I: Bus=(\w+) Vendor=(\w+) Product=(\w+) Version=(\w+)", part, re.M)
        name = re.search(r'^N: Name="(.*)"', part, re.M)
        if ids and name:
            keys, axes = re.search(r"^B: KEY=(.*)", part, re.M), re.search(r"^B: ABS=(.*)", part, re.M)
            bus, vendor, product, version = (int(x, 16) for x in ids.groups())
            found.append({"name": name[1], "bus": bus, "vendor": vendor, "product": product, "version": version,
                          "keys": bits(keys[1]) if keys else set(), "axes": bits(axes[1]) if axes else set()})
    return found


def guid(d):
    """SDL's name for this kind of controller."""
    return "".join(f"{n & 255:02x}{n >> 8:02x}0000" for n in (d["bus"], d["vendor"], d["product"], d["version"]))


def order(d):
    """(buttons, axes, has a hat) with the codes in the order SDL numbers them."""
    joystick = sorted(k for k in d["keys"] if k >= 0x120) + sorted(k for k in d["keys"] if k < 0x120)
    # these have a real hat; a Steam Controller's touchpads use the same codes as plain axes
    hat = d["vendor"] in (RAPHNET, NINTENDO) and {HAT0X, HAT0X + 1} <= d["axes"]
    return joystick, sorted(a for a in d["axes"] if not (hat and a in (HAT0X, HAT0X + 1))), hat


# ---------------------------------------------------------------- profiles
def button(d, name, number):
    keys = order(d)[0]
    return (name, "button", number, 1, keys[number]) if number < len(keys) else None


def key(d, name, code):
    keys = order(d)[0]
    return (name, "button", keys.index(code), 1, code) if code in keys else None


def axis(d, name, number, value):
    axes = order(d)[1]
    return (name, "axis", number, value, axes[number]) if number < len(axes) else None


def from_sdl(d, text, names=FROM_SDL):
    """[(Batocera's name, type, id, value, code)] from an SDL line, or None when this controller doesn't have what it names."""
    found, hat = [], order(d)[2]
    wanted = dict(p.split(":", 1) for p in text.split(",") if ":" in p)
    if "dpup" not in wanted and "rightx" not in wanted:        # only a D-pad, listed as a stick
        wanted = {k: v for k, v in wanted.items() if k not in ("leftx", "lefty")} | {"dpup": "h0.1", "dpdown": "h0.4", "dpleft": "h0.8", "dpright": "h0.2"}
    crossed = any(wanted.get(k, "").startswith("h") for k in ("dpup", "dpleft"))
    for sdl, what in wanted.items():
        name = names.get(sdl)
        if not name:                                           # C buttons as half sticks: Batocera has no word for those
            continue
        m = re.fullmatch(r"([+-]?)([abh])(\d+)(?:\.(\d+))?", what)
        sign, kind, number = -1 if m[1] == "-" else 1, m[2], int(m[3])
        if kind == "b":
            item = button(d, name, number)
        elif kind == "h":
            if hat:
                item = (name, "hat", 0, int(m[4]), HAT0X)
            else:                                              # its D-pad comes in as a stick
                item = axis(d, name, 1 if name in ("up", "down") else 0, -1 if name in ("up", "left") else 1)
        elif name in STICKS:
            if crossed and not hat and name.startswith("joystick1"):
                continue                                       # that "stick" is the D-pad
            item = axis(d, name, number, -1)
        else:
            item = axis(d, name, number, sign)
        if not item:
            return None
        found.append(item)
    return found


def steam_profile(d):
    names = {"b": "south", "a": "east", "y": "west", "x": "north", "pageup": "l1", "pagedown": "r1", "select": "select", "start": "start",
             "hotkey": "mode", "l3": "l3", "r3": "r3", "up": "up", "down": "down", "left": "left", "right": "right"}
    found = [key(d, name, KEY[what]) for name, what in names.items()]
    axes = order(d)[1]
    for name, codes, value in (("joystick1left", (X,), -1), ("joystick1up", (Y,), -1), ("joystick2left", (RX,), -1), ("joystick2up", (RY,), -1),
                               ("l2", (Z, 0x15), 1), ("r2", (RZ, 0x14), 1)):   # Batocera on a PC moves the triggers from the second codes to the first
        code = next((c for c in codes if c in axes), None)
        found.append((name, "axis", axes.index(code), value, code) if code is not None else None)
    return found if all(found) else None


def switch2_profile(d):
    """By the letters on it: that's how Batocera hands them to Dolphin. C is Select, because it has none."""
    names = {"a": "south", "b": "east", "x": "west", "y": "north", "pageup": "l1", "pagedown": "r1", "start": "start", "hotkey": "mode"}
    keys, axes, hat = order(d)
    found = [key(d, name, KEY[what]) for name, what in names.items()] + [key(d, "select", 0x132)]
    for name, code, value in (("joystick1left", X, -1), ("joystick1up", Y, -1), ("joystick2left", RX, -1), ("joystick2up", RY, -1), ("l2", Z, 1), ("r2", RZ, 1)):
        found.append((name, "axis", axes.index(code), value, code) if code in axes else None)
    found += [(name, "hat", 0, value, HAT0X) for name, value in (("up", 1), ("right", 2), ("down", 4), ("left", 8))] if hat else [None]
    return found if all(found) else None


def profile(d, kind=None, hotkey=None):
    """The profile for a controller. kind is "N64" or "GC" for an adapter that takes both."""
    if d["vendor"] == VALVE:
        return steam_profile(d)
    if d["vendor"] == NINTENDO:
        return switch2_profile(d)
    entry = raphnet_table().get(d["product"])
    if not entry:
        return None
    if (kind or family(entry["name"])) == "N64":
        found = [button(d, name, n) for name, n in N64.items()] + [axis(d, "joystick1left", 0, -1), axis(d, "joystick1up", 1, -1)]
        found = found if all(found) else None
    else:
        found = from_sdl(d, entry["buttons"], FROM_SDL | GC_LETTERS if "GC" in (kind or family(entry["name"])) else FROM_SDL)
    if found and not any(i[0] == "hotkey" for i in found):
        source = next((i for i in found if i[0] == (hotkey or "select")), None)
        if source and hotkey != "none":
            found.append(("hotkey", *source[1:]))
    return found


def family(name):
    return next((f for f in ("GC and N64", "N64", "GC", "Saturn", "Dreamcast") if f in name.replace("GameCube", "GC")), "")


# ---------------------------------------------------------------- EmulationStation's lists of profiles
def read_list(path):
    try:
        return ET.parse(path).getroot()
    except (OSError, ET.ParseError) as e:
        if Path(path).exists():
            core.log(f"{path}: {e!r}")
        return None


def entry_for(root, d):
    """The profile EmulationStation would take: the same name and ID."""
    return next((c for c in root.iter("inputConfig") if c.get("deviceGUID") == guid(d) and c.get("deviceName") == d["name"]), None) \
        if root is not None else None


def numbers(entry):
    return {i.get("name"): (i.get("type"), int(i.get("id") or 0), (int(i.get("value") or 1) > 0) - (int(i.get("value") or 1) < 0))
            for i in entry.iter("input")}


WORDS = {"up": "D-pad", "down": "D-pad", "left": "D-pad", "right": "D-pad", "a": "buttons", "b": "buttons", "x": "buttons", "y": "buttons",
         "pageup": "L1", "pagedown": "R1", "l2": "L2", "r2": "R2", "joystick1left": "left stick", "joystick1up": "left stick",
         "joystick2left": "right side", "joystick2up": "right side", "start": "Start", "select": "Select", "hotkey": "hotkey"}


def differences(entry, wanted):
    """What a profile gets wrong, in words."""
    now, wrong = numbers(entry), []
    for name, kind, number, value, _ in wanted:
        have = now.get(name)
        # a button counts as wrong when the number is. A trigger may be its click instead of its travel: that works too
        if name in WORDS and (have is None or have[1] != number and not (name in ("l2", "r2") and have[0] != kind)):
            wrong.append(WORDS[name])
    return list(dict.fromkeys(wrong))


def driver_for(product):
    """Whether this Linux has a driver for a Steam Controller."""
    return switch2gc.has_driver(f"v{VALVE:08X}p{product:08X}")


def usb_products(vendor):
    found = set()
    for folder in USB.glob("*") if USB.is_dir() else ():
        with contextlib.suppress(OSError, ValueError):
            if int((folder / "idVendor").read_text(), 16) == vendor:
                found.add(int((folder / "idProduct").read_text(), 16))
    return found


def scan():
    """[{"device", "label", "state", "why", "count", ...}] of the controllers this can do something about, or say something about."""
    devices, mine, theirs, table = plugged_in(), read_list(MINE), read_list(THEIRS), raphnet_table()
    groups, awake = {}, set()
    for d in devices:
        if d["vendor"] not in (RAPHNET, VALVE, NINTENDO) or not d["keys"] & set(range(0x120, 0x140)) or not {X, Y} <= d["axes"]:
            continue                                           # a mouse, a keyboard, motion sensors
        if d["vendor"] == VALVE and d["product"] not in STEAM_OLD | STEAM_NEW:
            continue                                           # a Steam Deck has its own profile
        if d["vendor"] == NINTENDO and d["product"] != GC2:
            continue                                           # Batocera knows the others
        groups.setdefault((d["name"], guid(d)), []).append(d)
        awake.add(d["product"])
    found = []
    for same in groups.values():
        d = same[0]
        entry = table.get(d["product"]) if d["vendor"] == RAPHNET else None
        item = {"device": d, "count": len(same), "family": family(entry["name"]) if entry else "Steam" if d["vendor"] == VALVE else "Switch 2" if d["vendor"] == NINTENDO else "",
                "label": ("raphnet " + entry["name"] if entry else GC2_NAME if d["vendor"] == NINTENDO else (STEAM_OLD | STEAM_NEW).get(d["product"]) or d["name"]), "untried": bool(entry) and not entry["linux"]}
        own, system, wanted = entry_for(mine, d), entry_for(theirs, d), profile(d)
        if own is not None:
            item |= {"state": "ours" if own.get("by") == core.SLUG else "yours", "why": "Set up" if own.get("by") == core.SLUG else "Another app set this one up" if own.get("by") else "You set this one up yourself"}
            if own.get("by") == core.SLUG and wanted and item["family"] == "Steam" and differences(own, wanted):
                item |= {"state": "wrong", "why": "This Batocera numbers it differently now"}
            if own.get("by") == core.SLUG and "GC" in item["family"] and numbers(own).get("a", (0, 0))[1] == 7:
                item |= {"state": "wrong", "why": "An older Omakasera mixed up A, B, X and Y"}
        elif not wanted:
            item |= {"state": "unknown", "why": "Not one Omakasera knows"}
        elif system is None:
            item |= {"state": "new", "why": "Batocera has no profile for it"}
        elif wrong := differences(system, wanted):
            item |= {"state": "wrong", "why": "Batocera's profile is out of date: " + ", ".join(wrong)}
        else:
            item |= {"state": "ready", "why": "Works by itself"}
        found.append(item)
    for product in sorted(usb_products(VALVE)):
        if product in STEAM_OLD | STEAM_NEW and product not in awake:
            label = (STEAM_OLD | STEAM_NEW)[product]
            if product in STEAM_NEW and not driver_for(product):
                on = HELPER.exists()
                found.append({"device": None, "label": label, "family": "Steam", "count": 1, "state": "asleep" if on else "helper",
                              "why": "The helper is on. Press the Steam button" if on else "This Batocera has no driver for it"})
            else:
                found.append({"device": None, "label": label, "family": "Steam", "count": 1, "state": "asleep", "why": "Turn it on: press the Steam button"})
    if switch2gc.saved() and not any(d["vendor"] == NINTENDO and d["product"] == GC2 for d in devices):
        found.append({"device": None, "label": GC2_NAME, "family": "Switch 2", "count": 1, "state": "asleep", "why": "Paired. Press a button on it to connect"})
    return found


# ---------------------------------------------------------------- setting one up
def element(d, wanted):
    entry = ET.Element("inputConfig", {"type": "joystick", "deviceName": d["name"], "deviceGUID": guid(d), "by": core.SLUG})
    for name, kind, number, value, code in sorted(wanted):
        ET.SubElement(entry, "input", {"name": name, "type": kind, "id": str(number), "value": str(value)} | ({"code": str(code)} if kind != "hat" else {}))
    return entry


def put(d_name, d_guid, new):
    """Put one controller's profile in the player's list, or take it out. The others stay as they are. Returns the old one's text."""
    root = read_list(MINE)
    if root is None:
        if MINE.exists() and MINE.stat().st_size:
            raise core.Problem("EmulationStation's list of controllers is damaged, so it was left alone.")
        root = ET.Element("inputList")
    old = None
    for c in list(root.iter("inputConfig")):
        if c.get("deviceGUID") == d_guid and c.get("deviceName") == d_name:
            old = ET.tostring(c, encoding="unicode").strip()
            root.remove(c)
    if new is not None:
        root.append(new)
    ET.indent(root, "\t")
    core.write_atomic(MINE, b'<?xml version="1.0"?>\n' + ET.tostring(root, encoding="utf-8") + b"\n")
    return old


def undo_put(value):
    if value["guid"] == guid(switch2gc.WHO) and switch2gc.shared(core.SLUG):
        return                                                 # another app has the same controller, and needs this
    put(value["name"], value["guid"], ET.fromstring(value["old"]) if value["old"] else None)


core.UNDOERS["pad"] = undo_put


def set_up(item, kind=None, hotkey=None, n64_players=0):
    """Write the profile. n64_players: also use Batocera's N64 layout in N64 games for that many players."""
    core.check_idle()
    d = item["device"]
    wanted = profile(d, kind, hotkey)
    if not wanted:
        raise core.Problem("This adapter sends something other than expected, so nothing was changed. "
                           "Set it up under Controller Settings in the main menu, and please tell the developer.")
    root = read_list(MINE)
    if root is None and MINE.exists() and MINE.stat().st_size:
        raise core.Problem("EmulationStation's list of controllers is damaged, so it was left alone.")
    with core.change(f"Controller: {item['label']}") as this:
        old = entry_for(root, d)
        this.note(do="pad", value={"name": d["name"], "guid": guid(d), "old": ET.tostring(old, encoding="unicode").strip() if old is not None else None})
        put(d["name"], guid(d), element(d, wanted))
        if n64_players:
            this.conf({f"n64.{option}-controller{n}": "n64" for option in N64_OPTIONS for n in range(1, n64_players + 1)})
    if d["vendor"] == NINTENDO and d["bus"] == 5:
        service("start")                                       # the same as unplugging it
    return "Set up. Unplug it and plug it back in"


def undo_helper(value):
    HELPER.unlink(missing_ok=True)


core.UNDOERS["helper"] = undo_helper


def turn_on_helper():
    with core.change("Steam Controller (2026) helper") as this:
        this.note(do="helper", value=1)
        core.write_atomic(HELPER, b"on\n")
    os.spawnlp(os.P_WAIT, "bash", "bash", str(core.HERE / "service.sh"), "start")
    return "The helper is on. Press the Steam button, then set it up here"


# ---------------------------------------------------------------- the GameCube controller for the Switch 2, wireless
def undo_switch2(value):
    if value["old"] is None:
        SWITCH2.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            SWITCH2.parent.rmdir()                             # stays while another app has one paired
    else:
        core.write_atomic(SWITCH2, value["old"].encode())


core.UNDOERS["switch2"] = undo_switch2
switch2gc.log = core.log


def can_pair():
    """Whether there's Bluetooth for it, and no driver that makes this unnecessary."""
    return not switch2gc.has_driver() and switch2gc.adapter() is not None


def service(what):
    os.spawnlp(os.P_WAIT, "bash", "bash", str(core.HERE / "service.sh"), what)


def pair_switch2(say, stop):
    core.check_idle()
    try:
        new = switch2gc.add(core.SLUG, *switch2gc.pair(say, stop))
    except switch2gc.Problem as e:
        raise core.Problem(str(e)) from None
    with core.change("GameCube controller (Switch 2), wireless") as this:
        this.note(do="switch2", value={"old": SWITCH2.read_text() if SWITCH2.exists() else None})
        core.write_atomic(SWITCH2, new.encode())
        d = switch2gc.WHO
        if entry_for(read_list(MINE), d) is None:              # its buttons are known, so that's done right away
            this.note(do="pad", value={"name": d["name"], "guid": guid(d), "old": None})
            put(d["name"], guid(d), element(d, profile(d)))
    service("start")
    return "It's paired and set up. Press a button on it, and give it a few seconds to connect"
