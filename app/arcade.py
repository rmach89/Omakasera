# SPDX-License-Identifier: GPL-2.0-or-later
"""Arcade games: compares each .zip with what the emulators in this Batocera ask for. FBNeo and MAME 2003-Plus come with their
lists, and MAME prints its own, so nothing is downloaded. It only reads, apart from what the player chooses to have fixed."""
import functools
import gzip
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import core

INIT = Path(os.environ.get("OMK_DATAINIT", "/usr/share/batocera/datainit")) / "bios"
MAME = Path(os.environ.get("OMK_MAME", "/usr/bin/mame/mame"))
BIOS = core.USERDATA / "bios"
SYSTEMS = ("mame", "fbneo", "neogeo", "cps1", "cps2", "cps3")
KINDS = {("libretro", "fbneo"): "fbneo", ("libretro", "mame078plus"): "mame2003", ("libretro", "mame"): "mame", ("mame", "mame"): "mame"}
NAMES = {"fbneo": "FinalBurn Neo", "mame2003": "MAME 2003-Plus", "mame": "MAME"}
ENDS = (".zip", ".7z")
UNKNOWN = ({}, {"7z itself doesn't work here"})


def folders(kind, home):
    """Where each emulator looks for a .zip, the game's own folder first."""
    return {"fbneo": (home, BIOS / "fbneo", BIOS / "fbneo/arcade", BIOS), "mame2003": (home,), "mame": (home, BIOS / "mame", BIOS)}[kind]


# ---------------------------------------------------------------- what the emulators ask for
def machine(node):
    """One game from a list, as little as is needed of it."""
    sets = [b.get("name") for b in node.iter("biosset")]
    usual = next((b.get("name") for b in node.iter("biosset") if b.get("default") == "yes"), sets[0] if sets else None)
    driver = node.find("driver")
    return {"title": node.findtext("description") or node.get("name"), "from": node.get("romof") or node.get("cloneof"),
            "bios": node.get("isbios") == "yes" or node.get("runnable") == "no", "poor": driver is not None and driver.get("status") in ("preliminary", "protection"),
            "roms": [(r.get("name"), int(r.get("crc"), 16), int(r.get("size") or 0), bool(r.get("merge"))) for r in node.iter("rom")
                     if r.get("crc") and r.get("status") != "nodump" and r.get("optional") != "yes" and r.get("bios") in (None, usual)],
            "discs": [((d.get("name") or "").removesuffix(".chd"), d.get("sha1")) for d in node.iter("disk") if d.get("status") != "nodump" and d.get("optional") != "yes"],
            "devices": list({d.get("name") for d in node.iter("device_ref")})}


def read(source, stop=None):
    out, top = {}, None
    for event, node in ET.iterparse(source, ("start", "end")):
        if event == "start":
            top = node if top is None else top
        elif node.tag in ("game", "machine"):
            out[node.get("name")] = machine(node)
            top.clear()
            if stop and stop.is_set():
                raise core.Problem("Stopped.")
    return out


class Lists:
    """The lists, each read when it's first needed, and what's in every archive that was looked at."""

    def __init__(self, stop=None):
        self.stop, self.lists, self.archives, self.checked, self.discs, self.homes = stop, {}, {}, {}, {}, {}

    def list(self, kind):
        if kind not in self.lists:
            self.lists[kind] = {}
            if file := source(kind):
                with (gzip.open if file.suffix == ".gz" else open)(file, "rb") as f:
                    self.lists[kind] = read(f, self.stop)
        return self.lists[kind]

    def ask_mame(self, names):
        """MAME's own word on these games and the parts they're made of, many at a time."""
        here = self.lists.setdefault("mame", {})
        names = [n for n in dict.fromkeys(names) if n not in here and re.fullmatch(r"\w+", n)]
        for i in range(0, len(names), 100):
            if self.stop and self.stop.is_set():
                raise core.Problem("Stopped.")
            some = names[i:i + 100]
            here.update(dict.fromkeys(some))
            # with one name it doesn't know, MAME may leave out the others, so those are asked for one by one
            said = listxml(some)
            here.update(said)
            for n in some if len(some) > 1 and not said else ():
                here.update(listxml([n]))
            parents = [g["from"] for g in list(here.values()) if g and g["from"] and g["from"] not in here]
            if parents:
                self.ask_mame(parents)

    def game(self, kind, name):
        if kind == "mame":
            self.ask_mame([name])
        return (self.lists["mame"] if kind == "mame" else self.list(kind)).get(name)

    def home(self, other, folder, system, home):
        """One new folder per drive for all the games on it, each with a link of its own."""
        key = other, home.stat().st_dev
        if key not in self.homes:
            self.homes[key] = new_home(other, folder, system, home, {p["link"] for p in self.homes.values() if p})
        return self.homes[key]

    def archive(self, path):
        """{checksum: name} and the names in an archive, or None when it can't be read."""
        if path not in self.archives:
            self.archives[path] = contents(path)
        return self.archives[path]


