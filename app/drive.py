# SPDX-License-Identifier: GPL-2.0-or-later
"""Games from the player's own discs, through a CD or DVD drive. Copies what's on the disc as it is; nothing is decrypted.
CDs are read by redumper, PS2 DVDs straight. Discs whose data is encrypted, or that a PC drive can't read, are turned down."""
import contextlib
import fcntl
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path

import core
import tools

BLOCK = Path(os.environ.get("OMK_BLOCK", "/sys/class/block"))
DEV = Path(os.environ.get("OMK_DEV", "/dev"))
TEMP = core.DATA / "reading"
SYSTEMS = {"psx": "PlayStation", "ps2": "PlayStation 2", "saturn": "Saturn", "megacd": "Mega CD / Sega CD", "pcenginecd": "PC Engine CD", "neogeocd": "Neo Geo CD",
           "3do": "3DO", "pcfx": "PC-FX", "cdi": "CD-i", "amigacd32": "Amiga CD32", "amigacdtv": "Amiga CDTV", "fmtowns": "FM Towns"}
DRIVE_STATUS, EJECT, TOC_HEAD, TOC_ENTRY = 0x5326, 0x5309, 0x5305, 0x5306
SECTOR = 2048
NO = {"dreamcast": "A PC drive can't read the part of a Dreamcast disc that holds the game.",
      "music": "This is a music CD.",
      "dvd": "This isn't a PS2 game. Movies, and Xbox, GameCube, Wii and PS3 discs, can't be copied here."}


def drives():
    return [f.name for f in sorted(BLOCK.glob("sr*"))] if BLOCK.is_dir() else []


