# SPDX-License-Identifier: GPL-2.0-or-later
"""Multi-disc games: finds the discs that belong together and writes the .m3u playlist that makes them one game."""
import contextlib
import copy
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import core

# Systems whose emulators swap discs from a playlist. PS2 isn't one: PCSX2 on its own can't open them.
WANTED = {"psx": "PlayStation", "saturn": "Saturn", "megacd": "Mega CD", "segacd": "Sega CD", "dreamcast": "Dreamcast",
          "pcenginecd": "PC Engine CD", "pcfx": "PC-FX", "gamecube": "GameCube", "3do": "3DO"}
BEST = (".chd", ".cue", ".gdi", ".rvz", ".ccd", ".iso", ".gcz", ".ciso", ".gcm", ".mds", ".cdi", ".toc")
DISC = re.compile(r"[\s_.-]*[\(\[]?(?<![a-z0-9])(?:dis[ck]|cd)[\s_.-]*(\d{1,2}|[a-d]|one|two|three|four)(?:\s*(?:of|/)\s*(\d{1,2}))?(?![a-z0-9])[\)\]]?", re.I)
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "a": 1, "b": 2, "c": 3, "d": 4}


def disc_number(name):
    """(what's before the disc number, what's after, number, how many there are) or None. "Disc 1" must be there in so many words."""
    hits = list(DISC.finditer(name))
    if not hits:
        return None
    m = hits[-1] if len(hits) == 1 or "(" in hits[-1].group(0) else hits[0]
    n = m.group(1).lower()
    before, after = name[:m.start()].strip(), name[m.end():].strip()
    return (before, after, WORDS.get(n) or int(n), int(m.group(2) or 0)) if before else None


def read_playlist(path):
    """(entries, needs tidying). Tidy means plain UTF-8 text with Linux line endings."""
    raw = Path(path).read_bytes()
    text = raw.removeprefix(b"\xef\xbb\xbf")
    lines = [os.fsdecode(line).strip() for line in text.replace(b"\r", b"\n").split(b"\n")]
    return [x for x in lines if x and not x.startswith("#")], raw != text or b"\r" in raw or b"\\" in raw


def find_file(folder, entry):
    """The file a playlist line means, also when only capitals or slashes are off."""
    here = Path(folder)
    entry = entry.replace("\\", "/")
    if entry.startswith("/"):
        return Path(entry) if Path(entry).exists() else None
    for part in entry.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            here = here.parent
            continue
        if not (here / part).exists():
            part = next((n for n in (os.listdir(here) if here.is_dir() else ()) if n.lower() == part.lower()), None)
            if not part:
                return None
        here = here / part
    return here if here.is_file() else None


def scan():
    """Every multi-disc game that needs something, as a list of findings to show and to give to fix()."""
    found = []
    for system, (folder, extensions) in core.systems().items():
        if system in WANTED and ".m3u" in extensions and folder.is_dir():
            try:
                found += scan_system(system, folder, extensions)
            except OSError as e:
                core.log(f"scan {system}: {e!r}")
    return sorted(found, key=lambda f: (not f["on"], f["name"].lower()))


def apart():
    """PS2 games on several discs. PCSX2 takes no playlist, but it can change discs itself: worth saying, nothing to fix."""
    folder, extensions = core.systems().get("ps2", (None, ()))
    try:
        return [f for f in scan_system("ps2", folder, extensions) if f["kind"] == "new"] if folder and folder.is_dir() else []
    except OSError as e:
        core.log(f"scan ps2: {e!r}")
        return []


def scan_system(system, root, extensions):
    listed, playlists, discs = set(), [], {}
    for folder, files in core.walk(root):
        for name in files:
            path = folder / name
            if path.suffix.lower() == ".m3u":
                playlists.append(path)
            elif path.suffix.lower() in extensions and path.suffix.lower() in BEST and (d := disc_number(path.stem)):
                # discs in a folder each ("Game (Disc 1)/Game (Disc 1).cue") belong to the folder above
                own = folder != root and disc_number(folder.name) is not None
                home = folder.parent if own else folder
                discs.setdefault((home, d[0].lower()), []).append((path, d))
    broken = []
    for path in playlists:
        entries, untidy = read_playlist(path)
        files = [find_file(path.parent, e) for e in entries]
        listed.update(f.resolve() for f in files if f)
        exact = all(f and (path.parent / e).exists() for f, e in zip(files, entries))
        if entries and all(files) and exact and not untidy:
            continue
        broken.append((path, entries, files))
    found, taken = [], {}
    for (home, _), group in discs.items():
        for finding in make_sets(system, root, home, group):
            taken[Path(finding["playlist"])] = finding
            if {f.resolve() for f in map(Path, finding["discs"])} & listed:
                continue                                       # an existing playlist has them already
            found.append(finding)
    for path, entries, files in broken:
        base = {"system": system, "root": str(root), "playlist": str(path), "name": path.stem, "kind": "repair"}
        if entries and all(files):
            found.append(base | {"discs": [str(f) for f in files], "on": True, "why": "Its playlist has wrong line endings or names"})
        elif path in taken and taken[path]["on"]:
            found = [f for f in found if f is not taken[path]]
            found.append(taken[path] | {"kind": "repair", "why": "Its playlist points at files that aren't there"})
        else:
            gone = next((e for e, f in zip(entries, files) if not f), "")
            found.append(base | {"discs": [], "on": False, "stuck": True,
                                 "why": f"Its playlist wants {gone}, which isn't there" if gone else "Its playlist is empty"})
    return found


