#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""A Game Boy Advance game in the DS's second slot, the way the first DS consoles had one. melonDS takes that game as one
more word when it starts, and Batocera never gives it. So Batocera's own hook for games (system/scripts) puts a small
helper in melonDS's place while such a game runs, and gives it a copy of the GBA game's save. melonDS 1.1 only reads that
copy when the cartridge is in from the start. Should a later one write to it, the change goes back to the GBA game."""
import contextlib
import hashlib
import json
import os
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path

import core

DS, GBA = core.ROMS / "nds", core.ROMS / "gba"
LINKS = core.DATA / "slot2.json"
KEEP = core.DATA / "slot2-saves"
HOOK = core.USERDATA / "system/scripts/omakasera"
BIN = Path(os.environ.get("OMK_BIN", "/usr/bin")) / "melonDS"
REAL = BIN.with_name("melonDS.batocera")
RUN = Path(os.environ.get("OMK_RUN", "/tmp/omakasera-slot2"))
SIZES = (512, 8192, 32768, 65536, 131072, 131072 + 16)         # what melonDS accepts, the last one with a clock
POKEMON3 = r"pok.?mon.*(ruby|sapphire|emerald|fire ?red|leaf ?green)"

# (DS game, GBA games, what it does). Found by file name.
PAIRS = (
    (r"pok.?mon.*(diamond|pearl|platinum|heart ?gold|soul ?silver)", POKEMON3, "Bring Pokemon over in Pal Park, and meet others in the wild"),
    (r"pok.?mon.*dash", POKEMON3, "Extra courses"),
    (r"(mega ?man|rockman).*zx(?!.*advent)", r"(mega ?man|rockman) zero (3|4)", "Extra bosses"),
    (r"(mega ?man|rockman).*(battle network 5|exe ?5)", r"(mega ?man|rockman).*(battle network|exe)|boktai", "Extra features"),
    (r"(mega ?man star force|ryuusei no rockman)", r"(mega ?man|rockman).*(battle network|exe)", "Extra features"),
    (r"advance wars.*dual strike", r"advance wars", "Extra maps"),
    (r"castlevania.*dawn of sorrow", r"castlevania.*aria of sorrow", "An extra item"),
)


def links():
    try:
        return json.loads(LINKS.read_text())
    except (OSError, ValueError):
        return {}


def save_links(value):
    core.write_atomic(LINKS, json.dumps(value, indent=1).encode())


def available():
    return BIN.exists() or REAL.exists()


def missing_bios():
    """Batocera has melonDS use the DS's own files, and it won't start without them."""
    return [f for f in ("bios7.bin", "bios9.bin", "firmware.bin") if not (core.USERDATA / "bios" / f).is_file()]


def files(folder, endings):
    return sorted((here / f for here, names in core.walk(folder) for f in names if f.lower().endswith(endings)), key=lambda p: p.name.lower()) if folder.is_dir() else []


def plain(path):
    return " ".join(re.sub(r"[_-]+", " ", core.nice(Path(path).name)).split()).lower()


def pair(ds, gba):
    """What a pair is known to do, or None."""
    return next((what for a, b, what in PAIRS if re.search(a, plain(ds)) and re.search(b, plain(gba))), None)


def scan():
    """[{"ds", "name", "gba", "good": [(path, what it does)]}], the games with something to gain first."""
    linked, cartridges, out = links(), files(GBA, (".gba", ".zip")), []
    for ds in files(DS, (".nds",)):
        good = [(g, what) for g in cartridges if (what := pair(ds, g))]
        gba = linked.get(str(ds))
        out.append({"ds": ds, "name": core.nice(ds.name), "gba": Path(gba) if gba else None, "good": good})
    return sorted(out, key=lambda g: (not g["gba"], not g["good"], g["name"].lower()))


def cartridges():
    return files(GBA, (".gba", ".zip"))


def link(ds, gba):
    """Put a GBA game in a DS game's second slot, or with None take it out. The DS game keeps using melonDS, where its progress is."""
    core.check_idle()
    ds, now = Path(ds), links()
    what = f"{core.nice(Path(gba).name)} in {core.nice(ds.name)}" if gba else f"Empty second slot: {core.nice(ds.name)}"
    with core.change(what) as this:
        if gba:
            prefix = core.game_prefix("nds", ds.name)
            if core.emulator_of("nds", ds.name)[0] != "melonds":
                bring_save(this, ds)
            this.conf({f"{prefix}.emulator": "melonds", f"{prefix}.core": "melonds"})
        this.note(do="slot2", value={str(ds): now.get(str(ds))})
        now.pop(str(ds), None)
        save_links(now | ({str(ds): str(gba)} if gba else {}))
    connect()


def _undo(value):
    now = links()
    for ds, gba in value.items():
        now.pop(ds, None)
        if gba:
            now[ds] = gba
    save_links(now)
    connect()


core.UNDOERS["slot2"] = _undo


def bring_save(this, ds):
    """RetroArch keeps a DS save as .srm and melonDS as .sav. DeSmuME adds a note of its own at the end."""
    old, new = core.SAVES / "nds" / f"{ds.stem}.srm", core.melonds_saves() / f"{ds.stem}.sav"
    if new.exists() or not old.is_file():
        return
    data = old.read_bytes()
    at = data.rfind(b"|<--Snip above here to create a raw sav by excluding this DeSmuME savedata footer:")
    data = data[:at] if at > 0 else data
    if len(data) >= 512 and not len(data) & len(data) - 1:
        this.write(new, data)


