# SPDX-License-Identifier: GPL-2.0-or-later
"""PC games and ports: finds games that were copied in but don't show up or start, because Batocera wants a launch file,
another folder name or lowercase files. The rules are the ones in each system's _info.txt and in Batocera's launchers."""
import fnmatch
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import core
import laserdisc

TOOLBOX = Path(os.environ.get("OMK_TOOLBOX", "/usr/share/file-manager/actions/toolbox"))   # what the right-click menu runs
PSN = core.CONFIGS / "rpcs3/dev_hdd0/game"
VITA = core.SAVES / "psvita/ux0/app"
SCUMMVM = os.environ.get("OMK_SCUMMVM", "/usr/bin/scummvm")
SEEN = core.DATA / "scummvm-seen-2.json"


def rule(systems, title, inside, *, take=(), place=None, text="", word="", lower=False):
    """systems: its name, newest first. title: the launch file. inside: what the game's folder has in it.
    take: only these go to the top of the system's folder. place: "" everything goes there, "=Name" the folder gets that
    name there, None it stays where it is, with the launch file inside. word: what tells this launch file from the others."""
    return {"systems": systems.split(), "title": title, "inside": inside, "take": take, "place": place, "text": text, "word": word, "lower": lower}


RULES = (
    rule("quake", "Quake.quake", ("id1/pak0.pak",), take=("id1",), lower=True),
    rule("quake", "Quake Mission Pack 1 - Scourge of Armagon.quake", ("hipnotic/pak0.pak",), take=("hipnotic",), word="scourge", lower=True),
    rule("quake", "Quake Mission Pack 2 - Dissolution of Eternity.quake", ("rogue/pak0.pak",), take=("rogue",), word="dissolution", lower=True),
    rule("quake2", "Quake II.quake2", ("baseq2/pak0.pak",), take=("baseq2",), lower=True),
    rule("quake2", "Quake II - The Reckoning.quake2", ("xatrix/pak0.pak",), take=("xatrix",), word="reckoning", lower=True),
    rule("quake2", "Quake II - Ground Zero.quake2", ("rogue/pak0.pak",), take=("rogue",), word="zero", lower=True),
    rule("quake2", "Quake II - Zaero.quake2", ("zaero/pak0.pak",), take=("zaero",), word="zaero", lower=True),
    rule("quake3", "Quake III Arena.quake3", ("baseq3/pak0.pk3",), take=("baseq3",), text="+set fs_game baseq3\n", lower=True),
    rule("quake3", "Quake III Team Arena.quake3", ("missionpack/pak0.pk3",), take=("missionpack",), text="+set fs_game missionpack\n", word="team", lower=True),
    rule("doom3", "Doom 3.d3", ("base/pak000.pk4",), take=("base",), text="base/pak000.pk4\n", lower=True),
    rule("doom3", "Doom 3 - Resurrection of Evil.d3", ("d3xp/pak000.pk4",), take=("d3xp",), text="d3xp/pak000.pk4\n", word="resurrection", lower=True),
    rule("iortcw", "Return to Castle Wolfenstein.rtcw", ("main/pak0.pk3",), take=("main",), lower=True),
    rule("etlegacy", "Wolfenstein - Enemy Territory.etl", ("etmain/pak0.pk3",), take=("etmain",), lower=True),
    rule("openjazz", "Jazz Jackrabbit.game", ("panel.000",), place=""),
    rule("jazz2", "Jazz Jackrabbit 2.game", ("anims.j2a",), place=""),
    rule("corsixth", "Theme Hospital.game", ("anims", "data", "intro", "levels", "qdata"), take=("ANIMS", "DATA", "INTRO", "LEVELS", "QDATA")),
    rule("fallout1-ce", "Fallout.f1ce", ("master.dat", "critter.dat"), take=("MASTER.DAT", "CRITTER.DAT", "DATA"), place=""),
    rule("fallout2-ce", "Fallout 2.f2ce", ("master.dat", "critter.dat"), place=""),
    rule("sonic3-air", "Sonic 3 - Angel Island Revisited.s3air", ("sonic_knuckles_wsonic3.bin",), take=("Sonic_Knuckles_wSonic3.bin",)),
    rule("sonic-mania", "Sonic Mania.sman", ("data.rsdk",), take=("Data.rsdk",)),
    rule("rott", "Rise of the Triad.rott", ("darkwar.wad",), place=""),
    rule("theforceengine", "Star Wars - Dark Forces.tfe", ("dark.gob",), place="=Star Wars - Dark Forces"),
    rule("catacomb", "Catacomb Abyss.game", ("abyss/*.exe",), take=("Abyss",), word="abyss"),
    rule("catacomb", "Catacomb Armageddon.game", ("armageddon/*.exe",), take=("Armageddon",), word="armageddon"),
    rule("catacomb", "Catacomb Apocalypse.game", ("apocalypse/*.exe",), take=("Apocalypse",), word="apocalypse"),
    rule("catacomb", "Catacomb 3-D - The Descent.game", ("cat3d/*.exe",), take=("Cat3D",), word="descent"),
    rule("mohaa", "Medal of Honor - Allied Assault.mohaa", ("main/pak0.pk3",)),
    rule("mohaa", "Medal of Honor - Allied Assault - Spearhead.mohaa", ("main/pak0.pk3", "mainta/*.pk3"), word="spear"),
    rule("mohaa", "Medal of Honor - Allied Assault - Breakthrough.mohaa", ("main/pak0.pk3", "maintt/*.pk3"), word="break"),
    rule("bstone", "Blake Stone - Aliens Of Gold.bstone", ("audiohed.bs6",)),
    rule("bstone", "Blake Stone - Aliens Of Gold (Shareware).bstone", ("audiohed.bs1",)),
    rule("bstone", "Blake Stone - Planet Strike.bstone", ("audiohed.vsi",)),
    rule("jkdf2", "Jedi Knight - Dark Forces 2.jedi", ("episode/jk1.gob",)),
    rule("jkdf2", "Mysteries of the Sith.jedi", ("episode/jkm.goo",)),
    rule("jknight", "Star Wars Jedi Knight II - Jedi Outcast.jedi", ("base/assets0.pk3", "base/assets5.pk3")),
    rule("jknight", "Star Wars Jedi Knight - Jedi Academy.jedi", ("base/assets0.pk3", "base/assets3.pk3")),
    rule("dxx-rebirth", "Descent.d1x", ("descent.hog", "descent.pig")),
    rule("dxx-rebirth", "Descent 2.d2x", ("descent2.hog",)),
) + tuple(rule("cgenius", f"{name}.cgenius", (f"*.ck{n}",), place="games/") for n, name in (
    (1, "Commander Keen 1 - Marooned on Mars"), (2, "Commander Keen 2 - The Earth Explodes"), (3, "Commander Keen 3 - Keen Must Die!"),
    (4, "Commander Keen 4 - Secret of the Oracle"), (5, "Commander Keen 5 - The Armageddon Machine"), (6, "Commander Keen 6 - Aliens Ate My Babysitter!")))

