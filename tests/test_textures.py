import io
import os
import shutil
import struct
import subprocess
import zipfile
import zlib

import arcade
import core
import doctor
import gameid
import pytest
import textures
from conftest import put, tree

PS2, GC = core.ROMS / "ps2", core.ROMS / "gamecube"
TEX = "c321d53987f3986d-eadd4df7c9d76527-00005dd4.png"
BOXPS2 = core.content_folder("ps2", "textures")
BOXGC = core.content_folder("gamecube", "textures")


def ps2_iso(path, serial=b"SLUS_203.12"):
    pycdlib = pytest.importorskip("pycdlib")
    iso = pycdlib.PyCdlib()
    iso.new()
    text = b"BOOT2 = cdrom0:\\" + serial + b";1\r\nVER = 1.00\r\n"
    iso.add_fp(io.BytesIO(text), len(text), "/SYSTEM.CNF;1")
    iso.add_fp(io.BytesIO(bytes(400000)), 400000, "/DATA.BIN;1")
    path.parent.mkdir(parents=True, exist_ok=True)
    iso.write(str(path))
    iso.close()
    return path


def make_zip(path, names):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.writestr(n, b"tex" + n.encode())
    return path


def scan():
    return textures.scan(textures.libraries())


def test_ps2_ids(tmp_path):
    iso = ps2_iso(PS2 / "Fantasy (USA).iso")
    assert gameid.playstation2(iso) == "SLUS-20312"
    raw = iso.read_bytes()
    sectors = [raw[i:i + 2048].ljust(2048, b"\0") for i in range(0, len(raw), 2048)]
    cd = tmp_path / "cd.bin"                                   # a CD: raw mode 2 sectors
    cd.write_bytes(b"".join(b"\0" + b"\xff" * 10 + b"\0" + b"\0\2\0\2" + bytes(8) + s + bytes(280) for s in sectors))
    assert gameid.playstation2(cd) == "SLUS-20312"
    cso, index, body = tmp_path / "g.cso", [], b""
    start = 24 + 4 * (len(sectors) + 1)
    for s in sectors:
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        index.append(start + len(body))
        body += c.compress(s) + c.flush()
    index.append(start + len(body))
    cso.write_bytes(b"CISO" + struct.pack("<IQIBBH", 24, len(raw), 2048, 1, 0, 0) + struct.pack(f"<{len(index)}I", *index) + body)
    assert gameid.playstation2(cso) == "SLUS-20312"


@pytest.mark.skipif(not shutil.which("chdman"), reason="no chdman")
def test_ps2_chd(tmp_path):
    iso = ps2_iso(tmp_path / "g.iso")
    subprocess.run(["chdman", "createraw", "-i", iso, "-o", tmp_path / "dvd.chd", "-us", "2048", "-hs", "4096"], check=True, capture_output=True)
    assert gameid.playstation2(tmp_path / "dvd.chd") == "SLUS-20312"
    raw = iso.read_bytes()
    (tmp_path / "cd.bin").write_bytes(b"".join(b"\0" + b"\xff" * 10 + b"\0" + b"\0\2\0\2" + bytes(8) + raw[i:i + 2048].ljust(2048, b"\0") + bytes(280) for i in range(0, len(raw), 2048)))
    (tmp_path / "cd.cue").write_text('FILE "cd.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n')
    subprocess.run(["chdman", "createcd", "-i", tmp_path / "cd.cue", "-o", tmp_path / "cd.chd"], check=True, capture_output=True)
    assert gameid.playstation2(tmp_path / "cd.chd") == "SLUS-20312"


def test_nintendo_ids(tmp_path):
    head = b"GALE01" + bytes(100)
    block = zlib.compress(head + bytes(16000))
    files = {"a.iso": head, "b.ciso": b"CISO" + bytes(0x7ffc) + head, "c.rvz": b"RVZ\x01" + bytes(0x54) + head,
             "d.wbfs": b"WBFS" + bytes(4) + b"\x09" + bytes(503) + head,
             "e.gcz": b"\x01\xc0\x0b\xb1" + struct.pack("<IQQII", 0, len(block), 16384, 16384, 1) + struct.pack("<QI", 0, 0) + block}
    for name, data in files.items():
        assert gameid.nintendo(put(tmp_path / name, data)) == "GALE01", name
    assert gameid.nintendo(put(tmp_path / "x.iso", b"\0" * 200)) is None


