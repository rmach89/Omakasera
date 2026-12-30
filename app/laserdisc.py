# SPDX-License-Identifier: GPL-2.0-or-later
"""Laserdisc games. Hypseus only starts them when the folder, the frame file and the .zip all have the name it knows the game by."""
import re
import zipfile
from pathlib import Path

import core

GAMES = {"ace": "Space Ace", "aceeuro": "Space Ace (Europe)", "ace91": "Space Ace '91", "astron": "Astron Belt", "badlands": "Badlands", "bega": "Bega's Battle", "blazer": "Star Blazer",
         "cliff": "Cliff Hanger", "cobra": "Cobra Command", "dle21": "Dragon's Lair Enhanced", "esh": "Esh's Aurunmilla", "firefox": "Firefox", "galaxy": "Galaxy Ranger",
         "gpworld": "GP World", "gtg": "Goal to Go", "interstellar": "Interstellar Laser Fantasy", "lair": "Dragon's Lair", "laireuro": "Dragon's Lair (Europe)",
         "lair2": "Dragon's Lair II - Time Warp", "lgp": "Laser Grand Prix", "mach3": "M.A.C.H. 3", "roadblaster": "Road Blaster", "sdq": "Super Don Quix-ote", "starrider": "Star Rider",
         "tq": "Thayer's Quest", "uvt": "Us vs Them"}
NAMES = {*GAMES, *("ace_a2 ace_a ace91_euro astronp badlandp begar1 cliffalt cliffalt2 cobraab cobraconv cobram3 dle11 dle2 dle20 eshalt eshalt2 firefoxa ffr galaxyp lair_f lair_e lair_d "
                   "lair_c lair_b lair_a lair_n1 lair_x lairalt lair_ita lair_d2 lair2_319_euro lair2_319_span lair2_318 lair2_316_euro lair2_315 lair2_314 lair2_300 lair2_211 sae "
                   "sdqshort sdqshortalt superdon timetrav tq_alt tq_swear").split()}
ZIP = {"dle2": "dle21", "superdon": "sdq", "lairalt": "lair_a"}   # where the .zip has another name than the game
ALSO = {"ace_a2": "ace", "ace_a": "ace", "lair_f": "lair", "lair_b": "lair_a", "lair_c": "lair_a", "begar1": "bega", "eshalt": "esh", "eshalt2": "esh", "lair_ita": "laireuro",
        "lair_d2": "laireuro", "sdqshort": "sdq", "sdqshortalt": "sdq", "tq_alt": "tq", "tq_swear": "tq", "firefoxa": "firefox", "blazer": "astron"}


def zips(name):
    return [ZIP.get(name, name), *([ALSO[name]] if name in ALSO else [])]


def frames(path):
    """The videos a frame file names, or None when it isn't one."""
    if path.stat().st_size > 200_000:
        return None
    lines = path.read_text(errors="replace").splitlines()
    found = [m[1].strip() for line in lines[1:] if (m := re.match(r"\s*-?\d+\s+(\S.*\.m2v)\s*$", line, re.I))]
    return [lines[0].strip(), *found] if found else None


def frame_files(folder):
    return [p for p in sorted(folder.iterdir()) if p.suffix.lower() == ".txt" and p.is_file() and frames(p)]


def folders(root):
    return [d for d in sorted(root.iterdir()) if d.is_dir() and not d.name.startswith((".", "_")) and d.name.lower() not in ("roms", "images", "videos", "manuals", "media")] if root.is_dir() else []


def letters(text):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"[(\[].*?[)\]]", "", text.lower()))


def which(folder, texts):
    """The name Hypseus knows this game by, from its folder, its files or its title."""
    inside = [p.stem.lower() for p in folder.iterdir() if p.suffix.lower() == ".zip"]
    for stem in (folder.name.lower().removesuffix(".daphne"), *(p.stem.lower() for p in texts), *inside):
        if stem in NAMES:
            return stem
    title = letters(folder.name.removesuffix(".daphne")).replace("dragonslair2", "dragonslairii")
    return next((n for n, t in GAMES.items() if letters(t) == title), None)


def daphne(system, root, item):
    out = []
    for d in folders(root):
        texts = frame_files(d)
        name = which(d, texts) if texts else None
        if not name:
            continue
        stem = d.stem if d.suffix == ".daphne" and d.stem.lower() == name else name
        home, ops, why = root / f"{stem}.daphne", [], []
        if d != home:
            if home.exists():
                continue
            ops.append(("move", d, home))
            why.append(f"its folder has to be called {home.name}")
        if not (d / f"{stem}.txt").is_file() and len(texts) == 1:
            ops.append(("move", home / texts[0].name, home / f"{stem}.txt"))
            why.append("a file has the wrong name")
        for z in zips(name):
            if not (root / f"{z}.zip").exists() and not (root / z).is_dir() and (at := find_zip(root, d, z)):
                ops.append(("move", home / at.name if at.parent == d else at, root / f"{z}.zip"))
                why.append(f"{z}.zip is in the wrong place")
        if ops:
            text = ", and ".join(why[:2])
            out.append(item(system, GAMES.get(name) or d.stem, text[0].upper() + text[1:], ops))
    return out


def find_zip(root, folder, name):
    return next((p for where in (folder, root / "roms", root) if where.is_dir() for p in sorted(where.iterdir()) if p.name.lower() == f"{name}.zip"), None)


def singe(system, root, item):
    out = []
    for d in folders(root):
        scripts = [p for p in d.iterdir() if p.suffix.lower() in (".singe", ".zip")]
        texts = frame_files(d)
        pairs = [p.stem for p in scripts if p.suffix.lower() == ".singe" and (d / f"{p.stem}.txt") in texts] or [p.stem for p in scripts if (d / f"{p.stem}.txt") in texts]
        if len(pairs) == 1 and d.name != f"{pairs[0]}.daphne" and not (root / f"{pairs[0]}.daphne").exists():
            out.append(item(system, d.stem if d.suffix == ".daphne" else d.name, f"Its folder has to be called {pairs[0]}.daphne", [("move", d, root / f"{pairs[0]}.daphne")]))
    return out


def problems(system, game):
    """[(title, line)] of what's missing, for the check of one game."""
    root, name, out = core.systems()[system][0], game.stem, []
    if not game.is_dir():
        return out
    text = game / f"{name}.txt"
    if not text.is_file():
        out.append(("Its frame file is missing", f"There should be a {name}.txt in {game.name}."))
    elif found := frames(text):
        way = Path(found[0].replace("\\", "/"))
        place = way if way.is_absolute() else game / way
        if gone := [v for v in found[1:] if not (place / v).is_file()]:
            out.append(("A video is missing", f"{name}.txt asks for {gone[0]}" + (f" and {len(gone) - 1} more." if len(gone) > 1 else ".")))
    if system == "daphne":
        if name.lower() not in NAMES:
            out.append(("Its folder has the wrong name", "It has to be the name the emulator knows, like lair.daphne or ace.daphne."))
        for z in zips(name.lower()) if name.lower() in NAMES else ():
            if not (root / z).is_dir():
                if not (root / f"{z}.zip").is_file():
                    out.append((f"{z}.zip is missing", "It goes in the daphne folder itself, not in the game's folder."))
                elif not zipfile.is_zipfile(root / f"{z}.zip"):
                    out.append((f"{z}.zip is damaged", "It wasn't copied or downloaded completely."))
    elif not (game / f"{name}.singe").is_file() and not (game / f"{name}.zip").is_file():
        out.append(("Its script is missing", f"There should be a {name}.singe in {game.name}."))
    return out
