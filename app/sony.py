#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Updates and DLC for PS3, PS4, PS Vita and PSP, from updates_dlc. Omakasera only looks at what each file says about itself. RPCS3,
Vita3K and Batocera's own package tools do the installing, so nothing about how these files are protected is in here."""
import contextlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import core
import gameid
import patches
import starters
import tools

SEEN = core.DATA / "sony.json"
BIN = Path(os.environ.get("OMK_BIN", "/usr/bin"))
RPCS3 = core.CONFIGS / "rpcs3"
HDD = core.SAVES / "ps3/rpcs3/dev_hdd0"                        # since Batocera 44; before, it was in RPCS3's own folder
VITA, VITA_CONF = core.SAVES / "psvita/ux0", core.CONFIGS / "vita3k/config.yml"
SYSTEMS = {"ps3": "PS3", "ps4": "PS4", "psvita": "PS Vita", "psp": "PSP"}
PSP = core.SAVES / "psp/PSP/GAME"                             # both PPSSPPs in Batocera look here
ENDS = {"ps3": (".pkg", ".rap", ".edat"), "ps4": (".pkg",), "psvita": (".zip", ".vpk")}


def toolbox(system):
    """Batocera's right-click tool for packages, to use its parts. Only Batocera 44 and newer have it."""
    file = starters.TOOLBOX / f"{system}.toolbox"
    if not file.is_file():
        return None
    name = f"batocera_{system}_toolbox"
    loader = importlib.machinery.SourceFileLoader(name, str(file))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    sys.modules[name], old = module, sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = old
    return module


def has_ps4():
    """Whether anything here can install a PS4 package."""
    return (starters.TOOLBOX / "ps4.toolbox").is_file()


def key(path):
    s = Path(path).stat()
    return f"{Path(path).name}|{s.st_size}"


# ---------------------------------------------------------------- what a file says about itself
def ps3_pkg(path):
    """(game ID, is it a whole game) from the open part at the start of a PS3 package."""
    with Path(path).open("rb") as f:
        head = f.read(0x80)
        if head[:4] != b"\x7fPKG" or int.from_bytes(head[6:8], "big") != 1:
            return None
        at, count = int.from_bytes(head[8:12], "big"), int.from_bytes(head[12:16], "big")
        found = re.match(rb"[A-Z0-9]{6}-([A-Z]{4}\d{5})_", head[0x30:0x60])
        f.seek(at)
        kind = 0
        for _ in range(min(count, 64)):
            packet = f.read(8)
            size = int.from_bytes(packet[4:8], "big")
            data = f.read(size) if size < 1 << 16 else b""
            if int.from_bytes(packet[:4], "big") == 2:
                kind = int.from_bytes(data[:4], "big")
    return (found[1].decode(), kind == 5) if found else None


def vita_zip(path):
    """The PARAM.SFO values of the first thing in a Vita dump."""
    with zipfile.ZipFile(path) as z:
        inside = next((n for n in z.namelist() if n.lower().endswith("sce_sys/param.sfo")), None)
        return starters.sfo_data(z.read(inside)) if inside else {}


def ps3_games():
    """{game ID: (name, its .squashfs when it's a downloaded game packed by Batocera, or None)}"""
    out, folder = {}, core.ROMS / "ps3"
    for p in sorted(folder.iterdir()) if folder.is_dir() else ():
        if p.suffix.lower() == ".squashfs" and (m := re.search(r"\[([A-Z]{4}\d{5})\]", p.name)):
            out[m[1]] = (core.nice(p.stem), p)
        elif p.suffix.lower() == ".psn" and p.is_file():
            out[p.read_text(errors="replace").strip()[:9].upper()] = (core.nice(p.stem), None)
        elif p.is_dir() and (p / "PS3_GAME/PARAM.SFO").is_file():
            out[starters.sfo(p / "PS3_GAME/PARAM.SFO").get("TITLE_ID", "")] = (core.nice(p.name.removesuffix(".ps3")), None)
    return out


