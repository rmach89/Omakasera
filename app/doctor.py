# SPDX-License-Identifier: GPL-2.0-or-later
"""Why won't this game start? Looks for the usual causes. It only reads, apart from putting back an emulator choice."""
import os
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import arcade
import core
import discs
import laserdisc
import patches

BIOS = os.environ.get("OMK_BIOS_TOOL", "/usr/bin/batocera-systems")
LOGS = [core.USERDATA / "system/logs" / f"es_launch_{x}.log" for x in ("stderr", "stdout")]
ARCADE = ("mame", "fbneo", "neogeo", "naomi", "naomi2", "atomiswave", "cps1", "cps2", "cps3", "model2", "model3", "hikaru", "triforce")
WORRY = re.compile(r"\b(error|failed|cannot|can't|couldn't|unable|missing|not found|no such file|invalid|unsupported|exception)\b", re.I)


def games(system):
    """Everything in the folder that could be meant as a game, also what Batocera doesn't accept."""
    folder, good = core.systems()[system]
    out = []
    if not folder.is_dir():
        return out
    for here, files in core.walk(folder):
        if any(p.suffix.lower() in good for p in (here, *here.parents) if p != folder and p.is_relative_to(folder)):
            continue                                           # inside a folder that is a game
        used = set()
        for f in files:
            if f.lower().endswith((".cue", ".gdi")):
                used |= {n.lower() for n in parts(here / f)}
        out += [here / f for f in files if f.lower() not in used and not f.lower().endswith((".txt", ".xml", ".srm", ".sav", ".cfg", ".old", ".dat", ".png", ".jpg"))]
        out += [d for d in sorted(here.iterdir()) if d.is_dir() and d.suffix.lower() in good]
    return sorted(out, key=lambda p: p.name.lower())


def systems():
    names = core.system_titles()
    found = [s for s, (folder, _) in core.systems().items() if folder.is_dir() and any(not f.name.startswith("_") and f.name not in ("gamelist.xml", "images", "videos", "manuals")
                                                                                     for f in folder.iterdir())]
    return sorted(((s, names.get(s, s)) for s in found), key=lambda x: x[1].lower())


def last_played():
    """(system, game) of the newest start, from Batocera's own log."""
    text = "".join(f.read_text(errors="replace") for f in LOGS if f.is_file() and f.stat().st_size < 5 << 20)
    here = core.systems()
    for m in re.finditer(rf"['\"]({re.escape(str(core.ROMS))}/[^'\"\n]+)['\"]", text):
        path = Path(m[1])
        if path.exists():
            system = next((s for s, (folder, _) in here.items() if path != folder and path.is_relative_to(folder)), None)
            if system:
                return system, path
    return None


def parts(sheet):
    text = Path(sheet).read_text(errors="replace")
    if str(sheet).lower().endswith(".gdi"):
        return [a or b for a, b in re.findall(r'^[ \t]*\d+[ \t]+\d+[ \t]+\d+[ \t]+\d+[ \t]+(?:"([^"]+)"|(\S+))', text, re.M)]
    return [a or b for a, b in re.findall(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))', text, re.M | re.I)]


def damaged(path):
    """What's wrong with one file, or None."""
    ending, size = path.suffix.lower(), path.stat().st_size
    if not size:
        return None if ending in (".game", ".m3u") or size == 0 and ending not in (".iso", ".chd", ".zip", ".7z", ".bin", ".rvz") else "It's empty, so copying it didn't work."
    if ending in (".part", ".crdownload", ".download", ".tmp", ".!qb"):
        return "It's an unfinished download."
    short = "It's shorter than it should be, so it wasn't copied or downloaded completely."
    with path.open("rb") as f:
        head = f.read(0x9000)
        if ending in (".iso", ".chd", ".bin", ".rvz", ".z64", ".gba", ".nds", ".3ds") and size > 1 << 20 and not (head + f.read((1 << 20) - len(head))).strip(b"\0"):
            return "It starts with nothing but zeros, so it wasn't copied or downloaded completely."
    little = lambda at, n=4: int.from_bytes(head[at:at + n], "little")
    if ending == ".chd":
        if head[:8] != b"MComprHD":
            return "It isn't a real .chd file."
        if int.from_bytes(head[12:16], "big") == 5:
            if int.from_bytes(head[40:48], "big") >= size:
                return short
            if any(head[104:124]):
                return "It only holds the differences to another .chd, and needs that one too."
    elif ending == ".iso" and head[0x8001:0x8006] == b"CD001" and little(0x8050) * 2048 > size + (1 << 20):
        return short
    elif ending == ".rvz" and head[:3] != b"RVZ":
        return "It isn't a real .rvz file."
    elif ending == ".nds" and size < little(0x80) <= 512 << 20:
        return short
    elif ending in (".3ds", ".cci") and head[0x100:0x104] == b"NCSD":
        if little(0x104) * 0x200 > size and little(0x120 + 0) * 0x200 + little(0x124) * 0x200 > size:
            return short
        with path.open("rb") as f:
            f.seek(little(0x120) * 0x200 + 0x188)
            flags = f.read(8)
        if len(flags) == 8 and not flags[7] & 4:
            return "It's encrypted, and Azahar needs a decrypted copy."
    elif ending == ".zip":
        try:
            with zipfile.ZipFile(path) as z:
                if any(i.flag_bits & 1 for i in z.infolist()):
                    return "It has a password."
                if bad := z.testzip():
                    return f"It's damaged: {Path(bad).name} inside it can't be read."
        except zipfile.BadZipFile:
            return "It isn't a complete .zip, so it wasn't copied or downloaded completely."
        except (NotImplementedError, OSError):
            return None
    elif ending == ".7z":
        try:
            if subprocess.run(["7z", "t", "-p", str(path)], capture_output=True, stdin=subprocess.DEVNULL, timeout=900).returncode > 1:
                return "It's damaged, or has a password."
        except (OSError, subprocess.TimeoutExpired):
            return None
    return None


