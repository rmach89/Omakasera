"""Arcade games against the real lists. OMK_ARCADE is a folder with FBNeo's arcade.dat and mame2003-plus.xml, and mame is the real one when it's installed."""
import gzip
import os
import shutil
import subprocess
import tempfile
import threading
import zipfile
import zlib
from pathlib import Path

import arcade
import core
import doctor
import pytest
from conftest import put, tree

GO, R = threading.Event(), core.ROMS
LISTS = os.environ.get("OMK_ARCADE")
MAME = shutil.which("mame") or "/usr/games/mame"
real = pytest.mark.skipif(not LISTS or not Path(MAME).exists(), reason="needs the real lists and MAME")


def rom(name, seed, size=4096):
    """A file of a game, with its checksum."""
    data = bytes([seed]) * size
    return name, data, zlib.crc32(data)


A, B, C, BIOS1, BIOS2, OLD = rom("a.1", 1), rom("b.2", 2), rom("c.3", 3), rom("bios1.rom", 9), rom("bios2.rom", 10), rom("a.1", 7)
CHIP = rom("pal.bin", 5, 260)


def game(name, roms, more="", inner="", driver="good"):
    rows = "".join(f'<rom name="{n}" size="{len(d)}" crc="{c:08x}"{" merge=" + chr(34) + n + chr(34) if m else ""}/>' for (n, d, c), m in roms)
    return f'<game name="{name}" {more}><description>{name.title()} (World)</description>{rows}{inner}<driver status="{driver}"/></game>'


def pack(path, *roms):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for n, d, _ in roms:
            z.writestr(n, d)
    return path


@pytest.fixture(autouse=True)
def box_too(box, monkeypatch):
    GO.clear()
    neo = "<datafile>" + game("neogeo", [(BIOS1, 0), (BIOS2, 0)], 'isbios="yes"') + game("quest", [(A, 0), (B, 0), (CHIP, 0)]) + \
        game("questj", [(C, 0), (B, 1)], 'cloneof="quest" romof="quest"') + game("slug", [(C, 0), (BIOS1, 1), (BIOS2, 1)], 'romof="neogeo"') + game("early", [(A, 0)], driver="preliminary") + "</datafile>"
    old = "<mame>" + game("quest", [(OLD, 0), (B, 0)]) + game("early", [(A, 0)]) + game("disc", [(A, 0)], inner='<disk name="thedisc" sha1="' + "ab" * 20 + '"/>') + game("only", [(C, 0), (B, 0)]) + "</mame>"
    put(box / "init/bios/fbneo/FinalBurn Neo (ClrMame Pro XML, Arcade only).dat", neo)
    put(box / "init/bios/mame2003-plus/mame2003-plus.xml.gz", gzip.compress(old.encode()))
    monkeypatch.setattr(arcade, "INIT", box / "init/bios")
    monkeypatch.setattr(arcade, "MAME", box / "no-mame")
    es = box / "es/es_systems.cfg"
    cores = lambda *names: "<emulators>" + "".join(f'<emulator name="{e}"><cores>' + "".join(f"<core{' default=' + chr(34) + 'true' + chr(34) if d else ''}>{c}</core>" for c, d in cs) + "</cores></emulator>" for e, cs in names) + "</emulators>"
    add = "".join(f"<system><name>{n}</name><fullname>{n}</fullname><path>/userdata/roms/{n}</path><extension>.zip .7z</extension>{c}</system>" for n, c in (
        ("fbneo", cores(("libretro", (("fbneo", True), ("fbalpha", False))))), ("mame", cores(("libretro", (("mame078plus", True), ("mame", False))), ("mame", (("mame", False),)))),
        ("neogeo", cores(("libretro", (("fbneo", True), ("mame078plus", False)))))))
    es.write_text(es.read_text().replace("</systemList>", add + "</systemList>"))
    for s in ("mame", "fbneo", "neogeo"):
        (R / s).mkdir(parents=True)
    return box


def judge(system, path):
    return arcade.judge(arcade.Lists(), system, path)


def test_good(box):
    assert judge("fbneo", pack(R / "fbneo/quest.zip", A, B))["bad"] is None      # the logic chip isn't needed
    assert judge("mame", pack(R / "mame/quest.zip", OLD, B))["bad"] is None


