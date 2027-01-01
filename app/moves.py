# SPDX-License-Identifier: GPL-2.0-or-later
"""Saves in another emulator: when a game starts in one emulator now and there's progress in another, copies it over in the form the new one reads.
Only where both formats are known from the emulators' source. The save it came from always stays, and nothing is chosen without asking."""
import configparser
import contextlib
import json
import os
import re
import struct
import time
from pathlib import Path

import core
import discs
import gameid
import patches
import saves
import textures

SEEN, IDS = core.DATA / "saves-moved.json", core.DATA / "ps1-ids.json"
CARDS, DUCK_INI = core.SAVES / "duckstation/memcards", core.CONFIGS / "duckstation/settings.ini"
RETRO = "RetroArch"
# RetroArch keeps all of an N64 game's memory in one file: EEPROM, four Controller Paks, SRAM, FlashRAM. Mupen64Plus has a file for each, with the same bytes
PARTS, PAKS, N64_SIZE = {"eep": (0, 0x800), "sra": (0x20800, 0x8000), "fla": (0x28800, 0x20000)}, (0x800, 0x20000), 0x48800


class Spot:
    """Where one emulator keeps one game's save. files: what's there now. read(): {part: bytes}. pack(parts): {path: bytes} to write there, or None."""

    def __init__(self, name, files, read, pack):
        self.name, self.files, self._read, self.pack = name, [Path(f) for f in files if Path(f).is_file()], read, pack

    def read(self):
        return self._read() if self.files else {}

    def when(self):
        return max((f.stat().st_mtime for f in self.files), default=0)

    def stamp(self):
        return max((f.stat().st_mtime_ns for f in self.files), default=0)

    def size(self):
        return sum(f.stat().st_size for f in self.files)


def blank(data):
    return not data.strip(b"\0") or not data.strip(b"\xff")


def games(system):
    """The files the menu starts. The discs of a playlist aren't games of their own."""
    here = core.systems()
    if system not in here:
        return []
    found = []
    for folder, files in core.walk(here[system][0]):
        low = [f.lower() for f in files]
        inside = set()
        for f in files:
            if f.lower().endswith(".m3u"):
                with contextlib.suppress(OSError):
                    inside |= {Path(n).name for n in discs.read_playlist(folder / f)[0]}
        found += [folder / f for f in files if Path(f).suffix.lower() in here[system][1] and f not in inside
                  and not (f.lower().endswith((".bin", ".img")) and any(n.endswith(".cue") for n in low))]
    return found


def serial(game):
    """The ID of a PS1 game. Reading it takes a while, so it's remembered."""
    key, known = f"{game}|{game.stat().st_mtime_ns}", patches.load(IDS)
    if key not in known:
        known[key] = gameid.of(gameid.playstation2, game) or ""
        core.write_atomic(IDS, json.dumps(known).encode())
    return known[key]


# ---------------------------------------------------------------- PS1: one memory card, the same 128 KB everywhere
def on_card(data):
    """The names of the saves on a PS1 memory card, like BASLUS-00594..."""
    if len(data) != 128 * 1024 or data[:2] != b"MC":
        return []
    return [data[at + 10:at + 30].split(b"\0")[0].decode("latin-1") for at in range(128, 2048, 128) if data[at] == 0x51]


def duck_card(game):
    """The card DuckStation uses for a game: None when it has none yet, False when the player set up something else.
    By title it has a name from DuckStation's own list, so it's found by what's on it."""
    ini = configparser.ConfigParser(strict=False, interpolation=None)
    with contextlib.suppress(OSError, configparser.Error, UnicodeDecodeError):
        ini.read(DUCK_INI)
    kind = ini.get("MemoryCards", "Card1Type", fallback="PerGameTitle")
    if kind == "Shared":
        return CARDS / "shared_card_1.mcd" if not ini.get("MemoryCards", "Card1Path", fallback="") else False
    if kind == "PerGame":
        return CARDS / f"{game}_1.mcd"
    if kind != "PerGameTitle":
        return False
    own = [c for c in CARDS.glob("*_1.mcd") if c.is_file() and c.name != "shared_card_1.mcd" and any(game in n for n in on_card(c.read_bytes()))]
    return max(own, key=lambda c: c.stat().st_mtime, default=None)