def source(kind):
    """The list file that comes with an emulator."""
    folder, pattern = {"fbneo": ("fbneo", "*Arcade only*.dat"), "mame2003": ("mame2003-plus", "mame2003-plus.xml*")}[kind]
    return next((f for root in (INIT, BIOS) for f in sorted((root / folder).glob(pattern))), None)


def listxml(names):
    try:
        with subprocess.Popen([str(MAME), "-listxml", *names], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, cwd="/tmp") as p:
            try:
                return read(p.stdout)
            except ET.ParseError:
                p.stdout.read()
                return {}
    except OSError:
        return {}


def known(kind):
    return MAME.exists() if kind == "mame" else source(kind) is not None


def contents(path):
    try:
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as z:
                files = [(i.CRC, i.filename) for i in z.infolist() if not i.is_dir()]
        else:
            try:
                said = core.seven("l", "-slt", "-ba", "-p", str(path), timeout=120)
            except FileNotFoundError:
                return UNKNOWN
            if said.returncode:
                return None
            files = [(int(c[1], 16), n[1]) for one in re.split(r"\r?\n\r?\n", said.stdout.decode(errors="replace"))
                     if (n := re.search(r"^Path = (.+?)\r?$", one, re.M)) and (c := re.search(r"^CRC = ([0-9A-F]{8})\r?$", one, re.M))]
    except (OSError, zipfile.BadZipFile, subprocess.TimeoutExpired, ValueError):
        return None
    return {crc: name for crc, name in files}, {name.rsplit("/", 1)[-1].lower() for _, name in files}


# ---------------------------------------------------------------- one game against one emulator
def chain(lists, kind, name):
    """The game, its parent and its BIOS."""
    out = []
    while name and name not in out and (g := lists.game(kind, name)):
        out.append(name)
        name = g["from"]
    return out


def parts(lists, name):
    """The parts of a machine that have files of their own, like a sound chip. Only MAME keeps those apart."""
    seen, todo = set(), list((lists.game("mame", name) or {"devices": ()})["devices"])
    while todo:
        d = todo.pop()
        if d not in seen:
            seen.add(d)
            todo += (lists.lists["mame"].get(d) or {"devices": ()})["devices"]
    return [d for d in sorted(seen) if (lists.lists["mame"].get(d) or {"roms": ()})["roms"]]


def find(name, where):
    return next((p for folder in where for end in ENDS if (p := folder / (name + end)).is_file()), None)


def check(lists, kind, name, home, extra=()):
    """How a game does with one emulator: {"state": "good", "close" (starts, but some files differ), "bad" or "unknown",
    "zips": whole archives that aren't there, "gone": files that are missing, "of": how many it needs, "discs": [(disc, where it is, where it goes)]}"""
    game = lists.game(kind, name)
    if not game:
        return {"state": "unknown"}
    if (kind, name, home, extra) in lists.checked:
        return lists.checked[kind, name, home, extra]
    where, line = (*folders(kind, home), *extra), chain(lists, kind, name)
    wanted = [(rom, name, line) for rom in game["roms"]]
    if kind == "mame":
        for d in parts(lists, name):
            wanted += [(rom, d, [*line, *chain(lists, kind, d)]) for rom in lists.lists["mame"][d]["roms"]]
    zips, gone, differs, bios_seen, bios_gone, total = [], [], 0, False, [], 0
    for (rom, crc, size, merged), owner, places in wanted:
        total += 1
        held = [a for p in places if (path := find(p, where)) and (a := lists.archive(path))]
        home_set = next((p for p in places[1:] if any(r[1] == crc for r in (lists.game(kind, p) or {"roms": ()})["roms"])), owner) if merged or owner != name else owner
        of_bios = kind == "fbneo" and lists.game(kind, home_set)["bios"]
        if any(crc in a[0] for a in held):
            bios_seen |= of_bios
        elif kind != "fbneo" and any(rom.lower() in a[1] for a in held):
            differs += 1                                       # MAME warns about it, and starts it anyway
        elif kind == "fbneo" and logic(size):
            pass
        elif of_bios:
            bios_gone.append((rom, home_set))                  # FBNeo is fine with one of several versions
        elif home_set != name and not find(home_set, where):
            zips.append(home_set)
        else:
            gone.append(rom)
    if bios_gone and not bios_seen:
        zips += [s for _, s in bios_gone if not find(s, where)]
        gone += [r for r, s in bios_gone if find(s, where)]
    discs = []
    for disc, sha1 in game["discs"]:
        places = [folder / p / f"{disc}.chd" for folder in where for p in (line if kind == "mame" else [name])]
        if not any(p.is_file() for p in places):
            discs.append((disc, loose(lists, home, disc, sha1), home / name / f"{disc}.chd"))
    zips = list(dict.fromkeys(zips))
    out = {"state": "bad" if zips or gone or discs else "close" if differs else "good", "zips": zips, "gone": gone, "of": total, "discs": discs, "poor": game["poor"], "title": game["title"]}
    lists.checked[kind, name, home, extra] = out
    return out


