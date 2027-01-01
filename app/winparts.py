# SPDX-License-Identifier: GPL-2.0-or-later
"""Windows games: adds the parts of Windows a game uses, with Batocera's own winetricks command, and keeps a game's saves in
/userdata/saves by writing the line Batocera reads for that."""
import os
import re
import struct
from pathlib import Path

import core
import starters
import tools

TOOL = os.environ.get("OMK_WINE_TOOL", "/usr/bin/batocera-wine")
BOTTLES = core.USERDATA / "system/wine-bottles/windows"
# what winetricks calls it, what it is, and the files that tell a game uses it
PARTS = (("vcrun2005", "Visual C++ 2005", r"(msvc[rp]|mfc)80"), ("vcrun2008", "Visual C++ 2008", r"(msvc[rp]|mfc)90"), ("vcrun2010", "Visual C++ 2010", r"(msvc[rp]|mfc)100"),
         ("vcrun2012", "Visual C++ 2012", r"(msvc[rp]|mfc|vcomp)110"), ("vcrun2013", "Visual C++ 2013", r"(msvc[rp]|mfc|vcomp)120"),
         ("vcrun2022", "Visual C++ 2015 to 2022", r"(vcruntime|msvcp|mfc|vcomp|concrt)140"), ("d3dx9", "DirectX 9 parts", r"d3dx9_\d+"), ("d3dx10", "DirectX 10 parts", r"d3dx10_\d+"),
         ("d3dx11_43", "DirectX 11 parts", r"d3dx11_\d+"), ("d3dcompiler_47", "DirectX shader compiler", r"d3dcompiler_\d+"), ("xact", "DirectX sound", r"xactengine|x3daudio1|xaudio2_[0-7]"),
         ("openal", "OpenAL sound", r"openal32"), ("physx", "PhysX", r"physx(loader|core|3)"), ("vb6run", "Visual Basic 6", r"msvbvm60"), ("mfc42", "Visual C++ 6", r"mfc42"),
         ("xna40", "XNA 4", r"microsoft\.xna\.framework"), ("dotnet48", ".NET 4.8", r"mscoree"))
PLACES = ("Documents", "Documents/My Games", "My Documents", "My Documents/My Games", "Saved Games", "AppData/Local", "AppData/LocalLow", "AppData/Roaming",
          "Local Settings/Application Data", "Application Data")
NOT_SAVES = re.compile(r"^(microsoft.*|temp|my games|my (music|pictures|videos)|fontconfig|dxvk.*|nvidia.*|cache|crashdumps|d3dscache|winetricks|gstreamer.*|programs|start menu)$", re.I)


def games(system="windows"):
    here = core.systems().get(system)
    top = [p for p in here[0].iterdir() if p.is_dir() and not p.name.startswith(".")] if here and here[0].is_dir() else []
    good = lambda p: p.suffix.lower() in (".pc", ".wine")
    inside = [q for p in top if not good(p) for q in p.iterdir() if q.is_dir() and good(q)]    # also in a folder or a link to another drive
    return sorted([*filter(good, top), *inside], key=lambda p: p.name.lower())


def bottle(game):
    """The Windows that belongs to a game. A .wine game is one itself; the others get theirs at the first start."""
    if game.suffix.lower() == ".wine":
        return game if (game / "drive_c").is_dir() else None
    home = BOTTLES if core.batocera() >= 39 else core.SAVES / "windows"
    found = [p for p in home.glob("*/*") if p.name == f"{game.name}.wine" and (p / "drive_c").is_dir()]
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


# ---------------------------------------------------------------- the parts a game uses
def imports(path):
    """The names of the .dll files a program asks Windows for."""
    out = set()
    with path.open("rb") as f:
        head = f.read(64)
        if head[:2] != b"MZ" or len(head) < 64:
            return out
        f.seek(struct.unpack_from("<I", head, 60)[0])
        pe = f.read(24 + 512)
        if pe[:4] != b"PE\0\0":
            return out
        count, optional = struct.unpack_from("<H", pe, 6)[0], struct.unpack_from("<H", pe, 20)[0]
        base = 24 + (112 if pe[24:26] == b"\x0b\x02" else 96)
        tables = pe[base:24 + optional].ljust(128, b"\0")
        f.seek(struct.unpack_from("<I", head, 60)[0] + 24 + optional)
        sections = [struct.unpack_from("<4I", s, 8) for s in (f.read(40) for _ in range(min(count, 96))) if len(s) == 40]

        def at(address, size):
            for _, start, length, where in sections:
                if start <= address < start + length:
                    f.seek(where + address - start)
                    return f.read(size)
            return b""
        for entry, step, name_at in ((1, 20, 12), (13, 32, 4)):    # what it needs at once, and what it asks for later
            address = struct.unpack_from("<I", tables, entry * 8)[0]
            for i in range(300):
                row = at(address + i * step, step) if address else b""
                name = struct.unpack_from("<I", row, name_at)[0] if len(row) == step else 0
                if not name:
                    break
                out.add(at(name, 80).split(b"\0")[0].decode("ascii", "replace").lower())
    return out


