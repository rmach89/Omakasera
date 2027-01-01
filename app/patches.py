# SPDX-License-Identifier: GPL-2.0-or-later
"""Fan translations and ROM hacks: applies a patch to a copy of a game, which then is a game of its own.
Reads .ips, .ebp, .bps, .ups, .ppf and .xdelta/.vcdiff patches, also straight out of an archive."""
import contextlib
import hashlib
import json
import mmap
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
import zlib
from pathlib import Path, PurePosixPath

import core
import textures

DROP = core.CONTENT / "patches"
DONE, SUMS = core.DATA / "patched.json", core.DATA / "crc.json"
KINDS = (".ips", ".ebp", ".bps", ".ups", ".ppf", ".xdelta", ".xdelta3", ".vcdiff", ".vcd", ".xd", ".delta")
CARTS = {"nes": ".nes .unf .unif", "fds": ".fds", "snes": ".sfc .smc", "n64": ".z64 .n64 .v64", "gb": ".gb", "gbc": ".gbc .gb", "gba": ".gba", "nds": ".nds",
         "megadrive": ".md .gen .bin .smd", "sega32x": ".32x", "mastersystem": ".sms", "gamegear": ".gg", "pcengine": ".pce", "virtualboy": ".vb",
         "wswan": ".ws", "wswanc": ".wsc", "ngp": ".ngp", "ngpc": ".ngc", "pokemini": ".min", "atari2600": ".a26 .bin", "atari7800": ".a78", "lynx": ".lnx"}
DISCS = {s: ".cue .chd .iso .img .bin" for s in ("psx", "segacd", "megacd", "saturn", "pcenginecd", "ps2", "psp", "gamecube", "wii", "dreamcast")}
CD = ("psx", "segacd", "megacd", "saturn", "pcenginecd")


def load(file):
    try:
        return json.loads(file.read_text())
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- the formats
class Bad(core.Problem):
    pass


def number(data, at):
    """BPS and UPS numbers."""
    value, shift = 0, 1
    while True:
        b = data[at]
        at += 1
        value += (b & 0x7F) * shift
        if b & 0x80:
            return value, at
        shift <<= 7
        value += shift


def ips(source, patch):
    out, at = bytearray(source), 5
    while patch[at:at + 3] != b"EOF" or len(patch) - at > 6 and patch[at + 3:at + 4] != b"{" and len(patch) - at != 3:
        where, size = int.from_bytes(patch[at:at + 3], "big"), int.from_bytes(patch[at + 3:at + 5], "big")
        at += 5
        if at > len(patch):
            raise Bad("This patch is damaged or unfinished.")
        if size:
            data = patch[at:at + size]
            at += size
        else:
            data = patch[at + 2:at + 3] * int.from_bytes(patch[at:at + 2], "big")
            at += 3
        if where > len(out):
            out.extend(bytes(where - len(out)))
        out[where:where + len(data)] = data
    if len(patch) - at == 6:                                   # a shorter game
        del out[int.from_bytes(patch[at + 3:at + 6], "big"):]
    return out


def sums(patch):
    """(source size, target size, source CRC, target CRC) of a BPS or UPS."""
    a, at = number(patch, 4)
    b, at = number(patch, at)
    return a, b, int.from_bytes(patch[-12:-8], "little"), int.from_bytes(patch[-8:-4], "little")


def bps(source, patch, out):
    at = 4
    for _ in range(2):
        _, at = number(patch, at)
    size, at = number(patch, at)
    at += size
    pos = src = dst = 0
    end = len(patch) - 12
    while at < end:
        n, at = number(patch, at)
        kind, n = n & 3, (n >> 2) + 1
        if kind == 0:
            out[pos:pos + n] = source[pos:pos + n]
        elif kind == 1:
            out[pos:pos + n] = patch[at:at + n]
            at += n
        else:
            move, at = number(patch, at)
            move = -(move >> 1) if move & 1 else move >> 1
            if kind == 2:
                src += move
                out[pos:pos + n] = source[src:src + n]
                src += n
            else:
                dst += move
                repeat(out, dst, pos, n)
                dst += n
        pos += n


