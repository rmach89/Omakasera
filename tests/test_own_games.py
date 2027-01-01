"""Cartridge readers and the disc drive. The real redumper splits and checks a made-up disc."""
import os
import sys
import threading
from pathlib import Path

import carts
import core
import drive
import fakedisc
import pytest
import tools
from conftest import put, tree
from test_app import wait

GO = threading.Event()
MORE = {"gb": ".gb .zip", "gbc": ".gbc .zip", "megadrive": ".bin .md .gen", "sega32x": ".32x .bin", "gba": ".gba", "msx1": ".rom .dsk", "wswanc": ".wsc", "c64": ".crt",
        "pcenginecd": ".cue .chd", "megacd": ".cue .chd .m3u", "neogeocd": ".cue .chd", "3do": ".iso .chd .cue", "amigacd32": ".cue .chd", "cdi": ".chd .cue", "pcfx": ".cue .chd"}


@pytest.fixture(autouse=True)
def places(box, monkeypatch):
    GO.clear()
    es = box / "es/es_systems.cfg"
    es.write_text(es.read_text().replace("</systemList>", "".join(f"<system><name>{n}</name><path>/userdata/roms/{n}</path><extension>{e}</extension></system>" for n, e in MORE.items()) + "</systemList>"))
    monkeypatch.setattr(carts, "MEDIA", box / "media")
    monkeypatch.setattr(carts, "TTY", box / "tty")
    monkeypatch.setattr(drive, "BLOCK", box / "block")
    monkeypatch.setattr(drive, "DEV", box / "dev")
    return box


def gb(color=0, size=0x8000, good=True):
    d = bytearray(os.urandom(size))
    d[0x143] = color
    n = (sum(d) - d[0x14E] - d[0x14F]) & 0xFFFF
    d[0x14E], d[0x14F] = n >> 8, n & 255
    if not good:
        d[0x4000] ^= 255
    return bytes(d)


def games():
    return {g["name"]: g for d in carts.scan() for g in d["games"]}


def quiet(_):
    pass


def test_oscr_card(places):
    card, save = places / "media/OSCR", os.urandom(8192)
    put(card / "GB/ROM/Blob Quest/3/Blob Quest.gb", gb(good=False))
    put(card / "GB/ROM/Blob Quest/12/Blob Quest.gb", good := gb())
    put(card / "GB/SAVE/Blob Quest/11/Blob Quest.sav", bytes(8192))
    put(card / "GB/SAVE/Blob Quest/13/Blob Quest.sav", save)
    put(card / "GB/ROM/Colour Blob/4/Colour Blob.gb", gb(0x80))
    put(card / "MD/ROM/Blob 32X/5/Blob 32X.BIN", b"\0" * 0x100 + b"SEGA 32X".ljust(0x100) + b"x" * 512)
    put(card / "MD/ROM/Blob Drive/6/Blob Drive.BIN", b"\0" * 0x100 + b"SEGA GENESIS".ljust(0x100) + b"x" * 512)
    put(card / "MSX/ROM/Blob/7/Blob.bin", b"AB" * 9000)
    put(card / "GBA/ROM/BLOBADV/8/BLOBADV.gba", b"z" * 4096)
    put(card / "GBA/SAVE/BLOBADV/9/BLOBADV.eep", os.urandom(512))
    put(card / "VSMILE/ROM/X/9/X.bin")
    put(card / "nes.txt")
    before = tree(card)
    found = games()
    assert {n: (g["system"], g["end"]) for n, g in found.items() if not g["why"]} == {
        "Blob Quest": ("gb", ".gb"), "Colour Blob": ("gbc", ".gbc"), "Blob 32X": ("sega32x", ".32x"), "Blob Drive": ("megadrive", ".bin"), "Blob": ("msx1", ".rom"), "BLOBADV": ("gba", ".gba")}
    assert "no system" in found["X"]["why"]
    got = carts.bring(found["Blob Quest"], "Blob Quest (USA)", quiet, GO)
    assert got["right"] is True and got["save"] == "placed"
    assert (core.ROMS / "gb/Blob Quest (USA).gb").read_bytes() == good and (core.SAVES / "gb/Blob Quest (USA).srm").read_bytes() == save
    assert games()["Blob Quest"]["have"].endswith("Blob Quest (USA).gb")
    new = [g for g in games().values() if not g["have"] and not g["why"]]
    assert carts.bring_all(new, quiet, GO) == (5, ["BLOBADV"])        # made up, so its header is wrong
    assert (core.SAVES / "gba/BLOBADV.srm").stat().st_size == 512
    assert not [g for g in games().values() if not g["have"] and not g["why"]]
    assert tree(card) == before                                # only ever read
    for h in core.history():
        core.undo(h["file"])
    assert not tree(core.ROMS) and not tree(core.SAVES)