def test_missing_parent(box):
    path = pack(R / "fbneo/questj.zip", C)
    found = judge("fbneo", path)
    assert found["bad"] and found["name"] == "quest.zip is missing" and not found["fix"]
    pack(R / "fbneo/quest.zip", A, B)
    assert judge("fbneo", path)["bad"] is None


def test_bios(box):
    path = pack(R / "fbneo/slug.zip", C)
    assert judge("fbneo", path)["name"] == "neogeo.zip is missing"
    pack(core.USERDATA / "bios/neogeo.zip", BIOS2)                                # one of its versions is enough, and the bios folder is fine
    assert judge("fbneo", path)["bad"] is None
    assert judge("fbneo", pack(R / "fbneo/neogeo.zip", BIOS1))["line"] == "A BIOS, not a game"


def test_other_emulator(box):
    path = pack(R / "neogeo/quest.zip", OLD, B)
    before = core.CONF.read_bytes()
    found = judge("neogeo", path)
    assert found["bad"] and "MAME 2003-Plus" in found["line"]
    found["fix"]()
    assert core.emulator_of("neogeo", "quest.zip") == ("libretro", "mame078plus")
    assert judge("neogeo", path)["bad"] is None
    core.undo(core.history()[0]["file"])
    assert core.CONF.read_bytes() == before


def test_other_folder(box):
    path, before = pack(R / "mame/questj.zip", C), None
    pack(R / "mame/quest.zip", A, B)
    before = tree(R)
    found = judge("mame", path)
    assert found["name"] == "It belongs in the fbneo folder"
    found["fix"]()
    assert not path.exists() and judge("fbneo", R / "fbneo/questj.zip")["bad"] is None and (R / "mame/quest.zip").exists()
    core.undo(core.history()[0]["file"])
    assert tree(R) == before


def test_wrong_version_and_damage(box):
    found = judge("fbneo", pack(R / "fbneo/quest.zip", rom("a.1", 77), B))
    assert found["bad"] and "1 of 3 files is missing or different for FinalBurn Neo: a.1" in found["line"] and not found["fix"]
    close = judge("mame", pack(R / "mame/only.zip", rom("c.3", 70), B))
    assert close["bad"] is False and "may have faults" in close["line"]           # MAME takes it by its name
    assert judge("fbneo", put(R / "fbneo/slug.zip", b"PK nonsense"))["name"] == "The file is damaged"
    inner = pack(box / "x/quest.zip", A, B)
    with zipfile.ZipFile(R / "fbneo/early.zip", "w") as z:
        z.write(inner, "early.zip")
    assert judge("fbneo", R / "fbneo/early.zip")["name"] == "It's a .zip in a .zip"


def test_wrong_name(box):
    path = pack(R / "fbneo/Quest (World).zip", A, B)
    found = judge("fbneo", path)
    assert found["name"] == "It has the wrong name"
    found["fix"]()
    assert (R / "fbneo/quest.zip").exists() and not path.exists()
    assert "doesn't know" not in judge("fbneo", pack(R / "fbneo/mystery.zip", rom("z", 50)))["name"] and judge("fbneo", R / "fbneo/mystery.zip")["bad"]


def chd(path, sha1="ab" * 20):
    return put(path, b"MComprHD" + (124).to_bytes(4, "big") + (5).to_bytes(4, "big") + bytes(68) + bytes.fromhex(sha1) + bytes(20))


def test_disc(box):
    path = pack(R / "mame/disc.zip", A)
    assert judge("mame", path)["name"] == "Its disc is missing"
    chd(R / "mame/Some Name.chd")
    found = judge("mame", path)
    assert found["name"] == "Its disc is in the wrong place"
    found["fix"]()
    assert (R / "mame/disc/thedisc.chd").exists() and judge("mame", path)["bad"] is None


def test_not_finished_in_emulator(box):
    found = judge("neogeo", pack(R / "neogeo/early.zip", A))
    assert found["bad"] is False and found["fix"]
    found["fix"]()
    assert core.emulator_of("neogeo", "early.zip")[1] == "mame078plus"


def test_whole_list(box):
    pack(R / "fbneo/quest.zip", A, B)
    pack(R / "neogeo/quest.zip", OLD, B)
    pack(R / "fbneo/questx.zip", rom("q", 90))
    chd(R / "mame/thedisc.chd")
    pack(R / "mame/disc.zip", A)
    found, fine = arcade.look(lambda t: None, GO)
    assert fine == 1 and [g["path"].name for g in found] == ["disc.zip", "quest.zip", "questx.zip"]
    assert arcade.fix_all([g for g in found if g["fix"]]) == "2 fixed"
    assert arcade.look(lambda t: None, GO)[1] == 3
    GO.set()
    with pytest.raises(core.Problem):
        arcade.look(lambda t: None, GO)