# {"file": ((launch file, lines), ...)} for the Build engine. {x} is where a file was found, and a game needs every one it names.
DUKE, WW2 = "FILE  = {DUKE3D.GRP}\n", "FILE  = {WW2GI.GRP}\n"
BUILD = {
    "eduke32": (("Duke_Nukem_3D", DUKE), ("Duke_Nukem_3D_-_Duke_It_Out_in_D.C.", DUKE + "FILE+ = {DUKEDC.GRP}\n"),
                ("Duke_Nukem_3D_-_Duke_Caribbean_-_Life's_a_Beach", DUKE + "FILE+ = {VACATION.GRP}\n"),
                ("Duke_Nukem_3D_-_Nuclear_Winter", DUKE + "FILE+ = {NWINTER.GRP}\n"), ("NAM", "FILE = {NAM.GRP}\nCON  = {NAM.CON}\n"),
                ("World_War_II_GI", WW2), ("World_War_II_GI_-_Platoon_Leader", WW2 + "FILE+ = {PLATOONL.DAT}\nCON   = {PLATOONL.DEF}\n")),
}
BUILD["raze"] = BUILD["eduke32"][:6] + (
    ("Blood", "FILE = {BLOOD.RFF}\n"), ("Exhumed", "FILE = {STUFF.DAT}\n"), ("Redneck_Rampage", "FILE = {REDNECK.GRP}\n"),
    ("Shadow_Warrior", "FILE  = {SW.GRP}\n"), ("Shadow_Warrior_-_Twin_Dragon", "FILE  = {SW.GRP}\nFILE+ = {TD.GRP}\n"),
    ("Shadow_Warrior_-_Wanton_Destruction", "FILE  = {SW.GRP}\nFILE+ = {WD.GRP}\n"))

