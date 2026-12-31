# SPDX-License-Identifier: GPL-2.0-or-later
"""Reads the ID out of a game: SLUS-20312 (PS1, PS2), GALE01 (GameCube, Wii), ULUS10064 (PSP), the title ID of a 3DS game,
and the name inside an N64 cartridge."""
import contextlib
import hashlib
import re
import struct
import subprocess
import tempfile
import zipfile
import zlib
from pathlib import Path

import core

DISC_ID = re.compile(rb"[A-Z0-9]{6}")
PS2 = re.compile(rb"BOOT2?\s*=\s*cdrom0?:\\*([A-Z]{4})[_-]?(\d{3})\.?(\d{2})", re.I)


def nintendo(path):
    """The six-letter ID of a GameCube or Wii disc in any format Dolphin opens, or None."""
    path = Path(path)
    if path.suffix.lower() == ".m3u":
        import discs
        first = next(iter(discs.read_playlist(path)[0]), None)
        target = first and discs.find_file(path.parent, first)
        return nintendo(target) if target and target.suffix.lower() != ".m3u" else None
    with path.open("rb") as f:
        head = f.read(0x60)
        at = {b"CISO": 0x8000, b"WBFS": None, b"RVZ\x01": 0x58, b"WIA\x01": 0x58}.get(head[:4], 0)
        if head[:4] == b"WBFS":
            at = 1 << head[8]                                  # the first disc's header, one drive sector in
        if head[:4] == b"\x01\xc0\x0b\xb1":                    # GCZ: compressed blocks after two tables
            blocks = struct.unpack("<I", head[0x1c:0x20])[0]
            f.seek(0x20)
            size = struct.unpack("<Q", f.read(8))[0]
            f.seek(0x20 + 12 * blocks + (size & ~(1 << 63)))
            data = f.read(65536)
            data = data if size >> 63 else zlib.decompressobj().decompress(data, 6)
        else:
            f.seek(at)
            data = f.read(6)
    return data[:6].decode() if DISC_ID.fullmatch(data[:6]) else None