def repeat(out, start, pos, n):
    """Copy inside the new file, where the piece may run into itself."""
    if start < 0 or start >= pos:
        raise Bad("This patch is damaged.")
    gap = pos - start
    piece = bytes(out[start:start + min(gap, n)])
    out[pos:pos + n] = piece if n <= gap else (piece * -(-n // gap))[:n]


def ups(source, patch, out):
    size, at = len(source), 4
    for _ in range(2):
        _, at = number(patch, at)
    both = min(size, len(out))
    out[:both] = source[:both]
    pos, end = 0, len(patch) - 12
    while at < end:
        skip, at = number(patch, at)
        pos += skip
        stop = patch.index(b"\0", at)
        for b in patch[at:stop]:
            if pos < len(out):
                out[pos] = (source[pos] if pos < size else 0) ^ b
            pos += 1
        at = stop + 1
        pos += 1


def ppf(out, patch):
    """Works on the copy itself."""
    kind = patch[:4]
    old, check = False, None
    if patch[:5] == b"PPF10":
        at = 56
    elif patch[:5] == b"PPF20":
        at, check = 1084, 0x9320
    elif patch[:5] == b"PPF30":
        at, old = 60, bool(patch[58])
        if patch[57]:
            at, check = 1084, 0x80A0 if patch[56] else 0x9320
    else:
        raise Bad(f"This is a kind of patch Omakasera doesn't know ({kind!r}).")
    if check and bytes(out[check:check + 1024]) != patch[at - 1024:at]:
        raise Bad("This patch is for another version of the game.")
    wide, end = 8 if patch[:5] == b"PPF30" else 4, patch.rfind(b"@BEGIN_FILE_ID.DIZ")
    end = end if end > 0 else len(patch)
    while at + wide < end:
        where, n = int.from_bytes(patch[at:at + wide], "little"), patch[at + wide]
        at += wide + 1
        if where + n > len(out):
            raise Bad("This patch is for another version of the game.")
        out[where:where + n] = patch[at:at + n]
        at += n * (2 if old else 1)


def vint(data, at):
    value = 0
    while True:
        b = data[at]
        at += 1
        value = value << 7 | b & 0x7F
        if not b & 0x80:
            return value, at


def code_table():
    """The standard one: 256 entries of up to two (what, size, mode). 1 add, 2 run, 3 copy."""
    t = [((2, 0, 0), None)] + [((1, n, 0), None) for n in range(18)]
    t += [((3, n, m), None) for m in range(9) for n in (0, *range(4, 19))]
    t += [((1, a, 0), (3, c, m)) for m in range(6) for a in range(1, 5) for c in (4, 5, 6)]
    t += [((1, a, 0), (3, 4, m)) for m in (6, 7, 8) for a in range(1, 5)]
    return t + [((3, 4, m), (1, 1, 0)) for m in range(9)]


@contextlib.contextmanager
def unpackers(patch, at):
    """What unpacks the three kinds of data in an xdelta patch: each takes the next piece and how big it gets."""
    try:
        import lzma                                            # Batocera's Python only has it from 42 on, on a PC
    except ImportError:
        pass
    else:
        def one(box):
            def more(piece, full):
                part = b""
                while len(part) < full:
                    new = box.decompress(piece, full - len(part))
                    if not new and not piece:
                        break
                    part, piece = part + new, b""
                return part
            return more
        try:
            yield [one(lzma.LZMADecompressor(lzma.FORMAT_XZ)) for _ in range(3)]
        except lzma.LZMAError:
            raise Bad("This patch is damaged or unfinished.") from None
        return
    if not shutil.which("xz"):
        raise Bad("This xdelta patch is packed in a way Omakasera can't read.")
    with contextlib.ExitStack() as stack:                      # Batocera's own xz instead, which wants all the pieces at once
        files = [stack.enter_context(tempfile.TemporaryFile()) for _ in range(3)]
        for *_, packed, parts in pieces(patch, at):
            for i, part in enumerate(parts):
                if packed >> i & 1:
                    files[i].write(part[vint(part, 0)[1]:])
        boxes = []
        for f in files:
            f.seek(0)
            boxes.append(stack.enter_context(subprocess.Popen(["xz", "-dc"], stdin=f, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)))
            stack.callback(boxes[-1].kill)
        yield [lambda piece, full, box=box: box.stdout.read(full) for box in boxes]


def pieces(patch, at):
    """Every window as it is in the patch: (flags, segment size, segment place, new size, checksum, which parts are packed, parts)."""
    while at < len(patch):
        how, at = patch[at], at + 1
        seg = place = 0
        if how & 3:
            seg, at = vint(patch, at)
            place, at = vint(patch, at)
        _, at = vint(patch, at)
        new, at = vint(patch, at)
        packed, at = patch[at], at + 1
        sizes = []
        for _ in range(3):
            n, at = vint(patch, at)
            sizes.append(n)
        check = None
        if how & 4:
            check, at = int.from_bytes(patch[at:at + 4], "big"), at + 4
        parts = []
        for n in sizes:
            parts.append(patch[at:at + n])
            at += n
        yield how, seg, place, new, check, packed, parts


def windows(patch):
    """Every window of an xdelta patch: (flags, segment size, segment place, new size, checksum, data, instructions, addresses)."""
    if patch[:3] != b"\xd6\xc3\xc4":
        raise Bad("This isn't an xdelta patch, or it's for an old version of xdelta.")
    flags, at, second = patch[4], 5, 0
    if flags & 1:
        second, at = patch[at], at + 1
        if second != 2:
            raise Bad("This xdelta patch is packed in a way Omakasera can't read.")
    if flags & 2:
        raise Bad("This xdelta patch is packed in a way Omakasera can't read.")
    if flags & 4:
        n, at = vint(patch, at)
        at += n
    if not any(w[5] for w in pieces(patch, at)):
        yield from ((*w[:5], *w[6]) for w in pieces(patch, at))
        return
    if not second:
        raise Bad("This patch is damaged or unfinished.")
    with unpackers(patch, at) as unpack:
        for *window, packed, parts in pieces(patch, at):
            for i, part in enumerate(parts):
                if packed >> i & 1:
                    full, start = vint(part, 0)
                    parts[i] = unpack[i](part[start:], full)
                    if len(parts[i]) != full:
                        raise Bad("This patch is damaged or unfinished.")
            yield *window, *parts


def xdelta(source, patch, out):
    table, base = code_table(), 0
    for how, seg, place, new, check, data, inst, addr in windows(patch):
        frm = source if how & 1 else out
        near, same, slot = [0] * 4, [0] * 768, 0
        pos = d = i = a = 0
        while i < len(inst):
            i += 1
            for op in table[inst[i - 1]]:
                if not op:
                    continue
                what, n, mode = op
                if not n:
                    n, i = vint(inst, i)
                here = base + pos
                if what == 1:
                    out[here:here + n] = data[d:d + n]
                    d += n
                elif what == 2:
                    out[here:here + n] = data[d:d + 1] * n
                    d += 1
                else:
                    if mode < 6:
                        where, a = vint(addr, a)
                        where = where if mode == 0 else seg + pos - where if mode == 1 else near[mode - 2] + where
                    else:
                        where, a = same[(mode - 6) * 256 + addr[a]], a + 1
                    near[slot], slot, same[where % 768] = where, (slot + 1) % 4, where
                    first = max(0, min(n, seg - where))
                    if first:
                        out[here:here + first] = frm[place + where:place + where + first]
                    if n > first:
                        repeat(out, base + where + first - seg, here + first, n - first)
                pos += n
        if pos != new or check is not None and zlib.adler32(out[base:base + new]) != check:
            raise Bad("This patch is for another version of the game.")
        base += new


# ---------------------------------------------------------------- games
def systems():
    """The systems a patch can be for, that have games here."""
    here = core.systems()
    return [s for s in (*CARTS, *DISCS) if s in here and games(s, first=True)]


def games(system, first=False):
    here = core.systems()
    if system not in here or not here[system][0].is_dir():
        return []
    good = tuple((CARTS.get(system) or DISCS[system]).split()) + ((".zip",) if system in CARTS else ())
    out = []
    for folder, files in core.walk(here[system][0]):
        sheets = any(f.lower().endswith(".cue") for f in files)
        out += [folder / f for f in files if f.lower().endswith(good) and not (sheets and system in DISCS and f.lower().endswith((".bin", ".img")))]
        if first and out:
            break
    return sorted(out, key=lambda p: p.name.lower())


def rom(system, path):
    """(ending, bytes) of a cartridge game, N64 ones in the byte order patches are made for."""
    path = Path(path)
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.lower().endswith(tuple(CARTS[system].split()))), None)
            if not name:
                raise core.Problem("There's no game in that .zip.")
            data, ending = z.read(name), Path(name).suffix.lower()
    else:
        data, ending = path.read_bytes(), path.suffix.lower()
    if system == "n64":
        if data[:4] == b"\x37\x80\x40\x12":
            out = bytearray(len(data))
            out[0::2], out[1::2] = data[1::2], data[0::2]
            data = bytes(out)
        elif data[:4] == b"\x40\x12\x37\x80":
            out = bytearray(len(data))
            for i in range(4):
                out[i::4] = data[3 - i::4]
            data = bytes(out)
        ending = ".z64"
    return ending, data