def ps4_games():
    """{game ID: (name, folder or .zar)}"""
    out, folder = {}, core.ROMS / "ps4"
    for p in sorted(folder.iterdir()) if folder.is_dir() else ():
        if p.suffix.lower() == ".zar" and (m := re.search(r"\[([A-Z]{4}\d{5})\]\.zar$", p.name)):
            out[m[1]] = (core.nice(p.stem), p)
        elif p.is_dir() and not re.search(r"-(update|patch|mods)$", p.name, re.I) and (p / "sce_sys/param.sfo").is_file():
            about = starters.sfo(p / "sce_sys/param.sfo")
            out.setdefault(about.get("TITLE_ID", ""), (about.get("TITLE") or p.name, p))
    return out


def look(system, path, tool, games):
    """What one file is: {"id", "kind", "version", "label", "state", "why"}"""
    kind = "dlc" if "dlc" in path.parent.name.lower() else "update"
    one = {"system": system, "path": str(path), "id": None, "kind": kind, "version": "", "label": path.stem, "state": "bad", "why": "Not finished copying, or not for this system"}
    if system == "ps3":
        if path.suffix.lower() != ".pkg":                      # a licence, which belongs to the package with its name in it
            return None
        if not (found := ps3_pkg(path)):
            return one
        one["id"], whole = found
        if m := re.search(r"-A(\d\d)(\d\d)-", path.name):
            one["version"] = f"{int(m[1])}.{m[2]}"
    elif system == "ps4":
        if tool is None:
            return one | {"why": "Needs Batocera 44 or newer"}
        with tool.PkgReader(str(path)) as reader:
            source = tool.PkgSource(str(path), reader.info())
        one |= {"id": source.info.title_id, "kind": source.role if source.role != "base" else kind, "version": tool.format_version(source.info.app_version) or "", "title": source.info.title}
        whole = source.role == "base"
    else:
        about = vita_zip(path)
        one["id"], category = about.get("TITLE_ID"), str(about.get("CATEGORY", ""))
        one |= {"kind": "dlc" if category.startswith("ac") else "update", "version": str(about.get("APP_VER", "")).lstrip("0"), "title": about.get("TITLE"),
                "content": str(about.get("CONTENT_ID", ""))[20:]}
        whole = category.startswith("gd")
    if not one["id"]:
        return one
    here = games.get(one["id"])
    one["label"] = here[0] if here else one.get("title") or path.stem
    if whole:
        return one | {"why": f"A whole game. Put it in roms/{system}"}
    if not here:
        return one | {"why": f"You don't have its game ({one['id']}), or in another version"}
    return one | {"state": "new", "why": "Ready to install"}


def vita_games():
    folder = VITA / "app"
    return {p.name: ((starters.sfo(p / "sce_sys/param.sfo").get("TITLE") if (p / "sce_sys/param.sfo").is_file() else None) or p.name, p)
            for p in sorted(folder.iterdir()) if p.is_dir()} if folder.is_dir() else {}


def scan():
    out, seen = [], patches.load(SEEN)
    for system in ENDS:
        folder = core.CONTENT / f"{system}-content"
        files = [f for f in sorted(core.everything(folder)) if f.suffix.lower() in ENDS[system] and f.is_file() and not f.name.startswith(".")] if folder.is_dir() else []
        if not files:
            continue
        tool = toolbox("ps4") if system == "ps4" else None
        games = {"ps3": ps3_games, "ps4": ps4_games, "psvita": vita_games}[system]()
        for f in files:
            try:
                one = look(system, f, tool, games)
            except Exception as e:                             # damaged files, and whatever Batocera's tool makes of them
                core.log(f"sony: {f}: {e!r}")
                one = {"system": system, "path": str(f), "id": None, "kind": "update", "version": "", "label": f.stem, "state": "bad", "why": "Damaged, or not finished copying"}
            if one:
                if one["state"] == "new" and seen.get(key(f)) == one["id"]:
                    one |= {"state": "in", "why": "Installed. The file can be deleted"}
                out.append(one)
    return out + psp_scan()