LINDBERGH = {                                                  # the program: names the wheel, gun and artwork lists know
    "apachem.elf": ("2spicy",), "vsg": ("ghostsev",), "gsevo": ("ghostsev",), "chopperm.elf": ("hdkotr",), "hummer_master.elf": ("hummerxt",),
    "lgj_final": ("letsgoju",), "lgjsp_app": ("letsgojusp",), "jennifer": ("outr2sdx",), "dsr": ("rtuned",), "rambom.elf": ("rambo",),
    "drive.elf": ("segartv",), "hodexri.elf": ("hotdex",), "vt3": ("vtennis3",), "vt3_lindbergh": ("vtennis3",),
    "id4.elf": ("initiad4", "initiad4ex"), "id5.elf": ("initiad5", "initiad5ex"), "hod4m.elf": ("hotd4", "hotd4sp"),
    "vf5": ("vf5", "vf5c", "vf5r", "vf5fs"), "abc": ("abclimax", "abclisdx")}

NOT_GAMES = re.compile(r"^(setup.*|install.*|uninst.*|unins\d*|config.*|cfg.*|setsound|sndset.*|sound|dos4gw|dos32a|cwsdpmi|readme.*|help|order|catalog|register|"
                       r"vc_?redist.*|dxsetup|dxwebsetup|dotnet.*|oalinst|.*crash.*|.*redist.*|notification_helper|quicksfv|dosbox.*|univbe|uvconfig|patch.*|update.*)$", re.I)


# ---------------------------------------------------------------- looking around
class Tree:
    """One system's folder, read once: {folder: {lowercase name: real name}}, and which of them are folders."""

    def __init__(self, root, depth=5):
        self.root, self.names, self.dirs, new = Path(root), {}, set(), core.fresh(root)
        for here, dirs, files in os.walk(self.root, followlinks=True):
            at = Path(here)
            near, files = len(at.parts) - len(self.root.parts) < 2, [f for f in files if core.there(here, f)]    # links as in core.walk
            dirs[:] = sorted((d for d in dirs if not d.startswith(".")), key=lambda d: (os.path.islink(at / d), d))
            dirs[:] = sorted(d for d in dirs if new(at / d, near))
            self.dirs.add(at)
            self.dirs.update(at / d for d in dirs)
            self.names[at] = {n.lower(): n for n in dirs + sorted(files)}
            if len(at.parts) - len(self.root.parts) >= depth:
                dirs[:] = []

    def find(self, folder, wanted):
        """The real path of "id1/pak0.pak" under folder, whatever its case, or None. The last part may be a pattern."""
        *way, last = wanted.lower().split("/")
        for part in way:
            name = self.names.get(folder, {}).get(part)
            if not name:
                return None
            folder = folder / name
        names = self.names.get(folder, {})
        hit = names.get(last) if "*" not in last else next((names[n] for n in sorted(names) if fnmatch.fnmatch(n, last)), None)
        return folder / hit if hit else None

    def folders(self):
        """Every folder, the nearest first."""
        return sorted(self.names, key=lambda p: (len(p.parts), str(p).lower()))


def item(system, name, why, ops, **more):
    return {"system": system, "name": name, "why": why, "ops": ops, "choices": None, "on": True, **more}


def scan():
    """What can be set up: [{"system", "name", "why", "ops", "choices": [(label, ops)] or None, "on"}]."""
    systems, found = core.systems(), []
    trees = {}

    def tree(name):
        if name not in trees:
            trees[name] = Tree(systems[name][0])
        return trees[name]

    there = lambda name: name in systems and systems[name][0].is_dir()
    for r in RULES:
        name = next((s for s in r["systems"] if there(s)), None)
        if name and Path(r["title"]).suffix in systems[name][1]:
            found += by_rule(name, r, tree(name))
    for name, look in (("scummvm", scummvm), ("halflife", half_life), ("xash3d_fwgs", half_life), ("eduke32", build), ("raze", build),
                       ("easyrpg", easyrpg), ("thextech", thextech), ("sonicretro", sonic), ("uqm", uqm), ("cannonball", cannonball),
                       ("lindbergh", lindbergh), ("ps3", ps3), ("ps4", ps4), ("psvita", psvita), ("dos", dos), ("windows", windows),
                       ("daphne", lambda s, t: laserdisc.daphne(s, t.root, item)), ("singe", lambda s, t: laserdisc.singe(s, t.root, item))):
        if there(name):
            try:
                found += look(name, tree(name))
            except OSError as e:
                core.log(f"starters {name}: {e!r}")
    return found