def shapes(system, data):
    """A SNES or NES game with and without the extra header some patches were made for: (data, bytes to take off or put back after)."""
    out = [(data, b"")]
    if system == "snes":
        out.append((data[512:], data[:512]) if len(data) % 1024 == 512 else (bytes(512) + data, None))
    return out


def crc_index(sizes):
    """{(size, CRC): (system, game)} of the cartridge games that have one of these sizes."""
    seen, now, found = load(SUMS), {}, {}
    for system in CARTS:
        for path in games(system):
            with contextlib.suppress(OSError, zipfile.BadZipFile, core.Problem):
                s = path.stat()
                key = f"{path}|{s.st_size}|{s.st_mtime_ns}"
                if path.suffix.lower() == ".zip":
                    with zipfile.ZipFile(path) as z:
                        size = next((i.file_size for i in z.infolist() if i.filename.lower().endswith(tuple(CARTS[system].split()))), 0)
                else:
                    size = s.st_size
                if not {size, size - 512, size + 512} & sizes:
                    continue
                if key not in seen:
                    seen[key] = [[len(d), zlib.crc32(d)] for d, _ in shapes(system, rom(system, path)[1])]
                now[key] = seen[key]
                for pair in seen[key]:
                    found.setdefault(tuple(pair), (system, path))
    if now:
        core.write_atomic(SUMS, json.dumps(seen).encode())
    return found


