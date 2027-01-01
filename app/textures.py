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
import gameid

SYSTEMS = {"ps2": "PlayStation 2", "gamecube": "GameCube", "wii": "Wii", "n64": "Nintendo 64", "nes": "NES", "psp": "PSP", "3ds": "Nintendo 3DS",
           "psx": "PlayStation"}
SWITCH = {"ps2": ("pcsx2_texture_replacements", "true"), "gamecube": ("hires_textures", "1"), "wii": ("hires_textures", "1"),
          "3ds": ("azahar_custom_textures", "1-normal"), "psx": ("duckstation_custom_textures", "normal"), "nes": ("mesen_hdpacks", "enabled")}
ARCHIVES = (".zip", ".7z", ".rar", ".hdn")
CACHED = "_HIRESTEXTURES.htc"                                  # a whole N64 pack in one file: "SUPER MARIO 64_HIRESTEXTURES.htc"
MUPEN = core.CONFIGS / "mupen64plus/mupen64plus.cfg"
LIBRARY = {}                                                   # the games found last time: {system: gameid.library(system)}
SERIAL = re.compile(r"(?<![A-Z])([A-Z]{4})[-_ ]?(\d{3})\.?(\d{2})(?!\d)")
DISC6, DISC3 = re.compile(r"[A-Z0-9]{3}[EPJKWDFSIRXYZ][A-Z0-9]{2}"), re.compile(r"[A-Z0-9]{3}")
FILE = {"ps2": re.compile(r"[0-9a-f]{1,16}(-[0-9a-f]{1,16})?(-r[0-9a-f]+(x\d+)?)?-[0-9a-f]{8}(-mip\d+)?\.(png|dds)", re.I),
        "dolphin": re.compile(r"tex1_\d+x\d+.*\.(png|dds)", re.I),
        "n64": re.compile(r"(.+)#[0-9a-f]{8}#[0-9a-f]#[0-9a-f](#[0-9a-f]{8})?_\w+\.(png|bmp|jpg|jpeg|dds)|(.+)_HIRESTEXTURES\.htc", re.I),
        "nes": re.compile(r"hires\.txt|.+\.(png|ogg)", re.I), "psp": re.compile(r"textures\.(ini|zip)|.+\.(png|dds|zim|ktx2)", re.I),
        "3ds": re.compile(r"tex1_\d+x\d+.*\.(png|dds)|pack\.json|.+\.(png|dds)", re.I), "psx": re.compile(r"vram-write-[0-9a-f]+\.(png|jpg|webp)", re.I)}
STAGING = core.DATA / "staging"
PACKS = core.DATA / "packs.json"


def in_retroarch():
    return core.emulator_of("n64")[0] == "libretro"


def n64_folder(name):
    """Where the N64 emulator that's in use reads hires_texture (loose pictures) or cache (.htc files)."""
    if in_retroarch():
        return core.USERDATA / "bios/Mupen64plus" / name
    with contextlib.suppress(OSError):                         # the player, or the emulator itself, may have written it down
        key = "txPath" if name == "hires_texture" else "txCachePath"
        if m := re.search(rf'^{key}\s*=\s*"?(/[^"\n]+)', MUPEN.read_text(errors="replace"), re.M):
            return Path(m[1].strip())
    return core.USERDATA / "system" / (".local/share/mupen64plus/hires_texture" if name == "hires_texture" else ".cache/mupen64plus/cache")


def emulator_folder(system, game=""):
    if system == "n64":
        return n64_folder("cache" if game.endswith(CACHED) else "hires_texture")
    return {"ps2": core.CONFIGS / "PCSX2/textures", "nes": core.USERDATA / "bios/HdPacks", "psp": core.CONFIGS / "ppsspp/PSP/TEXTURES",
            "3ds": core.SAVES / "3ds" / ("citra-emu" if core.citra() else "azahar-emu") / "load/textures",
            "psx": core.CONFIGS / "duckstation/textures"}.get(system, core.SAVES / "dolphin-emu/Load/Textures")


def off_folder(system, game=""):
    folder = emulator_folder(system, game)
    return folder.with_name(folder.name + "-off")


