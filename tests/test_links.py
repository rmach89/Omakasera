"""Games, updates and DLC that are links to another drive, as well as plain ones: found the same, and nothing big ends up on the main drive."""
import os
import tempfile
import threading
from pathlib import Path

import arcade
import core
import images
import patches
import pytest
import saves
import sony
import starters
import test_images
import textures
import threeds
import wiiu
from conftest import put, tree
from test_slot2 import cia
from test_sony import FAKE4, make_sfo, ps3_pkg
from test_wiiu import title

GO, R, U = threading.Event(), core.ROMS, core.CONTENT
TEX = "c321d53987f3986d-eadd4df7c9d76527-00005dd4.png"
two = pytest.mark.skipif(not os.access("/dev/shm", os.W_OK) or os.stat("/dev/shm").st_dev == os.stat("/tmp").st_dev, reason="needs a second drive")


@pytest.fixture
def other():
    with tempfile.TemporaryDirectory(dir="/dev/shm") as folder:
        yield Path(folder)


def link(path, target):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_dir() and not path.is_symlink():
        path.rmdir()
    path.symlink_to(target)
    return path


def undo():
    return core.undo(core.history()[0]["file"])


def real_files(folder):
    """What takes room there: files that aren't reached through a link."""
    return [str(p.relative_to(folder)) for p in Path(folder).rglob("*") if p.is_file() and not p.is_symlink()]


# ---------------------------------------------------------------- finding them
@pytest.mark.parametrize("how", ["plain", "folder", "each"])
def test_updates_and_dlc_are_found_either_way(box, tmp_path, how):
    """Plain files, the whole updates and dlc folders as links, or every file and folder a link by itself."""
    away = tmp_path / "drive"
    for system, kind in (("wiiu", "updates"), ("wiiu", "dlc"), ("3ds", "updates"), ("3ds", "dlc"), ("ps3", "updates"), ("ps3", "dlc"), ("psp", "dlc")):
        place = core.content_folder(system, kind)
        home = place if how == "plain" else away / system / kind
        if system == "wiiu":
            title(home / "Splat", "0005000E10176900" if kind == "updates" else "0005000C10176900")
        elif system == "3ds":
            cia(home / "Island.cia", (0x0004000E if kind == "updates" else 0x0004008C) << 32 | 0x112233, 16)
        elif system == "ps3":
            put(home / "a.pkg", ps3_pkg("BLUS30001", {"a": b"b"}))
        else:
            put(home / "ULUS10000/DATA.BIN")
        if how == "folder":
            link(place, home)
        elif how == "each":
            for p in home.iterdir():
                link(place / p.name, p)
    assert [t["kind"] for t in wiiu.scan()["ready"]] == ["dlc", "update"] and not wiiu.scan()["move"]
    assert sorted((c["kind"], c["state"]) for c in threeds.scan()) == [("dlc", "new"), ("update", "new")]
    assert sorted((s["system"], s["kind"], s["id"]) for s in sony.scan()) == [("ps3", "dlc", "BLUS30001"), ("ps3", "update", "BLUS30001"), ("psp", "dlc", "ULUS10000")]


def test_patches_and_saves_in_linked_folders(tmp_path):
    put(tmp_path / "d/p.ips", b"PATCHEOF"), put(tmp_path / "s/a.sav", bytes(8191) + b"x")
    link(U / "patches/more", tmp_path / "d"), link(U / "saves/more", tmp_path / "s")
    assert len(patches.scan()) == 1 and len(saves.scan()) == 1


def test_loops_end(tmp_path):
    title(tmp_path / "d/Splat", "0005000E10176900")
    link(U / "wiiu-content/updates/d", tmp_path / "d"), link(tmp_path / "d/back", U), link(tmp_path / "d/all", "/"), link(tmp_path / "d/self", tmp_path / "d")
    assert len(wiiu.scan()["ready"]) == 1
    cia(tmp_path / "c/a.cia", 0x0004000E00112233, 1), link(tmp_path / "c/up", U), link(tmp_path / "c/all", "/"), link(U / "3ds-content/updates/c", tmp_path / "c")
    assert len(threeds.scan()) == 1
    put(tmp_path / "q/id1/pak0.pak"), link(tmp_path / "q/id1/all", "/"), link(R / "quake/q", tmp_path / "q"), link(tmp_path / "q/up", R)
    assert len(starters.Tree(R / "quake").names) == 3