# ---------------------------------------------------------------- what's there
def scan():
    """[{"path", "inside", "name", "kind", "game": (system, path) or None, "notes", "problem", "made"}]"""
    out, done = [], load(DONE)
    for path in sorted(core.everything(DROP)) if DROP.is_dir() else ():
        ending = path.suffix.lower()
        if path.name.startswith((".", "_")) or not path.is_file() or ending not in (*KINDS, *textures.ARCHIVES):
            continue
        base = {"path": str(path), "inside": None, "name": path.stem, "kind": ending, "game": None, "notes": "", "problem": None, "made": None}
        key = f"{path.name}|{path.stat().st_size}"
        if ending in KINDS:
            out.append(base | {"key": key})
            continue
        try:
            names = [n for n, _ in textures.contents(path) if textures.safe(n)]
            inner = [n for n in names if n.lower().endswith(KINDS)]
            if not inner:
                raise core.Problem("There's no patch in it that Omakasera knows.")
            notes = "\n".join(textures.read_inside(path, n)[:200_000] for n in names if n.lower().endswith((".txt", ".md", ".nfo")))
            for n in inner:
                stem = PurePosixPath(n).stem
                out.append(base | {"inside": n, "kind": PurePosixPath(n).suffix.lower(), "name": path.stem if len(inner) == 1 else stem, "notes": notes, "key": f"{key}|{n}"})
        except core.Problem as e:
            out.append(base | {"problem": str(e), "key": key})
    exact = {}
    for p in out:
        p["name"] = " ".join(re.sub(r"[_+]+", " ", p["name"]).split())
        made = done.get(p["key"])
        p["made"] = made if made and Path(made).exists() else None
        if p["kind"] in (".bps", ".ups") and not p["made"] and not p["problem"]:
            with contextlib.suppress(core.Problem, IndexError):
                a, b, before, after = sums(read(p))
                exact[p["key"]] = [(a, before)] + ([(b, after)] if p["kind"] == ".ups" else [])
    if exact:
        index = crc_index({size for pairs in exact.values() for size, _ in pairs})
        for p in out:
            p["game"] = next((index[pair] for pair in exact.get(p["key"], ()) if pair in index), None)
    return out


