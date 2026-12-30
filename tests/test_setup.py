"""Laserdisc games, Xbox games as loose files, firmware and Windows games."""
import os
import struct
import subprocess
import threading
from pathlib import Path

import core
import doctor
import firmware
import images
import laserdisc
import pytest
import sony
import starters
import winparts
from conftest import put, tree

GO, R = threading.Event(), core.ROMS
quiet = lambda text: None


@pytest.fixture(autouse=True)
def box_too(box, monkeypatch):
    GO.clear()
    es = box / "es/es_systems.cfg"
    es.write_text(es.read_text().replace("</systemList>", "".join(f"<system><name>{n}</name><path>/userdata/roms/{n}</path><extension>{e}</extension></system>" for n, e in (
        ("daphne", ".daphne .squashfs"), ("singe", ".daphne .squashfs"), ("xbox", ".iso"), ("psvita", ".psvita"))) + "</systemList>"))
    for s in ("daphne", "singe", "xbox", "psvita"):
        (R / s).mkdir(parents=True)
    monkeypatch.setattr(starters, "TOOLBOX", box / "toolbox")
    return box


# ---------------------------------------------------------------- laserdisc
def lair(folder, text="lair.txt"):
    put(folder / text, ".\r\n\r\n151\tlair.m2v\r\n")
    put(folder / "lair.m2v")
    put(folder / "lair.ogg")


def test_laserdisc_names(box):
    lair(R / "daphne/Dragon's Lair (USA)", "frames.txt")
    put(R / "daphne/Dragon's Lair (USA)/LAIR.ZIP")
    before = tree(R)
    items = [i for i in starters.scan() if i["system"] == "daphne"]
    assert [i["name"] for i in items] == ["Dragon's Lair"]
    starters.fix(items)
    assert sorted(tree(R / "daphne")) == ["lair.daphne/lair.m2v", "lair.daphne/lair.ogg", "lair.daphne/lair.txt", "lair.zip"]
    assert not [i for i in starters.scan() if i["system"] == "daphne"]
    core.undo(core.history()[0]["file"])
    assert tree(R) == before


def test_laserdisc_zip_only(box):
    lair(R / "daphne/lair_f.daphne", "lair_f.txt")
    put(R / "daphne/lair_f.zip")
    put(R / "daphne/roms/lair.zip")
    items = [i for i in starters.scan() if i["system"] == "daphne"]
    assert items[0]["why"] == "Lair.zip is in the wrong place" and starters.fix(items)
    assert (R / "daphne/lair.zip").exists()


def test_laserdisc_left_alone(box):
    lair(R / "daphne/lair.daphne")
    put(R / "daphne/lair.zip")
    put(R / "daphne/Some folder/readme.txt", "1 hello")
    put(R / "singe/maddog.daphne/maddog.singe")
    put(R / "singe/maddog.daphne/maddog.txt", ".\n1 maddog.m2v\n")
    assert not [i for i in starters.scan() if i["system"] in ("daphne", "singe")]
    assert [n for n, _ in laserdisc.problems("singe", R / "singe/maddog.daphne")] == ["A video is missing"]


def test_singe(box):
    folder = R / "singe/Mad Dog McCree"
    put(folder / "maddog.singe")
    put(folder / "maddog-globals.singe")
    put(folder / "maddog.txt", ".\n1 maddog.m2v\n")
    items = [i for i in starters.scan() if i["system"] == "singe"]
    assert items[0]["why"] == "Its folder has to be called maddog.daphne" and starters.fix(items)
    assert (R / "singe/maddog.daphne/maddog.singe").exists()


def test_laserdisc_doctor(box):
    lair(R / "daphne/ace_a.daphne", "ace_a.txt")
    names = [o["name"] for o in doctor.look("daphne", R / "daphne/ace_a.daphne")]
    assert "ace_a.zip is missing" in names and "ace.zip is missing" in names


# ---------------------------------------------------------------- Xbox
def xbox_game(folder):
    put(folder / "Default.xbe", b"XBEH" + bytes(range(256)) * 40)
    put(folder / "empty.dat", b"")
    (folder / "nothing").mkdir()
    for i in range(230):                                       # more than one sector of names
        put(folder / f"media/file_{i:03d}_{'x' * (i % 17)}.bin", bytes([i]) * (i * 37))
    put(folder / "media/Deep/_a.txt", b"deep")
    put(folder / "media/Deep/B.txt", b"b" * 2048)