def whose(system, launch):
    """Which rule a launch file belongs to: the one whose word is in its name, else the plain game."""
    mine = [r for r in RULES if system in r["systems"]]
    name = launch.lower()
    return next((r for r in mine if r["word"] and r["word"] in name), None) or next((r for r in mine if not r["word"]), None)


def by_rule(system, r, t):
    root, ext = t.root, Path(r["title"]).suffix
    spots = [d for d in t.folders() if all(t.find(d, i) for i in r["inside"])]
    if not spots:
        return []
    if not r["take"] and r["place"] in (None, "games/"):       # every copy of it can stand on its own
        out = []
        for d in spots:
            have = [n for n in t.names[d] if n.endswith(ext)]
            if any(whose(system, n) is r for n in have) if r["word"] or any(x["word"] for x in RULES if system in x["systems"]) else have:
                continue
            home, ops = d, []
            if r["place"] and d != root and not d.is_relative_to(root / "games"):
                home = root / "games" / d.name
                ops.append(("move", d, home))
            elif r["place"] and d == root:
                continue                                       # loose files: can't tell which belong together
            out.append(item(system, Path(r["title"]).stem, "No launch file yet", ops + [("write", home / r["title"], r["text"].encode())]))
        return out
    spot, ops = spots[0], []
    if r["take"]:
        for name in r["take"]:
            here = t.find(spot, name)
            if here and here != root / name:
                ops.append(("move", here, root / name))
            if here and r["lower"]:
                for low, real in sorted(t.names.get(here, {}).items()):
                    if real != low and low.endswith((".pak", ".pk3", ".pk4")):
                        ops.append(("move", root / name / real, root / name / low))
    if r["place"] == "" and spot != root:
        taken = {n.lower() for n in r["take"]}
        ops += [("move", spot / real, root / real) for low, real in sorted(t.names[spot].items()) if low not in taken]
    elif r["place"] and r["place"].startswith("=") and spot != root and spot != root / r["place"][1:]:
        ops.append(("move", spot, root / r["place"][1:]))
    moved = bool(ops)
    if not any(n.endswith(ext) and whose(system, n) is r for n in t.names[root]):
        ops.append(("write", root / r["title"], r["text"].encode()))
        why = "No launch file yet" + (", and its files are in the wrong place or uppercase" if moved else "")
    else:
        why = "Its files are in the wrong place or uppercase"
    return [item(system, Path(r["title"]).stem, why, ops)] if ops else []


# ---------------------------------------------------------------- systems with rules of their own
def scummvm(system, t):
    """ScummVM recognizes its own games, so it's asked. Batocera reads the game's short name out of the launch file."""
    if not Path(SCUMMVM).exists():
        return []
    covered = {d for d, names in t.names.items() if any(n.endswith(".scummvm") for n in names)}
    try:
        seen = json.loads(SEEN.read_text())
    except (OSError, ValueError):
        seen = {}
    now, out = {}, []
    for real in sorted(t.names[t.root].values()):
        d = t.root / real
        if d not in t.dirs or real.lower() in ("images", "videos", "manuals", "media") or d in covered:
            continue
        key = f"{d}|{d.stat().st_mtime_ns}"
        now[key] = seen[key] if key in seen else ask_scummvm(d)
        places = {}
        for game, name, folder in now[key]:
            if Path(folder) not in covered:
                places.setdefault(folder, {}).setdefault(game, name)
        for folder, games in places.items():
            make = lambda g, n: [("write", Path(folder) / f"{clean(n)}.scummvm", f"{g}\n".encode())]
            short = lambda n: re.sub(r"\s*\([^)]*\)", "", n).strip() or n       # "Beneath a Steel Sky (v0.0372 CD/DOS)"
            plans = [(short(n), make(g, short(n))) for g, n in games.items()]
            out.append(item(system, plans[0][0], "No launch file yet", plans[0][1]) if len(plans) == 1 else
                       item(system, d.name, "ScummVM isn't sure which game it is", [], choices=plans, on=False))
    if now != seen:
        core.write_atomic(SEEN, json.dumps(now).encode())
    return out