def psx(game):
    ours = core.SAVES / "psx" / f"{game.stem}.srm"
    emulator, _ = core.emulator_of("psx", game.name)
    if emulator not in ("libretro", "duckstation") or not (ours.is_file() if emulator == "duckstation" else any(CARDS.glob("*_1.mcd"))):
        return None                                            # nothing to bring over, so the disc needn't be read
    code = serial(game)
    card = duck_card(code) if code else False
    if card is False:
        return None

    def read(path):
        data = path.read_bytes()
        return {"card": data} if on_card(data) else {}

    def pack(parts):
        """Not over a card with other games on it: their saves would be gone."""
        there = on_card(card.read_bytes()) if card and card.is_file() else []
        return {card: parts["card"]} if card and all(code in n or n in on_card(parts["card"]) for n in there) else None
    spots = {"libretro": Spot(RETRO, [ours], lambda: read(ours), lambda parts: {ours: parts["card"]}),
             "duckstation": Spot("DuckStation", [card] if card else [], lambda: read(card), pack)}
    return spots.pop(emulator), list(spots.values())


# ---------------------------------------------------------------- N64
def new_pak():
    """A formatted, empty Controller Pak, as both emulators make one. Without it, games say the pak is broken."""
    head = os.urandom(24) + struct.pack(">HBB", 1, 1, 0)
    total = sum(struct.unpack(">14H", head)) & 0xFFFF
    head += struct.pack(">HH", total, (0xFFF2 - total) & 0xFFFF)
    table = bytearray(10) + b"\0\3" * 123
    table[1] = sum(table[10:]) & 0xFF
    return (bytes(32) + head + bytes(32) + head * 2 + bytes(32) + head + bytes(32) + bytes(table) * 2).ljust(0x8000, b"\0")


def n64(game):
    folder = core.SAVES / "n64"
    ours, each = folder / f"{game.stem}.srm", {part: folder / f"{game.name}.{part}" for part in PARTS}

    def read():
        data = ours.read_bytes()
        found = {p: data[at:at + n] for p, (at, n) in PARTS.items()} if len(data) >= N64_SIZE else {}
        return {p: d for p, d in found.items() if not blank(d)}

    def pack(parts):
        """The Controller Paks in it stay as they are."""
        data = bytearray(ours.read_bytes() if ours.is_file() else b"")
        if len(data) < N64_SIZE:
            data = bytearray(b"\xff" * N64_SIZE)
            data[PAKS[0]:sum(PAKS)] = b"".join(new_pak() for _ in range(4))
        for part, (at, n) in PARTS.items():
            data[at:at + n] = parts.get(part, b"").ljust(n, b"\xff")[:n]
        return {ours: bytes(data)}

    def apart():
        found = {p: f.read_bytes() for p, f in each.items() if f.is_file()}
        return {p: d.ljust(PARTS[p][1], b"\xff") for p, d in found.items() if 0 < len(d) <= PARTS[p][1] and not blank(d)}
    spots = {"libretro": Spot(RETRO, [ours], read, pack), "mupen64plus": Spot("Mupen64Plus", each.values(), apart, lambda parts: {each[p]: d for p, d in parts.items()})}
    emulator, _ = core.emulator_of("n64", game.name)
    return (spots.pop(emulator), list(spots.values())) if emulator in spots else None


# ---------------------------------------------------------------- DS: the same memory, with DeSmuME's note after it or without
def nds(game):
    use = saves.place("nds", game)
    if not use:
        return None

    def spot(name, ending):
        path = use if ending == use.suffix else (core.melonds_saves() if ending == ".sav" else core.SAVES / "nds") / f"{game.stem}{ending}"

        def read():
            data = saves.raw("nds", path.read_bytes())
            return {"save": data} if data and not blank(data) else {}
        return Spot(name, [path], read, lambda parts: {path: saves.dress(path, parts["save"])})
    spots = {end: spot(name, end) for name, end in (("melonDS", ".sav"), ("melonDS DS", ".srm"), ("DeSmuME", ".dsv"))}
    return spots.pop(use.suffix), list(spots.values())


# ---------------------------------------------------------------- GameCube and Wii: Dolphin's own folders, in two places
def dolphin(system, code, emulator):
    def spot(name, home, config):
        ini = configparser.ConfigParser(strict=False, interpolation=None)
        with contextlib.suppress(OSError, configparser.Error, UnicodeDecodeError):
            ini.read(config)
        if system == "wii":
            base = home / "Wii/title/00010000" / code[:4].encode().hex() / "data"
            files = [f for f in core.everything(base) if f.is_file()] if base.is_dir() else []
        elif ini.get("Core", "SlotA", fallback="8") != "8" or ini.get("Core", "GCIFolderAPath", fallback=""):
            return None                                        # the player chose one big card or another folder
        else:
            base, files = home / "GC", []
            for f in sorted(home.glob("GC/*/Card A/*.gci")):
                with f.open("rb") as opened:
                    if opened.read(4) == code[:4].encode():
                        files.append(f)
        return Spot(name, files, lambda: {str(f.relative_to(base)): f.read_bytes() for f in files}, lambda parts: {base / p: d for p, d in parts.items()})
    alone = spot("Dolphin", core.SAVES / "dolphin-emu", core.CONFIGS / "dolphin-emu/Dolphin.ini")
    inside = spot(RETRO, core.SAVES / system / "User", core.SAVES / system / "User/Config/Dolphin.ini")
    if not alone or not inside or emulator not in ("dolphin", "libretro"):
        return None
    return (alone, [inside]) if emulator == "dolphin" else (inside, [alone])