def logic(size):
    """A dump of a logic chip, from its odd size. FBNeo lists those, but starts without them."""
    return size < 4096 and size & (size - 1) != 0


def loose(lists, home, disc, sha1):
    """A game's disc that's somewhere else in the folder, or has another name."""
    if home not in lists.discs:
        lists.discs[home] = [folder / f for folder, files in core.walk(home) for f in files if f.lower().endswith(".chd")]
    found = lists.discs[home]
    return next((p for p in found if sha1 and disc_sha1(p) == sha1), None) or next((p for p in found if p.stem.lower() == disc.lower()), None)


def disc_sha1(path):
    with path.open("rb") as f:
        head = f.read(124)
    at = {3: 80, 4: 48, 5: 84}.get(int.from_bytes(head[12:16], "big")) if head[:8] == b"MComprHD" else None
    return head[at:at + 20].hex() if at else None


def real_name(lists, path):
    """The name a renamed game should have, when everything in it is one known game."""
    held = lists.archive(path)
    if not held or not held[0]:
        return None
    best = (0, None)
    for kind in ("fbneo", "mame2003"):
        for name, g in lists.list(kind).items():
            own = [r[1] for r in g["roms"] if not r[3] and not (kind == "fbneo" and logic(r[2]))]
            if own and not g["bios"] and all(c in held[0] for c in own) and len(own) > best[0]:
                best = len(own), name
    return best[1]


# ---------------------------------------------------------------- what to tell the player
def label(kind):
    if kind != "mame":
        return NAMES[kind]
    return mame_version(MAME)


@functools.lru_cache
def mame_version(program):
    try:
        said = subprocess.run([str(program), "-version"], capture_output=True, text=True, timeout=20, cwd="/tmp").stdout
    except (OSError, subprocess.TimeoutExpired):
        said = ""
    return f"MAME {m[0]}" if (m := re.search(r"0\.\d+", said)) else "MAME"


def choices(system):
    """{kind: (emulator, core)} of what Batocera can start this system's games with, and has a list for."""
    out = {}
    for pair, usual in core.emulators(system).items():
        kind = KINDS.get(pair)
        if kind and known(kind) and (kind not in out or usual):
            out[kind] = pair
    return out


def switch(system, game, pair):
    def go():
        core.check_idle()
        with core.change(f"Emulator: {core.nice(game.name)}") as this:
            prefix = core.game_prefix(system, game.name)
            this.conf({f"{prefix}.emulator": pair[0], f"{prefix}.core": pair[1]})
        return "Done. It starts in the emulator that fits"
    return go


def move(title, moves, done):
    def go():
        core.check_idle()
        with core.change(title) as this:
            for a, b in moves:
                this.put(a, b)
        core.menu_call("/reloadgames")
        return done
    return go


