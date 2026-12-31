# SPDX-License-Identifier: GPL-2.0-or-later
"""Disc images: makes full copies of original Xbox discs, and Xbox games that are loose files, start in xemu, and shrinks CD and DVD games to .chd with the chdman
that comes with Batocera. An original is only deleted once its copy has been read back and holds exactly the same."""
import contextlib
import hashlib
import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import core
import discs
import doctor
import drive
import tools

SECTOR, PIECE = 2048, 1 << 20
# ---------------------------------------------------------------- original Xbox
MAGIC = b"MICROSOFT*XBOX*MEDIA"
GAME = 0x18300000                                              # where the game begins on a full copy, after the movie part


def used(f, base):
    """The parts of an Xbox disc with something in them: [(where, size)] counted from the start of the game part."""
    f.seek(base + 32 * SECTOR)
    head = f.read(SECTOR)
    if head[:20] != MAGIC:
        return None
    little = lambda data, at, n: int.from_bytes(data[at:at + n], "little")
    out, folders, seen = [(0, 33 * SECTOR)], [(little(head, 20, 4), little(head, 24, 4))], set()
    while folders:
        sector, size = folders.pop()
        if not size or sector in seen or size > 16 << 20:
            continue
        seen.add(sector)
        out.append((sector * SECTOR, size))
        f.seek(base + sector * SECTOR)
        table, todo, been = f.read(size), [0], set()
        while todo:
            at = todo.pop()
            if at in been or at + 14 > len(table) or table[at:at + 2] == b"\xff\xff":
                continue
            been.add(at)
            left, right, start, length = little(table, at, 2), little(table, at + 2, 2), little(table, at + 4, 4), little(table, at + 8, 4)
            todo += [x * 4 for x in (left, right) if x]
            if table[at + 12] & 0x10:
                folders.append((start, length))
            elif length:
                out.append((start * SECTOR, length))
    merged = []
    for at, size in sorted(out):
        end = at + -(-size // SECTOR) * SECTOR
        if merged and at <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([at, end])
    return [(a, b - a) for a, b in merged]


def xbox():
    """[{"path", "name", "size"}] of full Xbox disc copies, which xemu can't start."""
    here, out = core.systems(), []
    if "xbox" not in here or not here["xbox"][0].is_dir():
        return out
    for folder, files in core.walk(here["xbox"][0]):
        for name in files:
            path = folder / name
            if name.lower().endswith(".iso") and path.stat().st_size > GAME:
                with contextlib.suppress(OSError), path.open("rb") as f:
                    starts = [f.seek(at + 32 * SECTOR) and f.read(20) == MAGIC for at in (0, GAME)]
                    if starts == [False, True]:
                        out.append({"path": str(path), "name": core.nice(name), "size": path.stat().st_size})
    return out


def fix_xbox(game, keep, say, stop):
    """Take the game part out of a full copy, under the same name."""
    core.check_idle()
    path = core.real(game["path"])                             # a linked game is made ready on its own drive, and stays linked
    new = path.with_name(f".{core.SLUG}.iso")
    try:
        with path.open("rb") as f, new.open("w+b") as out:
            parts = used(f, GAME)
            if not parts or parts[-1][0] + parts[-1][1] > game["size"] - GAME:
                raise core.Problem("This copy is damaged or not finished, so it stays as it is.")
            total = sum(n for _, n in parts)
            if shutil.disk_usage(path.parent).free < total + (300 << 20):
                raise core.Problem(f"There isn't enough room. This needs {core.size_text(total)} free.")
            end = parts[-1][0] + parts[-1][1]
            out.truncate(-(-end // 65536) * 65536)             # what's empty on the disc takes no room, where the drive can do that
            sums = []
            for source, base, words in ((f, GAME, "Making it ready..."), (out, 0, "Checking it...")):
                if source is out:
                    out.flush()
                    if used(out, 0) != parts:
                        raise core.Problem("The new file didn't come out right, so nothing was changed.")
                sum_, done = hashlib.sha1(), 0
                for at, n in parts:
                    source.seek(base + at)
                    if source is f:
                        out.seek(at)
                    while n:
                        if stop.is_set():
                            raise core.Problem("Stopped. Nothing was changed.")
                        data = source.read(min(PIECE, n))
                        if not data:
                            raise core.Problem("This copy is damaged or not finished, so it stays as it is.")
                        sum_.update(data)
                        if source is f:
                            out.write(data)
                        n, done = n - len(data), done + len(data)
                        say(f"{words} {done * 100 // total}%")
                sums.append(sum_.digest())
            os.fsync(out.fileno())
        if sums[0] != sums[1]:
            raise core.Problem("The new file didn't come out right, so nothing was changed.")
        if keep:
            with core.change(f"Xbox: {game['name']}") as this:
                this.keep(path)
                this.tree(path)
                new.replace(path)
        else:
            new.replace(path)
    finally:
        new.unlink(missing_ok=True)
    return f"{game['name']} can be played now"


def xbox_folders():
    """[{"path", "name", "size"}] of games that are loose files, which xemu can't start."""
    here, out = core.systems(), []
    root = here["xbox"][0] if "xbox" in here else None
    top = sorted(root.iterdir()) if root and root.is_dir() else []
    linked = [d for d in top if d.is_symlink() and d.is_dir() and not any(f.name.lower() == "default.xbe" for f in d.iterdir())]     # folders of games on another drive
    for d in [*top, *(x for d in linked for x in sorted(d.iterdir()))]:
        spots = [d, *(x for x in sorted(d.iterdir()) if x.is_dir())] if d.is_dir() and not d.is_symlink() and not d.name.startswith(".") else []
        if home := next((x for x in spots if any(f.name.lower() == "default.xbe" for f in x.iterdir())), None):
            if not d.with_name(f"{d.name}.iso").exists():
                out.append({"path": str(home), "top": str(d), "name": core.nice(d.name), "size": sum(f.stat().st_size for f in home.rglob("*") if f.is_file())})
    return out


def lay_out(folder, sector):
    """Give every file its place on the disc: ((sector, size) of the folder's table, [(sector, bytes or file)], the next free sector)."""
    pieces, rows = [], []
    for p in sorted(folder.iterdir(), key=lambda p: p.name.upper()):
        name = p.name.encode("latin-1", "replace")
        if len(name) > 42 or p.is_symlink():
            raise core.Problem(f"{p.name} can't be on an Xbox disc, so nothing was made.")
        rows.append((p, name))
    if not rows:
        return (sector, SECTOR), [(sector, b"\xff" * SECTOR)], sector + 1
    order = shape(0, len(rows))
    # the console starts at the first entry, so that one has to be the middle of the tree
    where, at = {}, 0
    for row, _, _ in order:                                    # an entry never runs over the end of a sector
        n = -(-(14 + len(rows[row][1])) // 4) * 4
        if at // SECTOR != (at + n - 1) // SECTOR:
            at = -(-at // SECTOR) * SECTOR
        where[row], at = at, at + n
    size = -(-at // SECTOR) * SECTOR
    if size > 0xFFFF * 4:
        raise core.Problem(f"There are too many files in {folder.name} for an Xbox disc.")
    table, free = bytearray(b"\xff" * size), sector + size // SECTOR
    for row, left, right in order:
        p, name = rows[row]
        if p.is_dir():
            (start, length), more, free = lay_out(p, free)
            pieces += more
        else:
            start, length = free, p.stat().st_size
            if length >= 1 << 32:
                raise core.Problem(f"{p.name} is too big for an Xbox disc.")
            pieces.append((start, p))
            start, free = (start if length else 0), free + -(-length // SECTOR)
        entry_ = b"".join(n.to_bytes(k, "little") for n, k in ((where[left] // 4 if left is not None else 0, 2), (where[right] // 4 if right is not None else 0, 2), (start, 4), (length, 4),
                                                               (0x10 if p.is_dir() else 0x20, 1), (len(name), 1))) + name
        table[where[row]:where[row] + len(entry_)] = entry_
    return (sector, size), [(sector, bytes(table)), *pieces], free


def shape(first, end):
    """A balanced tree of the sorted entries first to end, the middle one first: [(entry, left, right)]."""
    if first >= end:
        return []
    mid = (first + end) // 2
    return [(mid, (first + mid) // 2 if first < mid else None, (mid + 1 + end) // 2 if mid + 1 < end else None), *shape(first, mid), *shape(mid + 1, end)]


def build_xbox(game, keep, say, stop):
    """Make a disc of loose files. The files are only deleted once the disc has been read back."""
    core.check_idle()
    folder, top = Path(game["path"]), Path(game["top"])
    final = top.with_name(f"{top.name}.iso")
    new = top.with_name(f".{core.SLUG}.iso")
    if shutil.disk_usage(top.parent).free < game["size"] + (300 << 20):
        raise core.Problem(f"There isn't enough room. This needs {core.size_text(game['size'])} free.")
    (root, size), pieces, end = lay_out(folder, 33)
    total, sums_ = max(1, sum(p.stat().st_size for _, p in pieces if isinstance(p, Path))), {}
    try:
        with new.open("w+b") as out:
            out.seek(32 * SECTOR)
            out.write((MAGIC + root.to_bytes(4, "little") + size.to_bytes(4, "little")).ljust(SECTOR - 20, b"\0") + MAGIC)
            for reading, words in ((False, "Making the disc..."), (True, "Checking it...")):
                done = 0
                for at, what in pieces:
                    out.seek(at * SECTOR)
                    if isinstance(what, bytes):
                        if reading and out.read(len(what)) != what:
                            raise core.Problem("The disc didn't come out right, so nothing was changed.")
                        reading or out.write(what)
                        continue
                    left, got = what.stat().st_size, hashlib.sha1()
                    with contextlib.ExitStack() as stack:
                        source = out if reading else stack.enter_context(what.open("rb"))
                        while left:
                            if stop.is_set():
                                raise core.Problem("Stopped. Nothing was changed.")
                            data = source.read(min(PIECE, left))
                            if not data:
                                raise core.Problem(f"{what.name} couldn't be read, so nothing was changed.")
                            got.update(data)
                            reading or out.write(data)
                            left, done = left - len(data), done + len(data)
                            say(f"{words} {done * 100 // total}%")
                    if sums_.setdefault(what, got.digest()) != got.digest():
                        raise core.Problem("The disc didn't come out right, so nothing was changed.")
                if not reading:
                    out.truncate(-(-end // 32) * 32 * SECTOR)
                    out.flush()
                    os.fsync(out.fileno())
        with core.change(f"Xbox: {game['name']}") if keep else contextlib.nullcontext() as this:
            if keep:
                this.keep(top)
                this.tree(final)
            new.replace(final)
    finally:
        new.unlink(missing_ok=True)
    if not keep:
        shutil.rmtree(top)
    core.menu_call("/reloadgames")
    return f"{game['name']} can be played now"


# ---------------------------------------------------------------- shrinking
# The emulators (and cores) in Batocera 42 and newer that open .chd. Others, like Tsugaru and FS-UAE, are left out.
OPENS = {"psx": ("libretro", "duckstation"), "ps2": ("pcsx2", "armsx2", "libretro/pcsx2"), "psp": ("ppsspp", "libretro"), "saturn": ("libretro",), "megacd": ("libretro",),
         "pcenginecd": ("libretro",), "pcfx": ("libretro",), "neogeocd": ("libretro",), "3do": ("libretro",), "dreamcast": ("libretro", "flycast"),
         "amigacd32": ("amiberry", "libretro/puae", "libretro/puae2021"), "amigacdtv": ("amiberry", "libretro/puae", "libretro/puae2021"),
         "cdi": ("libretro", "mame"), "fmtowns": ("libretro/mame", "mame")}
DVD = {"ps2": (), "psp": ("-hs", "2048")}                      # an .iso of these is a DVD to chdman; PPSSPP is fastest with small pieces
KINDS = (".cue", ".gdi", ".iso")


def opens(system, file):
    emulator, core_name = core.emulator_of(system, file)
    return emulator in OPENS[system] or f"{emulator}/{core_name}" in OPENS[system]


def scan():
    """[{"system", "path", "name", "files", "size", "on"}], the biggest first."""
    out, here = [], core.systems()
    if not drive.chdman():
        return out
    for system in OPENS:
        folder, ends = here.get(system, (None, ()))
        if ".chd" not in ends or not folder.is_dir():
            continue
        for where, files in core.walk(folder):
            low = {f.lower() for f in files}
            sheets = {f: doctor.parts(where / f) for f in files if f.lower().endswith((".cue", ".gdi"))}
            owned = [p.lower() for names in sheets.values() for p in names]
            for f in files:
                path, stem = where / f, Path(f).stem
                if not f.lower().endswith(KINDS) or f"{stem.lower()}.chd" in low or f"{stem.lower()}.sbi" in low or path.is_symlink():
                    continue
                parts = sheets.get(f, [])
                if parts and any("/" in p or p.lower() not in low or owned.count(p.lower()) > 1 for p in parts) or not parts and (f in sheets or f.lower() in owned):
                    continue
                names = [n for n in files if n.lower() in {p.lower() for p in parts}]
                if any((where / n).is_symlink() for n in names):
                    continue
                size = sum((where / n).stat().st_size for n in (f, *names))
                if size > PIECE and opens(system, f):
                    out.append({"system": system, "path": str(path), "name": core.nice(f) + (f" (Disc {d[2]})" if (d := discs.disc_number(stem)) else ""),
                                "files": [f, *names], "size": size, "on": True})
    return sorted(out, key=lambda g: -g["size"])


def sums(paths, stop):
    got = hashlib.sha1()
    for p in paths:
        with Path(p).open("rb") as f:
            while data := f.read(PIECE):
                got.update(data)
                if stop.is_set():
                    raise core.Problem("Stopped.")
    return got.digest()


def same(path, chd, parts, folder, tool, stop):
    """Take the new file apart again, and compare every byte with the original."""
    kind = path.suffix.lower()
    if kind == ".gdi":
        code, _ = tools.run([tool, "extractcd", "-i", chd, "-o", folder / "back.gdi"], None, stop)
        back = [folder / n for n in doctor.parts(folder / "back.gdi")] if code == 0 else []
        # tracks may come back with empty sectors at the end, which the disc's index accounts for
        return len(back) == len(parts) and all(begins(b, p, stop) for b, p in zip(back, parts))
    if kind == ".iso":
        dvd = drive_kind(chd, tool, stop) == "dvd"
        back = folder / "back.iso"
        code, _ = tools.run([tool, "extractdvd" if dvd else "extractcd", "-i", chd, "-o", back if dvd else folder / "back.cue", *(() if dvd else ("-ob", back))], None, stop)
        return code == 0 and sums([back], stop) == sums([path], stop)
    code, _ = tools.run([tool, "extractcd", "-i", chd, "-o", folder / "back.cue", "-ob", folder / "back.bin"], None, stop)
    return code == 0 and sums([folder / "back.bin"], stop) == sums(parts, stop)


def drive_kind(chd, tool, stop):
    return "dvd" if re.search(r"Tag='DVD ", tools.run([tool, "info", "-i", chd], None, stop)[1]) else "cd"


def begins(a, b, stop):
    """Whether one file starts with the other, with only zeros after it."""
    with a.open("rb") as x, b.open("rb") as y:
        while True:
            if stop.is_set():
                raise core.Problem("Stopped.")
            p, q = x.read(PIECE), y.read(PIECE)
            n = min(len(p), len(q))
            if p[:n] != q[:n] or p[n:].strip(b"\0") or q[n:].strip(b"\0"):
                return False
            if not p and not q:
                return True


def shrink_one(g, say, stop):
    path, tool = Path(g["path"]), drive.chdman()
    where, final = path.parent, path.with_suffix(".chd")
    if shutil.disk_usage(where).free < g["size"] * 2 + (300 << 20):
        raise core.Problem(f"There isn't enough room. This needs {core.size_text(g['size'] * 2)} free while it works.")
    by_name = {f.lower(): where / f for f in g["files"]}
    parts = [by_name[p.lower()] for p in doctor.parts(path)] if path.suffix.lower() != ".iso" else []
    parts = list(dict.fromkeys(parts))
    dvd = path.suffix.lower() == ".iso" and g["system"] in DVD
    with tempfile.TemporaryDirectory(prefix=f".{core.SLUG}-", dir=where) as folder:
        folder = Path(folder)
        chd = folder / "new.chd"
        code, _ = tools.run([tool, "createdvd" if dvd else "createcd", "-i", path, "-o", chd, *(DVD[g["system"]] if dvd else ())], lambda n: say(f"Shrinking... {n}%"), stop)
        if stop.is_set():
            raise core.Problem("Stopped.")
        if code or not chd.exists():
            raise core.Problem("it couldn't be read, so it may be damaged")
        say("Checking it...")
        if not same(path, chd, parts, folder, tool, stop):
            raise core.Problem("Stopped." if stop.is_set() else "the copy wasn't exactly the same")
        size = chd.stat().st_size
        if size >= g["size"]:
            raise core.Problem("it doesn't get any smaller")
        chd.replace(final)
    listed = playlists(g["system"], where, path.name, final.name)
    if not listed:
        entry(g["system"], path, final)
    settings(g["system"], path.name, final.name)
    for f in g["files"]:
        (where / f).unlink(missing_ok=True)
    return g["size"] - size


def playlists(system, where, old, new):
    """Point playlists at the new file. Returns whether there were any."""
    found, root = False, core.systems()[system][0]
    for folder in {where, where.parent if where != root else where}:
        for m3u in folder.glob("*.m3u"):
            entries, _ = discs.read_playlist(m3u)
            lines = [str(Path(e).with_name(new)) if (discs.find_file(folder, e) or Path()) == where / old else e for e in entries]
            if lines != entries:
                core.write_atomic(m3u, b"".join(os.fsencode(x) + b"\n" for x in lines))
                found = True
    return found


def entry(system, old, new):
    """The game's place in the list, with its artwork, now for the new file."""
    game = discs.gamelist_entry({"root": str(core.systems()[system][0]), "playlist": str(new), "discs": [str(old)]})
    title = title_of(system, old)
    if title:
        game.find("name").text = title
    root = ET.Element("gameList")
    root.append(game)
    with contextlib.suppress(UnicodeError):
        core.menu_call(f"/addgames/{system}", ET.tostring(root, encoding="utf-8"), "application/xml")


def title_of(system, path):
    root = core.systems()[system][0]
    with contextlib.suppress(OSError, ET.ParseError):
        wanted = "./" + path.relative_to(root).as_posix()
        return next((g.findtext("name") for g in ET.parse(root / "gamelist.xml").getroot().iter("game") if (g.findtext("path") or "").strip() == wanted), None)
    return None


def settings(system, old, new):
    before, after, now = core.game_prefix(system, old) + ".", core.game_prefix(system, new) + ".", core.conf_all()
    if changes := {after + k[len(before):]: v for k, v in now.items() if k.startswith(before)} | {k: None for k in now if k.startswith(before)}:
        core.conf_edit(changes)


def shrink(games, say, stop):
    """Shrink every game that's ticked. Returns a line about it."""
    core.check_idle()
    games, done, saved, trouble = [g for g in games if g["on"]], 0, 0, []
    for i, g in enumerate(games):
        if stop.is_set():
            break
        head = f"{i + 1} of {len(games)}. " if len(games) > 1 else ""
        try:
            saved += shrink_one(g, lambda text, head=head: say(head + text), stop)
            done += 1
        except core.Problem as e:
            core.log(f"shrink {g['path']}: {e}")
            if stop.is_set():
                break
            trouble.append(f"{g['name']}: {e}")
            if "enough room" in str(e):
                break
    core.menu_call("/reloadgames")
    if not done:
        raise core.Problem((trouble[0] if trouble else "Stopped.") + "|Your games are as they were.")
    return f"{done} game{'s' if done > 1 else ''} shrunk. That freed {core.size_text(saved)}." + (f"|These stay as they were: {', '.join(trouble[:4])}" if trouble else "")
