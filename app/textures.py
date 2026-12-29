# SPDX-License-Identifier: GPL-2.0-or-later
"""HD texture packs: works out which game a pack is for, puts it where the emulator looks, and switches it on."""
import contextlib
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

import core

SYSTEMS = {"ps2": "PlayStation 2", "gamecube": "GameCube", "wii": "Wii"}
SWITCH = {"ps2": ("pcsx2_texture_replacements", "true"), "gamecube": ("hires_textures", "1"), "wii": ("hires_textures", "1")}
ARCHIVES = (".zip", ".7z", ".rar")
SERIAL = re.compile(r"(?<![A-Z])([A-Z]{4})[-_ ]?(\d{3})\.?(\d{2})(?!\d)")
DISC6, DISC3 = re.compile(r"[A-Z0-9]{3}[EPJKWDFSIRXYZ][A-Z0-9]{2}"), re.compile(r"[A-Z0-9]{3}")
FILE = {"ps2": re.compile(r"[0-9a-f]{1,16}(-[0-9a-f]{1,16})?(-r[0-9a-f]+(x\d+)?)?-[0-9a-f]{8}(-mip\d+)?\.(png|dds)", re.I),
        "dolphin": re.compile(r"tex1_\d+x\d+.*\.(png|dds)", re.I)}
STAGING = core.DATA / "staging"
PACKS = core.DATA / "packs.json"


def emulator_folder(system):
    return core.CONFIGS / "PCSX2/textures" if system == "ps2" else core.SAVES / "dolphin-emu/Load/Textures"


def off_folder(system):
    folder = emulator_folder(system)
    return folder.with_name(folder.name + "-off")


def home_of(system, game, off=False):
    """The folder that holds one game's textures."""
    folder = (off_folder if off else emulator_folder)(system) / game
    return folder / "replacements" if system == "ps2" else folder


def remembered():
    try:
        return json.loads(PACKS.read_text())
    except (OSError, ValueError):
        return {}


def remember(key, value):
    packs = remembered()
    packs.pop(key, None)
    if value:
        packs[key] = value
    core.write_atomic(PACKS, json.dumps(packs, indent=1).encode())


# ---------------------------------------------------------------- looking inside
def contents(path):
    """[(name inside, size)] of a pack: a folder, or an archive without unpacking it."""
    path = Path(path)
    if path.is_dir():
        return [((Path(r) / f).relative_to(path).as_posix(), (Path(r) / f).stat().st_size)
                for r, _, files in os.walk(path) for f in files if not (Path(r) / f).is_symlink()]
    if path.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(path) as z:
                return [(i.filename.replace("\\", "/"), i.file_size) for i in z.infolist() if not i.is_dir()]
        except (zipfile.BadZipFile, NotImplementedError):
            raise core.Problem(f"{path.name} is damaged or still being copied.") from None
    out = seven("l", "-slt", "-ba", "-p", "--", str(path))
    found, name, size, folder = [], None, 0, False
    for line in out.splitlines() + [""]:
        key, _, value = line.partition(" = ")
        if key == "Path":
            name, size, folder = value.replace("\\", "/"), 0, False
        elif key == "Size":
            size = int(value or 0)
        elif key == "Attributes":
            folder = value.startswith("D")
        elif not line and name:
            if not folder:
                found.append((name, size))
            name = None
    return found