@pytest.mark.parametrize("keep", (True, False))
def test_xbox_folder(box, keep, tmp_path):
    folder = R / "xbox/My Game (USA)"
    xbox_game(folder)
    before = tree(R)
    got, = images.xbox_folders()
    assert images.build_xbox(got, keep, quiet, GO) == "My Game can be played now"
    disc = R / "xbox/My Game (USA).iso"
    assert disc.exists() and not folder.exists() and not images.xbox_folders() and not images.xbox()
    with disc.open("rb") as f:
        assert images.used(f, 0)
    if tool := os.environ.get("OMK_XISO"):
        subprocess.run([tool, "-q", "-d", str(tmp_path / "out"), "-x", str(disc)], check=True, capture_output=True)
        out = tree(tmp_path / "out")
        assert {k.removeprefix("My Game (USA)/"): v for k, v in out.items()} == {k.removeprefix("xbox/My Game (USA)/"): v for k, v in before.items() if k.startswith("xbox/")}
    if keep:
        core.undo(core.history()[0]["file"])
        assert tree(R) == before


def test_xbox_folder_stop(box):
    xbox_game(R / "xbox/Outer/Inner")
    before = tree(R)
    GO.set()
    with pytest.raises(core.Problem):
        images.build_xbox(images.xbox_folders()[0], False, quiet, GO)
    assert tree(R) == before and not list((R / "xbox").glob(".*"))


# ---------------------------------------------------------------- firmware
def pup(path, version="4.91"):
    text = version.encode() + b"\n"
    return put(path, b"SCEUF\0\0\0" + struct.pack(">QQQQQ", 1, 1, 1, 80, len(text)) + struct.pack(">QQQQ", 0x100, 80, len(text), 0) + text)


def tool(path, script):
    put(path, "#!/bin/sh\n" + script)
    path.chmod(0o755)
    return path


def test_ps3_firmware(box, monkeypatch):
    monkeypatch.setattr(sony, "BIN", box / "bin")
    put(R / "ps3/Game.psn", "NPUB12345")
    assert [f["state"] for f in firmware.scan()] == ["gone"]    # Batocera 42 and 43 don't download it
    pup(R / "ps3/PS3UPDAT (1).pup")
    one, = firmware.scan()
    assert one["state"] == "new" and "bios folder" in one["line"]
    assert "next PS3 game" in firmware.install([one], quiet, GO) and firmware.scan()[0]["state"] == "wait"
    put(box / "toolbox/ps3.toolbox")
    flash = core.CONFIGS / "rpcs3/dev_flash/vsh/etc"
    tool(box / "bin/rpcs3", f'[ "$1$2" = "--headless--installfw" ] || exit 1\nmkdir -p "{flash}"\necho "release:04.9100:" > "{flash}/version.txt"\nexit 134\n')
    assert firmware.install(firmware.scan(), quiet, GO) == "PS3 firmware 4.91 is installed."
    assert not firmware.scan()
    pup(core.CONTENT / "ps3-content/PS3UPDAT.PUP", "4.92")
    assert firmware.scan()[0]["line"] == "Version 4.92. Ready to install"
    with pytest.raises(core.Problem):                          # nothing changed, so it isn't called installed
        firmware.install(firmware.scan(), quiet, GO)