def test_a_save_here_is_kept(places):
    card = places / "media/BENNVENN"
    put(card / "MODE.TXT"), put(card / "DEBUG.TXT")
    put(card / "BLOBRED.GB", gb())
    put(card / "BLOBRED.SAV", theirs := os.urandom(8192))
    mine = put(core.SAVES / "gb/BLOBRED.srm", b"m" * 8192)
    before = tree(card)
    assert carts.scan()[0]["reader"] == "Joey Jr"
    got = carts.bring(games()["BLOBRED"], "BLOBRED", quiet, GO)
    assert got["save"] == "there" and mine.read_bytes() == b"m" * 8192
    carts.swap_save(games()["BLOBRED"], got["game"])
    assert mine.read_bytes() == theirs
    core.undo(core.history()[0]["file"])
    assert mine.read_bytes() == b"m" * 8192 and tree(card) == before


def test_joey_dirty_contacts_and_no_cartridge(places):
    card = places / "media/BENNVENN"
    put(card / "MODE!.TXT"), put(card / "DEBUG.TXT")
    assert "Clean" in carts.scan()[0]["note"] and not carts.scan()[0]["games"]
    put(card / "BLOB.GBC", gb(0xC0, good=False))
    assert carts.bring(games()["BLOB"], "Blob", quiet, GO)["right"] is False


def test_retrode_and_other_drives(places):
    card = places / "media/usb0"
    put(card / "RETRODE.CFG"), put(card / "SUPER BLOB.A0DA.sfc", b"s" * 0x8000), put(card / "SUPER BLOB.A0DA.srm", b"q" * 2048)
    put(places / "media/STICK/photo.gb"), put(places / "media/STICK/GB/notes.txt")
    (places / "media/usb1").mkdir()
    assert [d["reader"] for d in carts.scan()] == ["Retrode2"]
    got = carts.bring(games()["SUPER BLOB"], "Super Blob", quiet, GO)
    assert Path(got["game"]).name == "Super Blob.sfc" and got["save"] == "placed"
    put(core.ROMS / "snes/Other.sfc", b"different")
    assert carts.bring(games()["SUPER BLOB"], "Other", quiet, GO)["game"].endswith("Other (2).sfc")


def test_empty_and_stopped_reads_change_nothing(places):
    put(places / "media/J/MODE.TXT"), put(places / "media/J/A.GB", b"\xff" * 0x8000)
    with pytest.raises(core.Problem, match="empty"):
        carts.bring(games()["A"], "A", quiet, GO)
    put(places / "media/J/B.GB", gb())
    GO.set()
    with pytest.raises(core.Problem, match="Stopped"):
        carts.bring(games()["B"], "B", quiet, GO)
    assert not tree(core.ROMS) and not core.history()


def test_names():
    assert tools.clean('Final Blob VII: "The" Game disc 2') == "Final Blob VII The Game (Disc 2)"
    assert tools.clean("Blob (Disc 1)") == "Blob (Disc 1)" and tools.clean("Discworld 2") == "Discworld 2" and tools.clean(" ../../x ") == "x"


# ---------------------------------------------------------------- GBxCart RW
def flash(places, body):
    put(places / "usb/idVendor", "1a86\n"), put(places / "usb/idProduct", "7523\n")
    (places / "usb/1-1:1.0/ttyUSB0/tty/ttyUSB0").mkdir(parents=True)
    (places / "tty").mkdir()
    (places / "tty/ttyUSB0").mkdir()
    (places / "tty/ttyUSB0/device").symlink_to(places / "usb/1-1:1.0/ttyUSB0")
    home = tools.HOME / tools.FLASHGBX[0] / "FlashGBX"
    put(home / "__init__.py", ""), put(home / "__main__.py", "import sys\nfrom pathlib import Path\na = sys.argv\nout = Path(a[-1])\n" + body)


def test_gbxcart(places):
    assert carts.gbxcart() is None
    flash(places, "assert a[a.index('--device-port') + 1] == '/dev/ttyUSB0'\nassert a[a.index('--action') + 1].startswith('backup-')\n"
                  "print('\\r 40.5% \\r 100.0%')\nn = 'BLOB_RED-0' + ('.gb' if 'backup-rom' in a else '.sav')\n(out / n).write_bytes(b'r' * 32768)\n")
    assert carts.gbxcart() == "/dev/ttyUSB0"
    said = []
    one = carts.flashgbx(False, "/dev/ttyUSB0", said.append, GO)
    assert "Reading the game... 100%" in said and one["name"] == "BLOB RED-0" and one["save"]
    assert carts.bring(one, "Blob Red", quiet, GO)["save"] == "placed"