def read(p):
    path = Path(p["path"])
    if not p["inside"]:
        return path.read_bytes()
    if path.suffix.lower() in (".zip", ".hdn"):
        with zipfile.ZipFile(path) as z:
            return z.read(next(i for i in z.infolist() if i.filename.replace("\\", "/") == p["inside"]))
    try:
        done = core.seven("x", "-so", "-p", "--", str(path), p["inside"])
    except OSError:
        raise core.Problem("This computer can't open that kind of archive. Unpack it first.") from None
    if done.returncode > 1:
        raise core.Problem("The patch couldn't be taken out of its archive.")
    return done.stdout


def fits(p, system, game):
    """True when the patch's own notes list this game's checksum, False when they list others, None when they list none."""
    text = p["notes"].lower()
    listed = set(re.findall(r"\b[0-9a-f]{40}\b", text)) | set(re.findall(r"\b[0-9a-f]{32}\b", text)) | set(re.findall(r"crc(?:-?32)?\W{0,12}(?:0x)?([0-9a-f]{8})\b", text))
    if not listed or system not in CARTS:
        return None
    for data, _ in shapes(system, rom(system, game)[1]):
        if listed & {hashlib.sha1(data).hexdigest(), hashlib.md5(data).hexdigest(), f"{zlib.crc32(data):08x}"}:
            return True
        if system == "nes" and listed & {hashlib.sha1(data[16:]).hexdigest(), hashlib.md5(data[16:]).hexdigest(), f"{zlib.crc32(data[16:]):08x}"}:
            return True
    return False


# ---------------------------------------------------------------- doing it
def run(kind, source, patch, target):
    """One patch on one file, into a new file."""
    if patch[:4] in (b"BPS1", b"UPS1"):
        a, b, before, after = sums(patch)
        if (len(source), zlib.crc32(source)) != (a, before):
            back = patch[:4] == b"UPS1" and (len(source), zlib.crc32(source)) == (b, after)
            raise Bad("This game is already patched with it." if back else "This patch is for another version of the game.")
        size = b
    elif patch[:5] == b"PATCH":
        target.write_bytes(ips(source, patch))
        return
    elif patch[:3] == b"PPF":
        size = len(source)
    else:
        size = sum(w[3] for w in windows(patch))
    with target.open("w+b") as f:
        if patch[:3] == b"PPF":
            f.write(source)
        f.truncate(size)
        f.flush()
        with mmap.mmap(f.fileno(), size) as out:
            if patch[:4] == b"BPS1":
                bps(source, patch, out)
            elif patch[:4] == b"UPS1":
                ups(source, patch, out)
            elif patch[:3] == b"PPF":
                ppf(out, patch)
            else:
                xdelta(source, patch, out)
            if patch[:4] in (b"BPS1", b"UPS1") and zlib.crc32(out) != after:
                raise Bad("The patched game didn't come out right, so it wasn't kept. The patch may be damaged.")


def title(p, game):
    """"Quest - English v1.1", without saying the game's name twice."""
    base, name = core.nice(re.sub(r"\.[A-Za-z0-9]{2,4}$", "", Path(game).name)), p["name"]
    plain = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    whole = name if plain(base) in plain(name) else f"{base} - {name}"
    return " ".join(re.sub(r'[<>:"/\\|?*#=\x00-\x1f]', " ", whole).split()).strip(" .")