def test_add_off_on_undo():
    ps2_iso(PS2 / "Fantasy (USA).iso")
    make_zip(BOXPS2 / "FantasyHD.zip", [f"FantasyHD/SLUS-20312/replacements/ui/{TEX}", "FantasyHD/readme.txt", f"FantasyHD/SLUS-20312/dumps/{TEX}"])
    before = tree(core.USERDATA)
    (p,), have = scan()
    assert p["titles"] == {"SLUS-20312": "Fantasy"} and not have
    textures.add(p, p["games"])
    home = core.CONFIGS / "PCSX2/textures/SLUS-20312/replacements"
    assert tree(home) == {f"ui/{TEX}": f"texFantasyHD/SLUS-20312/replacements/ui/{TEX}".encode()}
    assert core.conf_all()["ps2.pcsx2_texture_replacements"] == "true" and "## a comment" in core.CONF.read_text()
    waiting, (h,) = scan()
    assert not waiting and h["title"] == "Fantasy" and not h["off"]
    textures.switch(h, False)
    assert not home.exists()
    h = scan()[1][0]
    assert h["off"]
    textures.switch(h, True)
    assert home.exists()
    for _ in range(3):
        core.undo(core.history()[0]["file"])
    after = tree(core.USERDATA)
    for extra in ("system/logs/omakasera.log", "system/add-ons/omakasera/packs.json"):
        after.pop(extra, None)
    assert after == before and scan()[0]


def test_second_pack_keeps_first():
    make_zip(BOXPS2 / "one SLUS-20312.zip", [TEX]), make_zip(BOXPS2 / "two.zip", [f"SLUS_203.12/{TEX}", f"SLUS_203.12/b/{TEX}"])
    one, two = scan()[0]
    assert one["games"] == {"SLUS-20312": ""} and two["games"] == {"SLUS-20312": "SLUS_203.12"}
    textures.add(one, one["games"]), textures.add(two, two["games"])
    home = core.CONFIGS / "PCSX2/textures/SLUS-20312/replacements"
    assert len(tree(home)) == 2
    core.undo(core.history()[0]["file"])
    assert len(tree(home)) == 1


def test_dolphin_folder_and_other_region():
    put(GC / "Fighters.iso", b"GALP01" + bytes(100))
    put(BOXGC / "Fighters HD/Load/Textures/GAL/hud/tex1_64x64_ab_14.png"), put(BOXGC / "Fighters HD/readme.txt")
    (p,), _ = scan()
    assert p["games"] == {"GAL": "Load/Textures/GAL"} and p["titles"] == {"GAL": "Fighters"}
    textures.add(p, p["games"])
    assert (core.SAVES / "dolphin-emu/Load/Textures/GAL/hud/tex1_64x64_ab_14.png").exists()
    assert core.conf_all()["gamecube.hires_textures"] == "1"
    core.undo(core.history()[0]["file"])
    assert scan()[0][0]["games"] == p["games"]
    textures.add(p | {"titles": {"GALP01": "Fighters"}}, {"GALP01": p["root"]})
    assert (core.SAVES / "dolphin-emu/Load/Textures/GALP01/tex1_64x64_ab_14.png").exists()


def test_no_id_and_bad_files():
    make_zip(BOXPS2 / "mystery.zip", [f"textures/{TEX}"]), make_zip(BOXPS2 / "photos.zip", ["cat.png"]), put(BOXPS2 / "half.zip", b"PK\3\4oops")
    got = {p["name"]: p for p in scan()[0]}
    assert got["mystery"]["games"] == {} and not got["mystery"]["problem"]
    assert "No PlayStation 2 textures" in got["photos"]["problem"] and "damaged" in got["half"]["problem"]