def bios(system):
    """[(missing or wrong, file)] from Batocera's own checker, which knows them all."""
    try:
        text = subprocess.run([BIOS, "--filter", system], capture_output=True, text=True, errors="replace", timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    block = re.search(rf"^> {re.escape(system)}$\n(.*?)(?=^> |\Z)", text, re.M | re.S)
    return re.findall(r"(MISSING|UNTESTED)\s.*?((?:bios|saves|system|roms)/\S.*)$", block[1] if block else "", re.M)


def look(system, game, ports=(), progress=lambda text: None):
    """[{"bad": sure or maybe, "name", "line", "fix": None or a function}]"""
    game, out = Path(game), []
    folder, good = core.systems()[system]

    def say(bad, name, line, fix=None):
        out.append({"bad": bad, "name": name, "line": line, "fix": fix})

    if any(isinstance(x, Path) and (x == game or game in x.parents or x.is_relative_to(game)) for p in ports if p["system"] == system
           for ops in ([p["ops"]] + [c[1] for c in p["choices"] or ()]) for op in ops for x in op[1:]):
        say(True, "It isn't set up yet", "PC games & ports on the first screen can do that.")
    progress("Checking the files...")
    if game.is_file():
        ending = game.suffix.lower()
        if time.time() - game.stat().st_mtime < 30:
            say(True, "It's still being copied", "Wait until it's done, then try again.")
        if ending not in good:
            say(True, f"Batocera doesn't take {ending or 'this file'} here", "Unpack it first." if ending in (".rar", ".7z", ".zip") else f"It takes {', '.join(sorted(good)[:9])}")
        files = [game]
        if ending in (".cue", ".gdi", ".m3u"):
            names = discs.read_playlist(game)[0] if ending == ".m3u" else parts(game)
            for n in names:
                real = game.parent / n.replace("\\", "/")
                other = None if real.is_file() else discs.find_file(game.parent, n)
                if real.is_file():
                    files.append(real)
                elif other:
                    say(True, "A file name doesn't match", f"The game asks for {n}, but the file is called {other.name}.")
                else:
                    say(True, "A file is missing", f"{n} should be in the same folder.")
            if not names:
                say(True, "It doesn't list any files", f"{game.name} is empty or damaged.")
        for file in files:
            if why := damaged(file):
                say(True, "The file isn't right" if file == game else f"{file.name} isn't right", why)
        if ending == ".zip" and system in patches.CARTS and not any(o["bad"] for o in out):
            with zipfile.ZipFile(game) as z:
                if not any(n.lower().endswith(tuple(good)) for n in z.namelist()):
                    say(True, "There's no game in the .zip", "Its contents aren't something this system can play.")
    emulator, name = core.emulator_of(system, game.name)
    known = core.emulators(system)
    if known and emulator and not any(e == emulator and (not name or c == name) for e, c in known):
        def reset():
            with core.change(f"Usual emulator: {core.nice(game.name)}") as this:
                this.conf({f"{p}.{k}": None for p in (core.game_prefix(system, game.name), system) for k in ("emulator", "core") if f"{p}.{k}" in core.conf_all()})
            return "It uses Batocera's usual emulator now"
        say(True, "Its emulator isn't in this Batocera", f"It's set to {emulator}{f', {name}' if name else ''}. Choose this to use the usual one.", reset)
    progress("Checking the BIOS files...")
    lacking = bios(system)
    wrong, gone = [f for k, f in lacking if k == "UNTESTED"], [f for k, f in lacking if k == "MISSING"]
    if gone:
        say(False, f"{len(gone)} BIOS file{'s aren' if len(gone) > 1 else ' isn'}'t there", f"Not every game needs them all: {', '.join(gone[:4])}{'...' if len(gone) > 4 else ''}")
    if wrong:
        say(False, "A BIOS file is another version", f"Batocera doesn't know this one: {', '.join(wrong[:3])}")
    if shutil.disk_usage(core.USERDATA).free < 300_000_000:
        say(True, "The drive is full", "Emulators can't start or save without some free space.")
    for name, line in laserdisc.problems(system, game) if system in ("daphne", "singe") else ():
        say(True, name, line)
    if system in arcade.SYSTEMS and game.is_file() and game.suffix.lower() in arcade.ENDS and not any(o["bad"] for o in out):
        progress("Comparing with the emulators' lists...")
        found = arcade.judge(arcade.Lists(), system, game)
        if found and found["bad"] is not None:
            say(found["bad"], found["name"], found["line"], found["fix"])
        sure = found is not None
    else:
        sure = False
    if system in ARCADE and not out and not sure:
        say(False, "Arcade games must match the emulator", "The same game exists in many versions. Try another emulator in the game's advanced options.")
    if last_played() == (system, game):
        lines = [x.strip() for x in LOGS[0].read_text(errors="replace").splitlines() if WORRY.search(x)] if LOGS[0].is_file() else []
        if lines:
            say(False, "What the emulator said last time", re.sub(r"^\S*\d{2}:\d{2}:\d{2}\S*\s*", "", lines[-1])[:160])
    return sorted(out, key=lambda o: not o["bad"])


def whole_disc(game):
    """chdman reads every byte. This takes minutes."""
    done = subprocess.run(["chdman", "verify", "-i", str(game)], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
    core.log(f"chdman verify {game}: {done.returncode} {(done.stdout + done.stderr)[-300:]}")
    if done.returncode:
        raise core.Problem("The disc is damaged. Copy or download it again.")
    return "The whole disc is fine"