def psp_parts(path):
    """{game ID: [(file, where it goes in the ID's folder, size)]} of a PSP DLC folder or zip."""
    if path.is_dir():
        files = [(str(f), f.relative_to(path.parent).parts, f.stat().st_size) for f in sorted(core.everything(path))]
    else:
        with zipfile.ZipFile(path) as z:
            files = [(i.filename, tuple(p for p in i.filename.replace("\\", "/").split("/") if p), i.file_size) for i in z.infolist() if not i.is_dir()]
    out = {}
    for name, parts, size in files:
        at = next((i for i, p in enumerate(parts[:-1]) if re.fullmatch(r"[A-Z]{4}\d{5}", p)), None)
        if at is not None and not any(p in ("..", ".", "__MACOSX") or p.startswith("._") for p in parts):
            out.setdefault(parts[at], []).append((name, "/".join(parts[at + 1:]), size))
    return out


def psp_scan():
    folder, out, names = core.CONTENT / "psp-content", [], None
    for kind, sub in (("update", "updates"), ("dlc", "dlc")):
        for path in sorted((folder / sub).iterdir()) if (folder / sub).is_dir() else ():
            if path.name.startswith(".") or not path.is_dir() and path.suffix.lower() != ".zip":
                continue
            one = {"system": "psp", "path": str(path), "id": None, "kind": kind, "version": "", "label": path.stem, "state": "bad", "why": "It needs a folder named after the game's ID, like ULUS10000"}
            try:
                found = psp_parts(path)
            except (OSError, zipfile.BadZipFile) as e:
                core.log(f"sony: {path}: {e!r}")
                found, one["why"] = {}, "Damaged, or not finished copying"
            if found and names is None:
                names = {g["id"]: g["name"] for g in gameid.library("psp")}
            for game, files in found.items():
                here = all((PSP / game / to).is_file() and (PSP / game / to).stat().st_size == size for _, to, size in files)
                out.append(one | {"id": game, "label": names.get(game, path.stem), "state": "in" if here else "new" if game in names else "bad",
                                  "why": "Installed. The file can be deleted" if here else "Ready to install" if game in names else f"You don't have its game ({game}), or in another version"})
            if not found:
                out.append(one)
    return out