def ask_scummvm(folder):
    with tempfile.TemporaryDirectory() as tmp:                 # its settings go here, not over the player's
        env = os.environ | {"XDG_CONFIG_HOME": tmp, "XDG_CACHE_HOME": tmp, "XDG_DATA_HOME": tmp, "SDL_AUDIODRIVER": "dummy"}
        ask = lambda **more: subprocess.run([SCUMMVM, "--detect", "--recursive", f"--path={folder}"], capture_output=True, stdin=subprocess.DEVNULL, env=env | more, timeout=60)
        try:
            done = ask(SDL_VIDEODRIVER="dummy")
            if b"Could not initialize SDL" in done.stdout + done.stderr:   # Batocera 44 leaves that driver out. It answers without opening a window
                done = ask()
            text = done.stdout.decode(errors="surrogateescape")
        except (OSError, subprocess.TimeoutExpired) as e:
            core.log(f"scummvm {folder}: {e!r}")
            return []
    found = []
    for line in text.splitlines():
        m = re.match(r"([a-z0-9-]+:[a-z0-9-]+)\s+(\S.*)$", line)
        if m and (at := m[2].find(str(folder))) > 0:
            found.append((m[1], m[2][:at].strip(), m[2][at:].rstrip("/")))
    return found


def half_life(system, t):
    out = []
    for d in t.folders():
        listing = t.find(d, "liblist.gam")
        if not listing or d == t.root or "=" in d.name:
            continue
        home = t.root / d.name
        ops = [] if d == home else [("move", d, home)]
        launch = t.root / f"{d.name}.game"                     # the launcher takes the folder from the file's name
        if launch.name.lower() not in t.names[t.root]:
            ops.append(("write", launch, b""))
        if ops:
            m = re.search(rb'^\s*game\s+"([^"]+)"', listing.read_bytes(), re.M | re.I)
            title = m[1].decode(errors="replace").strip() if m else d.name
            title = {"bshift": "Half-Life: Blue Shift", "gearbox": "Half-Life: Opposing Force"}.get(d.name.lower(), title)
            out.append(item(system, title, "No launch file yet", ops, title=(launch, title)))
    return out


def build(system, t):
    files, out = {}, []
    for d in t.folders():
        for low, real in t.names[d].items():
            if d / real not in t.dirs:
                files.setdefault(low, d / real)
    ext = f".{system}"
    text = " ".join(f.read_text(errors="replace").lower() for low, f in files.items() if low.endswith(ext) and f.stat().st_size < 65536)
    for name, lines in BUILD[system]:
        wanted = re.findall(r"\{([^}]+)\}", lines)
        if not all(w.lower() in files for w in wanted) or wanted[-1].lower() in text or f"{name}{ext}".lower() in files:
            continue
        if wanted == ["DUKE3D.GRP"] and "duke3d.grp" in text or any("=" in str(files[w.lower()]) for w in wanted):
            continue
        for w in wanted:
            lines = lines.replace("{" + w + "}", "/" + files[w.lower()].relative_to(t.root).as_posix())
        out.append(item(system, name.replace("_", " "), "No launch file yet", [("write", t.root / f"{name}{ext}", lines.encode())]))
    return out


def renamed(system, t, ext, test, why):
    """Folders that are a game as soon as their name ends right."""
    return [item(system, d.name, why, [("move", d, d.with_name(d.name + ext))]) for d in t.folders()
            if d != t.root and test(d) and not any(p.suffix.lower() == ext for p in (d, *d.parents))]


def easyrpg(system, t):
    return renamed(system, t, ".easyrpg", lambda d: t.find(d, "rpg_rt.ldb"), "Its folder name has to end in .easyrpg")


def thextech(system, t):
    return renamed(system, t, ".smbx", lambda d: t.find(d, "worlds") and t.find(d, "graphics"), "Its folder name has to end in .smbx")


def sonic(system, t):
    out = []
    for d in t.folders():
        data = t.find(d, "data.rsdk") or t.find(d, "data.rsdk.xmf")
        if not data or d == t.root or d.suffix.lower() in (".son", ".scd"):
            continue
        with data.open("rb") as f:
            head = f.read(6)
        if head.startswith(b"RSDKv") and head != b"RSDKvB":
            continue                                           # Sonic Mania or Origins: not for these engines
        ext = ".son" if head == b"RSDKvB" else ".scd"
        ops = [] if data.name == "Data.rsdk" else [("move", data, d / "Data.rsdk")]
        out.append(item(system, d.name, f"Its folder name has to end in {ext}", ops + [("move", d, d.with_name(d.name + ext))]))
    return out