def test_a_game_and_its_whole_drive_both_linked(tmp_path):
    put(tmp_path / "d/one/Game.iso"), put(tmp_path / "d/two/Other.iso")
    link(R / "ps2/a", tmp_path / "d/one"), link(R / "ps2/z", tmp_path / "d")
    assert sorted(f for _, files in core.walk(R / "ps2") for f in files) == ["Game.iso", "Other.iso"]


def test_a_drive_that_is_not_there():
    link(U / "wiiu-content/updates", "/media/GONE/updates"), link(R / "xbox/Gone.iso", "/media/GONE/Gone.iso"), link(R / "ps2/Gone.iso", "/media/GONE/Gone.iso")
    es = core.SHARE / "es_systems.cfg"
    es.write_text(es.read_text().replace("</systemList>", "<system><name>xbox</name><extension>.iso</extension></system></systemList>"))
    core.make_folders()
    assert images.xbox() == [] and not [f for _, files in core.walk(R / "ps2") for f in files]
    save = link(core.SAVES / "gba/a.srm", "/media/GONE/a.srm")
    with pytest.raises(core.Problem, match="isn't there now"), core.change("x") as this:
        this.write(save, b"new")
    with pytest.raises(OSError):
        core.write_atomic(save, b"new")
    assert save.is_symlink() and not Path("/media/GONE").exists()


# ---------------------------------------------------------------- links stay links
def test_a_linked_file_stays_linked(tmp_path):
    kept, conf = put(tmp_path / "a.srm", b"old"), put(tmp_path / "x.conf", b"old")
    save = link(core.SAVES / "gba/a.srm", kept)
    with core.change("x") as this:
        this.write(save, b"new")
    assert save.is_symlink() and kept.read_bytes() == b"new"
    undo()
    assert save.is_symlink() and kept.read_bytes() == b"old"
    core.write_atomic(link(core.CONFIGS / "x.conf", conf), b"new")
    assert (core.CONFIGS / "x.conf").is_symlink() and conf.read_bytes() == b"new"


def test_a_moved_link_still_leads_there(tmp_path):
    put(R / "real/file", b"data")
    link(R / "ps2/short", "../real")
    with core.change("x") as this:
        this.move(R / "ps2/short", R / "psx/deep/er/short")
    assert (R / "psx/deep/er/short/file").read_bytes() == b"data" and (R / "real/file").exists()
    undo()
    assert os.readlink(R / "ps2/short") == "../real" and (R / "ps2/short/file").exists() and not (R / "psx/deep/er/short").is_symlink()


def test_undo_never_deletes_what_a_link_leads_to(tmp_path):
    put(tmp_path / "keep/file")
    with core.change("x") as this:
        this.tree(R / "ps2/new")
        link(R / "ps2/new", tmp_path / "keep")
    undo()
    assert (tmp_path / "keep/file").exists() and not (R / "ps2/new").is_symlink()


# ---------------------------------------------------------------- nothing big on the main drive
@two
def test_put_aside_on_its_own_drive(other):
    put(other / "game/big", b"big")
    with core.change("x") as this:
        this.keep(other / "game/big")
    assert not (other / "game/big").exists() and not real_files(core.KEPT)
    undo()
    assert (other / "game/big").read_bytes() == b"big" and not Path("/dev/shm/.omakasera-kept").exists()


@two
def test_wiiu_updates_in_a_linked_games_folder(other):
    title(other / "Splat (Update)", "0005000E10176900", version=272), title(other / "Splat DLC", "0005000C10176900")
    link(R / "wiiu", other)
    before = tree(other)
    assert len(wiiu.scan()["move"]) == 2
    wiiu.fix(wiiu.scan())
    w = wiiu.scan()
    assert not w["move"] and len(w["ready"]) == 2 and w["linked"] and tree(other) == before and not real_files(wiiu.CONTENT)
    undo()
    assert tree(other) == before and len(wiiu.scan()["move"]) == 2


