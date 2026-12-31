# SPDX-License-Identifier: GPL-2.0-or-later
"""Games from the player's own cartridges, through a cartridge reader. Readers are only ever read from: on a Joey Jr or a
Retrode, writing a file would write to the cartridge."""
import contextlib
import json
import os
import re
import shutil
import sys
import time
import zlib
from pathlib import Path

import core
import patches
import saves
import tools

MEDIA = Path(os.environ.get("OMK_MEDIA", "/media"))
TTY = Path(os.environ.get("OMK_TTY", "/sys/class/tty"))
SEEN = core.DATA / "carts.json"
TEMP = core.DATA / "reading"
# what an OSCR calls its folders: the system, and the ending when Batocera wants another one
OSCR = {"NES": "nes", "SNES": "snes", "NP": "snes", "ST": "sufami", "N64": "n64", "GB": "gb", "GBA": "gba", "MD": "megadrive", "SMS": "mastersystem",
        "GG": "gamegear", "SG1000": "sg1000", "PCE": "pcengine", "WS": "wswan", "NGP": "ngp", "VBOY": "virtualboy", "ATARI": "atari2600", "5200": "atari5200",
        "7800": "atari7800", "LYNX": "lynx", "COL": "colecovision", "INTV": "intellivision", "MSX": "msx1", "VECTREX": "vectrex", "POKE": "pokemini",
        "FAIRCHILD": "channelf", "WSV": "supervision", "ARC": "arcadia", "PV1000": "pv1000", "VSMILE": "vsmile", "TRS80": "coco", "ATARI8": "atari800", "PYUUTA": "tutor"}
ENDS = {".nes": "nes", ".sfc": "snes", ".smc": "snes", ".bs": "satellaview", ".st": "sufami", ".z64": "n64", ".n64": "n64", ".gb": "gb", ".sgb": "gb", ".gbc": "gbc",
        ".gba": "gba", ".md": "megadrive", ".gen": "megadrive", ".bin": "megadrive", ".sms": "mastersystem", ".gg": "gamegear", ".sg": "sg1000", ".pce": "pcengine",
        ".wsc": "wswanc", ".ngc": "ngpc"}
SAVES = (".sav", ".srm", ".eep", ".fla", ".sra")
TOO_BIG = 600 << 20


def kind(system, end, head):
    """(system, ending) once the game itself says more than its file name."""
    if system == "gb" and len(head) > 0x143 and head[0x143] & 0x80:
        return "gbc", ".gbc"
    if system == "megadrive" and head[0x100:0x108] == b"SEGA 32X":
        return "sega32x", ".32x"
    if system == "ngp" and len(head) > 0x23 and head[0x23] == 0x10:
        return "ngpc", ".ngc"
    return system, {"gb": ".gb", "msx1": ".rom"}.get(system, end)


def right(system, data):
    """Whether the game's own checksum adds up. None when it has none that can be trusted."""
    n = len(data)
    if system in ("gb", "gbc") and n >= 0x8000:
        return (sum(data) - data[0x14E] - data[0x14F]) & 0xFFFF == data[0x14E] << 8 | data[0x14F]
    if system == "gba" and n > 0xC0:
        return -(sum(data[0xA0:0xBD]) + 0x19) & 0xFF == data[0xBD]
    if system == "snes" and n >= 0x8000 and not n & n - 1:
        for at in (0x7FDC, 0xFFDC):
            if n > at + 4:
                no, yes = (int.from_bytes(data[at + i:at + i + 2], "little") for i in (0, 2))
                if no ^ yes == 0xFFFF:
                    return sum(data) & 0xFFFF == yes
    return None


def folders():
    """The drives that are plugged in, and the folder above them."""
    for p in sorted(MEDIA.iterdir()) if MEDIA.is_dir() else ():
        with contextlib.suppress(OSError):
            if p.is_dir() and any(p.iterdir()):
                yield p


def newest(folder, ends):
    """The files of an OSCR folder, <name>/<number>/<file>. Every time a cartridge is read it gets a higher number."""
    out = {}
    for game in sorted(folder.iterdir()) if folder.is_dir() else ():
        dumps = sorted((d for d in game.iterdir() if d.name.isdigit()), key=lambda d: -int(d.name)) if game.is_dir() else ()
        for d in dumps:
            files = [f for f in sorted(d.iterdir()) if f.is_file() and not f.name.startswith(".") and (not ends or f.suffix.lower() in ends)]
            if files:
                out[game.name] = files[0]
                break
    return out


