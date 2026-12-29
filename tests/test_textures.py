import io
import shutil
import struct
import subprocess
import zipfile
import zlib

import core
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
    return textures.scan({s: gameid.library(s) for s in textures.SYSTEMS})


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
    subprocess.run(["7z", "a", str(BOXPS2 / "pack.7z"), "SLUS-20312"], cwd=tmp_path, check=True, capture_output=True)
    (p,), _ = scan()
    assert p["count"] == 1
    textures.add(p, p["games"])
    assert (core.CONFIGS / f"PCSX2/textures/SLUS-20312/replacements/a b/{TEX}").exists() and not textures.STAGING.exists()


def test_full_drive(monkeypatch):
    make_zip(BOXPS2 / "p.zip", [f"SLUS-20312/{TEX}"])
    (p,), _ = scan()
    monkeypatch.setattr(shutil, "disk_usage", lambda _: type("d", (), {"free": 1000}))
    with pytest.raises(core.Problem, match="Not enough room"):
        textures.add(p, p["games"])
    assert core.history() == [] and "ps2.pcsx2_texture_replacements" not in core.conf_all()