def test_wiiu_link_in_the_wrong_place(tmp_path):
    title(tmp_path / "Up", "0005000E10176900")
    link(R / "wiiu/Up", tmp_path / "Up")
    wiiu.fix(wiiu.scan())
    assert len(wiiu.scan()["ready"]) == 1 and not (R / "wiiu/Up").is_symlink() and (tmp_path / "Up/meta/meta.xml").exists()


@two
@pytest.mark.parametrize("inside", ["", "readme and pack/"])
def test_linked_texture_pack(other, inside):
    put(other / f"SLUS-20312/{inside}SLUS-20312/replacements/{TEX}", b"tex")
    before = tree(other)
    pack = link(core.content_folder("ps2", "textures") / "pack", other / "SLUS-20312")
    (waiting,), _ = textures.scan({"ps2": []})
    textures.add(waiting, waiting["games"])
    home = textures.home_of("ps2", "SLUS-20312")
    assert (home / TEX).read_bytes() == b"tex" and tree(other) == before and not real_files(textures.emulator_folder("ps2")) and pack.is_symlink()
    waiting, (have,) = textures.scan({"ps2": []})
    assert not waiting and not have["off"]
    textures.switch(have, False), textures.switch(have | {"off": True}, True)
    assert (home / TEX).exists()
    textures.remove(have)
    assert tree(other) == before and not textures.has("ps2", "SLUS-20312") and len(textures.scan({"ps2": []})[0]) == 1


@two
def test_ps4_linked_game(box, monkeypatch, other):
    """An update goes next to the game on its drive. A packed game comes back to its drive, and stays a link."""
    monkeypatch.setattr(starters, "TOOLBOX", box / "toolbox")
    monkeypatch.setenv("OMK_TOOLBOX", str(box / "toolbox"))
    fake = FAKE4.replace('pathlib.Path(root, "done").write_text(title_id + sources[0].role)', '''
    old = next(pathlib.Path(root).glob("*.zar")); old.unlink(); pathlib.Path(root, "Zar [v1.02] [CUSA00002].zar").write_text("newer")''')
    put(box / "toolbox/ps4.toolbox", fake)
    put(other / "Blob/eboot.bin", b"old"), put(other / "Blob/sce_sys/param.sfo", make_sfo(TITLE_ID="CUSA00001", TITLE="Blob"))
    put(other / "Zar [v1.00] [CUSA00002].zar", b"old")
    link(R / "ps4/Blob", other / "Blob"), link(R / "ps4/Zar [v1.00] [CUSA00002].zar", other / "Zar [v1.00] [CUSA00002].zar")
    put(U / "ps4-content/updates/a.pkg", "CUSA00001|gp|01.05|Blob"), put(U / "ps4-content/updates/b.pkg", "CUSA00002|gp|01.02|Zar")
    assert sony.install(sony.scan(), lambda t: None, GO) == "2 installed"
    assert (R / "ps4/Blob-UPDATE").is_symlink() and (other / "Blob-UPDATE/eboot.bin").read_bytes() == b"new"
    assert (R / "ps4/Zar [v1.02] [CUSA00002].zar").is_symlink() and (other / "Zar [v1.02] [CUSA00002].zar").read_text() == "newer"
    assert not list(other.glob("*v1.00*")) and not real_files(R / "ps4")
    undo()
    assert not (R / "ps4/Blob-UPDATE").is_symlink() and not (other / "Blob-UPDATE").exists() and (other / "Blob/eboot.bin").exists()


@two
def test_room_is_checked_where_it_goes(monkeypatch, tmp_path, other):
    """PS4 DLC goes to roms/ps4/DLC. When that's a link, the other drive is the one that needs the room."""
    package = put(tmp_path / "a.pkg")
    asked = []
    monkeypatch.setattr(sony.shutil, "disk_usage", lambda p: asked.append(core.drive(p)) or type("U", (), {"free": 1 << 50}))
    monkeypatch.setattr(sony, "ours", lambda *a: None)
    put(R / "ps4/Blob/sce_sys/param.sfo", make_sfo(TITLE_ID="CUSA00001", TITLE="Blob"))
    one = {"path": str(package), "id": "CUSA00001", "kind": "dlc", "label": "Blob"}
    sony.ps4(one, None, GO)
    link(R / "ps4/DLC", other)
    sony.ps4(one, None, GO)
    assert asked == [core.drive(R), core.drive(other)]