def test_escaping_zip():
    z = make_zip(BOXPS2 / "evil.zip", [f"SLUS-20312/{TEX}", f"SLUS-20312/../../../../../../../{TEX}", f"/tmp/omk/{TEX}"])
    (p,), _ = scan()
    textures.add(p, p["games"])
    assert len(tree(core.CONFIGS / "PCSX2/textures")) == 1 and z.exists() and not (core.CONFIGS / TEX).exists()


@pytest.mark.skipif(not shutil.which("7z"), reason="no 7z")
def test_7z(tmp_path):
    put(tmp_path / f"SLUS-20312/replacements/a b/{TEX}")
    subprocess.run([shutil.which("7z"), "a", str(BOXPS2 / "pack.7z"), "SLUS-20312"], cwd=tmp_path, check=True, capture_output=True)
    (p,), _ = scan()
    assert p["count"] == 1
    textures.add(p, p["games"])
    assert (core.CONFIGS / f"PCSX2/textures/SLUS-20312/replacements/a b/{TEX}").exists() and not textures.STAGING.exists()


@pytest.mark.skipif(not shutil.which("7z"), reason="no 7z")
def test_7z_as_on_batocera(tmp_path, monkeypatch):
    """Batocera 44's 7z only finds its other half when it's called by its full path. And one that can't run doesn't make an archive bad."""
    real, bin_ = shutil.which("7z"), tmp_path / "bin"
    put(tmp_path / f"SLUS-20312/replacements/{TEX}")
    subprocess.run([real, "a", str(BOXPS2 / "pack.7z"), "SLUS-20312"], cwd=tmp_path, check=True, capture_output=True)
    # a program, not a script: a script is always told its full path
    source = put(tmp_path / "7z.c", '#include <stdio.h>\n#include <string.h>\n#include <unistd.h>\nint main(int c, char **v) { if (!strchr(v[0], 47)) '
                 '{ fprintf(stderr, "Can\'t load \'./7z.dll\' (./7z.so: cannot open)"); return 2; } v[0] = "%s"; execv(v[0], v); return 9; }' % real)
    bin_.mkdir()
    if not shutil.which("gcc") or subprocess.run(["gcc", "-o", str(bin_ / "7z"), str(source)], check=False).returncode:
        pytest.skip("no compiler")
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    assert subprocess.run(["7z", "l", str(BOXPS2 / "pack.7z")], capture_output=True, check=False).returncode == 2
    assert scan()[0][0]["count"] == 1 and doctor.damaged(BOXPS2 / "pack.7z") is None
    assert arcade.contents(BOXPS2 / "pack.7z")[1] == {TEX.lower()}
    put(bin_ / "7z", "#!/bin/sh\necho \"Can't load './7z.dll'\" >&2\nexit 2\n")
    (bin_ / "7z").chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_))                      # without 7zr, which would stand in for it
    assert doctor.damaged(BOXPS2 / "pack.7z") is None and arcade.contents(BOXPS2 / "pack.7z") is arcade.UNKNOWN


def test_full_drive(monkeypatch):
    make_zip(BOXPS2 / "p.zip", [f"SLUS-20312/{TEX}"])
    (p,), _ = scan()
    monkeypatch.setattr(shutil, "disk_usage", lambda _: type("d", (), {"free": 1000}))
    with pytest.raises(core.Problem, match="Not enough room"):
        textures.add(p, p["games"])
    assert core.history() == [] and "ps2.pcsx2_texture_replacements" not in core.conf_all()


def n64_rom(name, order="z64"):
    data = b"\x80\x37\x12\x40" + bytes(28) + name.encode().ljust(20) + bytes(12)
    if order == "v64":
        return b"".join(data[i + 1:i + 2] + data[i:i + 1] for i in range(0, 64, 2))
    return b"".join(data[i:i + 4][::-1] for i in range(0, 64, 4)) if order == "n64" else data


def folder(system):
    return core.content_folder(system, "textures")