def make(p, system, game, progress=lambda text: None):
    """The patched copy, next to the game. Returns its name."""
    core.check_idle()
    game, patch, name = Path(game), read(p), title(p, game)
    folder = game.parent
    home = core.real(game).parent if core.drive(game) != core.drive(folder) else folder      # a linked game's copy goes on the game's drive, with a link too
    need = max(game.stat().st_size, 1 << 20) * (3 if game.suffix.lower() == ".chd" else 1) + 50_000_000
    if shutil.disk_usage(home).free < need:
        raise core.Problem(f"The drive is too full. This needs about {core.size_text(need)}.")
    with tempfile.TemporaryDirectory(prefix=".omakasera-", dir=home) as tmp:
        made = (cart if system in CARTS else disc)(patch, system, game, name, Path(tmp), p["notes"], progress)
        with core.change(f"Patch: {name}") as this:
            for file in made:
                if any(os.path.lexists(d / file.name) for d in (folder, home)):
                    raise core.Problem(f"{file.name} is already there.")
            for file in made:
                s = file.stat()
                this.note(do="file", path=str(home / file.name), size=s.st_size, mtime=int(s.st_mtime))
                shutil.move(file, home / file.name)
                if home != folder:
                    this.link(home / file.name, folder / file.name)
    core.write_atomic(DONE, json.dumps(load(DONE) | {p["key"]: str(folder / made[-1].name)}).encode())
    core.menu_call("/reloadgames")
    return name


def cart(patch, system, game, name, tmp, notes, progress):
    ending, data = rom(system, game)
    options, error = shapes(system, data), None
    if patch[:5] == b"PATCH":                                  # .ips can't tell, but its notes may
        plain = re.search(r"\bun-?headered|\bheaderless|\b(no|without( an?)?) (rom )?header", notes, re.I)
        headed = not plain and re.search(r"\bheadered|with( an?)? (512.byte |copier |rom )?header|add an? header", notes, re.I)
        has = len(data) % 1024 == 512
        options = options[1:] if len(options) > 1 and (plain and has or headed and not has) else options[:1]
    for source, header in options:
        target = tmp / f"{name}{ending}"
        try:
            run(None, source, patch, target)
        except (Bad, IndexError, ValueError) as e:
            error = error or (e if isinstance(e, Bad) else Bad("This patch is damaged or unfinished."))
            continue
        if header is None:                                     # it was only lent one
            target.write_bytes(target.read_bytes()[512:])
        elif header:
            target.write_bytes(header + target.read_bytes())
        return [target]
    raise error


def disc(patch, system, game, name, tmp, notes, progress):
    sheet, image = None, game
    if game.suffix.lower() == ".chd":
        if system not in CD:
            raise core.Problem("Patches for this system need the game as an .iso. This one is a .chd.")
        progress("Unpacking the disc...")
        sheet, image = tmp / "disc.cue", tmp / "disc.bin"
        done = subprocess.run(["chdman", "extractcd", "-i", str(game), "-o", str(sheet), "-ob", str(image)], capture_output=True, stdin=subprocess.DEVNULL)
        if done.returncode or not image.exists():
            core.log(f"chdman extractcd: {done.stderr[-400:]!r}")
            raise core.Problem("The disc couldn't be unpacked.")
    elif game.suffix.lower() == ".cue":
        import discs
        first = re.search(r'FILE\s+"?([^"\r\n]+?)"?\s+BINARY', game.read_text(errors="replace"), re.I)
        sheet, image = game, first and discs.find_file(game.parent, first[1])
        if not image:
            raise core.Problem("The disc's .bin file is missing.")
    progress("Patching the disc...")
    target = tmp / f"{name}{image.suffix.lower()}"
    with image.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as source:
        try:
            run(None, source, patch, target)
        except (IndexError, ValueError):
            raise Bad("This patch is damaged or unfinished.") from None
    if not sheet:
        return [target]
    text = re.sub(r'(FILE\s+)(?:"[^"\r\n]+"|\S+)(\s+BINARY)', lambda m: f'{m[1]}"{target.name}"{m[2]}', sheet.read_text(errors="surrogateescape"), count=1, flags=re.I)
    cue = tmp / f"{name}.cue"
    cue.write_text(text, errors="surrogateescape")
    return [target, cue]