def judge(lists, system, game):
    """What's up with one game: {"bad": True, False (only maybe) or None (fine), "name", "line", "fix", "how"}. how groups what can be fixed for many at once."""
    home, here, name = game.parent, choices(system), game.stem
    fine = {"bad": None, "name": "It has everything", "line": "", "fix": None, "how": "good"}
    say = lambda bad, title, line, fix=None, how="": {"bad": bad, "name": title, "line": line, "fix": fix, "how": how}
    now = KINDS.get(core.emulator_of(system, game.name))
    if not here:
        return None
    if lists.archive(game) is UNKNOWN:
        return None
    if lists.archive(game) is None:
        return say(True, "The file is damaged", "It wasn't copied or downloaded completely.")
    if any(n.endswith(".zip") for n in lists.archive(game)[1]) and len(lists.archive(game)[1]) == 1:
        return say(True, "It's a .zip in a .zip", "Unpack it once, and put what comes out here.")
    results = {k: check(lists, k, name, home) for k in here}
    if all(r["state"] == "unknown" for r in results.values()):
        if (new := real_name(lists, game)) and new != name:
            target = game.with_name(new + game.suffix.lower())
            if not target.exists():
                return say(True, "It has the wrong name", f"Arcade games must keep the emulator's name for them. This one is {new}.",
                           move(f"Rename: {name}", [(game, target)], f"It's called {new} now"), "name")
        if other := elsewhere(lists, system, game):
            return other
        return say(True, "The emulators here don't know it", f"There's no game called {name} in {' or '.join(label(k) for k in here)}. If you renamed it, give it its own name back.")
    if any((lists.game(k, name) or {}).get("bios") for k in here):
        return fine | {"line": "A BIOS, not a game", "how": "bios"}
    if now not in here:
        return None                                            # set to one there's no list for
    mine = results[now]
    if mine["state"] in ("good", "close"):
        if mine["poor"]:
            better = next((k for k in here if results[k]["state"] == "good" and not results[k]["poor"]), None)
            return say(False, "It doesn't fully work yet", f"{label(now)} says so itself." + (f" Choose this to use {NAMES[better]}." if better else ""), switch(system, game, here[better]) if better else None, "emulator" if better else "")
        return fine if mine["state"] == "good" else say(False, "Some files are another version", f"It starts in {label(now)}, but may have faults.", None, "close")
    fits = sorted((k for k in here if results[k]["state"] in ("good", "close") and not results[k]["poor"]), key=lambda k: results[k]["state"] != "good")
    if fits:
        return say(True, "It's made for another emulator", f"It fits {label(fits[0])}. Choose this to use that for this game.", switch(system, game, here[fits[0]]), "emulator")
    for kind in sorted(here, key=lambda k: k != now):          # all it needs is its disc in the right place
        r = results[kind]
        if r["state"] == "bad" and r["discs"] and not r["zips"] and not r["gone"] and all(at for _, at, _ in r["discs"]):
            moves = [(at, to) for _, at, to in r["discs"]]
            fix = move(f"Arcade disc: {name}", moves, "The disc is where it belongs now")
            if kind != now:
                fix = both(fix, switch(system, game, here[kind]))
            return say(True, "Its disc is in the wrong place", f"{moves[0][0].name} has to be in a folder called {name}.", fix, "disc")
    if other := elsewhere(lists, system, game):
        return other
    kind = min((k for k in here if results[k]["state"] == "bad"), key=lambda k: (len(results[k]["gone"]), len(results[k]["zips"]), k != now))
    r = results[kind]
    if r["zips"] and not r["gone"]:
        z = r["zips"]
        what = " and ".join(f"{x}.zip" for x in z[:3])
        return say(True, f"{what} {'is' if len(z) == 1 else 'are'} missing", f"{'It needs that file' if len(z) == 1 else 'It needs those files'} next to it, without unpacking. For {label(kind)}.")
    if r["discs"] and not r["gone"]:
        return say(True, "Its disc is missing", f"It needs {r['discs'][0][0]}.chd in a folder called {name}, next to {game.name}.")
    n = len(r["gone"])
    return say(True, "It's for another version of the emulator", f"{n} of {r['of']} files {'is' if n == 1 else 'are'} missing or different for {label(kind)}: {', '.join(r['gone'][:3])}{'...' if n > 3 else '.'} It needs a copy made for that one.")


def both(first, second):
    def go():
        second()
        return first()
    return go