def uqm(system, t):
    ops, main = [], False
    for d in t.folders():
        for low, real in sorted(t.names[d].items()):
            if low.endswith(".uqm"):
                content = bool(re.fullmatch(r"uqm-.*-content\.uqm", low))
                main = main or content
                home = t.root / ("packages" if content else "addons")
                if d != home and (content or home not in d.parents) and not (home / real).exists():
                    ops.append(("move", d / real, home / real))
    if not main:
        return []
    if not any(n.endswith(".game") for n in t.names[t.root]):
        ops.append(("write", t.root / "Ur-Quan Masters.game", b""))
    return [item(system, "Ur-Quan Masters", "Needs a launch file, and its files in packages", ops)] if ops else []


def cannonball(system, t):
    off = t.find(t.root, "cannonball.cannonball.disabled")
    if off and t.find(t.root, "epr-10187.88") and not t.find(t.root, "*.cannonball"):
        return [item(system, "OutRun (Cannonball)", "Its launch file is still off", [("move", off, t.root / "Cannonball.cannonball")])]
    return []


def lindbergh(system, t):
    out = []
    for d in t.folders():
        if d == t.root or any(n.endswith(".game") for n in t.names[d]):
            continue
        ids = next((LINDBERGH[n] for n in t.names[d] if n in LINDBERGH and d / t.names[d][n] not in t.dirs), None)
        if ids:
            plans = [(i, [("write", d / f"{i}.game", b"")]) for i in ids]
            name = d.relative_to(t.root).parts[0]
            out.append(item(system, name, "No launch file yet", plans[0][1]) if len(plans) == 1 else
                       item(system, name, "Choose which version it is", [], choices=plans, on=False))
    return out


def sfo(path):
    """The names and values in a PlayStation PARAM.SFO."""
    return sfo_data(Path(path).read_bytes())


def sfo_data(data):
    if data[:4] != b"\0PSF" or len(data) < 20:
        return {}
    keys, values, count = struct.unpack("<3I", data[8:20])
    out = {}
    for i in range(min(count, 200)):
        entry = data[20 + i * 16:36 + i * 16]
        if len(entry) < 16:
            break
        key, kind, size, _, at = struct.unpack("<HHIII", entry)
        name = data[keys + key:data.find(b"\0", keys + key)].decode(errors="replace")
        value = data[values + at:values + at + size]
        out[name] = int.from_bytes(value[:4], "little") if kind == 0x0404 else value.split(b"\0")[0].decode(errors="replace")
    return out


def clean(name):
    """A name every kind of drive accepts."""
    return " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f™®©]', " ", name).split()).strip(" .") or "Game"


def ps3(system, t):
    out = renamed(system, t, ".ps3", lambda d: t.find(d, "ps3_game/usrdir/eboot.bin"), "Its folder name has to end in .ps3")
    if ".psn" not in core.systems()["ps3"][1] or not PSN.is_dir():
        return out
    known = " ".join([str(n) for names in t.names.values() for n in names] +
                     [(d / real).read_text(errors="replace") for d, names in t.names.items() for low, real in names.items() if low.endswith(".psn")]).upper()
    for d in sorted(PSN.iterdir()):
        if re.fullmatch(r"NP[A-Z]{2}\d{5}", d.name) and d.name not in known and (d / "USRDIR/EBOOT.BIN").is_file():
            about = sfo(d / "PARAM.SFO") if (d / "PARAM.SFO").is_file() else {}
            if about.get("CATEGORY", "HG") == "HG":
                name = clean(about.get("TITLE") or d.name)
                out.append(item(system, name, "Installed in RPCS3, but not in your list", [("write", t.root / f"{name} [{d.name}].psn", d.name.encode() + b"\n")]))
    return out


def psvita(system, t):
    """Vita3K keeps its games to itself. Batocera wants an empty file per game, with the ID in its name."""
    known, out = " ".join(str(n) for names in t.names.values() for n in names.values()).upper(), []
    for d in sorted(VITA.iterdir()) if VITA.is_dir() else ():
        if re.fullmatch(r"[A-Z]{4}\d{5}", d.name) and f"[{d.name}]" not in known and (d / "eboot.bin").is_file():
            about = sfo(d / "sce_sys/param.sfo") if (d / "sce_sys/param.sfo").is_file() else {}
            name = clean(about.get("TITLE") or d.name)
            out.append(item(system, name, "Installed in Vita3K, but not in your list", [("write", t.root / f"{name} [{d.name}].psvita", b"")]))
    return out