def loaded(name):
    try:
        fd = os.open(DEV / name, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        return fcntl.ioctl(fd, DRIVE_STATUS, 0x7FFFFFFF) == 4
    except OSError:
        return False
    finally:
        os.close(fd)


def tracks(name):
    """[(where it starts, is it data)] or [] when the drive won't say."""
    fd = os.open(DEV / name, os.O_RDONLY | os.O_NONBLOCK)
    try:
        first, last = struct.unpack("BB", fcntl.ioctl(fd, TOC_HEAD, bytes(2)))
        out = []
        for n in range(first, last + 1):
            got = fcntl.ioctl(fd, TOC_ENTRY, struct.pack("BBBxiBxxx", n, 0, 1, 0, 0))
            _, control, _, start = struct.unpack("BBBxi", got[:8])
            out.append((start, bool(control >> 4 & 4)))
        return out
    except OSError:
        return []
    finally:
        os.close(fd)


def size(name):
    return int((BLOCK / name / "size").read_text()) * 512


def is_dvd(name):
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        said = subprocess.run(["udevadm", "info", "-q", "property", "-n", f"/dev/{name}"], capture_output=True, text=True, timeout=10).stdout
        if "ID_CDROM_MEDIA_DVD" in said:
            return True
        if "ID_CDROM_MEDIA_CD" in said:
            return False
    return size(name) > 900_000_000


# ---------------------------------------------------------------- whose disc is it?
def files(read):
    """(system name, disc name, {file: (sector, size)}) of the top folder of a normal disc."""
    top = read(16, 1)
    if top[1:6] != b"CD001":
        return "", "", {}
    system, label = (top[a:b].decode("ascii", "replace").strip(" \0") for a, b in ((8, 40), (40, 72)))
    at, length = int.from_bytes(top[158:162], "little"), int.from_bytes(top[166:170], "little")
    data, found = read(at, max(1, min(32, -(-length // SECTOR)))), {}
    for start in range(0, len(data), SECTOR):
        i = start
        while i < start + SECTOR and data[i]:
            n = data[i + 32]
            found[data[i + 33:i + 33 + n].decode("ascii", "replace").split(";")[0].upper()] = (
                int.from_bytes(data[i + 2:i + 6], "little"), int.from_bytes(data[i + 10:i + 14], "little"))
            i += data[i]
    return system, label, found


def text(data):
    return re.sub(r"\s+", " ", data.decode("ascii", "ignore").replace("\0", " ")).strip()


def pretty(name):
    name = re.sub(r"[_\s]+", " ", name).strip()
    return tools.clean(name.title() if name.isupper() and len(name) > 4 else name)


def identify(read, start=0):
    """(system or None, a name to begin with, the disc's code). read(sector, count) gives the disc's data."""
    head = read(start, 2)
    if head.startswith(b"SEGA SEGAKATANA"):
        return "dreamcast", "", ""
    if head.startswith(b"SEGA SEGASATURN"):
        disc = re.search(rb"CD-(\d)/(\d)", head[0x20:0x40])
        name = pretty(text(head[0x60:0xD0]))
        return "saturn", name + (f" (Disc {disc[1].decode()})" if disc and disc[2] > b"1" else ""), text(head[0x20:0x2A])
    if head[:14] in (b"SEGADISCSYSTEM", b"SEGABOOTDISC  ") or head[0x100:0x104] == b"SEGA" and head.startswith(b"SEGA"):
        return "megacd", pretty(text(head[0x150:0x180]) or text(head[0x120:0x150])), text(head[0x180:0x18E])
    if head.startswith(b"\x01ZZZZZ\x01"):
        return "3do", pretty(text(head[40:72])), ""
    if head.startswith(b"PC-FX:Hu_CD-ROM"):
        return "pcfx", "", ""
    if b"PC Engine CD-ROM SYSTEM" in head[SECTOR:]:
        return "pcenginecd", pretty(text(head[SECTOR + 106:SECTOR + 128])), ""
    if head.startswith(b"IPL4"):
        return "fmtowns", "", ""
    if start:
        return None, "", ""
    system, label, found = files(read)
    if "SYSTEM.CNF" in found:
        at, length = found["SYSTEM.CNF"]
        cnf = read(at, 1)[:min(length, SECTOR)].decode("ascii", "ignore")
        if m := re.search(r"BOOT(2?)\s*=\s*cdrom0?:\\*([^;\s]+)", cnf, re.I):
            code = re.sub(r"^([A-Z]{4})[_-]?(\d{3})\.?(\d{2}).*", r"\1-\2\3", m[2].replace("\\", "/").rsplit("/", 1)[-1].upper())
            return "ps2" if m[1] else "psx", "" if re.fullmatch(r"[A-Z]{4}[ _-]?\d{5}", label) else pretty(label), code
    if system == "PLAYSTATION" and "PSX.EXE" in found:
        return "psx", pretty(label), ""
    for file, name in (("IPL.TXT", "neogeocd"), ("CD32.TM", "amigacd32"), ("CDTV.TM", "amigacdtv")):
        if file in found:
            return name, pretty(label), ""
    if system.startswith("CD-RTOS"):
        return "cdi", pretty(label), ""
    return None, pretty(label), ""


def look(name):
    """What's in the drive: {"drive", "system", "name", "code", "dvd", "no": why it can't be copied}"""
    if not loaded(name):
        raise core.Problem("There's no disc in the drive, or it isn't ready yet. Put one in, wait until the light is off, and try again.")
    unmount(name)
    dvd = is_dvd(name)
    starts = [s for s, data in tracks(name) if data] if not dvd else [0]
    one = {"drive": name, "system": None, "name": "", "code": "", "dvd": dvd, "no": "" if starts else NO["music"]}
    if starts:
        fd = os.open(DEV / name, os.O_RDONLY)
        try:
            one["system"], one["name"], one["code"] = identify(lambda at, n: os.pread(fd, n * SECTOR, at * SECTOR).ljust(n * SECTOR, b"\0"), starts[0])
        except OSError as e:
            core.log(f"drive: {e!r}")                          # some can't read a console's disc this way, but redumper can
        finally:
            os.close(fd)
    if one["system"] == "dreamcast" or dvd and one["system"] != "ps2":
        one["no"] = NO["dreamcast" if one["system"] == "dreamcast" else "dvd"]
    here = core.systems()
    if one["system"] and not one["no"] and one["system"] not in here:
        one["no"] = f"This is a {SYSTEMS[one['system']]} disc, and your Batocera has no {SYSTEMS[one['system']]}."
    return one


def systems():
    here = core.systems()
    return [(s, n) for s, n in SYSTEMS.items() if s in here]


def unmount(name):
    with contextlib.suppress(OSError):
        for line in Path("/proc/mounts").read_text().splitlines():
            if line.split()[0] == f"/dev/{name}":
                subprocess.run(["umount", line.split()[1].replace("\\040", " ")], check=False, timeout=20)


def eject(name):
    with contextlib.suppress(OSError):
        fd = os.open(DEV / name, os.O_RDONLY | os.O_NONBLOCK)
        try:
            fcntl.ioctl(fd, EJECT, 0)
        finally:
            os.close(fd)


# ---------------------------------------------------------------- copying
def copy_dvd(name, target, say, stop):
    """The whole disc as an .iso. Returns how many of its sectors couldn't be read."""
    total, bad, piece = size(name) // SECTOR, 0, 64
    fd = os.open(DEV / name, os.O_RDONLY)
    try:
        with target.open("wb") as out:
            at = 0
            while at < total:
                if stop.is_set():
                    raise core.Problem("Stopped. Nothing was kept.")
                n = min(piece, total - at)
                try:
                    data = os.pread(fd, n * SECTOR, at * SECTOR)
                except OSError:
                    data = b""
                if len(data) != n * SECTOR:
                    data = b""
                    for i in range(n):
                        one = sector(fd, at + i)
                        bad += one is None
                        data += one or bytes(SECTOR)
                        if bad > 200:
                            raise core.Problem("Too much of this disc can't be read. Clean it, from the middle straight to the edge, and try again.")
                        if stop.is_set():
                            break
                out.write(data)
                at += n
                say(f"Copying the disc... {at * 100 // total}%")
            out.flush()
            os.fsync(out.fileno())
    finally:
        os.close(fd)
    return bad


def sector(fd, at):
    for _ in range(4):
        with contextlib.suppress(OSError):
            data = os.pread(fd, SECTOR, at * SECTOR)
            if len(data) == SECTOR:
                return data
    return None


def generic(name):
    """The device redumper wants: the drive's own number under /dev/sg."""
    for again in (False, True):
        found = sorted((BLOCK / name / "device/scsi_generic").glob("sg*"))
        if found:
            return f"/dev/{found[0].name}"
        if not again:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                subprocess.run(["modprobe", "sg"], check=False, capture_output=True, timeout=20)
    return f"/dev/{name}"


def libcrypt(said):
    """The .sbi file PS1 emulators need for a game with LibCrypt: the few places on the disc that are marked in a special way,
    as redumper read them. b"" when the game has none."""
    if not re.search(r"libcrypt: yes", said):
        return b""
    out = bytearray(b"SBI\0")
    for m in re.finditer(r"MSF: (\d\d):(\d\d):(\d\d) Q-Data: ([0-9A-F]{6}) ([0-9A-F:]{8}) ([0-9A-F]{2}) ([0-9A-F:]{8})", said):
        out += bytes.fromhex("".join(m.group(1, 2, 3))) + b"\x01" + bytes.fromhex("".join(m.group(4, 5, 6, 7)).replace(":", ""))
    return bytes(out) if len(out) > 4 else b""


def copy_cd(device, name, folder, say, stop):
    """Read a CD into folder as name.cue with its tracks. Returns (errors that stayed, redumper's notes on it)."""
    tool = next(tools.unpack(tools.redumper()).rglob("bin/redumper"))
    where = [f"--image-path={folder}", f"--image-name={name}"]

    def go(command, text, *more, disc=True):
        code, said = tools.run([tool, command, *([f"--drive={device}"] if disc else []), *where, *more], lambda n: say(f"{text} {n}%"), stop)
        if stop.is_set():
            raise core.Problem("Stopped. Nothing was kept.")
        return code, said
    code, said = go("dump", "Reading the disc...")
    if code or not (folder / f"{name}.scram").exists():
        why = re.search(r"error: (.*)", said)
        core.log(f"drive: {why[1] if why else said[-300:]}")
        raise core.Problem("The drive couldn't read this disc. Clean the disc and try again. Some drives can't copy CDs this way at all.")
    say("Checking the copy...")
    code, _ = go("split", "Checking the copy...", disc=False)
    if code:
        go("refine", "Reading the hard parts again...", "--retries=20", "--speed=8")
        code, _ = go("split", "Checking the copy...", "--overwrite", disc=False)
    left = bool(code)
    if left:                                                   # better a game with a scratch in its music than none
        code, _ = go("split", "Checking the copy...", "--overwrite", "--force-split", disc=False)
    if code or not (folder / f"{name}.cue").exists():
        raise core.Problem("Too much of this disc couldn't be read. Clean it, from the middle straight to the edge, and try again.")
    return left, said + go("info", "Checking the copy...", disc=False)[1]


def chdman():
    return next((p for p in (shutil.which("chdman"), "/usr/bin/mame/chdman") if p and os.access(p, os.X_OK)), None)


def bring(disc, system, name, say, stop):
    """Copy the disc in the drive to roms. {"game": path, "notes": [...]}"""
    core.check_idle()
    folder, ends = core.systems()[system]
    if not disc["dvd"] and not tools.redumper():
        raise core.Problem("CDs can't be copied on this computer: the program for it needs a 64-bit PC or ARM board.")
    need = size(disc["drive"]) + (300 << 20) if disc["dvd"] else 3 << 30
    if shutil.disk_usage(core.USERDATA).free < need:
        raise core.Problem(f"There isn't enough room. This needs {core.size_text(need)} free while it works.")
    shutil.rmtree(TEMP, ignore_errors=True)
    TEMP.mkdir(parents=True)
    folder.mkdir(parents=True, exist_ok=True)
    notes = []
    try:
        if disc["dvd"]:
            made, bad = TEMP / "disc.iso", 0
            bad = copy_dvd(disc["drive"], made, say, stop)
            if bad:
                notes.append(f"{bad} small part{'s' if bad > 1 else ''} of the disc couldn't be read, so the game may stop somewhere. Clean the disc and copy it again.")
            game = tools.free(folder, name, ".iso")
            put, target = made, game
        else:
            left, said = copy_cd(generic(disc["drive"]), name, TEMP, say, stop)
            if left:
                notes.append("Parts of the disc couldn't be read, so the game may skip or stop. Clean the disc and copy it again.")
            for file in TEMP.iterdir():                        # only the game itself stays
                if not re.search(r"\.(cue|bin)$", file.name):
                    file.unlink()
            sbi = libcrypt(said) if system == "psx" else b""
            if sbi:
                (TEMP / f"{name}.sbi").write_bytes(sbi)
                notes.append("This game has LibCrypt. What it checks for was copied too, in the .sbi file next to it.")
            elif system == "psx" and disc["code"][:4] in ("SLES", "SCES") and "doesn't support reading of subchannel" in said:
                notes.append("This drive can't read the marks some European games check for. If the game freezes, try another drive.")
            made, tool = TEMP / f"{name}.chd", chdman()
            if not sbi and tool and ".chd" in ends:
                say("Packing the game...")
                code, _ = tools.run([tool, "createcd", "-i", TEMP / f"{name}.cue", "-o", made], lambda n: say(f"Packing the game... {n}%"), stop)
                if stop.is_set():
                    raise core.Problem("Stopped. Nothing was kept.")
                if code:
                    made.unlink(missing_ok=True)
            if made.exists():
                put = made
                target = game = tools.free(folder, name, ".chd")
            else:                                              # its files stay together in a folder of their own
                put, target = TEMP, tools.free(folder, name, "")
                game = target / f"{name}.cue"
        say("Putting it in place...")
        with core.change(f"Copied {core.nice(game.name)}") as this:
            this.tree(target)
            shutil.move(put, target)
    finally:
        shutil.rmtree(TEMP, ignore_errors=True)
    eject(disc["drive"])
    core.menu_call("/reloadgames")
    return {"game": str(game), "notes": notes}