def test_vita_firmware(box, monkeypatch):
    monkeypatch.setattr(sony, "BIN", box / "bin")
    assert not firmware.scan()                                 # no Vita games, so nothing to say
    put(R / "psvita/Game [PCSE00001].psvita")
    assert [f["state"] for f in firmware.scan()] == ["gone", "gone"]
    head = b"SCEUF\0\0\1" + struct.pack("<IIIIQ", 1, 0, 0x3650000, 0, 5) + bytes(100)
    put(core.USERDATA / "bios/PSVUPDAT.PUP", head)
    put(core.USERDATA / "bios/psvita/PSP2UPDAT.PUP", head + b"fonts")
    items = firmware.scan()
    assert [(f["kind"], f["state"]) for f in items] == [("psvita", "new"), ("psvita-fonts", "new")]
    with pytest.raises(core.Problem):
        firmware.install(items, quiet, GO)
    put(sony.VITA_CONF, "pref-path: x\n")
    v = core.SAVES / "psvita"
    tool(box / "bin/vita3k/Vita3K", f'[ "$1$3" = "-c--firmware" ] || exit 1\ncase "$4" in *PSV*) mkdir -p "{v}/vs0/vsh/a";; *) mkdir -p "{v}/sa0/data/font/pvf";; esac\n')
    assert "PS Vita firmware is installed" in firmware.install(items, quiet, GO) and not firmware.scan()


# ---------------------------------------------------------------- Windows
def exe(path, *dlls):
    """A small but valid program that asks for these files."""
    base, names, rows = 0x1000, b"", b""
    at = (len(dlls) + 1) * 20
    for d in dlls:
        rows += struct.pack("<5I", 0, 0, 0, base + at + len(names), 0)
        names += d.encode() + b"\0"
    data = rows + bytes(20) + names
    optional = struct.pack("<H", 0x10B).ljust(96, b"\0") + struct.pack("<4I", 0, 0, base, len(data)) + bytes(112)
    section = b".idata\0\0" + struct.pack("<4I", len(data), base, len(data), 0x400) + bytes(16)
    head = b"MZ".ljust(60, b"\0") + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<HHIIIHH", 0x14C, 1, 0, 0, 0, len(optional), 0) + optional + section
    return put(path, head.ljust(0x400, b"\0") + data)


def test_windows_parts(box, monkeypatch):
    game = R / "windows/My Quest.pc"
    exe(game / "bin/quest.exe", "KERNEL32.dll", "MSVCP140.dll", "d3dx9_43.dll", "OpenAL32.dll")
    exe(game / "vcredist_x86.exe", "MSVCR90.dll")               # an installer, not the game
    put(game / "bin/OpenAL32.dll")                             # brought along
    put(game / "autorun.cmd", 'CMD="quest.exe"\r\nDIR=./bin\r\n')
    assert winparts.uses(game) == [("vcrun2022", "Visual C++ 2015 to 2022"), ("d3dx9", "DirectX 9 parts")]
    with pytest.raises(core.Problem, match="Start the game once"):
        winparts.add(game, "d3dx9", "DirectX 9 parts", quiet, GO)
    place = core.USERDATA / "system/wine-bottles/windows/wine-tkg/My Quest.pc.wine"
    (place / "drive_c").mkdir(parents=True)
    monkeypatch.setattr(winparts, "TOOL", str(tool(box / "batocera-wine", f'cp "{core.CONF}" "{box}/seen"\n[ "$1$2$5$W_OPT_UNATTENDED" = "windowstricks1" ] && echo "$4" >> "$3/winetricks.log"\n')))
    core.conf_edit({'windows["My Quest.pc"].core': "proton"})
    before = core.CONF.read_bytes()
    winparts.add(game, "d3dx9", "DirectX 9 parts", quiet, GO)
    assert winparts.added(game) == {"d3dx9"} and 'windows["My Quest.pc.wine"].core=proton' in (box / "seen").read_text() and core.CONF.read_bytes() == before
    monkeypatch.setattr(winparts, "TOOL", "/bin/false")
    with pytest.raises(core.Problem):
        winparts.add(game, "physx", "PhysX", quiet, GO)


def test_windows_on_another_drive(box):
    """Games in a linked folder are found, and the links inside a game's Windows, one of them to the whole computer, aren't followed."""
    game = box / "drive/My Quest.wine"
    exe(game / "drive_c/quest.exe", "MSVCR90.dll")
    exe(box / "elsewhere/other.exe", "MSVCP140.dll")
    (game / "dosdevices").mkdir()
    (game / "dosdevices/z:").symlink_to("/")
    (game / "drive_c/y").symlink_to(box / "elsewhere")
    (R / "windows/roms").symlink_to(box / "drive")
    found, = winparts.games()
    assert found == R / "windows/roms/My Quest.wine" and winparts.uses(found) == [("vcrun2008", "Visual C++ 2008")]


