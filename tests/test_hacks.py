import lzma
import random
import shutil
import subprocess
import sys
import zipfile
import zlib

import core
import doctor
import patches
import pytest
import saves
from conftest import put, tree

rnd = random.Random(5)
ROM = rnd.randbytes(65536)
NEW = bytearray(ROM + b"more" * 3000)
NEW[100:140] = b"ENGLISH" * 5 + b"!!!!!"
NEW[30000:34000] = ROM[5000:9000]
NEW[40000:42000] = b"\7" * 2000
NEW = bytes(NEW)


def num(n):
    out = b""
    while True:
        x, n = n & 0x7F, n >> 7
        if not n:
            return out + bytes([x | 0x80])
        out, n = out + bytes([x]), n - 1


def end(body, a, b):
    body += zlib.crc32(a).to_bytes(4, "little") + zlib.crc32(b).to_bytes(4, "little")
    return body + zlib.crc32(body).to_bytes(4, "little")


def make_bps(a, b):
    body = b"BPS1" + num(len(a)) + num(len(b)) + num(0)
    body += num((99 << 2) | 0) + num((39 << 2) | 1) + b[100:140] + num((29859 << 2) | 0)                        # as it was, new bytes, as it was
    body += num((3999 << 2) | 2) + num(5000 << 1) + num((5999 << 2) | 0)                                        # from elsewhere in the source
    body += num((0 << 2) | 1) + b"\7" + num((1998 << 2) | 3) + num(40000 << 1) + num(((65536 - 42000 - 1) << 2) | 0)   # a run that copies itself
    body += num((3 << 2) | 1) + b"more" + num((11995 << 2) | 3) + num((65536 - 41999) << 1)
    return end(body, a, b)


def make_ups(a, b):
    body, at, last = b"UPS1" + num(len(a)) + num(len(b)), 0, 0
    a2 = a.ljust(len(b), b"\0")
    while at < len(b):
        if a2[at] != b[at]:
            start = at
            while at < len(b) and a2[at] != b[at]:
                at += 1
            body += num(start - last) + bytes(x ^ y for x, y in zip(a2[start:at], b[start:at])) + b"\0"
            last = at + 1
        at += 1
    return end(body, a, b)


def ips_of(*records, cut=None):
    out = b"PATCH"
    for at, data in records:
        out += at.to_bytes(3, "big") + (len(data).to_bytes(2, "big") + data if isinstance(data, bytes) else b"\0\0" + data[0].to_bytes(2, "big") + data[1])
    return out + b"EOF" + (cut.to_bytes(3, "big") if cut else b"")


def only():
    (p,) = patches.scan()
    return p


def test_ips():
    assert patches.ips(b"abcdef", ips_of((1, b"XY"), (8, (3, b"z")))) == b"abXYef"[:0] + b"aXYdef\0\0zzz"
    assert patches.ips(b"abcdef", ips_of((0, b"Q"), cut=4)) == b"Qbcd"
    assert patches.ips(b"abcdef", ips_of((0, b"Q")) + b'{"patcher":"EBPatcher"}') == b"Qbcdef"


@pytest.mark.parametrize("kind, build", [("bps", make_bps), ("ups", make_ups)])
def test_bps_and_ups_find_their_game(kind, build):
    put(core.ROMS / "snes/Quest (Japan).smc", bytes(512) + ROM), put(core.ROMS / "snes/Other (Japan).sfc", bytes(65536))
    put(patches.DROP / f"quest_english.{kind}", build(ROM, NEW))
    before = tree(core.ROMS)
    p = only()
    assert p["game"] == ("snes", core.ROMS / "snes/Quest (Japan).smc")
    assert patches.make(p, *p["game"]) == "quest english"
    assert (core.ROMS / "snes/quest english.smc").read_bytes() == bytes(512) + NEW        # the header it had stays on
    assert only()["made"]
    with pytest.raises(core.Problem, match="another version"):
        patches.make(p | {"name": "x"}, "snes", core.ROMS / "snes/Other (Japan).sfc")
    core.undo(core.history()[0]["file"])
    assert tree(core.ROMS) == before and not only()["made"]