OTHERS = []                     # other parts of the app that need the same hook


def connect():
    """Batocera calls every program in system/scripts before and after a game. Ours is there only while something needs it."""
    if links() or any(f() for f in OTHERS):
        HOOK.parent.mkdir(parents=True, exist_ok=True)
        hook = Path(__file__).with_name("hook.sh")
        with contextlib.suppress(OSError):
            hook.chmod(0o755)
        if HOOK.is_symlink() or HOOK.exists():
            HOOK.unlink()
        try:
            HOOK.symlink_to(hook)
        except OSError:                                        # a drive without symlinks
            shutil.copy(hook, HOOK)
    else:
        HOOK.unlink(missing_ok=True)


# ---------------------------------------------------------------- while a game runs
def gba_save(gba):
    """The save the GBA game uses in Batocera: .srm in RetroArch, .sav in the emulators of their own. The newest counts."""
    found = [p for e in (".srm", ".sav") if (p := core.SAVES / "gba" / f"{Path(gba).stem}{e}").is_file()]
    return max(found, key=lambda p: p.stat().st_mtime, default=core.SAVES / "gba" / f"{Path(gba).stem}.srm")


def digest(path):
    return hashlib.sha1(Path(path).read_bytes()).hexdigest() if Path(path).is_file() else None


def start(ds, emulator):
    """Before the DS game: the helper, the GBA game and its save."""
    stop()
    gba = links().get(ds)
    if not gba or emulator != "melonds":
        return
    gba = Path(gba)
    if not gba.is_file():
        core.log(f"slot 2: {gba} is gone")
        return
    RUN.mkdir(parents=True, exist_ok=True)
    name = f"{gba.stem} (slot 2)"                              # so it can't be taken for a DS game's save
    rom, ours, theirs = RUN / f"{name}.gba", core.melonds_saves() / f"{name}.sav", gba_save(gba)
    if gba.suffix.lower() == ".zip":
        with zipfile.ZipFile(gba) as z:
            inside = next((n for n in z.namelist() if n.lower().endswith(".gba")), None)
            if not inside:
                core.log(f"slot 2: no .gba in {gba}")
                return
            with z.open(inside) as a, rom.open("wb") as b:
                shutil.copyfileobj(a, b)
    else:
        rom.symlink_to(gba)
    if ours.is_file() and theirs.is_file() and ours.stat().st_mtime > theirs.stat().st_mtime + 2:
        take_back(ours, theirs)                                # the power went out last time
    ours.unlink(missing_ok=True)
    if theirs.is_file():
        data = theirs.read_bytes()
        size = next((s for s in reversed(SIZES) if s <= len(data)), 0)
        ours.parent.mkdir(parents=True, exist_ok=True)
        ours.write_bytes(data[:size])
    (RUN / "state.json").write_text(json.dumps({"ours": str(ours), "theirs": str(theirs), "was": digest(ours)}))
    if not REAL.exists():
        BIN.rename(REAL)
    BIN.write_text(f'#!/bin/bash\n# Put here by Omakasera while a DS game with a GBA cartridge runs. The emulator itself is {REAL.name}.\n'
                   f'[ -e {quoted(rom)} ] && exec "{REAL}" "$@" {quoted(rom)}\nexec "{REAL}" "$@"\n')
    BIN.chmod(0o755)
    core.log(f"slot 2: {gba.name} for {Path(ds).name}, save {theirs.name if theirs.is_file() else 'none yet'}")


def quoted(path):
    return "'" + str(path).replace("'", "'\\''") + "'"


def stop():
    """After it: melonDS back, and what changed in the GBA save goes back to the GBA game."""
    if REAL.exists():
        REAL.replace(BIN)
    with contextlib.suppress(OSError, ValueError, KeyError):
        state = json.loads((RUN / "state.json").read_text())
        ours, theirs = Path(state["ours"]), Path(state["theirs"])
        if ours.is_file():
            if digest(ours) != state["was"]:
                take_back(ours, theirs)
            ours.unlink()
    shutil.rmtree(RUN, ignore_errors=True)


def take_back(ours, theirs):
    """The save from before is kept, the last five times."""
    data = ours.read_bytes()
    if theirs.is_file():
        old = theirs.read_bytes()
        if old[:len(data)] == data:
            return
        KEEP.mkdir(parents=True, exist_ok=True)
        shutil.copy2(theirs, KEEP / f"{theirs.name}.{time.strftime('%Y%m%d-%H%M%S')}")
        kept = sorted(p for p in KEEP.iterdir() if p.name.startswith(theirs.name + "."))
        for extra in kept[:-5]:
            extra.unlink()
        data += old[len(data):]
    core.write_atomic(theirs, data)
    core.log(f"slot 2: {theirs.name} updated")


if __name__ == "__main__":                                     # hook gameStart system emulator core rom
    try:
        if sys.argv[1:2] == ["hook"] and len(sys.argv) >= 7:
            event, _, emulator, _, rom = sys.argv[2:7]
            start(rom, emulator) if event == "gameStart" else stop()
        elif sys.argv[1:2] == ["connect"]:
            stop()
            import playdisc                                    # it may need the hook too
            playdisc.slot2.connect()
    except Exception as e:                                     # a DS game must start whatever happens here
        core.log(f"slot 2: {e!r}")
        with contextlib.suppress(OSError):
            if REAL.exists():
                REAL.replace(BIN)