def test_linked_folder(box):
    """A whole collection on another drive, linked into the folder, as the menu shows it."""
    drive = box / "drive/arcade"
    pack(drive / "quest.zip", OLD, B)
    pack(drive / "questj.zip", C)
    (R / "mame/roms").symlink_to(drive)
    (drive / "loop").symlink_to(R / "mame")
    (R / "mame/everything").symlink_to("/")
    assert sorted(p.name for _, p in arcade.games()) == ["quest.zip", "questj.zip"]
    pack(R / "fbneo/quest.zip", A, B)
    found, fine = arcade.look(lambda t: None, GO)
    assert fine == 2 and found[0]["name"] == "It belongs in the fbneo folder"
    pack(R / "fbneo/questj.zip", C)
    found, _ = arcade.look(lambda t: None, GO)
    assert found[0]["name"] == "You have it in the fbneo folder" and not found[0]["fix"]


@pytest.mark.skipif(not os.access("/dev/shm", os.W_OK) or os.stat("/dev/shm").st_dev == os.stat("/tmp").st_dev, reason="needs a second drive")
def test_stays_on_its_drive(box, monkeypatch):
    """A game that belongs in the other folder isn't copied off its own drive when that folder has a link there."""
    with tempfile.TemporaryDirectory(dir="/dev/shm") as drive:
        drive = Path(drive)
        (drive / "fbneo").mkdir()
        pack(drive / "mame/questj.zip", C)
        pack(drive / "mame/quest.zip", A, B)
        (R / "mame/roms").symlink_to(drive / "mame")
        (R / "fbneo/roms").symlink_to(drive / "fbneo")
        judge("mame", R / "mame/roms/questj.zip")["fix"]()
        assert (drive / "fbneo/questj.zip").is_file() and not (drive / "mame/questj.zip").exists()
        assert judge("fbneo", R / "fbneo/roms/questj.zip")["bad"] is None
        core.undo(core.history()[0]["file"])
        assert (drive / "mame/questj.zip").is_file() and not (drive / "fbneo/questj.zip").exists()
        (R / "fbneo/roms").unlink()
        monkeypatch.setattr(arcade, "new_home", lambda *a: None)
        judge("mame", R / "mame/roms/questj.zip")["fix"]()
        assert (R / "fbneo/questj.zip").is_file()


@pytest.mark.skipif(not os.access("/dev/shm", os.W_OK) or os.stat("/dev/shm").st_dev == os.stat("/tmp").st_dev, reason="needs a second drive")
def test_asks_before_leaving_the_drive(box, monkeypatch):
    """Where no folder can be made on their drive, Fix says which games would go to another, and can leave those out."""
    import app
    import pygame
    from test_app import wait
    monkeypatch.setattr(app.App, "load", lambda self: None)
    monkeypatch.setattr(arcade.os, "access", lambda *a: False)
    pygame.init()
    with tempfile.TemporaryDirectory(dir="/dev/shm") as drive:
        drive = Path(drive)
        pack(drive / "mame/questj.zip", C)
        pack(drive / "mame/quest.zip", A, B)                                       # fine where it is, but the other one needs it too
        pack(drive / "mame/slug.zip", C, BIOS1)
        (R / "mame/roms").symlink_to(drive / "mame")
        chd(R / "mame/thedisc.chd")
        pack(R / "mame/disc.zip", A)
        before = tree(drive), tree(R)

        def opened(size=(640, 480)):
            a = app.App(pygame.display.set_mode(size))
            wait(a)
            a.open_arcade(), wait(a)
            return a
        a = opened()
        assert a.pages[-1]["items"][0]["label"] == "Fix 3 games"
        a.act("ok"), a.draw()
        assert not a.busy and (tree(drive), tree(R)) == before                     # one press changes nothing
        sizes = sum((drive / "mame" / n).stat().st_size for n in ("quest.zip", "questj.zip", "slug.zip"))
        assert a.dialog["text"].startswith("2 games would leave the drive they are on and go to the fbneo folder on your main drive. "
                                           f"That takes {core.size_text(sizes)} there") and "roms/fbneo" in a.dialog["text"]
        assert [o[0] for o in a.dialog["options"]] == ["Fix only 1", "Fix all 3", "Cancel"] and a.dialog["sel"] == 0
        a.act("ok"), wait(a)
        assert tree(drive) == before[0] and (R / "mame/disc/thedisc.chd").is_file()

        a = opened((1920, 1080))
        a.act("ok"), a.draw()
        assert [o[0] for o in a.dialog["options"]] == ["Fix all 2", "Cancel"] and a.dialog["sel"] == 1
        a.act("ok")
        assert not a.busy and tree(drive) == before[0]
        a.act("down"), a.act("ok"), a.draw()                                       # one game by itself says so too
        assert "1 game would leave the drive it is on" in a.dialog["text"] and a.dialog["options"][a.dialog["sel"]][0] == "Cancel"
        a.act("back")

        (drive / "fbneo").mkdir()
        (R / "fbneo/roms").symlink_to(drive / "fbneo")
        a = opened()
        a.act("ok"), wait(a)
        assert (drive / "fbneo/questj.zip").is_file() and not (R / "fbneo/questj.zip").exists()


