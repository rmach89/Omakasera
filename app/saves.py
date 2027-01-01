# SPDX-License-Identifier: GPL-2.0-or-later
"""Saves from another device: finds the game each one is for, and puts a copy where Batocera's emulator looks."""
import json
import re
import struct
from pathlib import Path

import core
import patches

DROP = core.CONTENT / "saves"
SEEN = core.DATA / "saves-in.json"
KB = 1024
SIZES = {"gb": (512, 2 * KB, 8 * KB, 32 * KB, 64 * KB, 128 * KB), "gba": (512, 8 * KB, 32 * KB, 64 * KB, 128 * KB), "nes": (2 * KB, 8 * KB, 16 * KB, 32 * KB),
         "snes": (2 * KB, 8 * KB, 16 * KB, 32 * KB, 64 * KB, 128 * KB), "nds": tuple(512 << n for n in range(15)), "psx": (128 * KB,)}
SIZES["gbc"] = SIZES["gb"]
ENDS = (".sav", ".srm", ".sa1", ".dsv", ".mcr", ".mcd", ".mc", ".ps1")
STATES = re.compile(r"\.(state\d*|state\.auto|ss\d|st\d|sgm|dst|ds\d|ml\d|zs\d|sts?)$", re.I)
OTHER = (".sps", ".xps", ".gsv", ".duc", ".gme", ".eep", ".sra", ".fla", ".mpk", ".ps2", ".psu", ".max", ".gci")
DESMUME = b"|<--Snip above here to create a raw sav by excluding this DeSmuME savedata footer:"


def raw(system, data):
    """Only the save itself, without a clock or note some emulators put after it. None when it can't be one for this system."""
    if system == "nds" and (at := data.rfind(DESMUME)) > 0:
        data = data[:at]
    if system == "psx":
        return data if len(data) == 128 * KB and data[:2] == b"MC" else None
    if len(data) in SIZES[system]:
        return data
    size = max((s for s in SIZES[system] if s < len(data)), default=0)
    return data[:size] if size and len(data) - size <= 64 and system in ("gb", "gbc", "gba") else None


def dress(path, data):
    """The save as the emulator that reads path wants it. DeSmuME looks for its own note at the end."""
    if path.suffix != ".dsv":
        return data
    kinds = {512: (1, 1), 8 * KB: (2, 2), 64 * KB: (3, 2), 32 * KB: (4, 2)} | {(256 * KB) << n: (5 + n, 3) for n in range(9)}
    kind, address = kinds.get(len(data), (0, 1 if len(data) <= 512 else 2 if len(data) <= 64 * KB else 3))
    return data + DESMUME + struct.pack("<6I", len(data), len(data), kind, address, len(data), 0) + b"|-DESMUME SAVE-|"


def place(system, game):
    """Where the emulator this game starts in keeps its save, or None when it can't be used there."""
    emulator, core_name = core.emulator_of(system, Path(game).name)
    folder, stem = core.SAVES / system, Path(game).stem
    if system == "nds":
        ending = ".sav" if emulator == "melonds" else {"melonds": ".sav", "melondsds": ".srm", "desmume": ".dsv"}.get(core_name) if emulator == "libretro" else None
        return (core.melonds_saves() if emulator == "melonds" else folder) / f"{stem}{ending}" if ending else None
    if emulator == "mgba":
        return folder / f"{stem}.sav"
    return folder / f"{stem}.srm" if emulator in ("libretro", None) else None


def games(system):
    if system == "psx":
        here = core.systems()
        if system not in here:
            return []
        found = []
        for folder, files in core.walk(here[system][0]):
            low = [f.lower() for f in files]
            good = ".m3u", ".cue", ".chd", ".pbp", ".iso", *(() if any(f.endswith(".cue") for f in low) else (".bin", ".img"))
            found += [folder / f for f in files if f.lower().endswith(good)]
        return found
    return patches.games(system)


def plain(name):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\([^)]*\)|\[[^\]]*\]", "", name.lower()))


def scan():
    """[{"path", "name", "systems", "game": (system, path) or None, "state": new|in|bad, "why"}]"""
    out, seen, lists = [], patches.load(SEEN), None
    for path in sorted(core.everything(DROP)) if DROP.is_dir() else ():
        ending = path.suffix.lower()
        if not path.is_file() or path.name.startswith((".", "_")):
            continue
        one = {"path": str(path), "name": path.stem, "systems": [], "game": None, "state": "bad", "why": ""}
        s = path.stat()
        if STATES.search(path.name):
            one["why"] = "A save state. Those only work in the emulator that made them"
        elif ending in OTHER:
            one["why"] = "Omakasera can't use this kind of save yet"
        elif ending not in ENDS:
            continue
        elif f"{path}|{s.st_mtime_ns}" in seen:
            one |= {"state": "in", "why": f"In use for {core.nice(Path(seen[f'{path}|{s.st_mtime_ns}']).name)}"}
        else:
            data = path.read_bytes() if s.st_size <= 9 << 20 else b""
            here = core.systems()
            named = [p.lower() for p in path.relative_to(DROP).parts[:-1] if p.lower() in SIZES]
            one["systems"] = [x for x in named or SIZES if x in here and raw(x, data) is not None]
            if not data.strip(b"\0\xff"):
                one["why"] = "It's empty"
            elif one["systems"]:
                if lists is None:
                    lists = {x: games(x) for x in SIZES}
                exact = [(x, g) for x in one["systems"] for g in lists[x] if g.stem.lower() == path.stem.lower()]
                close = exact or [(x, g) for x in one["systems"] for g in lists[x] if plain(g.stem) == plain(path.stem) and plain(path.stem)]
                one |= {"state": "new", "game": close[0] if len(close) == 1 or exact else None}
            else:
                one["why"] = "Not the size of a save for GB, GBA, NES, SNES, DS or PS1"
        out.append(one)
    return out


def bring(one, system, game):
    core.check_idle()
    path, game = Path(one["path"]), Path(game)
    target, data = place(system, game), raw(system, path.read_bytes())
    if not target:
        raise core.Problem("This game is set to an emulator that keeps its saves in another way.")
    if data is None:
        raise core.Problem("That save can't be for this game's system.")
    with core.change(f"Save for {core.nice(game.name)}") as this:
        this.write(target, dress(target, data), path.stat().st_mtime)
    key = f"{path}|{path.stat().st_mtime_ns}"
    core.write_atomic(SEEN, json.dumps(patches.load(SEEN) | {key: str(game)}).encode())
    return f"{core.nice(game.name)} has the save now"