def home_of(system, game, off=False):
    """The folder, or for an N64 .htc the file, that holds one game's textures."""
    folder = (off_folder if off else emulator_folder)(system, game) / game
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
    if path.is_file() and path.suffix.lower() not in ARCHIVES:
        return [(path.name, path.stat().st_size)]
    if path.is_dir():
        return [(f.relative_to(path).as_posix(), f.stat().st_size) for f in core.everything(path) if not f.is_symlink()]
    if path.suffix.lower() in (".zip", ".hdn"):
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
        done = core.seven(*args, timeout=timeout)
    except FileNotFoundError:
        raise core.Problem("This computer can't open that kind of archive. Unpack it first.") from None
    except subprocess.TimeoutExpired:
        raise core.Problem("Opening the archive took too long.") from None
    if done.returncode > 1:
        core.log(f"7z {args}: {done.stderr[-400:]!r}")
        raise core.Problem("That archive couldn't be opened. It may be damaged, or have a password.")
    return done.stdout.decode(errors="replace")


def read_inside(path, name):
    """A small text file out of a pack."""
    path = Path(path)
    try:
        if path.is_dir():
            return (path / name).read_text(errors="replace")
        if path.suffix.lower() in (".zip", ".hdn"):
            with zipfile.ZipFile(path) as z:
                real = next((i for i in z.infolist() if i.filename.replace("\\", "/") == name), None)
                return z.read(real).decode(errors="replace") if real and real.file_size < 16 << 20 else ""
        return seven("x", "-so", "-p", "--", str(path), name)
    except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError):
        return ""


def safe(name):
    parts = PurePosixPath(name).parts
    return bool(parts) and not name.startswith("/") and ".." not in parts and ":" not in parts[0]


def look(system, path, known=()):
    """What's in a pack: {"games": {id: folder inside}, "root": where its textures start, "count", "size"}, or None without textures."""
    if system in FINDERS:
        return FINDERS[system](path, [(n, size) for n, size in contents(path) if safe(n) and "__MACOSX" not in n and "dumps" not in PurePosixPath(n).parts[:-1]])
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


def deepest(names):
    """The folder all these files are in."""
    root = os.path.commonpath([str(PurePosixPath(n).parent) for n in names])
    return "" if root == "." else root


def summary(files, games, root):
    return {"games": games, "root": root, "count": len(files), "size": sum(s for _, s in files)}


def look_n64(path, files):
    """Every texture starts with the name inside its cartridge: SUPER MARIO 64#0A1B2C3D#0#2_all.png."""
    by, good = {}, []
    for n, size in files:
        if m := FILE["n64"].fullmatch(PurePosixPath(n).name):
            by.setdefault((m[1] or m[4], bool(m[4])), []).append(n)
            good.append((n, size))
    if not good:
        if any(n.lower().endswith(".hts") for n, _ in files):
            raise core.Problem("This pack is an .hts file, which Batocera's N64 emulators don't load. Look for its .htc or .png version")
        return None
    games = {(name.replace(":", "-") + CACHED if whole else name.replace(":", "-")): names[0] if whole else deepest(names) for (name, whole), names in by.items()}
    return summary(good, games, deepest([n for n, _ in good]))


def look_nes(path, files):
    """An HD pack has a hires.txt that names the ROMs it's for, by SHA-1."""
    lists = [n for n, _ in files if PurePosixPath(n).name.lower() == "hires.txt"]
    if not lists:
        return None
    games, roms = {}, LIBRARY.get("nes", [])
    for n in lists:
        root = "" if (at := str(PurePosixPath(n).parent)) == "." else at
        wanted = set(re.findall(r"[0-9a-f]{40}", " ".join(re.findall(r"<supportedrom>(.*)", read_inside(path, n), re.I)).lower()))
        names = {PurePosixPath(root).name.lower(), Path(path).stem.lower()}
        hit = next((g for g in roms if g["id"].lower() in names), None)
        for g in roms if wanted and not hit else ():
            with contextlib.suppress(OSError, zipfile.BadZipFile):
                if gameid.nes_hashes(g["path"]) & wanted:
                    hit = g
                    break
        if hit:
            games[hit["id"]] = root
    return summary(files, games, deepest(lists))