def back_to_start(before, times=1):
    for _ in range(times):
        core.undo(core.history()[0]["file"])
    after = tree(core.USERDATA)
    for extra in ("system/logs/omakasera.log", "system/add-ons/omakasera/packs.json"):
        after.pop(extra, None)
    assert after == before


def test_n64_loose_and_whole():
    put(core.ROMS / "n64/Plumber (USA).v64", n64_rom("SUPER PLUMBER 64", "v64")), put(core.ROMS / "n64/Racer.n64", n64_rom("RACER: 64", "n64"))
    with zipfile.ZipFile(core.ROMS / "n64/Zip.zip", "w") as z:
        z.writestr("Zipped.z64", n64_rom("ZIPPED"))
    assert {gameid.n64(core.ROMS / "n64" / f) for f in ("Plumber (USA).v64", "Racer.n64", "Zip.zip")} == {"SUPER PLUMBER 64", "RACER- 64", "ZIPPED"}
    put(textures.MUPEN, "[Core]\nVersion = 1.01\n\n[Video-GLideN64]\ntxHiresEnable = False\nFXAA = 1\n\n[Video-Rice]\ntxHiresEnable = 7\n")
    make_zip(folder("n64") / "a.zip", ["Pack/hires_texture/SUPER PLUMBER 64/x/SUPER PLUMBER 64#0A1B2C3D#0#2_all.png", "Pack/readme.txt",
                                       "Pack/hires_texture/SUPER PLUMBER 64/SUPER PLUMBER 64#0A1B2C3D#2#1#00AA11BB_ciByRGBA.png"])
    put(folder("n64") / "RACER- 64_HIRESTEXTURES.htc", b"cache"), put(folder("n64") / "NEW_HIRESTEXTURES.hts")
    before = tree(core.USERDATA)
    waiting = {p["name"]: p for p in scan()[0]}
    assert waiting["a"]["games"] == {"SUPER PLUMBER 64": "Pack/hires_texture/SUPER PLUMBER 64"} and waiting["a"]["titles"] == {"SUPER PLUMBER 64": "Plumber"}
    racer = waiting["RACER- 64_HIRESTEXTURES"]
    assert racer["titles"] == {"RACER- 64_HIRESTEXTURES.htc": "Racer"} and ".hts" in waiting["NEW_HIRESTEXTURES"]["problem"]
    textures.add(waiting["a"], waiting["a"]["games"]), textures.add(racer, racer["games"])
    assert set(tree(core.USERDATA / "system/.local/share/mupen64plus/hires_texture")) == {
        "SUPER PLUMBER 64/x/SUPER PLUMBER 64#0A1B2C3D#0#2_all.png", "SUPER PLUMBER 64/SUPER PLUMBER 64#0A1B2C3D#2#1#00AA11BB_ciByRGBA.png"}
    assert (core.USERDATA / "system/.cache/mupen64plus/cache/RACER- 64_HIRESTEXTURES.htc").read_bytes() == b"cache"
    conf = core.conf_all()
    assert conf['n64["Plumber (USA).v64"].core'] == "gliden64" and conf['n64["Racer.n64"].mupen64plus_LoadHiResTextures'] == "True" and 'n64["Zip.zip"].core' not in conf
    text = textures.MUPEN.read_text()
    assert "txHiresEnable = True" in text and "txHiresFullAlphaChannel = True" in text and "txHiresEnable = 7" in text and "FXAA = 1" in text
    have = {h["title"]: h for h in scan()[1]}
    assert set(have) == {"Plumber", "Racer"}
    textures.switch(have["Racer"], False)
    assert {h["title"]: h["off"] for h in scan()[1]} == {"Plumber": False, "Racer": True}
    back_to_start(before, 3)


def test_n64_in_retroarch():
    core.conf_edit({"n64.emulator": "libretro", "n64.core": "mupen64plus-next"})
    put(core.ROMS / "n64/Plumber.z64", n64_rom("SUPER PLUMBER 64")), put(folder("n64") / "p/SUPER PLUMBER 64#0A1B2C3D#0#2_all.png")
    (p,), _ = scan()
    textures.add(p, p["games"])
    assert (core.USERDATA / "bios/Mupen64plus/hires_texture/SUPER PLUMBER 64/SUPER PLUMBER 64#0A1B2C3D#0#2_all.png").exists() and not textures.MUPEN.exists()