def test_gbxcart_says_what_is_wrong(places):
    flash(places, "print('No devices found.')\nsys.exit(1)\n")
    with pytest.raises(core.Problem, match="No GBxCart RW answers"):
        carts.flashgbx(True, "/dev/ttyUSB0", quiet, GO)


def test_real_flashgbx_without_a_reader():
    pytest.importorskip("PIL")
    with pytest.raises(core.Problem, match="No GBxCart RW answers"):
        carts.flashgbx(True, "/dev/ttyUSB0", quiet, GO)


# ---------------------------------------------------------------- discs
def from_dict(sectors):
    return lambda at, n: b"".join(sectors.get(at + i, bytes(2048)) for i in range(n))


@pytest.mark.parametrize("sectors, start, wanted", [
    (fakedisc.iso({"SYSTEM.CNF": b"BOOT = cdrom:\\SLUS_005.94;1\r\n"}), 0, ("psx", "Blob Quest", "SLUS-00594")),
    (fakedisc.iso({"SYSTEM.CNF": b"BOOT2 = cdrom0:\\SLES_500.09;1\r\n"}, label=b"SLES_50009"), 0, ("ps2", "", "SLES-50009")),
    (fakedisc.iso({"PSX.EXE": b"PS-X EXE"}), 0, ("psx", "Blob Quest", "")),
    (fakedisc.iso({"IPL.TXT": b"x"}, b"APPLE"), 0, ("neogeocd", "Blob Quest", "")),
    (fakedisc.iso({"CD32.TM": b"x"}, b"CDTV"), 0, ("amigacd32", "Blob Quest", "")),
    (fakedisc.iso({}, b"CD-RTOS CD-BRIDGE"), 0, ("cdi", "Blob Quest", "")),
    (fakedisc.iso({"SETUP.EXE": b"MZ"}, b"WIN32"), 0, (None, "Blob Quest", "")),
    ({0: (b"SEGA SEGASATURN SEGA ENTERPRISESGS-9999   V1.00019990101CD-2/3  ".ljust(0x60) + b"BLOB SAGA").ljust(2048)}, 0, ("saturn", "Blob Saga (Disc 2)", "GS-9999")),
    ({0: (b"SEGADISCSYSTEM  ".ljust(0x100) + b"SEGA MEGA DRIVE ".ljust(0x50) + b"BLOB CD".ljust(48) + b"GM T-00000 -00").ljust(2048)}, 0, ("megacd", "Blob CD", "GM T-00000 -00")),
    ({0: b"SEGA SEGAKATANA ".ljust(2048)}, 0, ("dreamcast", "", "")),
    ({0: b"\x01ZZZZZ\x01".ljust(2048, b"\0")}, 0, ("3do", "", "")),
    ({3000: bytes(2048), 3001: (bytes(32) + b"PC Engine CD-ROM SYSTEM\0").ljust(2048, b"\0")}, 3000, ("pcenginecd", "", "")),
    ({3000: b"PC-FX:Hu_CD-ROM ".ljust(2048)}, 3000, ("pcfx", "", "")),
    ({}, 0, (None, "", ""))])
def test_whose_disc(sectors, start, wanted):
    got = drive.identify(from_dict(sectors), start)
    assert got == wanted or wanted[1] == "Blob CD" and got[1].lower() == "blob cd" and got[::2] == wanted[::2]