def make_sets(system, root, home, group):
    """Turn discs that start with the same words into findings."""
    by_tail = {}
    for path, d in group:
        by_tail.setdefault(re.sub(r"\s+", " ", d[1].lower()), []).append((path, d))
    sets = [(items, True) for items in by_tail.values() if len({d[2] for _, d in items}) > 1]
    lonely = [items[0] for items in by_tail.values() if len({d[2] for _, d in items}) == 1]
    # "(Disc 1) (Leon)" and "(Disc 2) (Claire)": probably one game, but the player should look
    if len(lonely) > 1 and len({d[2] for _, d in lonely}) == len(lonely) and not sets:
        sets.append((lonely, False))
    for items, sure in sets:
        chosen = {}
        for path, d in sorted(items, key=lambda x: BEST.index(x[0].suffix.lower())):
            chosen.setdefault(d[2], (path, d))                 # the same disc in two formats: the better one
        numbers = sorted(chosen)
        first = chosen[numbers[0]][1]
        total = max([numbers[-1]] + [d[3] for _, d in chosen.values()])
        missing = [n for n in range(1, total + 1) if n not in chosen]
        name = f"{first[0]} {first[1]}".strip() if sure else first[0]
        name = re.sub(r"\s{2,}", " ", name).strip(" -_.")
        yield {"system": system, "root": str(root), "playlist": str(home / f"{name}.m3u"), "name": name, "kind": "new",
               "discs": [str(chosen[n][0]) for n in numbers], "on": sure and not missing,
               "why": "Disc " + " and ".join(map(str, missing)) + (" is" if len(missing) == 1 else " are") + " missing" if missing
               else f"{len(numbers)} discs" if sure else "The disc names differ, so check they belong together"}


# ---------------------------------------------------------------- fixing
STATE = re.compile(r"\.state(\d+|\.auto)?(\.png)?$|\.(auto|\d+)\.png$", re.I)


def newest_saves(system, stems):
    """{ending: file} of the save files (not save states) the discs had, the most recently played disc winning."""
    folder, found = core.SAVES / system, {}
    if folder.is_dir():
        for path in folder.iterdir():
            for stem in stems:
                end = path.name[len(stem):]
                if path.name.startswith(stem + ".") and path.is_file() and not STATE.search(end) and path.stat().st_size:
                    if end not in found or path.stat().st_mtime > found[end].stat().st_mtime:
                        found[end] = path
    return found


def gamelist_entry(finding):
    """Disc 1's entry from the game list, made over for the playlist, so art and playtime carry on."""
    root, playlist = Path(finding["root"]), Path(finding["playlist"])
    rel = lambda p: "./" + Path(p).relative_to(root).as_posix()
    game = None
    try:
        wanted = {rel(d) for d in finding["discs"]}
        games = [g for g in ET.parse(root / "gamelist.xml").getroot().iter("game") if (g.findtext("path") or "").strip() in wanted]
        game = next((g for g in games if g.findtext("image")), games[0] if games else None)
    except (OSError, ET.ParseError):
        pass
    game = copy.deepcopy(game) if game is not None else ET.Element("game")
    for tag in ("path", "name", "multidisk", "hash", "md5", "crc32", "cheevosHash", "cheevosId"):
        for old in game.findall(tag):
            game.remove(old)
    ET.SubElement(game, "path").text = rel(playlist)
    ET.SubElement(game, "name").text = core.nice(playlist.name)
    return game


def fix(findings):
    """Write the playlists, and bring each game's save, settings and artwork along. Returns a line about it."""
    core.check_idle()
    findings = [f for f in findings if f["discs"]]
    if not findings:
        return "Nothing to do"
    title = f"Multi-disc: {findings[0]['name']}" if len(findings) == 1 else f"Multi-disc: {len(findings)} games"
    lists, saves = {}, 0
    with core.change(title) as this:
        for f in findings:
            playlist = Path(f["playlist"])
            lines = [Path(os.path.relpath(d, playlist.parent)).as_posix() for d in f["discs"]]
            this.write(playlist, b"".join(os.fsencode(line) + b"\n" for line in lines))
            if f["kind"] == "new":
                lists.setdefault(f["system"], []).append(gamelist_entry(f))
                saves += carry_over(this, f)
    for system, games in lists.items():
        root = ET.Element("gameList")
        root.extend(games)
        with contextlib.suppress(UnicodeError):
            core.menu_call(f"/addgames/{system}", ET.tostring(root, encoding="utf-8"), "application/xml")
    n = len(findings)
    return f"{n} game{'s are' if n > 1 else ' is'} ready" + (f", and {saves} save{'s' if saves > 1 else ''} came along" if saves else "")


def carry_over(this, f):
    """Emulators name saves and settings after the file that's started, which is now the playlist."""
    system, playlist = f["system"], Path(f["playlist"])
    count = 0
    for end, src in newest_saves(system, [Path(d).stem for d in f["discs"]]).items():
        dst = src.with_name(playlist.stem + end)
        if not dst.exists():
            this.copy(src, dst)
            count = 1
    now, new = core.conf_all(), {}
    prefix = core.game_prefix(system, playlist.name)
    for disc in reversed(f["discs"]):                          # disc 1 last, so its settings win
        old = core.game_prefix(system, Path(disc).name) + "."
        new.update({f"{prefix}.{k[len(old):]}": v for k, v in now.items() if k.startswith(old)})
    this.conf({k: v for k, v in new.items() if k not in now})
    return count