def ps4(system, t):
    out = []
    for d in t.folders():
        if d == t.root or d.suffix.lower() == ".ps4" or not t.find(d, "eboot.bin") or t.find(d, "*.ps4"):
            continue
        param = t.find(d, "sce_sys/param.sfo")
        about = sfo(param) if param else {}
        if param and about.get("CATEGORY", "gd").startswith("gd") and not re.search(r"-(update|patch|dlc|mods)$", d.name, re.I):
            name = clean(about.get("TITLE") or d.name)
            out.append(item(system, name, "No launch file yet", [("write", d / f"{name}.ps4", b"")]))
    return out


def programs(t, game, endings):
    """The programs in a game's folder that could be the game itself, the likeliest first."""
    found, hints = [], set()
    for d, names in t.names.items():
        if d == game or d.is_relative_to(game):
            for low, real in names.items():
                path = d / real
                if path in t.dirs:
                    continue
                if low.startswith("dosbox") and low.endswith(".conf") and path.stat().st_size < 500_000:   # GOG says which one it is
                    text = path.read_text(errors="replace").lower()
                    hints.update(re.findall(r"^\s*(?:@?call\s+|@)?([\w~!-]+(?:\.\w+)?)\s*$", text.partition("[autoexec]")[2], re.M))
                elif low.endswith(endings) and not NOT_GAMES.match(Path(low).stem) and low != "dosbox.bat":
                    found.append(path)
    letters = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    title = letters(game.stem)

    def rank(p):
        stem = p.stem.lower()
        return (not (stem in hints or p.name.lower() in hints), not (letters(stem) and (letters(stem) in title or title in letters(stem))),
                len(p.parts), p.suffix.lower() != ".exe", p.name.lower())
    found.sort(key=rank)
    return found


def on_computer(system, t, endings, folder_ends, settings, start):
    """DOS and Windows: the same file Batocera's right-click menu makes, without a mouse."""
    out = []
    for real in sorted(t.names[t.root].values(), key=str.lower):
        game = t.root / real
        if game not in t.dirs or real.lower() in ("images", "videos", "manuals", "media"):
            continue
        ready = game.suffix.lower() in folder_ends
        if ready and any(t.find(game, s) for s in settings) or not ready and any(
                d.suffix.lower() in folder_ends for d in t.names if d != game and d.is_relative_to(game)):
            continue
        found = programs(t, game, endings)
        if not found:
            continue
        home = game if ready else game.with_name(real + folder_ends[0])
        first = [] if ready else [("move", game, home)]
        plans = [(str(p.relative_to(game)), first + [start(home, p.relative_to(game))]) for p in found[:40]]
        name = game.stem if ready else real
        out.append(item(system, name, f"Starts {plans[0][0]}", plans[0][1]) if len(plans) == 1 else
                   item(system, name, f"Choose what starts it, probably {plans[0][0]}", [], choices=plans, on=False))
    return out


def dos(system, t):
    def start(home, p):
        go = "" if str(p.parent) == "." else "cd " + str(p.parent).replace("/", "\\") + "\r\n"
        call = "call " if p.suffix.lower() == ".bat" else ""
        return ("write", home / "dosbox.bat", os.fsencode(f"@echo off\r\n{go}{call}{p.name}\r\n"))
    return on_computer(system, t, (".exe", ".com", ".bat"), (".pc", ".dos"), ("dosbox.bat", "dosbox.cfg", "dosbox.conf"), start)


def windows(system, t):
    def start(home, p):
        where = "." if str(p.parent) == "." else f"./{p.parent}"
        return ("write", home / "autorun.cmd", os.fsencode(f'CMD="{p.name}"\nDIR={where}\n'))
    return on_computer(system, t, (".exe",), (".pc", ".wine"), ("autorun.cmd",), start)