two = pytest.mark.skipif(not os.access("/dev/shm", os.W_OK) or os.stat("/dev/shm").st_dev == os.stat("/tmp").st_dev, reason="needs a second drive")


@two
@pytest.mark.parametrize("whole", [False, True])
def test_makes_a_folder_on_their_drive(box, monkeypatch, whole):
    """Games on another drive get an fbneo folder there, linked for them, whether roms/mame has a link in it or is one. Fix shows that first."""
    import app
    import pygame
    from test_app import wait
    monkeypatch.setattr(app.App, "load", lambda self: None)
    pygame.init()
    with tempfile.TemporaryDirectory(dir="/dev/shm") as drive:
        drive = Path(drive)
        pack(drive / "mame/questj.zip", C)
        pack(drive / "mame/slug.zip", C, BIOS1)
        pack(R / "fbneo/quest.zip", A, B)                      # the parent game is only on the main drive
        if whole:
            (R / "mame").rmdir()
        (R / "mame" if whole else R / "mame/roms").symlink_to(drive / "mame")
        before = tree(drive), tree(R)
        a = app.App(pygame.display.set_mode((640, 480)))
        wait(a)
        a.open_arcade(), wait(a)
        a.act("ok"), a.draw()
        assert not a.busy and (tree(drive), tree(R)) == before and not (drive / "fbneo").exists()
        assert f"to {drive}/fbneo, on the drive" in a.dialog["text"] and "leave" not in a.dialog["text"] and [o[0] for o in a.dialog["options"]] == ["Fix", "Cancel"]
        a.act("ok"), wait(a)
        (link,) = [p for p in (R / "fbneo").iterdir() if p.is_symlink()]
        assert link.resolve() == drive / "fbneo" and (drive / "fbneo/questj.zip").is_file() and not (drive / "mame/questj.zip").exists()
        assert sorted(p.name for p in (R / "fbneo").iterdir() if not p.is_symlink()) == ["quest.zip"]
        assert judge("fbneo", link / "questj.zip")["bad"] is None and (drive / "fbneo/quest.zip").is_file()
        assert len([1 for s, p in arcade.games() if p.name == "questj.zip"]) == 1
        changes = [h["file"] for h in core.history()]
        core.undo(changes[-1])                                 # the first one, while the other still needs the folder
        assert link.is_symlink() and any((drive / "fbneo").iterdir())
        for f in changes[:-1]:
            core.undo(f)
        assert (tree(drive), tree(R)) == before and not link.is_symlink() and not (drive / "fbneo").exists()