@pytest.mark.skipif(not shutil.which("xdelta3"), reason="needs xdelta3")
@pytest.mark.parametrize("packing", ["none", "lzma", "lzma without Python's own"])
def test_xdelta_like_the_real_one(monkeypatch, tmp_path, packing):
    if packing not in ("none", "lzma"):                        # like Batocera 41, and newer ones that don't run on a PC
        monkeypatch.setitem(sys.modules, "lzma", None)
    a = put(tmp_path / "a", ROM * 40)
    big = bytearray(ROM * 40)
    for _ in range(900):
        at = rnd.randrange(len(big) - 3000)
        big[at:at + 40] = rnd.randbytes(40) if rnd.random() < .5 else big[at + 100:at + 140]
    b = put(tmp_path / "b", bytes(big) + b"text " * 9000 + b"end")
    subprocess.run(["xdelta3", "-e", "-f", "-S", packing.split()[0], "-W", "262144", "-s", a, b, tmp_path / "p"], check=True)
    patches.run(None, a.read_bytes(), (tmp_path / "p").read_bytes(), tmp_path / "out")
    assert (tmp_path / "out").read_bytes() == b.read_bytes()
    with pytest.raises(core.Problem):
        patches.run(None, bytes(len(ROM) * 40), (tmp_path / "p").read_bytes(), tmp_path / "out")


@pytest.mark.parametrize("without", [False, True])
def test_xdelta_with_a_packed_part(monkeypatch, tmp_path, without):
    """Made by hand, so that it's also tested where there's no xdelta3: one packed window, one that isn't."""
    patch = b"\xd6\xc3\xc4\0\1\2"
    texts = [b"Hello from a patch! " * 5, b"And the second part. " * 5]
    for text in texts:
        packed = text == texts[0]
        data = bytes([len(text)]) + lzma.compress(text) if packed else text
        rest = bytes([len(text), packed]) + patches_vint(len(data)) + b"\2\0" + data + bytes([1, len(text)])
        patch += b"\0" + patches_vint(len(rest)) + rest
    if without:
        monkeypatch.setitem(sys.modules, "lzma", None)
        if not shutil.which("xz"):
            pytest.skip("needs xz")
    patches.run(None, b"old", patch, tmp_path / "out")
    assert (tmp_path / "out").read_bytes() == b"".join(texts)
    for bad in (patch.replace(b"\xfd7zXZ", b"\xfd7zXX"), patch[:-30], patch[:4] + b"\0" + patch[6:]):
        with pytest.raises((core.Problem, IndexError, ValueError)):
            patches.run(None, b"old", bad, tmp_path / "out2")
    if without:
        monkeypatch.setenv("PATH", str(tmp_path))
        with pytest.raises(core.Problem, match="can't read"):
            patches.run(None, b"old", patch, tmp_path / "out2")


def test_7z_like_batocera_41(tmp_path, monkeypatch):
    """Its 7z can't load the rest of itself. Its 7zr works, for .7z only, and doesn't know -p."""
    tools = {"7z": "echo \"Can't load './7z.dll' (./7z.so: cannot open shared object file)\"; exit 2", "7zr": 'echo "$@"'}
    for name, does in tools.items():
        put(tmp_path / name, f"#!/bin/sh\n{does}\n").chmod(0o755)
    monkeypatch.setattr(core.shutil, "which", lambda name, **_: str(tmp_path / name) if (tmp_path / name).exists() else None)
    assert core.seven("l", "-p", "--", "a b.7z").stdout == b"l -- a b.7z\n"
    for archive in ("a.rar", "a.zip"):
        with pytest.raises(FileNotFoundError):
            core.seven("x", "-p", "--", archive, "inside.7z")
    put(tmp_path / "7zr", "#!/bin/sh\necho 'ERROR: Unsupported Method : a'; exit 2\n")      # a good archive isn't called damaged
    with pytest.raises(FileNotFoundError):
        core.seven("t", "-p", "a.7z")
    (tmp_path / "7zr").unlink()
    with pytest.raises(FileNotFoundError):
        core.seven("l", "-p", "--", "a.7z")


def patches_vint(n):
    return bytes([n >> 7 | 128, n & 127]) if n > 127 else bytes([n])