def look(drive):
    """(reader, [(file, system or None, save or None)], note) when a drive is one of the readers."""
    names = {f.name.lower(): f for f in drive.iterdir()}
    if "retrode.cfg" in names or "mode.txt" in names or "mode!.txt" in names:
        reader = "Retrode2" if "retrode.cfg" in names else "Joey Jr"
        games = [f for f in names.values() if f.is_file() and f.suffix.lower() in ENDS and not f.name.startswith(".")]
        if reader == "Joey Jr" and not games and "debug.txt" not in names:
            return None
        found = []
        for f in sorted(games):
            save = [s for s in names.values() if s.suffix.lower() in SAVES and s.stem.lower() == f.stem.lower()]
            found.append((f, ENDS[f.suffix.lower()], save[0] if len(save) == 1 else None))
        return reader, found, "The reader says the cartridge isn't read right. Clean its contacts and plug it in again." if "mode!.txt" in names else ""
    found, is_card = [], False
    for f in names.values():
        if f.name.upper() in OSCR and (f / "ROM").is_dir():
            is_card = True
            kept = newest(f / "SAVE", SAVES)
            found += [(file, OSCR[f.name.upper()], kept.get(name)) for name, file in newest(f / "ROM", ()).items()]
    return ("OSCR", found, "") if is_card else None


def key(reader, file):
    return f"{reader}|{'/'.join(file.parts[-3:]) if reader == 'OSCR' else file.name}|{file.stat().st_size}"


def entry(reader, file, system, save, here, seen):
    end = file.suffix.lower()
    size = file.stat().st_size
    head = b""
    if system in ("gb", "megadrive", "ngp") or system == "wswan":
        with file.open("rb") as f:
            head = f.read(0x200)
    system, end = ("wswanc", ".wsc") if end == ".wsc" else kind(system, end, head)
    one = {"reader": reader, "path": str(file), "system": system, "end": end, "size": size, "save": str(save) if save else None, "why": "", "have": None,
           "name": tools.clean(re.sub(r"[ ._][0-9A-F]{4}$", "", file.stem) if reader == "Retrode2" else file.stem.replace("_", " ")) or "Game"}
    if system not in here:
        one["why"] = "Your Batocera has no system for this one"
    elif end not in here[system][1]:
        one["why"] = "Batocera doesn't take this kind of file"
    elif not 0 < size < TOO_BIG:
        one["why"] = "It's empty" if not size else "Too big for a cartridge"
    elif (done := seen.get(key(reader, file))) and Path(done).exists():
        one["have"] = done
    elif (there := here[system][0] / f"{one['name']}{end}").exists() and there.stat().st_size == size:
        one["have"] = str(there)
    return one


def scan():
    """[{"reader", "where", "note", "games": [...]}] of the readers that show up as a drive."""
    out, here, seen = [], core.systems(), patches.load(SEEN)
    for drive in folders():
        try:
            if got := look(drive):
                games = [entry(got[0], *g, here, seen) for g in got[1]]
                out.append({"reader": got[0], "where": str(drive), "note": got[2], "games": sorted(games, key=lambda g: (bool(g["have"] or g["why"]), g["name"].lower()))})
        except OSError as e:
            core.log(f"carts: {drive}: {e!r}")
    return out


def read(path, say, stop):
    """All of a file, slowly when the reader is slow."""
    size, out = os.path.getsize(path), bytearray()
    try:
        with open(path, "rb") as f:
            while piece := f.read(256 * 1024):
                out += piece
                say(f"Reading the game... {len(out) * 100 // size}%")
                if stop.is_set():
                    raise core.Problem("Stopped. Nothing was changed.")
    except OSError as e:
        core.log(f"carts: {path}: {e!r}")
        raise core.Problem("The reader stopped answering. Plug it in again, with the cartridge in it, then try once more.") from None
    if len(out) != size:
        raise core.Problem("The cartridge couldn't be read to the end. Clean its contacts, then try again.")
    return bytes(out)