def look_psp(path, files):
    """textures.ini says which game IDs it's for, or the folder does."""
    lists = [n for n, _ in files if PurePosixPath(n).name.lower() in ("textures.ini", "textures.zip")]
    good = [(n, s) for n, s in files if FILE["psp"].fullmatch(PurePosixPath(n).name)]
    if not good:
        return None
    games, code = {}, re.compile(r"([A-Z]{4})-?(\d{5})")
    for n in lists or [n for n, _ in good]:
        folder = PurePosixPath(n).parent
        for i, part in enumerate(folder.parts):
            if m := code.fullmatch(part.upper()):
                games.setdefault(m[1] + m[2], "/".join(folder.parts[:i + 1]))
                break
    root = deepest(lists or [n for n, _ in good])
    if not games and len(lists) == 1:
        section = re.search(r"^\[games\]\s*$(.*?)(?=^\[|\Z)", read_inside(path, lists[0]), re.M | re.S | re.I)
        ids = [a + b for a, b in re.findall(r"^\s*([A-Z]{4})-?(\d{5})\s*=", section[1] if section else "", re.M)]
        own = {g["id"] for g in LIBRARY.get("psp", [])}
        hit = next((i for i in ids if i in own), ids[0] if ids else None)
        if hit:
            games[hit] = root
    if not games and (m := code.search(Path(path).name.upper())):
        games[m[1] + m[2]] = root
    return summary(good, games, root)


def by_folder(system, code, tidy, problem=None):
    def find(path, files):
        good = [(n, s) for n, s in files if FILE[system].fullmatch(PurePosixPath(n).name)]
        if not good:
            if problem and any(n.lower().endswith((".png", ".dds")) for n, _ in files):
                raise core.Problem(problem)
            return None
        games = {}
        for n, _ in good:
            folder = PurePosixPath(n).parent.parts
            at = next((i for i, part in enumerate(folder) if code.fullmatch(part.upper().strip())), None)
            if at is not None:
                games.setdefault(tidy(code.fullmatch(folder[at].upper().strip())), "/".join(folder[:at + 1]))
        root = deepest([n for n, _ in good])
        if not games and (m := code.search(Path(path).name.upper())):
            games[tidy(m)] = root
        return summary(good, games, root)
    return find


FINDERS = {"n64": look_n64, "nes": look_nes, "psp": look_psp, "3ds": by_folder("3ds", re.compile(r"0004[0-9A-F]{12}"), lambda m: m[0]),
           "psx": by_folder("psx", SERIAL, lambda m: f"{m[1]}-{m[2]}{m[3]}",
                            "This pack is for another PS1 emulator. The DuckStation in Batocera only takes vram-write textures")}


# ---------------------------------------------------------------- what's there
def libraries():
    """The games of each system that has a pack. Reading every game takes a while, so the others are left out."""
    found = {}
    for system in SYSTEMS:
        folder = core.content_folder(system, "textures")
        there = [folder, emulator_folder(system), off_folder(system)] + ([n64_folder("cache")] if system == "n64" else [])
        if system in ("ps2", "gamecube", "wii") or any(f.is_dir() and any(f.iterdir()) for f in there):
            found[system] = gameid.library(system)
    return found


def scan(libraries):
    """(packs waiting in updates_dlc, packs the emulators have). libraries is {system: gameid.library(system)}."""
    waiting, have, packs = [], [], remembered()
    LIBRARY.clear()
    LIBRARY.update(libraries)
    for system in SYSTEMS:
        games = libraries.get(system, [])
        names = {}
        for g in games:
            names.setdefault(g["id"], g["name"])
        folder = core.content_folder(system, "textures")
        for path in sorted(folder.iterdir(), key=lambda p: p.name.lower()) if folder.is_dir() else ():
            if path.name.startswith((".", "_")) or not (path.is_dir() or path.suffix.lower() in (*ARCHIVES, *((".htc", ".hts") if system == "n64" else ()))):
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
        for off, kind in [(o, k) for k in ("", *((CACHED,) if system == "n64" else ())) for o in (False, True)]:
            base = (off_folder if off else emulator_folder)(system, kind)
            for path in sorted(base.iterdir()) if base.is_dir() else ():
                if (path.name.endswith(CACHED) if kind else path.is_dir()) and has(system, path.name, off):
                    kind = "wii" if system == "gamecube" and any(g["id"].startswith(path.name) for g in libraries.get("wii", [])) else system
                    have.append({"system": kind, "game": path.name, "title": title(system, path.name, both), "off": off})
    return waiting, have


