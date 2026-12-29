"""Makes a small PS1 disc, and the raw data redumper keeps of a disc, without a drive."""
import struct

START = -45150
MARKS = (13955, 14081, 14335, 14429, 14499, 14749, 14906, 14980)      # eight of LibCrypt's sixteen places


def bcd(n):
    return n // 10 << 4 | n % 10


def msf(lba):
    lba += 150
    return bytes((bcd(lba // 4500), bcd(lba // 75 % 60), bcd(lba % 75)))


def table():
    out, reg = bytearray(12), 1
    while len(out) < 2352:
        byte = 0
        for bit in range(8):
            byte |= (reg & 1) << bit
            carry = (reg ^ reg >> 1) & 1
            reg = reg >> 1 | carry << 14
        out.append(byte)
    return int.from_bytes(out, "big")


SCRAMBLE = table()


def crc(data):
    c = 0
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = (c << 1 ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
    return struct.pack(">H", c ^ 0xFFFF)


def iso(files, system=b"PLAYSTATION", label=b"BLOB_QUEST", total=16000):
    """{sector: 2048 bytes} of an ISO 9660 disc with these files in its top folder."""
    both = lambda n: struct.pack("<I", n) + struct.pack(">I", n)

    def record(name, at, size, folder=False):
        n = 33 + len(name) + (len(name) + 1) % 2
        return (bytes((n, 0)) + both(at) + both(size) + bytes(7) + bytes((2 if folder else 0, 0, 0)) + b"\1\0\0\1" + bytes((len(name),)) + name).ljust(n, b"\0")
    top, at, out = record(b"\0", 20, 2048, True) + record(b"\1", 20, 2048, True), 24, {}
    for name, data in files.items():
        top += record(name.encode() + b";1", at, len(data))
        out[at] = data.ljust(2048, b"\0")[:2048]
        at += 1
    pvd = (b"\1CD001\1\0" + system.ljust(32) + label.ljust(32) + bytes(8) + both(total)).ljust(156, b"\0") + record(b"\0", 20, 2048, True)
    return out | {16: pvd.ljust(2048, b"\0"), 17: b"\xffCD001\1".ljust(2048, b"\0"), 20: top.ljust(2048, b"\0")}


def raw_read(folder, name, sectors, data=16000, music=600, marks=MARKS, broken=()):
    """What redumper's dump step leaves behind: scrambled sectors, how each was read, subchannels and the disc's index."""
    end = data + music
    scram, state, sub = (open(f"{folder}/{name}.{x}", "wb") for x in ("scram", "state", "subcode"))
    with scram, state, sub:
        first = -150 - START
        scram.truncate((end + 100 - START) * 2352)
        state.truncate((end + 100 - START) * 588)
        for f, n in ((scram, 2352), (state, 588), (sub, 96)):
            f.seek(first * n)
        for lba in range(-150, end + 100):
            track, where = (0xAA, end) if lba >= end else (2, data) if lba >= data else (1, 0)
            if lba < data:
                plain = b"\0" + b"\xff" * 10 + b"\0" + msf(lba) + b"\2" + bytes((0, 0, 8, 0)) * 2 + sectors.get(lba, bytes(2048)) + bytes(280)
                scram.write((int.from_bytes(plain, "big") ^ SCRAMBLE).to_bytes(2352, "big"))
            else:
                scram.write((struct.pack("<hh", lba % 3000 + 1, -(lba % 3000) - 1) * 588) if lba < end else bytes(2352))
            state.write((b"\0" if lba in broken else b"\4") * 588)
            rel = lba - where if lba >= where else where - lba
            q = bytes((0x41 if lba < data else 0x01, track if track == 0xAA else bcd(track), 1 if lba >= where else 0)) + msf(rel - 150) + b"\0" + msf(lba)
            q += crc(q)
            if any(lba in (m, m + 5) for m in marks):
                q = q[:4] + bytes((q[4] ^ 1,)) + q[5:8] + bytes((q[8] ^ 1,)) + q[9:]
            sub.write(bytes((q[i // 8] >> 7 - i % 8 & 1) << 6 for i in range(96)))
    toc = b"".join(struct.pack(">BBBBi", 0, c, t, 0, at) for c, t, at in ((0x14, 1, 0), (0x10, 2, data), (0x10, 0xAA, end)))
    open(f"{folder}/{name}.toc", "wb").write(struct.pack(">HBB", len(toc) + 2, 1, 2) + toc)