@two
def test_ps3_packed_game_stays_linked(box, monkeypatch, other):
    monkeypatch.setattr(starters, "TOOLBOX", box / "toolbox")
    put(box / "toolbox/ps3.toolbox", "import pathlib\ndef scan_groups(f): return 0, [], []\ndef unsquashfs(a, b): pass\ndef build_dev_hdd0(*a): pass\ndef create_squashfs(a, b): pathlib.Path(b).write_text('new')\n")
    monkeypatch.setenv("OMK_TOOLBOX", str(box / "toolbox"))
    real, game = put(other / "Blob [NPUB30001].squashfs", b"old"), R / "ps3/Blob [NPUB30001].squashfs"
    link(game, real), put(U / "ps3-content/dlc/a.pkg", ps3_pkg("NPUB30001", {"a": b"b"}))
    assert sony.install(sony.scan(), lambda t: None, GO) == "1 installed"
    assert game.is_symlink() and real.read_bytes() == b"new"


@two
def test_linked_xbox_copy(box, other):
    es = box / "es/es_systems.cfg"
    es.write_text(es.read_text().replace("</systemList>", "<system><name>xbox</name><extension>.iso</extension></system></systemList>"))
    test_images.xiso(other / "Halo.iso")
    game = link(R / "xbox/Halo.iso", other / "Halo.iso")
    images.fix_xbox(images.xbox()[0], True, lambda t: None, GO)
    assert game.is_symlink() and not images.xbox() and not real_files(R / "xbox") and not real_files(core.KEPT)
    undo()
    assert game.is_symlink() and len(images.xbox()) == 1
    put(other / "games/Blob/default.xbe"), put(other / "games/Slug/default.xbe")
    link(R / "xbox/drive", other / "games")
    assert [g["name"] for g in images.xbox_folders()] == ["Blob", "Slug"]
    images.build_xbox(images.xbox_folders()[0], False, lambda t: None, GO)
    assert sorted(p.name for p in (other / "games").iterdir()) == ["Blob.iso", "Slug"]


@test_images.chd
def test_a_linked_track_is_left_alone(tmp_path):
    """Shrinking deletes the original, so a real .cue with its track linked from another drive isn't offered."""
    put(R / "psx/A.cue", 'FILE "A.bin" BINARY\n'), put(R / "psx/A.bin", bytes(3 << 20))
    assert len(images.scan()) == 1
    (R / "psx/A.bin").rename(tmp_path / "A.bin")
    link(R / "psx/A.bin", tmp_path / "A.bin")
    assert images.scan() == []


@two
def test_arcade_links(monkeypatch, other):
    """A disc on another drive is linked, not copied. A linked game changes folders without its file leaving the drive."""
    disc = put(other / "x/thedisc.chd")
    link(R / "mame/x", other / "x")
    arcade.move("disc", [(R / "mame/x/thedisc.chd", R / "mame/disc/thedisc.chd")], "ok")()
    assert (R / "mame/disc/thedisc.chd").is_symlink() and disc.exists()


@two
def test_ports_on_another_drive(other):
    put(other / "stuff/ID1/PAK0.PAK"), link(R / "quake/drive", other / "stuff")
    before = sorted(real_files(other))
    (one,) = [i for i in starters.scan() if i["system"] == "quake"]
    starters.fix([one])
    assert (R / "quake/id1/pak0.pak").exists() and not [f for f in real_files(R / "quake") if f.lower().endswith(".pak")]
    assert not [i for i in starters.scan() if i["system"] == "quake"]
    undo()
    assert sorted(real_files(other)) == before


@two
def test_patched_copy_of_a_linked_disc(other):
    from test_hacks import NEW as new, ROM as old, make_bps
    put(other / "Quest.iso", old), link(R / "ps2/Quest.iso", other / "Quest.iso"), put(U / "patches/English.bps", make_bps(old, new))
    (p,) = patches.scan()
    name = patches.make(p, "ps2", R / "ps2/Quest.iso")
    assert (R / f"ps2/{name}.iso").is_symlink() and (other / f"{name}.iso").read_bytes() == new
    undo()
    assert sorted(p.name for p in other.iterdir()) == ["Quest.iso"] and [p.name for p in (R / "ps2").iterdir()] == ["Quest.iso"]
