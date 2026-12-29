"""Xbox copies and smaller discs, with the real chdman. OMK_XISO is the real extract-xiso, to have it read what comes out."""
import os
import random
import shutil
import struct
import subprocess
import threading
import zipfile

import core
import discs
import doctor
import drive
import images
import pytest
import sony
from conftest import put, tree

GO, R = threading.Event(), core.ROMS
chd = pytest.mark.skipif(not shutil.which("chdman"), reason="needs chdman")


@pytest.fixture(autouse=True)
def box_too(box):
    GO.clear()
    es = box / "es/es_systems.cfg"
    text = es.read_text().replace("<extension>.iso .cso</extension>", '<extension>.iso .cso .chd</extension><emulators><emulator name="ppsspp"><cores><core default="true">ppsspp</core></cores></emulator></emulators>')
    text = text.replace("<extension>.iso .chd .m3u .cso</extension>", '<extension>.iso .cue .chd .cso</extension><emulators><emulator name="pcsx2"><cores><core default="true">pcsx2</core></cores></emulator></emulators>')
    text = text.replace("<extension>.gdi .chd .m3u</extension>", '<extension>.gdi .chd .m3u</extension><emulators><emulator name="libretro"><cores><core default="true">flycast</core></cores></emulator></emulators>')
    es.write_text(text.replace("</systemList>", "<system><name>xbox</name><path>/userdata/roms/xbox</path><extension>.iso</extension></system><system><name>fmtowns</name><path>/userdata/roms/fmtowns</path>"
                               '<extension>.cue .chd</extension><emulators><emulator name="tsugaru"><cores><core default="true">tsugaru</core></cores></emulator></emulators></system></systemList>'))
    for s in ("xbox", "fmtowns"):
        (R / s).mkdir(parents=True)
    return box