def test_windows_saves(box):
    game = R / "windows/My Quest.pc"
    put(game / "autorun.cmd", 'CMD="quest.exe"\r\nDIR=./bin\r\n')
    assert winparts.save_folders(game) == []
    user = core.USERDATA / "system/wine-bottles/windows/wine-tkg/My Quest.pc.wine/drive_c/users/root"
    put(user / "AppData/Roaming/Microsoft/x", b"1")
    put(user / "AppData/Local/Other/log.txt", b"1")
    put(user / "Documents/My Games/Quest/slot1.sav", b"12345")
    found = winparts.save_folders(game)
    assert found[0] == ("drive_c/users/root/Documents/My Games/Quest", 5) and len(found) == 2
    before = tree(R)
    winparts.keep_saves(game, found[0][0])
    assert (game / "autorun.cmd").read_bytes() == b'CMD="quest.exe"\r\nDIR=./bin\r\nSAVEDIR=drive_c/users/root/Documents/My Games/Quest\r\n' and winparts.kept(game) == found[0][0]
    core.undo(core.history()[0]["file"])
    assert tree(R) == before


def test_real_programs():
    """The reader against programs somebody else made, when Python's own are around."""
    setuptools = pytest.importorskip("setuptools")
    for name in ("cli-32.exe", "cli-64.exe", "gui-arm64.exe"):
        path = Path(setuptools.__file__).with_name(name)
        if path.exists():
            assert "kernel32.dll" in winparts.imports(path)


# ---------------------------------------------------------------- the screens
def test_screens(box, monkeypatch):
    import app
    import arcade
    import pygame
    from test_app import wait
    fixed = []
    monkeypatch.setattr(arcade, "look", lambda say, stop: ([
        {"system": "mame", "path": Path("a.zip"), "title": "Aa", "bad": True, "name": "Wrong", "line": "It fits X. Choose this to use that for this game.", "fix": lambda: fixed.append(1), "how": ""},
        {"system": "mame", "path": Path("b.zip"), "title": "Bb", "bad": True, "name": "b", "line": "c", "fix": None, "how": ""}], 3))
    game = R / "windows/My Quest.pc"
    put(game / "autorun.cmd", 'CMD="quest.exe"\nDIR=.\n')
    exe(game / "quest.exe", "MSVCP140.dll")
    put(core.USERDATA / "system/wine-bottles/windows/wine-tkg/My Quest.pc.wine/drive_c/users/root/Documents/Quest/a.sav")
    xbox_game(R / "xbox/Loose Game")
    pup(core.USERDATA / "bios/other.pup")
    pygame.init()
    a = app.App(pygame.display.set_mode((1280, 720)))
    wait(a)

    def pick(text):
        page = a.pages[-1]
        page["sel"] = next(i for i, x in enumerate(page["items"]) if text in x.get("label", ""))
        a.act("ok")
        wait(a)

    def answer():
        a.act("ok")
        wait(a)
    a.open_help()
    wait(a)
    pick("Check my arcade")
    assert [x["label"] for x in a.pages[-1]["items"]] == ["Fix 1 game", "Aa", "Bb"] and "Choose" not in a.pages[-1]["items"][1]["line"]
    pick("Bb")
    answer()
    pick("Aa")
    answer()
    assert fixed == [1] and a.dialog
    a.dialog = None
    a.pages.clear()
    a.open_ports()
    wait(a)
    pick("Windows games")
    pick("My Quest")
    assert [x["label"] for x in a.pages[-1]["items"]] == ["Visual C++ 2015 to 2022", "Add another part", "Quest"]
    pick("Quest")
    answer()
    assert winparts.kept(game) and any("kept safe" in x["label"] for x in a.pages[-1]["items"])
    a.pages.clear()
    a.open_wiiu()
    wait(a)
    pick("PS3 firmware")
    answer()
    assert (core.USERDATA / "bios/PS3UPDAT.PUP").exists() and a.dialog
    a.dialog = None
    a.pages.clear()
    a.open_discs()
    wait(a)
    pick("Loose Game")
    answer()
    assert (R / "xbox/Loose Game.iso").exists()