def elsewhere(lists, system, game):
    """MAME games in the FBNeo folder and the other way round: whether it fits the emulators of the other one."""
    home = game.parent
    for other in ("fbneo", "mame"):
        there = core.systems().get(other)
        if other == system or not there or not there[0].is_dir():
            continue
        place, plan = nearest(there[0], home), None
        if not game.is_symlink() and place.stat().st_dev != game.stat().st_dev and (plan := lists.home(other, there[0], core.systems()[system][0], home)):
            place = Path(plan["link"])
        if (copy := next((p for p in dict.fromkeys((place / game.name, there[0] / game.name)) if p.is_file()), None)) and copy.samefile(game):
            continue
        for kind, pair in sorted(choices(other).items(), key=lambda c: c[1] != core.emulator_of(other)):
            near = (home, there[0]) if plan else (home,)       # what's in the folder on the main drive counts too, and comes along
            r = check(lists, kind, game.stem, place, near)
            if r["state"] != "good" or r["poor"]:
                continue
            if copy:
                return {"bad": True, "name": f"You have it in the {other} folder", "line": f"It starts there, in {label(kind)}. It can't start from here, so this copy isn't needed.", "fix": None, "how": "twice"}

            def along(kind=kind, folder=place, near=near):
                """Its parent, BIOS and parts, as far as they're next to it and not there yet."""
                needs = [*chain(lists, kind, game.stem)[1:], *(parts(lists, game.stem) if kind == "mame" else ())]
                return [path for n in needs if (path := find(n, near)) and not find(n, folders(kind, folder))]

            def go(kind=kind, pair=pair, folder=place, other=other, along=along, plan=plan):
                core.check_idle()
                if not plan and game.stat().st_dev != folder.stat().st_dev and shutil.disk_usage(folder).free < sum(p.stat().st_size for p in (game, *along()) if not p.is_symlink()) + (1 << 30):
                    raise core.Problem(f"There isn't enough room on the drive with the {other} folder.")
                with core.change(f"To {other}: {game.stem}") as this:
                    if plan:
                        make_home(this, plan)
                    target = folder / game.name
                    this.move(game, target)
                    for path in along():
                        (this.link if path.is_symlink() else this.copy)(path, folder / path.name)
                    if core.emulator_of(other) != pair:
                        prefix = core.game_prefix(other, game.name)
                        this.conf({f"{prefix}.emulator": pair[0], f"{prefix}.core": pair[1]})
                core.menu_call("/reloadgames")
                return f"It's in your {core.system_titles().get(other, other)} games now"
            return {"bad": True, "name": f"It belongs in the {other} folder", "line": f"It fits {label(kind)}. Choose this to move it there.", "fix": go, "how": "folder", "home": plan, "after": len(chain(lists, kind, game.stem)),
                    "far": {"system": other, "to": place, "files": [game, *along()]} if not plan and not game.is_symlink() and game.stat().st_dev != place.stat().st_dev else None}
    return None


def nearest(folder, home):
    """Where in another system's folder a game goes. When the games are on another drive, that's the linked folder there, if there is one."""
    drive = home.stat().st_dev
    if folder.stat().st_dev == drive:
        return folder
    return next((p for p in sorted(folder.iterdir()) if p.is_symlink() and p.is_dir() and p.stat().st_dev == drive), folder)


def new_home(other, folder, system, home, taken=()):
    """A folder for these games on their own drive, and the link to it that goes in the other system's folder, when there's none yet:
    {"system", "folder", "link", "made"}. None for games on the main drive, and when that can't be done there."""
    drive = home.stat().st_dev
    if drive == core.drive(core.USERDATA):
        return None
    # next to the folder the games are in, as far up as it's on that drive
    top = next(core.real(p) for p in reversed([home, *home.parents]) if (p == system or p.is_relative_to(system)) and p.stat().st_dev == drive)
    if core.drive(top.parent) != drive or not os.access(top.parent, os.W_OK) or not os.access(folder, os.W_OK):
        return None
    names = [other, *(f"{other}-{n}" for n in range(2, 100))]
    new = next((p for n in names if not os.path.lexists(p := top.parent / n) or p.is_dir() and not p.is_symlink() and not any(p.iterdir())), None)
    root = top.parent
    while root != root.parent and core.drive(root.parent) == drive:
        root = root.parent
    label_ = root.name.strip(".") or "drive"
    label_ = f"{label_} drive" if label_.lower() in ("images", "videos", "manuals", "media", "downloaded_images") else label_
    link = next((p for n in (label_, *(f"{label_}-{n}" for n in range(2, 100))) if not os.path.lexists(p := folder / n) and str(p) not in taken), None)
    return {"system": other, "folder": str(new), "link": str(link), "made": not new.exists()} if new and link else None