@two
def test_new_folder_leaves_others_alone(box):
    """A folder of that name with something in it isn't used. Without another drive nothing is linked, and a parent goes before its clones."""
    with tempfile.TemporaryDirectory(dir="/dev/shm") as drive:
        drive = Path(drive)
        put(drive / "fbneo/mine.txt")
        pack(drive / "mame/questj.zip", C), pack(drive / "mame/quest.zip", A, B)
        (R / "mame/roms").symlink_to(drive / "mame")
        pack(drive / "more/sub/slug.zip", C, BIOS1), pack(drive / "more/sub/questj.zip", C), (R / "mame/more").symlink_to(drive / "more/sub")
        lists = arcade.Lists()
        g, other = (arcade.judge(lists, "mame", R / "mame" / n) for n in ("roms/questj.zip", "more/slug.zip"))
        assert g["home"] == other["home"]                      # one folder for the whole drive
        g["fix"](), other["fix"]()
        assert (drive / "fbneo-2/slug.zip").is_file() and not (drive / "more/fbneo").exists()
        assert (drive / "fbneo-2/questj.zip").is_file() and [p.name for p in (drive / "fbneo").iterdir()] == ["mine.txt"]
    pack(R / "mame/questj.zip", C), pack(R / "mame/quest.zip", A, B)
    g = judge("mame", R / "mame/questj.zip")
    assert g["home"] is None and g["far"] is None and g["after"] > 1
    done = []
    arcade.fix_all([g | {"fix": lambda: done.append("clone"), "title": "a"}, {"fix": lambda: done.append("parent"), "after": 1, "title": "b"}])
    assert done == ["parent", "clone"]


def test_doctor(box):
    path = pack(R / "fbneo/questj.zip", C)
    os.utime(path, (1, 1))
    assert any(o["name"] == "quest.zip is missing" and o["bad"] for o in doctor.look("fbneo", path))
    pack(R / "fbneo/quest.zip", A, B)
    assert not any("Arcade" in o["name"] or o["bad"] for o in doctor.look("fbneo", path))


def forged(name, crc, size):
    """A file with the wanted checksum, which isn't the real one."""
    data = bytes(size - 4)
    raw = [0] * 256
    for i in range(256):
        c = i
        for _ in range(8):
            c = c >> 1 ^ (0xEDB88320 if c & 1 else 0)
        raw[i] = c
    top = {t >> 24: i for i, t in enumerate(raw)}
    want, now, order = crc ^ 0xFFFFFFFF, zlib.crc32(data) ^ 0xFFFFFFFF, []
    for _ in range(4):
        i = top[want >> 24]
        order.insert(0, i)
        want = (want ^ raw[i]) << 8 & 0xFFFFFFFF
    out = bytearray()
    for i in order:
        out.append((now ^ i) & 0xFF)
        now = now >> 8 ^ raw[i]
    data += bytes(out)
    assert zlib.crc32(data) == crc
    return name, data, crc


@real
def test_real_lists(box, monkeypatch):
    """The answers must be the ones MAME itself gives, for games made of files with the right checksums."""
    shutil.copy(Path(LISTS) / "arcade.dat", next((box / "init/bios/fbneo").iterdir()))
    (box / "init/bios/mame2003-plus/mame2003-plus.xml.gz").write_bytes(gzip.compress((Path(LISTS) / "mame2003-plus.xml").read_bytes(), 1))
    monkeypatch.setattr(arcade, "MAME", Path(MAME))
    lists = arcade.Lists()
    assert len(lists.list("fbneo")) > 5000 and len(lists.list("mame2003")) > 4000
    assert arcade.chain(lists, "fbneo", "pacman") == ["pacman", "puckman"] and arcade.chain(lists, "fbneo", "mslug") == ["mslug", "neogeo"]
    assert lists.game("mame", "kinst")["discs"] == [("kinst", "81d833236e994528d1482979261401b198d1ca53")]
    assert arcade.parts(lists, "ssf2") == ["qsound_hle"] or "qsound" in " ".join(arcade.parts(lists, "ssf2"))
    assert arcade.label("mame").startswith("MAME 0.")
    home = R / "mame"
    for name, needs in (("pacman", "puckman"), ("mslug", "neogeo"), ("ssf2", "qsound_hle"), ("ssf2", None)):
        own = [x for x in lists.game("mame", name)["roms"] if not x[3]]
        pack(home / f"{name}.zip", *(forged(*x[:3]) for x in own[None if needs else 1:]))
        r = arcade.check(lists, "mame", name, home)
        said = subprocess.run([MAME, "-rompath", str(home), "-verifyroms", name], capture_output=True, text=True, cwd="/tmp").stdout
        gone = {line.split(":")[1].split("(")[0].strip() for line in said.splitlines() if "NOT FOUND" in line}
        assert r["state"] == "bad" and set(r["gone"]) <= gone and (r["zips"] == [needs] and not r["gone"] if needs else r["gone"] == [own[0][0]]), (name, r, said)
        assert gone, said
        lists = arcade.Lists()