def noise(n, seed=1):
    return random.Random(seed).randbytes(n // 4) + bytes(n - n // 4)


def quiet(_):
    pass


# ---------------------------------------------------------------- Xbox
def xiso(path, at=images.GAME):
    """A disc with a.xbe, media/b.bin and an empty file, the way the console lays them out."""
    def entry(left, right, sector, size, attr, name):
        return (struct.pack("<HHIIBB", left, right, sector, size, attr, len(name)) + name).ljust(-(-(14 + len(name)) // 4) * 4, b"\xff")
    a, b = noise(5000), noise(70000, 2)
    root = entry(20 // 4, 44 // 4, 60, len(a), 0x20, b"a.xbe").ljust(20, b"\xff")
    root += entry(0, 0, 0, 0, 0x20, b"NOTHING.TX").ljust(24, b"\xff") + entry(0, 0, 40, 2048, 0x10, b"media")
    media = entry(0, 0, 900, len(b), 0x20, b"b.bin")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        for sector, data in ((32, images.MAGIC + struct.pack("<II", 33, 2048) + bytes(0x7EC - 28) + images.MAGIC), (33, root.ljust(2048, b"\xff")), (40, media.ljust(2048, b"\xff")), (60, a), (900, b)):
            f.seek(at + sector * 2048)
            f.write(data)
        f.truncate(at + 40000 * 2048)
    return a, b


def test_xbox_copy(tmp_path):
    a, b = xiso(R / "xbox/Blob Halo (USA).iso")
    xiso(R / "xbox/Fine.iso", 0), put(R / "xbox/No.iso", b"x")
    before = (R / "xbox/Blob Halo (USA).iso").stat().st_size
    (g,) = images.xbox()
    images.fix_xbox(g, True, quiet, GO)
    new = R / "xbox/Blob Halo (USA).iso"
    data = new.read_bytes()
    assert not images.xbox() and len(data) < 2_100_000 and data[60 * 2048:][:5000] == a and data[900 * 2048:][:70000] == b
    if os.environ.get("OMK_XISO"):                             # the tool the wiki tells you to use agrees
        said = subprocess.run([os.environ["OMK_XISO"], "-d", tmp_path / "x", "-x", new], capture_output=True, text=True)
        out = {k.split("/", 1)[-1] if k.startswith("Blob") else k: v for k, v in tree(tmp_path / "x").items()}
        assert out["a.xbe"] == a and out["media/b.bin"] == b, said.stdout + said.stderr
    core.undo(core.history()[0]["file"])
    assert new.stat().st_size == before and images.xbox()
    images.fix_xbox(images.xbox()[0], False, quiet, GO)
    assert not images.xbox() and not core.history() and sorted(p.name for p in (R / "xbox").iterdir()) == ["Blob Halo (USA).iso", "Fine.iso", "No.iso"]


def test_xbox_unfinished_and_stopped():
    path = R / "xbox/B.iso"
    xiso(path)
    with path.open("r+b") as f:
        f.truncate(images.GAME + 901 * 2048)
    with pytest.raises(core.Problem, match="not finished"):
        images.fix_xbox(images.xbox()[0], False, quiet, GO)
    xiso(path)
    GO.set()
    with pytest.raises(core.Problem, match="Stopped"):
        images.fix_xbox(images.xbox()[0], False, quiet, GO)
    assert [p.name for p in (R / "xbox").iterdir()] == ["B.iso"] and images.xbox()


# ---------------------------------------------------------------- shrinking
def cd(folder, name, tracks=2):
    sheet = ""
    for n in range(1, tracks + 1):
        put(folder / f"{name} (Track {n}).bin", noise(2352 * 900, n))
        sheet += f'FILE "{name} (Track {n}).bin" BINARY\n  TRACK {n:02d} {"MODE2/2352" if n == 1 else "AUDIO"}\n' + ("    INDEX 00 00:00:00\n    INDEX 01 00:02:00\n" if n > 1 else "    INDEX 01 00:00:00\n")
    put(folder / f"{name}.cue", sheet)


@chd
def test_shrink_cds_with_playlist_settings_and_art(monkeypatch):
    calls = []
    monkeypatch.setattr(core, "menu_call", lambda p, *a, **k: calls.append((p, a)))
    for n in (1, 2):
        cd(R / "psx", f"Blob (Disc {n})")
    put(R / "psx/Blob.m3u", "Blob (Disc 1).cue\nBlob (Disc 2).cue\n")
    cd(R / "psx", "Solo"), put(R / "psx/gamelist.xml", "<gameList><game><path>./Solo.cue</path><name>Solo Quest</name><image>./images/s.png</image></game></gameList>")
    core.conf_edit({'psx["Solo.cue"].core': "duckstation", 'psx["Solo.cue"].emulator': "duckstation"})
    games = images.scan()
    assert sorted(g["name"] for g in games) == ["Blob (Disc 1)", "Blob (Disc 2)", "Solo"]
    text = images.shrink(games, quiet, GO)
    assert text.startswith("3 games shrunk") and "|" not in text
    assert sorted(p.name for p in (R / "psx").iterdir()) == ["Blob (Disc 1).chd", "Blob (Disc 2).chd", "Blob.m3u", "Solo.chd", "gamelist.xml"]
    assert (R / "psx/Blob.m3u").read_text() == "Blob (Disc 1).chd\nBlob (Disc 2).chd\n" and not discs.scan()
    added = [a[0].decode() for p, a in calls if p == "/addgames/psx"]
    assert len(added) == 1 and "./Solo.chd" in added[0] and "Solo Quest" in added[0] and "s.png" in added[0]
    conf = core.conf_all()
    assert conf['psx["Solo.chd"].core'] == "duckstation" and 'psx["Solo.cue"].core' not in conf
    assert not images.scan() and not core.history()


@chd
@pytest.mark.parametrize("system", ["ps2", "psp"])
def test_shrink_dvds(system, tmp_path):
    data = noise(2048 * 3000)
    put(R / system / "Blob.iso", data)
    images.shrink(images.scan(), quiet, GO)
    assert [p.name for p in (R / system).iterdir()] == ["Blob.chd"]
    subprocess.run(["chdman", "extractdvd", "-i", R / system / "Blob.chd", "-o", tmp_path / "x"], check=True, capture_output=True)
    assert (tmp_path / "x").read_bytes() == data
    if system == "psp":
        assert "Hunk Size:    2,048" in subprocess.run(["chdman", "info", "-i", R / "psp/Blob.chd"], capture_output=True, text=True).stdout


@chd
def test_shrink_gdi():
    for n, size in ((1, 2352 * 600), (2, 2352 * 700), (3, 2352 * 1500)):
        put(R / f"dreamcast/track0{n}.{'raw' if n == 2 else 'bin'}", noise(size, n))
    put(R / "dreamcast/Blob.gdi", "3\n1 0 4 2352 track01.bin 0\n2 600 0 2352 track02.raw 0\n3 45000 4 2352 track03.bin 0\n")
    assert doctor.parts(R / "dreamcast/Blob.gdi") == ["track01.bin", "track02.raw", "track03.bin"]
    assert images.shrink(images.scan(), quiet, GO).startswith("1 game shrunk")
    assert [p.name for p in (R / "dreamcast").iterdir()] == ["Blob.chd"]


@chd
def test_what_is_left_alone(monkeypatch):
    cd(R / "psx", "Crypt"), put(R / "psx/Crypt.sbi"), cd(R / "psx", "Done"), put(R / "psx/Done.chd"), cd(R / "psx", "Holes")
    (R / "psx/Holes (Track 2).bin").unlink()
    cd(R / "fmtowns", "Towns")                                 # Tsugaru can't open .chd
    put(R / "psp/Tiny.iso", b"x" * 2048)
    assert images.scan() == []
    core.conf_edit({"ps2.emulator": "play", "ps2.core": "play"})
    put(R / "ps2/Blob.iso", noise(2048 * 3000))
    assert images.scan() == []
    core.conf_edit({"ps2.emulator": None, "ps2.core": None})
    assert len(images.scan()) == 1
    before = tree(R)
    monkeypatch.setattr(images, "same", lambda *_: False)
    with pytest.raises(core.Problem, match="wasn't exactly the same"):
        images.shrink(images.scan(), quiet, GO)
    GO.set()
    with pytest.raises(core.Problem, match="Stopped"):
        images.shrink(images.scan(), quiet, GO)
    GO.clear()
    monkeypatch.setattr(images.shutil, "disk_usage", lambda _: type("D", (), {"free": 1000}))
    with pytest.raises(core.Problem, match="enough room"):
        images.shrink(images.scan(), quiet, GO)
    monkeypatch.setattr(drive, "chdman", lambda: None)
    assert tree(R) == before and images.scan() == []


# ---------------------------------------------------------------- PSP DLC
def test_psp_dlc(monkeypatch):
    monkeypatch.setattr(sony.gameid, "library", lambda s: [{"id": "ULUS10001", "name": "Blob Portable", "path": "x"}])
    C = core.CONTENT / "psp-content"
    put(C / "dlc/ULUS10001/PARAM.PBP", b"p"), put(C / "dlc/ULUS10001/sub/A.EDAT", b"a"), put(C / "dlc/ULES99999/x", b"x"), put(C / "dlc/loose/file")
    with zipfile.ZipFile(C / "updates/up.zip", "w") as z:
        z.writestr("PSP/GAME/ULUS10001/PBOOT.PBP", b"new"), z.writestr("PSP/GAME/ULUS10001/../../../evil", b"no")
    mine = put(sony.PSP / "ULUS10001/PBOOT.PBP", b"older")
    assert sorted((s["label"], s["kind"], s["state"]) for s in sony.scan()) == [("Blob Portable", "dlc", "new"), ("Blob Portable", "update", "new"), ("ULES99999", "dlc", "bad"), ("loose", "dlc", "bad")]
    assert sony.install(sony.scan(), quiet, GO) == "2 installed"
    assert tree(sony.PSP) == {"ULUS10001/PARAM.PBP": b"p", "ULUS10001/sub/A.EDAT": b"a", "ULUS10001/PBOOT.PBP": b"new"}
    assert [s["state"] for s in sony.scan() if s["id"] == "ULUS10001"] == ["in", "in"]
    for h in core.history():
        core.undo(h["file"])
    assert mine.read_bytes() == b"older" and not (sony.PSP / "ULUS10001/PARAM.PBP").exists()


@chd
def test_the_screen():
    import app
    import pygame
    from test_app import wait
    put(R / "ps2/Blob.iso", noise(2048 * 3000)), xiso(R / "xbox/Halo.iso")
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    assert a.cards()[0][3] == ("1 TO FIX", True)
    a.open_discs(), a.draw(), a.act("ok"), a.draw(), a.act("right"), a.act("ok"), wait(a)
    assert "can be played" in a.toast and [i["label"] for i in a.pages[-1]["items"]] == ["Save drive space", "How to swap discs"]
    a.act("ok"), a.draw(), a.act("ok"), a.draw(), a.act("ok"), wait(a)
    assert "1 game shrunk" in a.dialog["text"] and (R / "ps2/Blob.chd").exists()