def make_home(this, plan):
    """Every game that goes there notes it, so the folder and its link go away with the last one that's undone."""
    folder, link = Path(plan["folder"]), Path(plan["link"])
    this.note(do="arcade", value=plan)
    folder.mkdir(exist_ok=True)
    if not link.is_symlink():
        link.symlink_to(folder)


def _undo_home(plan):
    folder, link = Path(plan["folder"]), Path(plan["link"])
    if folder.is_dir() and any(folder.iterdir()):
        return
    if link.is_symlink() and core.real(link) == core.real(folder):
        link.unlink()
    if plan["made"] and folder.is_dir():
        folder.rmdir()


core.UNDOERS["arcade"] = _undo_home


def staying(found):
    """What to say about games that get a new folder on their own drive. None when there are none."""
    plans = [g["home"] for g in found if g.get("home")]
    lines = []
    for folder in dict.fromkeys(p["folder"] for p in plans):
        some = [p for p in plans if p["folder"] == folder]
        n = len(some)
        lines.append(f"{n} game{'s move' if n > 1 else ' moves'} to {folder}, on the drive {'they are' if n > 1 else 'it is'} on now. "
                     f"Omakasera makes that folder if needed and links it into roms/{some[0]['system']}, so nothing goes to your main drive.")
    return "|".join(lines) or None


def leaving(found):
    """What to say before fixing these, when some would go to another drive than the one they're on. None when they all stay."""
    far = [g["far"] for g in found if g.get("far")]
    if not far:
        return None
    lines = []
    for system in dict.fromkeys(f["system"] for f in far):
        some = [f for f in far if f["system"] == system]
        to, n = some[0]["to"], len(some)
        size = sum(p.stat().st_size for p in {p for f in some for p in f["files"]} if p.is_file() and not p.is_symlink())
        drive = "your main drive" if to.stat().st_dev == core.USERDATA.stat().st_dev else "another drive"
        lines.append(f"{n} game{'s' if n > 1 else ''} would leave the drive {'they are' if n > 1 else 'it is'} on and go to the {system} folder on {drive}. "
                     f"That takes {core.size_text(size)} there, and {core.size_text(shutil.disk_usage(to).free)} is free.")
    names = " and ".join(dict.fromkeys(f["system"] for f in far))
    return "|".join([*lines, f"To keep {'them' if len(far) > 1 else 'it'} on the same drive, first link a folder from that drive into roms/{names.replace(' and ', ' and roms/')}, then check again."])


def games():
    """[(system, file)] of every arcade game that can be checked."""
    here, out = core.systems(), []
    for s in SYSTEMS:
        if s in here and here[s][0].is_dir() and choices(s):
            out += [(s, folder / f) for folder, files in core.walk(here[s][0]) for f in files if f.lower().endswith(ENDS)]
    return out


def look(say, stop):
    """Every arcade game: ([{"system", "path", "name", and what judge says}] with the problems first, how many are fine)."""
    out, fine, all_games = [], 0, games()
    lists = Lists(stop)
    if any("mame" in choices(s) for s in {s for s, _ in all_games}):
        say("Asking MAME...")
        lists.ask_mame([p.stem for _, p in all_games])
    for i, (system, path) in enumerate(all_games):
        if stop.is_set():
            raise core.Problem("Stopped.")
        say(f"{i + 1} of {len(all_games)}: {path.stem}")
        found = judge(lists, system, path)
        if found is None or found["bad"] is None:
            fine += found is not None and found["how"] == "good"
            continue
        title = next((g["title"] for k in choices(system) if (g := lists.game(k, path.stem))), path.stem)
        out.append({"system": system, "path": path, "title": core.nice(title), **found})
    return sorted(out, key=lambda g: (not g["bad"], not g["fix"], g["title"].lower())), fine


def fix_all(found):
    """Everything that can be fixed without a new file, one undoable step each. Returns a line about it."""
    done, trouble = 0, []
    for g in sorted(found, key=lambda g: g.get("after", 0)):   # a parent game before the ones that need it, or it's there twice
        try:
            g["fix"]()
            done += 1
        except (core.Problem, OSError, shutil.Error) as e:
            core.log(f"arcade {g['path']}: {e!r}")
            trouble.append(g["title"])
    if not done:
        raise core.Problem("That didn't work. Nothing was changed.")
    return f"{done} fixed" + (f", {len(trouble)} not" if trouble else "")