def title(system, game, names):
    """The player's own name for a game, else what PCSX2 calls it, else its ID."""
    game = game.removesuffix(CACHED)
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
    return folder.is_file() or folder.is_dir() and any(True for _ in core.everything(folder))


def pack_key(path):
    s = Path(path).stat()
    return f"{Path(path).name}|{s.st_size}"


# ---------------------------------------------------------------- adding and switching
def add(pack, games, progress=lambda percent: None):
    """Install a pack. games is {id: folder inside}. Returns a line about it."""
    core.check_idle()
    system, path = pack["system"], Path(pack["path"])
    archive = path.is_file() and path.suffix.lower() in ARCHIVES
    if system == "n64" and len(games) == 1:                    # picked by hand: it still has to be named after the cartridge
        (game, inside), = games.items()
        if inside.endswith(".htc") and not game.endswith(CACHED):
            games = {game + CACHED: inside}
    names = ", ".join(pack.get("titles", {}).get(g, g) for g in games)
    key = pack_key(path) if path.is_file() else None
    stays = path.is_symlink() or core.drive(path) != core.drive(emulator_folder(system))    # on another drive: linked to, not moved
    try:
        with core.change(f"Texture pack: {names}") as this:
            if archive:
                staged = unpack(path, games, progress)
            for game, inside in games.items():
                home = home_of(system, game)
                if archive:
                    source = staged[game]
                    if game.endswith(CACHED):
                        source /= PurePosixPath(inside).name
                elif path.is_file():
                    source = path
                else:
                    source = path / inside
                    if any(o != inside and (o + "/").startswith(inside + "/" if inside else "") for o in games.values()):
                        raise core.Problem("This pack's folders are inside each other. Unpack it differently and try again.")
                if home.exists() or home.is_symlink():
                    if has(system, game):
                        this.keep(home)                        # another pack for this game: put aside, back with undo
                    else:
                        core.delete(home)
                if archive:
                    this.tree(home)
                    home.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(source, home)
                elif path.is_symlink() and not source.is_symlink():
                    this.link(source, home)                    # what a link leads to stays where it is
                else:
                    this.put(source, home)
            turn_on(this, system, games)
    finally:
        shutil.rmtree(STAGING, ignore_errors=True)
    if key or stays and path.exists():
        remember(key or pack_key(path), {"system": system, "games": list(games)})
    needs = {"ps2": "pcsx2", "gamecube": "dolphin", "wii": "dolphin", "psp": "ppsspp", "3ds": "citra" if core.citra() else "azahar", "psx": "duckstation"}.get(system)
    if needs and (now := core.emulator_of(system)[0]) and not now.startswith(needs) and (now == "libretro" or system == "psx"):
        if system == "psx":
            return "Added. It needs DuckStation: choose it in the game's advanced options. It has its own memory cards"
        return f"Added, but {SYSTEMS[system]} is set to a libretro emulator, which won't show it"
    return f"{names}: textures are in and on"


def turn_on(this, system, games):
    """The settings that make the emulator use packs. N64 and NES games also need an emulator that can, for that game only."""
    if system in SWITCH:
        option, value = SWITCH[system]
        if system == "3ds" and core.citra():
            option = "citra_custom_textures"
        this.conf({f"{system}.{option}": value})
    if system not in ("n64", "nes"):
        return
    files = [Path(g["path"]).name for g in LIBRARY.get(system, []) if any(g["id"] == game.removesuffix(CACHED) for game in games)]
    for file in files:
        prefix = core.game_prefix(system, file)
        if system == "nes":
            this.conf({f"{prefix}.emulator": "libretro", f"{prefix}.core": "mesen"})
        elif in_retroarch():
            this.conf({f"{prefix}.emulator": "libretro", f"{prefix}.core": "mupen64plus-next", f"{prefix}.mupen64plus-rdpPlugin": "gliden64"})
        else:                                                  # the same emulator and saves, with the graphics plugin that shows packs
            this.conf({f"{prefix}.emulator": "mupen64plus", f"{prefix}.core": "gliden64", f"{prefix}.mupen64plus_LoadHiResTextures": "True"})
    if system == "n64" and not in_retroarch():                 # Batocera 42 and 43 don't pass their own option on to GLideN64
        wanted = {"txHiresEnable": "True"}
        loose = [emulator_folder("n64") / g for g in games if not g.endswith(CACHED)]
        if any(re.search(r"_(all|\w*ciByRGBA)\.\w+$", f, re.I) for d in loose for _, _, fs in os.walk(d) for f in fs):
            wanted["txHiresFullAlphaChannel"] = "True"         # what packs newer than the Rice plugin's are made for
        old = ini_set(MUPEN, "Video-GLideN64", wanted, dry=True)
        if old != wanted:
            this.note(do="ini", value={"path": str(MUPEN), "section": "Video-GLideN64", "old": old})
            ini_set(MUPEN, "Video-GLideN64", wanted)


