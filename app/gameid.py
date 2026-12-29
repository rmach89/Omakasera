# SPDX-License-Identifier: GPL-2.0-or-later
"""Reads the ID out of a PS2, GameCube or Wii disc image: SLUS-20312, GALE01."""
import contextlib
import re
import struct
import subprocess
import tempfile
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
    """The serial from SYSTEM.CNF, as PCSX2 writes it, or None."""
    path = Path(path)
    if path.suffix.lower() == ".cue":
        m = re.search(rb'FILE\s+"([^"]+)"', path.read_bytes())
        if not m:
            return None
        path = path.with_name(m.group(1).decode(errors="surrogateescape"))
    disc = Sectors(path)
    try:
        volume = disc.read(16)
        if volume[1:6] != b"CD001":
            return None
        where, length = struct.unpack("<I", volume[158:162])[0], struct.unpack("<I", volume[166:170])[0]
        folder = disc.read(where, min(16, max(1, -(-length // 2048))))
        at = folder.find(b"SYSTEM.CNF")
        if at < 33:
            return None
        record = folder[at - 33:at]
        m = PS2.search(disc.read(struct.unpack("<I", record[2:6])[0]))
        return f"{m[1].decode().upper()}-{m[2].decode()}{m[3].decode()}" if m else None
    finally:
        disc.close()


def library(system):
    """[{"name", "path", "id"}] of the games on this computer whose ID could be read."""
    folder, extensions = core.systems().get(system, (core.ROMS / system, set()))
    read = playstation2 if system == "ps2" else nintendo
    good = {".iso", ".chd", ".cso", ".bin"} if system == "ps2" else {".iso", ".rvz", ".gcz", ".gcm", ".ciso", ".wbfs", ".wia", ".m3u"}
    found = []
    for here, files in core.walk(folder) if folder.is_dir() else ():
        for name in files:
            path = here / name
            if path.suffix.lower() in good:
                game = None
                with contextlib.suppress(OSError, ValueError, struct.error, zlib.error, subprocess.SubprocessError):
                    game = read(path)
                if game:
                    found.append({"name": core.nice(name), "path": str(path), "id": game})
                else:
                    core.log(f"no ID in {path}")
    return sorted(found, key=lambda g: g["name"].lower())