class Sectors:
    """2048-byte sectors out of an .iso, a raw .bin, a .cso or a .chd."""

    def __init__(self, path):
        self.path, self.f = Path(path), None
        self.kind = self.path.suffix.lower()
        self.size, self.skip = 2048, 0
        if self.kind == ".chd":
            return
        self.f = self.path.open("rb")
        head = self.f.read(24)
        if head[:4] == b"CISO":
            self.kind, self.block = ".cso", struct.unpack("<I", head[16:20])[0]
            self.shift = head[21]
        elif head[:12] == b"\x00" + b"\xff" * 10 + b"\x00":
            self.size, self.skip = 2352, 24 if head[15] == 2 else 16
        if self.kind == ".cso" and head[:4] != b"CISO":
            raise ValueError("not a CSO")

    def close(self):
        if self.f:
            self.f.close()

    def read(self, sector, count=1):
        if self.kind == ".chd":
            return self.chd(sector, count)
        if self.kind == ".cso":
            return b"".join(self.cso(sector + i) for i in range(count))
        out = b""
        for i in range(count):
            self.f.seek((sector + i) * self.size + self.skip)
            out += self.f.read(2048)
        return out

    def cso(self, sector):
        block, inside = divmod(sector * 2048, self.block)
        self.f.seek(24 + 4 * block)
        a, b = struct.unpack("<II", self.f.read(8))
        start, end = (a & 0x7fffffff) << self.shift, (b & 0x7fffffff) << self.shift
        self.f.seek(start)
        data = self.f.read(end - start)
        if not a >> 31:
            data = zlib.decompressobj(-15).decompress(data, self.block)
        return data[inside:inside + 2048]

    def chd(self, sector, count):
        """chdman comes with Batocera. It unpacks just the part that's asked for."""
        if self.size == 2048 and not hasattr(self, "unit"):
            info = subprocess.run(["chdman", "info", "-i", str(self.path)], capture_output=True, text=True, errors="replace", timeout=30).stdout
            m = re.search(r"Unit Size:\s*([\d,]+)", info)
            if not m:
                raise ValueError("chdman couldn't read it")
            self.unit = int(m.group(1).replace(",", ""))
            hunk = re.search(r"Hunk Size:\s*([\d,]+)", info)
            self.hunk = int(hunk.group(1).replace(",", ""))
            self.length = int(re.search(r"Logical size:\s*([\d,]+)", info).group(1).replace(",", ""))
        first = sector * self.unit
        start = first // self.hunk * self.hunk
        length = -(-(first + count * self.unit - start) // self.hunk) * self.hunk
        length = min(length, self.length - start)              # chdman refuses to read past the end
        if length <= 0:
            return b""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "part"
            subprocess.run(["chdman", "extractraw", "-i", str(self.path), "-o", str(out), "-isb", str(start), "-ib", str(length)],
                           capture_output=True, timeout=60, check=True)
            data = out.read_bytes()[first - start:]
        parts = [data[i * self.unit:(i + 1) * self.unit] for i in range(count)]
        if self.unit != 2048:                                  # a CD: 2352-byte sectors, sometimes without the sync part
            parts = [p[24:2072] if p[:12] == b"\x00" + b"\xff" * 10 + b"\x00" and p[15] == 2 else
                     p[16:2064] if p[:12] == b"\x00" + b"\xff" * 10 + b"\x00" else p[:2048] for p in parts]
        return b"".join(parts)


def playstation2(path):
    """The serial from a PS1 or PS2 disc's SYSTEM.CNF, as PCSX2 and DuckStation write it, or None."""
    path = Path(path)
    if path.suffix.lower() == ".m3u":
        import discs
        first = next(iter(discs.read_playlist(path)[0]), None)
        path = first and discs.find_file(path.parent, first)
        if not path or path.suffix.lower() == ".m3u":
            return None
    if path.suffix.lower() == ".cue":
        m = re.search(rb'FILE\s+"([^"]+)"', path.read_bytes())
        if not m:
            return None
        path = path.with_name(m.group(1).decode(errors="surrogateescape"))
    m = PS2.search(first_sector(path, b"SYSTEM.CNF"))
    return f"{m[1].decode().upper()}-{m[2].decode()}{m[3].decode()}" if m else None


def first_sector(path, name):
    """The first 2048 bytes of a file in a disc's top folder."""
    disc = Sectors(path)
    try:
        volume = disc.read(16)
        if volume[1:6] != b"CD001":
            return b""
        where, length = struct.unpack("<I", volume[158:162])[0], struct.unpack("<I", volume[166:170])[0]
        folder = disc.read(where, min(16, max(1, -(-length // 2048))))
        at = folder.find(name)
        if at < 33:
            return b""
        return disc.read(struct.unpack("<I", folder[at - 31:at - 27])[0])
    finally:
        disc.close()


def psp(path):
    m = re.match(rb"([A-Z]{4})-?(\d{5})", first_sector(path, b"UMD_DATA.BIN"))
    return (m[1] + m[2]).decode() if m else None


def nintendo3ds(path):
    with Path(path).open("rb") as f:
        head = f.read(0x120)
    at = {b"NCSD": 0x108, b"NCCH": 0x118}.get(head[0x100:0x104])
    number = int.from_bytes(head[at:at + 8], "little") if at else 0
    return f"{number:016X}" if number >> 48 == 4 else None


def cartridge(path, endings):
    """(name, how to open it) of the ROM in a file or a zip."""
    path = Path(path)
    if path.suffix.lower() != ".zip":
        return path.name, lambda: path.open("rb")
    with zipfile.ZipFile(path) as z:
        name = next((n for n in z.namelist() if n.lower().endswith(endings)), None)
    return name and Path(name).name, lambda: zipfile.ZipFile(path).open(name)


def n64(path):
    """The name inside the cartridge, which is what N64 texture packs go by."""
    name, opened = cartridge(path, (".z64", ".n64", ".v64"))
    if not name:
        return None
    with opened() as f:
        head = f.read(64)
    if head[:4] == b"\x37\x80\x40\x12":
        head = b"".join(head[i + 1:i + 2] + head[i:i + 1] for i in range(0, 64, 2))
    elif head[:4] == b"\x40\x12\x37\x80":
        head = b"".join(head[i:i + 4][::-1] for i in range(0, 64, 4))
    if head[:1] != b"\x80":
        return None
    title = head[32:52].split(b"\0")[0].rstrip(b" ")
    if not title or any(c < 32 or c > 126 for c in title) or b"/" in title:
        return None
    return title.decode().replace(":", "-")


def nes(path):
    """Mesen looks for a folder with the ROM's own file name, or the name in its zip."""
    name, _ = cartridge(path, (".nes", ".unf", ".unif"))
    return name and Path(name).stem


def nes_hashes(path):
    """The SHA-1 of the ROM, with and without its header: packs list the ROMs they're for."""
    with cartridge(path, (".nes", ".unf", ".unif"))[1]() as f:
        data = f.read(16 << 20)
    return {hashlib.sha1(d).hexdigest() for d in (data, data[16:])}


READERS = {"ps2": (playstation2, ".iso .chd .cso .bin"), "psx": (playstation2, ".cue .chd .iso .img .bin .m3u"), "psp": (psp, ".iso .cso .chd"),
           "3ds": (nintendo3ds, ".3ds .cci .cxi .app"), "n64": (n64, ".z64 .n64 .v64 .zip"), "nes": (nes, ".nes .unf .unif .zip")}


def of(read, path):
    """What one of the readers makes of a file, or None when it can't be read."""
    with contextlib.suppress(OSError, ValueError, struct.error, zlib.error, subprocess.SubprocessError, zipfile.BadZipFile, NotImplementedError, RuntimeError):
        return read(path)
    return None


def library(system):
    """[{"name", "path", "id"}] of the games on this computer whose ID could be read."""
    folder, extensions = core.systems().get(system, (core.ROMS / system, set()))
    read, good = READERS.get(system, (nintendo, ".iso .rvz .gcz .gcm .ciso .wbfs .wia .m3u"))
    good = set(good.split())
    found = []
    for here, files in core.walk(folder) if folder.is_dir() else ():
        sheets = system == "psx" and any(f.lower().endswith(".cue") for f in files)
        for name in files:
            path = here / name
            if path.suffix.lower() in good and not (sheets and path.suffix.lower() == ".bin"):
                game = of(read, path)
                if game:
                    found.append({"name": core.nice(name), "path": str(path), "id": game})
                else:
                    core.log(f"no ID in {path}")
    return sorted(found, key=lambda g: g["name"].lower())