def test_nes_by_hash():
    import hashlib
    rom = b"NES\x1a" + bytes(12) + b"program" * 100
    put(core.ROMS / "nes/Blob Quest (USA).nes", rom), put(core.ROMS / "nes/Other.nes", b"NES\x1aother")
    with zipfile.ZipFile(folder("nes") / "blobhd.zip", "w") as z:
        z.writestr("blob/hires.txt", f"<ver>106\n<supportedRom>{'0' * 40},{hashlib.sha1(rom[16:]).hexdigest().upper()}\n<img>a.png\n")
        z.writestr("blob/a.png", "png")
    before = tree(core.USERDATA)
    (p,), _ = scan()
    assert p["games"] == {"Blob Quest (USA)": "blob"}
    textures.add(p, p["games"])
    assert set(tree(core.USERDATA / "bios/HdPacks")) == {"Blob Quest (USA)/hires.txt", "Blob Quest (USA)/a.png"}
    assert core.conf_all()['nes["Blob Quest (USA).nes"].core'] == "mesen"
    back_to_start(before)


def test_psp_and_3ds():
    pycdlib = pytest.importorskip("pycdlib")
    iso = pycdlib.PyCdlib()
    iso.new()
    iso.add_fp(io.BytesIO(b"ULUS-10064|0001|G"), 17, "/UMD_DATA.BIN;1")
    iso.write(str(core.ROMS / "psp/Pocket Game.iso"))
    put(core.ROMS / "3ds/Island.3ds", bytes(0x100) + b"NCSD" + bytes(4) + (0x0004000000112233).to_bytes(8, "little") + bytes(32))
    make_zip(folder("psp") / "hd.zip", ["Some pack/new/a.png"])
    with zipfile.ZipFile(folder("psp") / "hd.zip", "a") as z:
        z.writestr("Some pack/textures.ini", "[options]\nversion = 1\n[games]\nULES00151 = textures.ini\nULUS10064 = textures.ini\n[hashes]\nx = new/a.png\n")
    put(folder("3ds") / "pack/load/textures/0004000000112233/tex1_64x64_0123456789ABCDEF_13.png")
    before = tree(core.USERDATA)
    waiting = {p["system"]: p for p in scan()[0]}
    assert waiting["psp"]["titles"] == {"ULUS10064": "Pocket Game"} and waiting["3ds"]["titles"] == {"0004000000112233": "Island"}
    textures.add(waiting["psp"], waiting["psp"]["games"]), textures.add(waiting["3ds"], waiting["3ds"]["games"])
    assert set(tree(core.CONFIGS / "ppsspp/PSP/TEXTURES")) == {"ULUS10064/textures.ini", "ULUS10064/new/a.png"}
    assert (core.SAVES / "3ds/azahar-emu/load/textures/0004000000112233/tex1_64x64_0123456789ABCDEF_13.png").exists()
    assert core.conf_all()["3ds.azahar_custom_textures"] == "1-normal"
    back_to_start(before, 2)


def test_ps1_kinds():
    ps2_iso(core.ROMS / "psx/Old One.iso", b"SLUS_005.94")
    put(folder("psx") / "good/SLUS-00594/vram-write-0123456789abcdef0123456789abcdef.png"), put(folder("psx") / "SLUS-00594 beetle/0a1b2c3d-11223344.png")
    waiting = {p["name"]: p for p in scan()[0]}
    assert "another PS1 emulator" in waiting["SLUS-00594 beetle"]["problem"] and waiting["good"]["titles"] == {"SLUS-00594": "Old One"}
    assert "DuckStation" in textures.add(waiting["good"], waiting["good"]["games"])
    assert (core.CONFIGS / "duckstation/textures/SLUS-00594/vram-write-0123456789abcdef0123456789abcdef.png").exists()