# ---------------------------------------------------------------- ScummVM: Batocera 40 and 41 look one folder deeper than the others
def scummvm_folders():
    """(where ScummVM looks now, where another Batocera had it look)"""
    folders = core.SAVES / "scummvm", core.SAVES / "scummvm/saves"
    return folders[::-1] if core.batocera() in (40, 41) else folders


def scummvm(game):
    def spot(name, folder):
        files = [f for f in sorted(folder.glob("*")) if f.is_file() and f.stem == game]
        return Spot(name, files, lambda: {f.name: f.read_bytes() for f in files}, lambda parts: {folder / p: d for p, d in parts.items()})
    now, other = scummvm_folders()
    return spot("ScummVM", now), [spot("ScummVM in another Batocera" if core.batocera() in (40, 41) else "ScummVM before Batocera 42", other)]


# ---------------------------------------------------------------- all of them
def spots():
    """(system, game, its name, (the spot it uses now, [the others])) for every game that may have a save in two places."""
    for system, look in (("psx", psx), ("n64", n64), ("nds", nds)):
        for game in games(system):
            yield system, str(game), core.nice(game.name), lambda look=look, game=game: look(game)
    for system in ("gamecube", "wii"):
        if not (core.SAVES / system / "User").is_dir() and not (core.SAVES / "dolphin-emu").is_dir():
            continue
        seen = set()
        for g in textures.LIBRARY.get(system) or gameid.library(system):
            if g["id"][:4] not in seen:
                seen.add(g["id"][:4])
                yield system, g["path"], g["name"], lambda system=system, g=g: dolphin(system, g["id"], core.emulator_of(system, Path(g["path"]).name)[0])
    old = scummvm_folders()[1]
    for name in sorted({f.stem for f in old.glob("*") if f.is_file() and re.fullmatch(r"\.s\d+", f.suffix)}) if old.is_dir() else ():
        yield "scummvm", name, name, lambda name=name: scummvm(name)


def mark(one):
    return f"{one['system']}|{one['game']}|{one['from'].name}"


def scan():
    """[{"system", "game", "name", "from": Spot, "to": Spot, "state": new|older|first}]: only saves the player hasn't decided about yet.
    older: the one in use is newer. first: the emulator has to make its own card first."""
    out, seen = [], patches.load(SEEN)
    for system, game, name, look in spots():
        try:
            to, others = look() or (None, ())
            here = to and to.read()
            for source in others:
                parts = source.read()
                one = {"system": system, "game": game, "name": name, "from": source, "to": to}
                if not parts or parts == here or seen.get(mark(one)) == source.stamp():
                    continue
                if to.pack(parts) is None:
                    if to.files:
                        continue                               # a card that other games are on too
                    one["state"] = "first"
                else:
                    one["state"] = "older" if here and to.when() >= source.when() else "new"
                out.append(one)
        except OSError as e:
            core.log(f"saves of {name}: {e!r}")
    return sorted(out, key=lambda o: (o["state"] != "new", o["name"].lower()))


def told(spot):
    return f"{time.strftime('%d %b %Y, %H:%M', time.localtime(spot.when())).lstrip('0')}, {core.size_text(spot.size())}"


def targets(one):
    return sorted(one["to"].pack(one["from"].read()) or {})


def decided(one):
    core.write_atomic(SEEN, json.dumps(patches.load(SEEN) | {mark(one): one["from"].stamp()}).encode())


def ask_again(key):
    core.write_atomic(SEEN, json.dumps({k: v for k, v in patches.load(SEEN).items() if k != key}).encode())


core.UNDOERS["decided"] = ask_again


def keep(one):
    decided(one)
    return f"{one['name']} keeps the save it has"


def use(one):
    """Copy it over. What was there is put aside, and Undo brings it back."""
    core.check_idle()
    source, to = one["from"], one["to"]
    new, when = to.pack(source.read()), source.when()
    if not new:
        raise core.Problem("That save isn't there any more. Look again.")
    with core.change(f"{source.name} save for {one['name']}") as this:
        for path in to.files:
            if path not in new:
                this.keep(path)
        for path, data in new.items():
            this.write(path, data, when)
        this.note(do="decided", value=mark(one))
        decided(one)
    return f"{one['name']} has the save from {source.name} now"