def bring(one, name, say, stop, this=None):
    """Put a game in its system's folder. {"game": path, "right": True/False/None, "save": placed|there|other|None}"""
    core.check_idle()
    data = read(one["path"], say, stop)
    if not data.strip(b"\0\xff"):
        raise core.Problem("The game that came out is empty. Clean the cartridge's contacts, then try again.")
    folder = core.systems()[one["system"]][0]
    game = folder / f"{name}{one['end']}"
    same = game.is_file() and game.stat().st_size == len(data) and zlib.crc32(game.read_bytes()) == zlib.crc32(data)
    if not same:
        game = tools.free(folder, name, one["end"])
    save = None
    with contextlib.nullcontext(this) if this else core.change(f"Copied {core.nice(name)}") as change:
        if not same:
            change.write(game, data)
        if one["save"]:
            save = bring_save(one, game, change)
    remember = key(one["reader"], Path(one["path"]))
    core.write_atomic(SEEN, json.dumps(patches.load(SEEN) | {remember: str(game)}).encode())
    if not this:
        core.menu_call("/reloadgames")
    return {"game": str(game), "right": right(one["system"], data), "save": save}


def bring_save(one, game, change, instead=False):
    """Only where there's none yet: the player may be further along here than on the cartridge."""
    data = Path(one["save"]).read_bytes()
    if not data.strip(b"\0\xff"):
        return None
    data = saves.raw(one["system"], data) if one["system"] in saves.SIZES else None
    target = data and saves.place(one["system"], game)
    if not target:
        return "other"
    if target.exists() and not instead:
        return "same" if target.read_bytes() == data else "there"
    change.write(target, saves.dress(target, data), time.time())
    return "placed"


def swap_save(one, game):
    core.check_idle()
    with core.change(f"Cartridge save for {core.nice(game)}") as this:
        bring_save(one, Path(game), this, True)
    return f"{core.nice(game)} has the cartridge's save now"


def bring_all(games, say, stop):
    done, bad = 0, []
    with core.change(f"Copied {len(games)} games") as this:
        for i, one in enumerate(games):
            if stop.is_set():
                break
            got = bring(one, one["name"], lambda text, i=i: say(f"Game {i + 1} of {len(games)}..."), stop, this)
            done += 1
            if got["right"] is False:
                bad.append(one["name"])
    core.menu_call("/reloadgames")
    return done, bad


# ---------------------------------------------------------------- GBxCart RW
def gbxcart():
    """The port a GBxCart RW may be on. Its USB chip is a common one, so FlashGBX finds out for sure."""
    for tty in sorted(TTY.glob("ttyUSB*")) if TTY.is_dir() else ():
        for up in (tty / "device").resolve().parents:
            with contextlib.suppress(OSError):
                if (up / "idVendor").exists():
                    if ((up / "idVendor").read_text().strip().lower(), (up / "idProduct").read_text().strip().lower()) == ("1a86", "7523"):
                        return f"/dev/{tty.name}"
                    break
    return None


def flashgbx(advance, port, say, stop):
    """Read the cartridge in a GBxCart RW, and return it like a game on one of the other readers."""
    home = tools.unpack(tools.FLASHGBX)
    shutil.rmtree(TEMP, ignore_errors=True)
    TEMP.mkdir(parents=True)

    def go(action, text):
        return tools.run([sys.executable, "-u", "-m", "FlashGBX", "--cli", "--no-plugins", "--language", "en", "--mode", "agb" if advance else "dmg", "--action", action,
                          "--device-port", port, "--overwrite", str(TEMP)], lambda n: say(f"{text} {n}%"), stop, {"PYTHONPATH": str(home), "HOME": str(home / "home"), "NO_COLOR": "1"})
    code, said = go("backup-rom", "Reading the game...")
    if stop.is_set():
        raise core.Problem("Stopped. Nothing was changed.")
    games = [f for f in TEMP.iterdir() if f.suffix.lower() in (".gb", ".gbc", ".sgb", ".gba") and f.stat().st_size]
    if code or not games:
        if "No devices found" in said or "connect to the device" in said:
            raise core.Problem("No GBxCart RW answers. Plug it in again. An old one may need its firmware updated on a PC first.")
        raise core.Problem("The cartridge couldn't be read. Check that it's all the way in, that its contacts are clean, and that you chose the right kind.")
    go("backup-save", "Reading the save...")
    save = [f for f in TEMP.iterdir() if f.suffix.lower() == ".sav" and f.stat().st_size]
    system = ENDS[games[0].suffix.lower()]
    return entry("GBxCart RW", games[0], system, save[0] if save else None, core.systems(), patches.load(SEEN)) | {"have": None}


def tidy():
    shutil.rmtree(TEMP, ignore_errors=True)