def seven(*args, timeout=120):
    try:
        done = subprocess.run(["7z", *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)
    except FileNotFoundError:
        raise core.Problem("This computer can't open that kind of archive. Use a .zip, or unpack it first.") from None
    except subprocess.TimeoutExpired:
        raise core.Problem("Opening the archive took too long.") from None
    if done.returncode > 1:
        core.log(f"7z {args}: {done.stderr[-400:]!r}")
        raise core.Problem("That archive couldn't be opened. It may be damaged, or have a password.")
    return done.stdout.decode(errors="replace")


def safe(name):
    parts = PurePosixPath(name).parts
    return bool(parts) and not name.startswith("/") and ".." not in parts and ":" not in parts[0]


def look(system, path, known=()):
    """What's in a pack: {"games": {id: folder inside}, "root": where its textures start, "count", "size"}, or None without textures."""
    pattern = FILE["ps2" if system == "ps2" else "dolphin"]
    textures = [(PurePosixPath(n), size) for n, size in contents(path) if safe(n) and pattern.fullmatch(PurePosixPath(n).name)
                and "dumps" not in PurePosixPath(n).parts[:-1] and "__MACOSX" not in n]
    if not textures:
        return None
    games = {}
    known6 = {k for k in known}
    known3 = {k[:3] for k in known}
    for name, _ in textures:
        folders = name.parts[:-1]
        for i, part in enumerate(folders):
            here = "/".join(folders[:i + 1])
            if system == "ps2":
                if m := SERIAL.fullmatch(part.upper().strip()):
                    if i + 1 < len(folders) and folders[i + 1].lower() == "replacements":
                        here += "/" + folders[i + 1]
                    games.setdefault(f"{m[1]}-{m[2]}{m[3]}", here)
                    break
            elif part in known6 or part in known3 or (DISC6.fullmatch(part) or DISC3.fullmatch(part)) and \
                    (i and folders[i - 1].lower() == "textures" or i == 0 and DISC6.fullmatch(part) and re.search(r"\d", part)):
                games.setdefault(part, here)
                break
    root = os.path.commonpath([str(n.parent) for n, _ in textures]) if len(textures) > 1 else str(textures[0][0].parent)
    root = "" if root == "." else root
    if not games:                                              # the pack's own name may say it
        stem = Path(path).name
        if system == "ps2" and (m := SERIAL.search(stem.upper())):
            games[f"{m[1]}-{m[2]}{m[3]}"] = root
        elif system != "ps2":
            hit = next((w for w in re.findall(r"[A-Z0-9]{6}", stem) if w in known6 or DISC6.fullmatch(w) and re.search(r"\d", w)), None)
            if hit:
                games[hit] = root
    return {"games": games, "root": root, "count": len(textures), "size": sum(s for _, s in textures)}


# ---------------------------------------------------------------- what's there
def scan(libraries):
    """(packs waiting in updates_dlc, packs the emulators have). libraries is {system: gameid.library(system)}."""
    waiting, have, packs = [], [], remembered()
    for system in SYSTEMS:
        games = libraries.get(system, [])
        names = {}
        for g in games:
            names.setdefault(g["id"], g["name"])
        folder = core.content_folder(system, "textures")
        for path in sorted(folder.iterdir(), key=lambda p: p.name.lower()) if folder.is_dir() else ():
            if path.name.startswith((".", "_")) or not (path.is_dir() or path.suffix.lower() in ARCHIVES):
                continue
            item = {"system": system, "path": str(path), "name": path.stem if path.is_file() else path.name, "problem": None, "games": {}}
            key = pack_key(path)
            if key in packs and any(has(system, g) for g in packs[key]["games"]):
                continue                                       # already added from this archive
            try:
                inside = look(system, path, names)
            except (core.Problem, OSError) as e:
                inside, item["problem"] = {}, str(e)
            if inside is None:
                item["problem"] = f"No {SYSTEMS[system]} textures in it"
            waiting.append(item | (inside or {}) | {"titles": {g: title(system, g, names) for g in (inside or {}).get("games", ())}})
        if system == "wii":
            continue                                           # GameCube and Wii share one folder: listed once, below
        both = names | {g["id"]: g["name"] for g in libraries.get("wii", [])} if system == "gamecube" else names
        for off in (False, True):
            base = (off_folder if off else emulator_folder)(system)
            for path in sorted(base.iterdir()) if base.is_dir() else ():
                if path.is_dir() and has(system, path.name, off):
                    kind = "wii" if system == "gamecube" and any(g["id"].startswith(path.name) for g in libraries.get("wii", [])) else system
                    have.append({"system": kind, "game": path.name, "title": title(system, path.name, both), "off": off})
    return waiting, have


def title(system, game, names):
    """The player's own name for a game, else what PCSX2 calls it, else its ID."""
    own = names.get(game) or next((n for i, n in names.items() if len(game) == 3 and i.startswith(game)), None)
    return own or (system == "ps2" and pcsx2_name(game)) or game


def pcsx2_name(serial, _cache={}):
    if "text" not in _cache:
        _cache["text"] = ""
        for file in ("/usr/pcsx2/bin/resources/GameIndex.yaml", "/usr/bin/pcsx2/resources/GameIndex.yaml", "/usr/share/PCSX2/resources/GameIndex.yaml"):
            with contextlib.suppress(OSError):
                _cache["text"] = Path(file).read_text(encoding="utf-8", errors="replace")
                break
    m = re.search(rf"^{re.escape(serial)}:\s*\n(?:\s+.*\n)*?\s+name(?:-en)?:\s*\"?([^\"\n]+)", _cache["text"], re.M)
    return m[1].strip() if m else None


def has(system, game, off=False):
    folder = home_of(system, game, off)
    return folder.is_dir() and any(files for _, _, files in os.walk(folder))


def pack_key(path):
    s = Path(path).stat()
    return f"{Path(path).name}|{s.st_size}"


# ---------------------------------------------------------------- adding and switching
def add(pack, games, progress=lambda percent: None):
    """Install a pack. games is {id: folder inside}. Returns a line about it."""
    core.check_idle()
    system, path = pack["system"], Path(pack["path"])
    names = ", ".join(pack.get("titles", {}).get(g, g) for g in games)
    key = pack_key(path) if path.is_file() else None
    try:
        with core.change(f"Texture pack: {names}") as this:
            if path.is_file():
                staged = unpack(path, games, progress)
            for game, inside in games.items():
                home = home_of(system, game)
                if path.is_file():
                    source = staged[game]
                else:
                    source = path / inside
                    if any(o != inside and (o + "/").startswith(inside + "/" if inside else "") for o in games.values()):
                        raise core.Problem("This pack's folders are inside each other. Unpack it differently and try again.")
                if home.exists() or home.is_symlink():
                    if has(system, game):
                        this.keep(home)                        # another pack for this game: put aside, back with undo
                    else:
                        shutil.rmtree(home)
                if path.is_file():
                    this.tree(home)
                    home.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(source, home)
                else:
                    this.move(source, home)
            option, value = SWITCH[system]
            this.conf({f"{system}.{option}": value})
    finally:
        shutil.rmtree(STAGING, ignore_errors=True)
    if key:
        remember(key, {"system": system, "games": list(games)})
    conf = core.conf_all()
    if conf.get(f"{system}.emulator") == "libretro":
        return f"Added, but {SYSTEMS[system]} is set to a libretro emulator, which won't show it"
    return f"{names}: textures are in and on"


def unpack(path, games, progress):
    """Unpack only what belongs to the games. Returns {id: folder}."""
    shutil.rmtree(STAGING, ignore_errors=True)
    STAGING.mkdir(parents=True)
    files = [(n, size) for n, size in contents(path) if safe(n) and "__MACOSX" not in n]
    belongs = lambda n: next((g for g, inside in games.items() if not inside or n.startswith(inside + "/")), None)
    wanted = [(n, size) for n, size in files if belongs(n) and "dumps" not in PurePosixPath(n).parts]
    total = sum(s for _, s in wanted)
    if total + 300_000_000 > shutil.disk_usage(STAGING).free:
        raise core.Problem(f"Not enough room: this pack needs {core.size_text(total)} unpacked.")
    folders = {g: STAGING / f"game-{i}" for i, g in enumerate(games)}
    for f in folders.values():
        f.mkdir()

    def place(name):
        game = belongs(name)
        rel = name[len(games[game]) + 1:] if games[game] else name
        dest = folders[game] / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        return dest

    if path.suffix.lower() == ".zip":
        try:
            zip_out(path, dict(wanted), total, place, progress)
            return folders
        except NotImplementedError:                            # a compression Python doesn't know
            pass
        except (zipfile.BadZipFile, EOFError, zipfile.zlib.error, RuntimeError) as e:
            core.log(f"{path}: {e!r}")
            raise core.Problem("That zip is damaged or has a password.") from None
    raw = STAGING / "all"
    seven("x", "-y", "-p", f"-o{raw}", "--", str(path), timeout=7200)
    for name, _ in wanted:
        source = raw / name
        if source.is_file() and not source.is_symlink() and source.resolve().is_relative_to(raw.resolve()):
            source.replace(place(name))
    return folders


def zip_out(path, wanted, total, place, progress):
    done, shown = 0, -1
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            if info.is_dir() or name not in wanted:
                continue
            with z.open(info) as src, place(name).open("wb") as dst:
                left = info.file_size                          # never more than the zip said, so the room check holds
                while chunk := src.read(min(1 << 20, left + 1)):
                    left -= len(chunk)
                    if left < 0:
                        raise zipfile.BadZipFile("bigger than it says")
                    dst.write(chunk)
                    done += len(chunk)
            percent = done * 100 // max(1, total)
            if percent != shown:
                shown = percent
                progress(percent)


def switch(item, on):
    """Turn one game's pack off by moving it out of the emulator's sight, or back on."""
    core.check_idle()
    system, game = item["system"], item["game"]
    a, b = off_folder(system) / game, emulator_folder(system) / game
    with core.change(f"Textures {'on' if on else 'off'}: {item['title']}") as this:
        source, dest = (a, b) if on else (b, a)
        if dest.exists() and not any(f for _, _, f in os.walk(dest)):
            shutil.rmtree(dest)                                # an empty folder PCSX2 made
        this.move(source, dest)
        if on:
            option, value = SWITCH[system]
            this.conf({f"{system}.{option}": value})


def remove(item):
    core.check_idle()
    folder = (off_folder if item["off"] else emulator_folder)(item["system"]) / item["game"]
    shutil.rmtree(folder)
    core.log(f"removed {folder}")