def ini_set(path, section, values, dry=False):
    """Set keys in one section of a settings file, leaving every other line as it is. None takes a key out. Returns the old values."""
    path = Path(path)
    lines = path.read_text(errors="surrogateescape").splitlines() if path.exists() else []
    start = next((i for i, line in enumerate(lines) if line.strip().lower() == f"[{section}]".lower()), None)
    if start is None:
        if not dry and any(v is not None for v in values.values()):
            lines += ["", f"[{section}]"] if lines else [f"[{section}]"]
        start = len(lines) - 1
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("[")), len(lines))
    old = {}
    for key, value in values.items():
        at = next((i for i in range(start + 1, end) if lines[i].partition("=")[0].strip() == key), None)
        old[key] = lines[at].partition("=")[2].strip() if at is not None else None
        if at is not None and value is not None:
            lines[at] = f"{key} = {value}"
        elif at is not None:
            del lines[at]
            end -= 1
        elif value is not None:
            lines.insert(start + 1, f"{key} = {value}")
            end += 1
    if not dry:
        core.write_atomic(path, ("\n".join(lines) + "\n").encode(errors="surrogateescape"))
    return old


core.UNDOERS["ini"] = lambda v: ini_set(v["path"], v["section"], v["old"])


def unpack(path, games, progress):
    """Unpack only what belongs to the games. Returns {id: folder}."""
    shutil.rmtree(STAGING, ignore_errors=True)
    STAGING.mkdir(parents=True)
    files = [(n, size) for n, size in contents(path) if safe(n) and "__MACOSX" not in n]
    belongs = lambda n: next((g for g, inside in games.items() if not inside or n == inside or n.startswith(inside + "/")), None)
    wanted = [(n, size) for n, size in files if belongs(n) and "dumps" not in PurePosixPath(n).parts]
    total = sum(s for _, s in wanted)
    if total + 300_000_000 > shutil.disk_usage(STAGING).free:
        raise core.Problem(f"Not enough room: this pack needs {core.size_text(total)} unpacked.")
    folders = {g: STAGING / f"game-{i}" for i, g in enumerate(games)}
    for f in folders.values():
        f.mkdir()

    def place(name):
        game = belongs(name)
        rel = PurePosixPath(name).name if name == games[game] else name[len(games[game]) + 1:] if games[game] else name
        dest = folders[game] / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        return dest

    if path.suffix.lower() in (".zip", ".hdn"):
        try:
            zip_out(path, dict(wanted), total, place, progress)
            return folders
        except NotImplementedError:                            # a compression Python doesn't know
            pass
        except (zipfile.BadZipFile, EOFError, zipfile.zlib.error, RuntimeError) as e:
            if "(missing)" not in str(e):                      # or one that Batocera's Python comes without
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
    a, b = off_folder(system, game) / game, emulator_folder(system, game) / game
    with core.change(f"Textures {'on' if on else 'off'}: {item['title']}") as this:
        source, dest = (a, b) if on else (b, a)
        if dest.exists() and not any(f for _, _, f in os.walk(dest)):
            core.delete(dest)                                  # an empty folder PCSX2 made
        this.move(source, dest)
        if on:
            turn_on(this, system, [game])


def remove(item):
    core.check_idle()
    folder = (off_folder if item["off"] else emulator_folder)(item["system"], item["game"]) / item["game"]
    core.delete(folder)
    core.log(f"removed {folder}")