# ---------------------------------------------------------------- doing it
def fix(items):
    """Set up everything that's ticked, as one change. Returns a line about it."""
    core.check_idle()
    items = [i for i in items if i["ops"]]
    if not items:
        return "Nothing to do"
    names = []
    with core.change(f"Set up: {items[0]['name']}" if len(items) == 1 else f"Set up: {len(items)} PC games and ports") as this:
        for i in items:
            left = set()
            for what, a, b in i["ops"]:
                if what == "write":
                    if not b and a.exists():
                        continue
                    this.write(a, b)
                elif not a.exists() and b.exists() or b.exists() and a.samefile(b):
                    continue                                   # a drive that doesn't tell upper and lower case apart
                else:
                    this.put(a, b)
                    left.add(a.parent)
            for folder in left:
                if folder.is_dir() and folder != core.systems()[i["system"]][0] and not any(folder.iterdir()):
                    folder.rmdir()
            if i.get("title"):
                names.append((i["system"], *i["title"]))
        for system, path, title in names:
            name_it(this, system, path, title)
    core.menu_call("/reloadgames")
    return f"{len(items)} game{'s are' if len(items) > 1 else ' is'} ready"


def name_it(this, system, path, title):
    """A launch file that must be called valve.game still gets a proper name in the menu."""
    listing = path.parent / "gamelist.xml"
    root = ET.Element("gameList")
    game = ET.SubElement(root, "game")
    ET.SubElement(game, "path").text = f"./{path.name}"
    ET.SubElement(game, "name").text = title
    if listing.exists():
        try:
            old = ET.parse(listing).getroot()
        except ET.ParseError:
            return
        if any(g.findtext("path") == f"./{path.name}" for g in old.iter("game")):
            return
        old.append(game)
        root = old
    this.write(listing, b'<?xml version="1.0"?>\n' + ET.tostring(root, encoding="utf-8"))


# ---------------------------------------------------------------- Batocera's own right-click tools
TOOLS = {"ps3": ("ps3.toolbox", ".squashfs"), "ps4": ("ps4.toolbox", ".zar")}


def packages():
    """[{"system", "count", "size"}] of .pkg files that Batocera's own tool can turn into games."""
    out = []
    for system, (tool, ending) in TOOLS.items():
        folder = core.ROMS / system
        if (TOOLBOX / tool).is_file() and folder.is_dir():
            files = [p for p in folder.iterdir() if p.suffix.lower() == ".pkg" and p.is_file()]
            made = [p.stat().st_mtime for p in folder.iterdir() if p.suffix.lower() == ending]
            new = [p for p in files if not made or p.stat().st_ctime > max(made)]
            if files:
                out.append({"system": system, "count": len(files), "size": sum(p.stat().st_size for p in files), "new": bool(new)})
    return out


def convert(system, keep, progress=lambda line: None):
    """Run the tool behind the file manager's right-click menu. It's Batocera's, so it isn't copied here."""
    core.check_idle()
    tool, ending = TOOLS[system]
    folder = core.ROMS / system
    size = sum(p.stat().st_size for p in folder.iterdir() if p.suffix.lower() == ".pkg")
    if size * 2 > shutil.disk_usage(folder).free:
        raise core.Problem(f"Not enough room: this needs about {core.size_text(size * 2)} free while it works.")
    before = {p.name: p.stat().st_mtime_ns for p in folder.iterdir()}
    run = subprocess.Popen(["python3", "-u", str(TOOLBOX / tool), str(folder), *(["--keep"] if keep else [])],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    last = []
    for raw in run.stdout:
        line = raw.decode(errors="replace").strip()
        if line and not line.startswith("---"):
            core.log(f"{tool}: {line}")
            last = (last + [line])[-3:]
            if re.match(r"extracting |\[created\]|===", line):
                progress(line.strip("= "))
    run.wait()
    made = [p for p in sorted(folder.iterdir()) if p.suffix.lower() == ending and before.get(p.name) != p.stat().st_mtime_ns]
    fresh = [p for p in made if p.name not in before]
    if keep and fresh:                                         # without the packages, undo would delete the only copy
        with core.change(f"{system.upper()} packages: {len(fresh)} game{'s' if len(fresh) > 1 else ''}") as this:
            for p in fresh:
                this.note(do="file", path=str(p), size=p.stat().st_size, mtime=int(p.stat().st_mtime))
    core.menu_call("/reloadgames")
    if run.returncode or not made:
        raise core.Problem(f"Batocera's tool made no game from them. It said: {last[-1] if last else 'nothing'}")
    return f"{len(made)} game{'s are' if len(made) > 1 else ' is'} ready"