def uses(game):
    """[(part, title)] that the game's programs ask for, leaving out what they bring along."""
    asked, own, looked = set(), set(), 0
    for folder, files in core.walk(game, 6, links=False):
        if any(p.lower() in ("windows", "windowsapps") for p in folder.relative_to(game).parts):
            continue
        for f in files:
            low = f.lower()
            if low.endswith(".dll"):
                own.add(low)
            if low.endswith((".exe", ".dll")) and not starters.NOT_GAMES.match(Path(low).stem) and looked < 400:
                looked += 1
                try:
                    asked |= imports(folder / f)
                    if "mscoree.dll" in asked and low.endswith(".exe") and (folder / f).stat().st_size < 64 << 20 and b"Microsoft.Xna.Framework" in (folder / f).read_bytes():
                        asked.add("microsoft.xna.framework.dll")
                except (OSError, struct.error):
                    continue
    asked -= own
    return [(part, title) for part, title, names in PARTS if any(re.match(names, a) for a in asked)]


def added(game):
    """What winetricks wrote down about this game's Windows."""
    place = bottle(game)
    file = place / "winetricks.log" if place else None
    return set(file.read_text(errors="replace").split()) if file and file.is_file() else set()


def add(game, part, title, say, stop):
    core.check_idle()
    place = bottle(game)
    if not place:
        raise core.Problem("Start the game once first, so Batocera makes its Windows. Then try again.")
    # Batocera looks up which Wine to use by the folder's name, so for a game with its own choice that name gets the same for a moment
    now, mine, its = core.conf_all(), core.game_prefix("windows", game.name), core.game_prefix("windows", place.name)
    lent = {f"{its}.{k}": now[f"{mine}.{k}"] for k in ("wine-runner", "core") if f"{mine}.{k}" in now and f"{its}.{k}" not in now} if place != game else {}
    say(f"Adding {title}. This can take several minutes...")
    try:
        if lent:
            core.conf_edit(lent)
        code, said = tools.run([TOOL, "windows", "tricks", place, part], lambda n: say(f"Adding {title}... {n}%"), stop, {"W_OPT_UNATTENDED": "1", "DISPLAY": os.environ.get("DISPLAY", ":0")})
    finally:
        if lent:
            core.conf_edit(dict.fromkeys(lent))
    if stop.is_set():
        raise core.Problem("Stopped.")
    if part not in added(game):
        raise core.Problem("It couldn't be downloaded. Check the internet connection, then try again." if re.search(r"resolve|unable to connect|download|curl|wget|aria2", said, re.I) else
                           "It couldn't be added. Its own installer may not work with the Wine this game uses.")
    return f"{title} is in this game's Windows now. Start the game to see if it helps."


# ---------------------------------------------------------------- saves
def save_folders(game):
    """[(place in the game's Windows, size)] of folders that could hold its saves, the likeliest first."""
    place, out = bottle(game), []
    if not place:
        return out
    users = place / "drive_c/users"
    for user in sorted(users.iterdir()) if users.is_dir() else ():
        spots = [user / p for p in (("Documents", "Public Documents") if user.name.lower() == "public" else PLACES)]
        for spot in spots:
            if not spot.is_dir() or spot.is_symlink():
                continue
            for d in sorted(spot.iterdir()):
                if d.is_dir() and not d.is_symlink() and not NOT_SAVES.match(d.name):
                    files = [f for f in d.rglob("*") if f.is_file()]
                    if files:
                        out.append((str(d.relative_to(place)), sum(f.stat().st_size for f in files), max(f.stat().st_mtime for f in files)))
    title = starters.clean(game.stem).lower().split()
    return [(p, s) for p, s, _ in sorted(out, key=lambda x: (not any(len(w) > 3 and w in Path(x[0]).name.lower() for w in title), x[1] > 1 << 30, -x[2]))]


def settings(game):
    return next((p for p in sorted(game.iterdir()) if p.name == "autorun.cmd"), None)


def can_keep():
    """Batocera 42 and newer can keep a game's saves apart from its Windows."""
    try:
        return b"SAVEDIR" in Path(TOOL).read_bytes()
    except OSError:
        return core.batocera() >= 42


def kept(game):
    """The save folder that's already set."""
    file = settings(game)
    m = re.search(r"^SAVEDIR=(.+?)\r?$", file.read_text(errors="replace"), re.M) if file else None
    return m[1] if m else None


def keep_saves(game, folder):
    core.check_idle()
    file = settings(game)
    if not file:
        raise core.Problem("Set up the game under PC games & ports first.")
    data = file.read_bytes()
    end = b"\r\n" if b"\r\n" in data else b"\n"
    lines = [x for x in data.split(end) if not x.startswith(b"SAVEDIR=")]
    while lines and not lines[-1]:
        lines.pop()
    with core.change(f"Saves: {game.stem}") as this:
        this.write(file, end.join([*lines, b"SAVEDIR=" + os.fsencode(folder), b""]))
    return "From the next start, its saves are in saves/windows"