@pytest.mark.skipif(not shutil.which("chdman"), reason="needs chdman")
def test_disc_patches():
    data = rnd.randbytes(2352 * 60)
    put(core.ROMS / "psx/Tale (Japan).bin", data), put(core.ROMS / "psx/Tale (Japan).cue", 'FILE "Tale (Japan).bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')
    ppf = b"PPF30\x02" + b"Tale in English".ljust(50) + bytes([0, 1, 0, 0]) + data[0x9320:0x9320 + 1024] + (5000).to_bytes(8, "little") + b"\5HELLO"
    put(patches.DROP / "Tale English.ppf", ppf)
    chd = core.ROMS / "psx/Chd (Japan).chd"
    subprocess.run(["chdman", "createcd", "-i", core.ROMS / "psx/Tale (Japan).cue", "-o", chd], check=True, capture_output=True)
    for game, name in ((core.ROMS / "psx/Tale (Japan).cue", "Tale English"), (chd, "Chd - Tale English")):
        assert patches.make(only(), "psx", game) == name
        assert (core.ROMS / f"psx/{name}.bin").read_bytes()[:len(data)] == data[:5000] + b"HELLO" + data[5005:]
        assert f'FILE "{name}.bin" BINARY' in (core.ROMS / f"psx/{name}.cue").read_text()
    put(core.ROMS / "psx/Wrong.bin", bytes(2352 * 60))
    with pytest.raises(core.Problem, match="another version"):
        patches.make(only(), "psx", core.ROMS / "psx/Wrong.bin")
    assert not list(core.ROMS.rglob(".omakasera*")) and not (core.ROMS / "psx/Wrong - Tale English.bin").exists()


def test_archives_notes_and_headers():
    game = put(core.ROMS / "snes/Farm (Japan).sfc", ROM)
    with zipfile.ZipFile(put(patches.DROP / "Farm EN.zip"), "w") as z:
        z.writestr("farm.ips", ips_of((512 + 7, b"EN")))
        z.writestr("readme.txt", f"Use a headered ROM.\nCRC32: {zlib.crc32(bytes(512) + ROM):08X}")
    with zipfile.ZipFile(put(patches.DROP / "nothing.zip"), "w") as z:
        z.writestr("a.txt", "x")
    p, bad = patches.scan()
    assert bad["problem"] and patches.fits(p, "snes", game) is True
    assert patches.fits(p, "snes", put(core.ROMS / "snes/Farm (USA).sfc", bytes(65536))) is False
    patches.make(p, "snes", game)
    assert (core.ROMS / "snes/Farm EN.sfc").read_bytes() == ROM[:7] + b"EN" + ROM[9:]


def test_n64_order():
    z64 = b"\x80\x37\x12\x40" + ROM[:4092]
    v64 = b"".join(z64[i + 1:i + 2] + z64[i:i + 1] for i in range(0, len(z64), 2))
    n64 = b"".join(z64[i:i + 4][::-1] for i in range(0, len(z64), 4))
    for name, data in (("a.v64", v64), ("b.n64", n64), ("c.z64", z64)):
        assert patches.rom("n64", put(core.ROMS / "n64" / name, data)) == (".z64", z64)


# ---------------------------------------------------------------- saves
def test_saves():
    put(core.ROMS / "gba/Monsters - Red (USA).gba"), put(core.ROMS / "gba/Kart.gba"), put(core.ROMS / "nds/Dogs (Europe).nds"), put(core.ROMS / "psx/Tale.chd")
    old = put(core.SAVES / "gba/Monsters - Red (USA).srm", b"\1" * 131072)
    put(saves.DROP / "Monsters Red.sav", b"\2" * 131072 + bytes(16)), put(saves.DROP / "mystery.sav", b"\3" * 8192), put(saves.DROP / "nds/Dogs (Europe).dsv", b"\4" * 8192 + saves.DESMUME + bytes(30))
    put(saves.DROP / "Tale.mcr", b"MC" + b"\5" * 131070), put(saves.DROP / "Kart.state1"), put(saves.DROP / "Kart.sav", bytes(8192)), put(saves.DROP / "odd.sav", b"x" * 777)
    found = {s["name"]: s for s in saves.scan()}
    assert found["Monsters Red"]["game"][1].name == "Monsters - Red (USA).gba" and found["mystery"]["game"] is None and "gba" in found["mystery"]["systems"]
    assert found["Dogs (Europe)"]["systems"] == ["nds"] and found["Tale"]["game"][0] == "psx" and "empty" in {s["path"].split("/")[-1]: s["why"] for s in saves.scan()}["Kart.sav"]
    assert found["odd"]["state"] == "bad"
    before = tree(core.SAVES)
    for name in ("Monsters Red", "Dogs (Europe)", "Tale"):
        saves.bring(found[name], *found[name]["game"])
    assert old.read_bytes() == b"\2" * 131072 and (core.SAVES / "nds/Dogs (Europe).sav").read_bytes() == b"\4" * 8192 and (core.SAVES / "psx/Tale.srm").exists()
    assert {s["name"]: s["state"] for s in saves.scan()}["Monsters Red"] == "in"
    for _ in range(3):
        core.undo(core.history()[0]["file"])
    assert tree(core.SAVES) == before