def insert(places, monkeypatch, image=b"", dvd=False, index=((0, True),)):
    put(places / "dev/sr0", image), put(places / "block/sr0/size", str(len(image) // 512))
    (places / "block/sr0/device/scsi_generic/sg3").mkdir(parents=True)
    monkeypatch.setattr(drive, "loaded", lambda n: True)
    monkeypatch.setattr(drive, "is_dvd", lambda n: dvd)
    monkeypatch.setattr(drive, "tracks", lambda n: list(index))


def image(sectors, total=300):
    return b"".join(sectors.get(i, bytes(2048)) for i in range(total))


def test_ps2_dvd(places, monkeypatch):
    insert(places, monkeypatch, disc := image(fakedisc.iso({"SYSTEM.CNF": b"BOOT2 = cdrom0:\\SLUS_200.02;1\r\n"})), True)
    one = drive.look("sr0")
    assert (one["system"], one["no"]) == ("ps2", "")
    got = drive.bring(one, "ps2", "Blob 2", quiet, GO)
    assert Path(got["game"]).read_bytes() == disc and got["notes"] == [] and not drive.TEMP.exists()
    core.undo(core.history()[0]["file"])
    assert not tree(core.ROMS)


def test_scratched_dvd(places, monkeypatch):
    insert(places, monkeypatch, image(fakedisc.iso({"SYSTEM.CNF": b"BOOT2 = cdrom0:\\SLUS_200.02;1\r\n"})), True)
    real, bad = os.pread, {200}

    def pread(fd, n, at):
        if any(at <= b * 2048 < at + n for b in bad):
            raise OSError(5, "Input/output error")
        return real(fd, n, at)
    one = drive.look("sr0")
    monkeypatch.setattr(os, "pread", pread)
    assert "1 small part of" in drive.bring(one, "ps2", "A", quiet, GO)["notes"][0]
    bad |= set(range(30, 290))
    with pytest.raises(core.Problem, match="Too much"):
        drive.bring(one, "ps2", "B", quiet, GO)
    GO.set()
    with pytest.raises(core.Problem, match="Stopped"):
        drive.bring(one, "ps2", "C", quiet, GO)
    assert [p for p in tree(core.ROMS)] == ["ps2/A.iso"] and not drive.TEMP.exists()


def test_what_is_turned_down(places, monkeypatch):
    insert(places, monkeypatch, image(fakedisc.iso({"VIDEO_TS": b""}, b"")), True)
    assert "PS2" in drive.look("sr0")["no"]
    insert2 = lambda **k: [monkeypatch.setattr(drive, a, b) for a, b in k.items()]
    insert2(is_dvd=lambda n: False, tracks=lambda n: [(0, False)])
    assert "music" in drive.look("sr0")["no"]
    (places / "dev/sr0").write_bytes(b"SEGA SEGAKATANA ".ljust(9000))
    insert2(tracks=lambda n: [(0, True)])
    assert "Dreamcast" in drive.look("sr0")["no"]
    insert2(loaded=lambda n: False)
    with pytest.raises(core.Problem, match="no disc"):
        drive.look("sr0")


def fake_drive(monkeypatch, broken=(), marks=fakedisc.MARKS):
    """The real redumper, except that reading the disc is replaced by the made-up one."""
    tool = next(tools.unpack(tools.redumper()).rglob("bin/redumper"))
    own = tool.with_name("own")
    tool.rename(own)
    put(tool, f"""#!{sys.executable}
import os, sys
sys.path.insert(0, {str(Path(__file__).parent)!r})
import fakedisc
c, o = sys.argv[1], dict(a[2:].split("=", 1) for a in sys.argv[2:] if "=" in a)
if c in ("dump", "refine"):
    assert o["drive"] == "/dev/sg3"
    s = fakedisc.iso({{"SYSTEM.CNF": b"BOOT = cdrom:\\\\SLES_123.45;1\\r\\n", "SLES_123.45": b"PS-X EXE"}})
    if c == "dump":
        fakedisc.raw_read(o["image-path"], o["image-name"], s, marks={tuple(marks)!r}, broken={tuple(broken)!r})
    print("[ 57%] LBA")
else:
    os.execv({str(own)!r}, ["redumper"] + sys.argv[1:])
""").chmod(0o755)
    monkeypatch.setattr(core, "check_idle", lambda: None)


real = pytest.mark.skipif(not tools.redumper(), reason="redumper has no build for this computer")


@real
def test_libcrypt_cd(places, monkeypatch):
    insert(places, monkeypatch, image(fakedisc.iso({"SYSTEM.CNF": b"BOOT = cdrom:\\SLES_123.45;1\r\n"})))
    fake_drive(monkeypatch)
    said = []
    got = drive.bring(drive.look("sr0"), "psx", "Blob Quest (Disc 1)", said.append, GO)
    assert "Reading the disc... 57%" in said and "LibCrypt" in got["notes"][0]
    folder = core.ROMS / "psx/Blob Quest (Disc 1)"
    assert sorted(p.name for p in folder.iterdir()) == [f"Blob Quest (Disc 1){x}" for x in (" (Track 1).bin", " (Track 2).bin", ".cue", ".sbi")]
    sbi = (folder / "Blob Quest (Disc 1).sbi").read_bytes()
    assert sbi[:4] == b"SBI\0" and len(sbi) == 4 + 16 * 14
    spots = {sbi[i:i + 3] for i in range(4, len(sbi), 14)}
    assert spots == {fakedisc.msf(m + n) for m in fakedisc.MARKS for n in (0, 5)}
    assert not drive.TEMP.exists()


@real
def test_plain_cd_becomes_one_file(places, monkeypatch):
    insert(places, monkeypatch, image(fakedisc.iso({"SYSTEM.CNF": b"BOOT = cdrom:\\SLES_123.45;1\r\n"})))
    fake_drive(monkeypatch, marks=())
    got = drive.bring(drive.look("sr0"), "psx", "Blob", quiet, GO)
    assert list(tree(core.ROMS)) == ["psx/Blob.chd"] and got["notes"] == []
    monkeypatch.setattr(drive, "chdman", lambda: None)
    assert drive.bring(drive.look("sr0"), "psx", "Blob", quiet, GO)["game"].endswith("psx/Blob/Blob.cue")


@real
def test_scratched_cd_is_kept_with_a_warning(places, monkeypatch):
    insert(places, monkeypatch, image(fakedisc.iso({"SYSTEM.CNF": b"BOOT = cdrom:\\SLES_123.45;1\r\n"})))
    fake_drive(monkeypatch, broken=(16100, 16101), marks=())
    got = drive.bring(drive.look("sr0"), "psx", "Blob", quiet, GO)
    assert "couldn't be read" in got["notes"][0] and Path(got["game"]).exists()


def test_helpers_come_with_the_app(monkeypatch):
    old = put(tools.HOME / "redumper-b700/x")
    for tool in (tools.FLASHGBX, ("redumper-b793", tuple(tools.REDUMPERS.values()))):
        assert any(tools.unpack(tool).rglob("LICENSE" if tool is tools.FLASHGBX else "bin/redumper"))
    assert not old.exists()
    with pytest.raises(core.Problem, match="damaged"):
        tools.unpack(("t-1", (("version.txt", "0" * 64),)))
    assert not (tools.HOME / "t-1").exists()


def test_stop_ends_a_program():
    threading.Timer(.5, GO.set).start()
    code, _ = tools.run([sys.executable, "-c", "import time; time.sleep(30)"], None, GO)
    assert code


# ---------------------------------------------------------------- with a controller
def settle(a):
    a.worker.join()
    a.finish_job()


def pick(a, label):
    a.pages[-1]["sel"] = next(i for i, x in enumerate(a.pages[-1]["items"]) if label in x["label"])
    a.act("ok")


def test_from_the_couch(places, monkeypatch):
    import app
    import pygame
    pygame.init()
    monkeypatch.setattr(app, "tools", tools)
    card = places / "media/BENNVENN"
    put(card / "MODE.TXT"), put(card / "BLOBRED.GB", gb()), put(card / "BLOBRED.SAV", os.urandom(8192)), put(core.SAVES / "gb/Blob Red.srm", b"m" * 8192)
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    a.open_hacks()
    pick(a, "Joey Jr"), a.draw(), pick(a, "BLOBRED"), a.draw()
    a.act("right"), a.act("ok")                                # another name, typed with no capitals
    a.writer["text"] = "blob red"
    a.draw(), a.type_key("Done"), a.draw(), a.act("ok")
    a.draw(), settle(a)
    assert (core.ROMS / "gb/Blob Red.gb").exists() and "already have a save" in a.dialog["text"]
    a.act("right"), a.act("ok"), settle(a)
    assert (core.SAVES / "gb/Blob Red.srm").read_bytes() == (card / "BLOBRED.SAV").read_bytes()
    a.draw()

    insert(places, monkeypatch, image(fakedisc.iso({"SYSTEM.CNF": b"BOOT2 = cdrom0:\\SLUS_200.02;1\r\n"})), True)
    a.back_to("Your own games"), a.rescan(), a.fresh()
    pick(a, "Copy a disc"), a.draw(), settle(a), a.draw()
    assert "PlayStation 2, SLUS-20002" in a.dialog["text"]
    a.act("ok"), settle(a), a.draw()
    assert (core.ROMS / "ps2/Blob Quest.iso").exists() and "is ready" in a.dialog["title"]


def test_back_stops_a_long_job(places):
    import app
    import pygame
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))

    wait(a)

    def work(say, stop):
        assert stop.wait(10)
        raise core.Problem("Stopped. Nothing was kept.")
    a.slowly(work, None, "Reading...")
    a.draw(), a.act("ok")
    assert not a.stop.is_set()
    a.act("back"), a.draw(), settle(a)
    assert (a.dialog["title"], a.dialog["text"]) == ("Stopped", "Nothing was kept.") and not a.can_stop
    a.result = ("Stopped.", None)
    a.finish_job()
    assert (a.dialog["title"], a.dialog["text"]) == ("Stopped", "You stopped it.")