def psp(one, say, stop):
    path = Path(one["path"])
    files, home = psp_parts(path)[one["id"]], PSP / one["id"]
    if shutil.disk_usage(core.near(home)).free < sum(s for *_, s in files) + (100 << 20):
        raise core.Problem("There isn't enough room.")
    with contextlib.ExitStack() as stack, core.change(f"PSP: {one['label']}") as this:
        z = None if path.is_dir() else stack.enter_context(zipfile.ZipFile(path))
        if not home.exists():
            this.tree(home)
        for name, to, _ in files:
            if stop.is_set():
                raise core.Problem("Stopped. This one wasn't installed.")
            target = home / to
            if target.exists():
                this.keep(target)
            this.tree(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            with (z.open(name) if z else open(name, "rb")) as a, target.open("wb") as b:
                shutil.copyfileobj(a, b)


# ---------------------------------------------------------------- installing
def remember(one):
    core.write_atomic(SEEN, json.dumps(patches.load(SEEN) | {key(one["path"]): one["id"]}).encode())


def install(items, say, stop):
    """Everything that's new, older versions first. Returns a line about it."""
    core.check_idle()
    items = sorted((i for i in items if i["state"] == "new"), key=lambda i: (i["system"], i["id"], i["kind"] == "dlc", [int(n) for n in re.findall(r"\d+", i["version"])], i["path"]))
    done, trouble = 0, []
    for i in items:
        if stop.is_set():
            break
        say(f"{i['label']}...")
        try:
            {"ps3": ps3, "ps4": ps4, "psvita": vita, "psp": psp}[i["system"]](i, say, stop)
            if i["system"] != "psp":                           # that one can be seen by looking
                remember(i)
            done += 1
        except core.Problem as e:
            core.log(f"sony: {i['path']}: {e}")
            trouble.append(str(e))
            if stop.is_set():
                break
    if not done:
        raise core.Problem(trouble[0] if trouble else "Stopped. Nothing was installed.")
    core.menu_call("/reloadgames")
    return f"{done} installed" + (f", {len(trouble)} not: {trouble[0]}" if trouble else "")


def room(path, times, where):
    """Whether there's room on the drive it goes to, which a link can make another one."""
    need = path.stat().st_size * times + (500 << 20)
    if shutil.disk_usage(core.near(where)).free < need:
        raise core.Problem(f"There isn't enough room. This needs {core.size_text(need)} free while it works.")


def ours(command, say, stop):
    """Run a part of this file as a program of its own, so it can be stopped, with Batocera's tool doing the work."""
    code, said = tools.run([sys.executable, "-u", __file__, *command], lambda n: say(f"Installing... {n}%"), stop)
    if stop.is_set():
        raise core.Problem("Stopped. This one wasn't installed.")
    if code:
        raise core.Problem("Batocera's own tool couldn't install it. The file may be damaged, or need a licence file (.rap) next to it.")
    return said


def hdd():
    """Where RPCS3 keeps what's installed, as this Batocera has it."""
    if HDD.is_dir():
        return HDD
    raise core.Problem("Start any PS3 game once first, so RPCS3 makes its folders. Then try again." if starters.TOOLBOX.joinpath("ps3.toolbox").is_file() else
                       "Before Batocera 44, RPCS3 only takes these in its own window: press F1, open rpcs3-config under Applications, then File, Install Packages.")


def ps3(one, say, stop):
    path, packed = Path(one["path"]), ps3_games()[one["id"]][1]
    if packed:                                                 # a downloaded game in one file only sees what's in that file
        packed = core.real(packed)                             # a linked one is put together on its own drive
        room(path, 3, packed.parent)
        room(packed, 3, packed.parent)
        ours(["ps3", str(packed), one["id"], str(path)], say, stop)
        return
    place = hdd() / "game" / one["id"]
    room(path, 3, place)
    fix_vfs()
    fresh, began = not place.exists(), time.time() - 2
    licences = [f for f in path.parent.iterdir() if f.suffix.lower() in (".rap", ".edat") and one["id"] in f.name]
    with core.change(f"PS3: {one['label']}") as this:
        if fresh:
            this.tree(place)                                   # what was there before is a game or an older update: that can't be undone
        for file in (*licences, path):
            tools.run([BIN / "rpcs3", "--headless", "--installpkg", file], None, stop, {"XDG_CONFIG_HOME": str(core.CONFIGS), "XDG_CACHE_HOME": str(core.USERDATA / "system/cache")})
        if stop.is_set() or not came(place, began):
            raise core.Problem("Stopped. This one wasn't installed." if stop.is_set() else "RPCS3 couldn't install it. The file may be damaged or for another version of the game.")


def came(place, began):
    """Whether something was installed since: in the game's own folder, or in a new one next to it, as some DLC has."""
    return any(f.is_file() and f.stat().st_ctime >= began for f in place.rglob("*")) or \
        any(d.is_dir() and d.stat().st_ctime >= began and any(d.iterdir()) for d in place.parent.iterdir())


def fix_vfs():
    """Batocera points RPCS3 at the game's own file while a packed game runs. Point it back, as Batocera does at the next start."""
    file = RPCS3 / "vfs.yml"
    if file.is_file():
        text = file.read_text(errors="surrogateescape")
        new = re.sub(r"(?m)^(['\"]?/dev_hdd0/['\"]?\s*:).*$", lambda m: f"{m[1]} {HDD}/", text)
        if new != text:
            core.write_atomic(file, new.encode(errors="surrogateescape"))


def ps4(one, say, stop):
    path, game = Path(one["path"]), ps4_games()[one["id"]][1]
    if game.is_dir() and one["kind"] == "update":              # shadPS4 looks for an update next to the game's folder
        place = next((p for p in (game.with_name(f"{game.name}-{x}") for x in ("UPDATE", "patch")) if p.exists()), game.with_name(f"{game.name}-UPDATE"))
        # with a linked game, the update goes on the game's drive and gets a link of its own
        spot = core.real(place) if place.is_symlink() else core.real(game).with_name(place.name) if game.is_symlink() else place
        room(path, 3, spot)
        with core.change(f"PS4 update: {one['label']}") as this:
            for old in dict.fromkeys((place, spot)):
                if os.path.lexists(old):
                    this.keep(old)
            this.tree(spot)
            ours(["ps4-folder", str(path), str(spot)], say, stop)
            if spot != place:
                this.link(spot, place)
        return
    roms = core.ROMS / "ps4"
    room(path, 3, roms / "DLC" if one["kind"] == "dlc" else roms)
    if one["kind"] == "update":
        room(game, 1, roms)
    linked = game.is_symlink() and not game.is_dir() and core.real(game)
    ours(["ps4", one["id"], str(path), str(roms)], say, stop)
    if linked:
        back(game, linked, ps4_games().get(one["id"], (None, game))[1])


def back(link, old, new):
    """Batocera's tool puts the updated game where the link was. It goes to the game's own drive, and is linked again."""
    if new.is_symlink() or not new.is_file():
        return
    home, part = old.with_name(new.name), old.with_name(f".{core.SLUG}.zar")
    if home != old and home.exists():
        return
    try:
        shutil.copy2(new, part)
        part.replace(home)
    except OSError as e:                                       # it works from here too
        core.log(f"{new} stays there: {e!r}")
        part.unlink(missing_ok=True)
        return
    new.unlink()
    new.symlink_to(home)
    if home != old and not os.path.lexists(link):              # it got another name, and the tool took the old one away
        old.unlink()


def vita(one, say, stop):
    path, program = Path(one["path"]), BIN / "vita3k/Vita3K"
    if not program.exists() or not VITA_CONF.is_file():
        raise core.Problem("Start any PS Vita game once first, so Vita3K makes its settings. Then try again.")
    place = VITA / "patch" / one["id"] if one["kind"] == "update" else VITA / "addcont" / one["id"] / (one["content"] or "none")
    room(path, 3, place)
    with core.change(f"PS Vita: {one['label']}") as this:
        if place.exists():
            this.keep(place)
        this.tree(place)
        # it would go on to its menu, so it's closed as soon as it says how it went
        _, said = tools.run([program, "-w", "-f", "-l", "2", "-c", VITA_CONF, path], None, stop,
                            {"XDG_CONFIG_HOME": str(core.CONFIGS), "XDG_DATA_HOME": str(core.SAVES), "XDG_CACHE_HOME": str(core.USERDATA / "system/cache"), "SDL_JOYSTICK_HIDAPI": "0"},
                            rb"installed successfully|could not be decrypted|installation failed|before patch|Failed to|miniz error|Vitamin dump|not supported|not installing")
        if stop.is_set() or "installed successfully" not in said or not place.is_dir():
            raise core.Problem("Stopped. This one wasn't installed." if stop.is_set() else "Vita3K couldn't install it. It takes .zip and .vpk dumps with their licence inside.")


# ---------------------------------------------------------------- run as a program of its own, by ours()
def merge_ps3(packed, game, pkg):
    """Batocera's tool would name the result after the update, so its parts are used to put it in the game that's there."""
    tool, packed, pkg = toolbox("ps3"), Path(packed), Path(pkg)
    _, raps, edats = tool.scan_groups(str(pkg.parent))
    building = packed.with_name(f".{core.SLUG}.building")
    try:
        with tempfile.TemporaryDirectory(prefix=f".{core.SLUG}-", dir=packed.parent) as folder:
            tool.unsquashfs(str(packed), folder)
            tool.build_dev_hdd0([str(pkg)], os.path.join(folder, "dev_hdd0"), raps, edats, game)
            tool.create_squashfs(folder, str(building))
        building.replace(packed)
    finally:
        building.unlink(missing_ok=True)


def merge_ps4(game, pkg, roms):
    tool = toolbox("ps4")
    with tool.PkgReader(pkg) as reader:
        source = tool.PkgSource(pkg, reader.info())
    return 0 if tool.process_group(game, [source], roms, keep_sources=True, jobs=min(8, os.cpu_count() or 1)) else 1


def unpack_ps4(pkg, place):
    tool = toolbox("ps4")
    with tool.PkgReader(pkg) as reader:
        meter = tool.Progress(sum(i.size for i in reader.files))
        for item in reader.files:
            target = Path(place, *(p for p in item.path.split("/") if p not in ("", ".", "..")))
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("wb") as out:
                for piece in reader.read_file(item):
                    out.write(piece)
                    meter.advance(len(piece))


if __name__ == "__main__":
    sys.exit({"ps3": merge_ps3, "ps4": merge_ps4, "ps4-folder": unpack_ps4}[sys.argv[1]](*sys.argv[2:]))