# ---------------------------------------------------------------- why won't it start?
def said(system, game, **more):
    return {o["name"]: o for o in doctor.look(system, game, **more)}


def test_doctor(monkeypatch, tmp_path):
    import os
    tool = put(tmp_path / "bios", "#!/bin/bash\n[ \"$2\" = gb ] && printf '> gb2players\\nMISSING - bios/no.bin\\n'\necho '> psx'\necho 'MISSING 1 or 2 bios/scph1001.bin'\necho 'UNTESTED 3 bios/scph101.bin'\necho '> psxx'\necho 'MISSING - bios/x.bin'\n")
    tool.chmod(0o755)
    monkeypatch.setattr(doctor, "BIOS", str(tool))
    cue = put(core.ROMS / "psx/Game.cue", 'FILE "Track 1.bin" BINARY\nFILE "Track 2.bin" BINARY\nFILE "gone.bin" BINARY\n')
    put(core.ROMS / "psx/Track 1.bin", b"x"), put(core.ROMS / "psx/track 2.bin", b"x"), put(core.ROMS / "psx/a.rar"), put(core.ROMS / "psx/fake.chd", b"no" * 99)
    whole = put(core.ROMS / "psx/ok.chd", b"MComprHD" + bytes(4) + (5).to_bytes(4, "big") + bytes(24) + (200).to_bytes(8, "big") + bytes(300))
    cut = put(core.ROMS / "psx/cut.chd", b"MComprHD" + bytes(4) + (5).to_bytes(4, "big") + bytes(24) + (99999).to_bytes(8, "big") + bytes(300))
    zipped = put(core.ROMS / "gba/z.zip", b"PK\3\4 not all of it")
    for f in core.ROMS.rglob("*"):
        os.utime(f, (1e9, 1e9))
    names = said("psx", cue)
    assert "gone.bin" in names["A file is missing"]["line"] and "track 2.bin" in names["A file name doesn't match"]["line"]
    assert names["1 BIOS file isn't there"]["line"].endswith("bios/scph1001.bin") and "A BIOS file is another version" in names
    assert "Batocera doesn't take .rar here" in said("psx", core.ROMS / "psx/a.rar") and not any(o["bad"] for o in said("psx", whole).values())
    assert "real" in said("psx", core.ROMS / "psx/fake.chd")["The file isn't right"]["line"] and "shorter" in said("psx", cut)["The file isn't right"]["line"]
    assert "complete .zip" in said("gba", zipped)["The file isn't right"]["line"]
    assert [g.name for g in doctor.games("psx")] == ["a.rar", "cut.chd", "fake.chd", "Game.cue", "ok.chd"]
    core.conf_edit({'psx["ok.chd"].emulator': "retired", 'psx["ok.chd"].core': "old"})
    said("psx", whole)["Its emulator isn't in this Batocera"]["fix"]()
    assert 'psx["ok.chd"].emulator' not in core.conf_all() and not any(o["bad"] for o in said("psx", whole).values())
    put(doctor.LOGS[1], f"command: ['retroarch', '-L', 'x.so', '{whole}']\n"), put(doctor.LOGS[0], "ok\n2026-12-29 10:00:00,1 ERROR Failed to load content\nbye\n")
    assert doctor.last_played() == ("psx", whole) and "Failed to load content" in said("psx", whole)["What the emulator said last time"]["line"]


def test_only_real_games_to_choose_from(monkeypatch):
    for n in ("Monkey/0.FON", "Monkey/0.MAP", "Monkey/voice.wav", "Monkey/monkey.scummvm", "Loom/DISK01.LEC", "kq6/kq6.scummvm", "kq6/ACTORS/1.BIN", "kq6/ACTORS/2.iso", "Loom/music.BIN", "Loom/loom.iso", "gamelist.xml.bak-20261207", "_info.txt (link)", "Game.sh.keys"):
        put(core.ROMS / "scummvm" / n)
    put(core.ROMS / "psx/Packed.rar"), put(core.ROMS / "snes/_info.txt (link)"), put(core.ROMS / "nes/gamelist.xml.bak-20261207"), put(core.ROMS / "gba/music.mp3")
    assert [g.name for g in doctor.games("scummvm")] == ["kq6.scummvm", "loom.iso", "monkey.scummvm"]
    assert [s for s, _ in doctor.systems()] == ["psx", "scummvm"]
    assert [g.name for g in doctor.games("psx")] == ["Packed.rar"]    # a wrong kind of file is what it's there to explain
