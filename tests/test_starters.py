import os
import re
import shutil
import struct
import sys
from pathlib import Path

import core
import pytest
import starters
from conftest import put, tree

R = core.ROMS


def names():
    return {i["name"]: i for i in starters.scan()}


def all_back(before):
    core.undo(core.history()[0]["file"])
    assert tree(R) == before


def test_every_kind_and_back():
    put(R / "quake/Quake/ID1/PAK0.PAK", b"q"), put(R / "quake/Quake/ID1/config.cfg"), put(R / "quake/Quake/hipnotic/pak0.pak")
    put(R / "quake3/baseq3/pak0.pk3"), put(R / "doom3/base/pak000.pk4")
    put(R / "halflife/Half-Life/valve/liblist.gam", b'// x\ngame "Half-Life"\n'), put(R / "halflife/Half-Life/valve/pak0.pak")
    put(R / "openjazz/Jazz/PANEL.000"), put(R / "openjazz/Jazz/Sub/a")
    [put(R / f"corsixth/Hospital/{d}/x") for d in ("Anims", "Data", "Intro", "Levels", "QData")]
    put(R / "fallout1-ce/Fallout/master.dat"), put(R / "fallout1-ce/Fallout/critter.dat"), put(R / "fallout1-ce/Fallout/data/a")
    put(R / "mohaa/main/Pak0.pk3"), put(R / "mohaa/mainta/pak1.pk3")
    put(R / "jknight/JO/base/assets0.pk3"), put(R / "jknight/JO/base/assets5.pk3")
    put(R / "cgenius/Keen4/GAMEMAPS.CK4"), put(R / "theforceengine/Dark Forces/Game/DARK.GOB")
    put(R / "uqm/uqm-0.8.0-content.uqm"), put(R / "uqm/uqm-0.7.0-voice.uqm")
    put(R / "easyrpg/Yume/RPG_RT.ldb"), put(R / "sonicretro/Sonic 1/Data.rsdk.xmf", b"RSDKvB.."), put(R / "sonicretro/Sonic CD/Data.rsdk", b"\x20\0\0..")
    put(R / "sonicretro/Mania/Data.rsdk", b"RSDKv5..")
    put(R / "lindbergh/House/disk0/hodexRI.elf")
    before = tree(R)
    found = names()
    assert not any(i["choices"] for i in found.values()) and "Mania" not in found
    starters.fix(list(found.values()))
    after = tree(R)
    for path in ("quake/id1/pak0.pak", "quake/Quake.quake", "quake/hipnotic/pak0.pak", "quake/Quake Mission Pack 1 - Scourge of Armagon.quake", "quake3/Quake III Arena.quake3",
                 "doom3/Doom 3.d3", "halflife/valve/pak0.pak", "halflife/valve.game", "openjazz/PANEL.000", "openjazz/Sub/a", "openjazz/Jazz Jackrabbit.game",
                 "corsixth/ANIMS/x", "corsixth/QDATA/x", "corsixth/Theme Hospital.game", "fallout1-ce/MASTER.DAT", "fallout1-ce/DATA/a", "fallout1-ce/Fallout.f1ce",
                 "mohaa/Medal of Honor - Allied Assault.mohaa", "mohaa/Medal of Honor - Allied Assault - Spearhead.mohaa",
                 "jknight/JO/Star Wars Jedi Knight II - Jedi Outcast.jedi", "cgenius/games/Keen4/Commander Keen 4 - Secret of the Oracle.cgenius",
                 "theforceengine/Star Wars - Dark Forces/DARK.GOB", "theforceengine/Star Wars - Dark Forces.tfe", "uqm/packages/uqm-0.8.0-content.uqm",
                 "uqm/addons/uqm-0.7.0-voice.uqm", "easyrpg/Yume.easyrpg/RPG_RT.ldb", "sonicretro/Sonic 1.son/Data.rsdk", "sonicretro/Sonic CD.scd/Data.rsdk",
                 "lindbergh/House/disk0/hotdex.game"):
        assert path in after, path
    assert after["doom3/Doom 3.d3"].split(b"/")[0] == b"base" and after["quake3/Quake III Arena.quake3"].split() == [b"+set", b"fs_game", b"baseq3"]
    assert b"<name>Half-Life</name>" in after["halflife/gamelist.xml"]
    assert not (R / "quake/Quake").exists()
    assert not names()                                         # a second look finds nothing left to do
    all_back(before)


def test_own_launch_files_are_respected():
    put(R / "quake/id1/pak0.pak"), put(R / "quake/My Quake.quake"), put(R / "mohaa/main/pak0.pk3"), put(R / "mohaa/MOHAA.mohaa")
    put(R / "eduke32/duke/DUKE3D.GRP"), put(R / "eduke32/Mine.eduke32", b"FILE = /duke/duke3d.grp"), put(R / "dos/A.pc/A.EXE"), put(R / "dos/A.pc/dosbox.cfg")
    put(R / "ps3/Game.ps3/PS3_GAME/USRDIR/EBOOT.BIN"), put(R / "scummvm/Sky/sky.scummvm")
    assert not names()


def test_build_engine():
    put(R / "raze/Duke/DUKE3D.GRP"), put(R / "raze/Duke/add/NWINTER.GRP"), put(R / "raze/shadow/TD.GRP"), put(R / "raze/blood/blood.rff")
    found = names()
    assert set(found) == {"Duke Nukem 3D", "Duke Nukem 3D - Nuclear Winter", "Blood"}
    starters.fix(list(found.values()))
    assert (R / "raze/Duke_Nukem_3D_-_Nuclear_Winter.raze").read_text() == "FILE  = /Duke/DUKE3D.GRP\nFILE+ = /Duke/add/NWINTER.GRP\n"
    assert (R / "raze/Blood.raze").read_text() == "FILE = /blood/blood.rff\n" and not names()


def test_dos_and_windows():
    put(R / "dos/Mini Putt/MP.EXE"), put(R / "dos/Mini Putt/SETUP.EXE")
    put(R / "dos/Big/BIG.EXE"), put(R / "dos/Big/BIN/TOOL.EXE"), put(R / "dos/Big/RUN.BAT")
    put(R / "dos/Big/dosbox_big_single.conf", b"[autoexec]\n@echo off\ncd BIN\ncall RUN\nexit\n")
    put(R / "dos/Old.pc/SUB/GAME.BAT"), put(R / "dos/Only/INSTALL.EXE")
    put(R / "windows/Cool Game/bin/CoolGame.exe"), put(R / "windows/Cool Game/UnityCrashHandler64.exe"), put(R / "windows/Cool Game/unins000.exe")
    before, found = tree(R), names()
    assert set(found) == {"Mini Putt", "Big", "Old", "Cool Game"}
    assert not found["Big"]["on"] and [label for label, _ in found["Big"]["choices"]][:2] == ["RUN.BAT", "BIG.EXE"]
    found["Big"].update(ops=found["Big"]["choices"][0][1], on=True)
    starters.fix(list(found.values()))
    assert (R / "dos/Mini Putt.pc/dosbox.bat").read_bytes() == b"@echo off\r\nMP.EXE\r\n"
    assert (R / "dos/Big.pc/dosbox.bat").read_bytes() == b"@echo off\r\ncall RUN.BAT\r\n"
    assert (R / "dos/Old.pc/dosbox.bat").read_bytes() == b"@echo off\r\ncd SUB\r\ncall GAME.BAT\r\n"
    assert (R / "windows/Cool Game.pc/autorun.cmd").read_text() == 'CMD="CoolGame.exe"\nDIR=./bin\n'
    assert not names()
    all_back(before)


def make_sfo(**values):
    keys, data, entries = b"", b"", b""
    for k, v in values.items():
        v = v.encode() + b"\0"
        entries += struct.pack("<HHIII", len(keys), 0x0204, len(v), len(v), len(data))
        keys, data = keys + k.encode() + b"\0", data + v
    at = 20 + len(entries)
    return b"\0PSF" + struct.pack("<4I", 0x101, at, at + len(keys), len(values)) + entries + keys + data


def test_playstation():
    put(R / "ps3/BLUS1/PS3_GAME/USRDIR/EBOOT.BIN")
    put(R / "ps4/CUSA1/eboot.bin"), put(R / "ps4/CUSA1/sce_sys/param.sfo", make_sfo(CATEGORY="gd", TITLE="A: Game™"))
    put(R / "ps4/CUSA1-patch/eboot.bin"), put(R / "ps4/CUSA1-patch/sce_sys/param.sfo", make_sfo(CATEGORY="gp", TITLE="A"))
    put(starters.PSN / "NPUB30000/USRDIR/EBOOT.BIN"), put(starters.PSN / "NPUB30000/PARAM.SFO", make_sfo(CATEGORY="HG", TITLE="Tiny Game"))
    put(starters.PSN / "NPUB30001/USRDIR/EBOOT.BIN"), put(starters.PSN / "NPUB30002/PARAM.SFO")
    put(R / "ps3/Had [NPUB30001].psn", b"NPUB30001")
    before = tree(R)
    starters.fix(starters.scan())
    assert (R / "ps3/BLUS1.ps3").is_dir() and (R / "ps4/CUSA1/A Game.ps4").exists() and not list((R / "ps4/CUSA1-patch").glob("*.ps4"))
    assert (R / "ps3/Tiny Game [NPUB30000].psn").read_text() == "NPUB30000\n" and not names()
    all_back(before)


def test_a_clash_changes_nothing():
    put(R / "openjazz/Jazz/PANEL.000"), put(R / "openjazz/Jazz/music/a"), put(R / "openjazz/music/b")
    before = tree(R)
    with pytest.raises(core.Problem):
        starters.fix(starters.scan())
    assert tree(R) == before and not core.history()


def test_batoceras_package_tool(monkeypatch, tmp_path):
    put(R / "ps3/a.pkg"), put(tmp_path / "ps3.toolbox", b"import sys,pathlib\nf=pathlib.Path(sys.argv[1])\n(f/'Game [X].squashfs').write_text('g')\nprint('Number of gids 1\\nextracting a.pkg')\n"
                                                        b"if '--keep' not in sys.argv: (f/'a.pkg').unlink()\n")
    monkeypatch.setattr(starters, "TOOLBOX", tmp_path)
    assert [(p["system"], p["count"], p["new"]) for p in starters.packages()] == [("ps3", 1, True)]
    lines = []
    assert starters.convert("ps3", True, lines.append) == "1 game is ready" and lines == ["extracting a.pkg"]
    core.undo(core.history()[0]["file"])
    assert not (R / "ps3/Game [X].squashfs").exists() and (R / "ps3/a.pkg").exists()
    starters.convert("ps3", False)
    assert not core.history()                                  # it's the only copy now, so there's nothing to undo
    put(R / "ps3/a.pkg"), put(tmp_path / "ps3.toolbox", b"print('Error: broken')")
    with pytest.raises(core.Problem, match="broken"):
        starters.convert("ps3", True)


@pytest.mark.skipif(not os.environ.get("OMK_SCUMMVM_GAME"), reason="needs ScummVM and a free game's folder")
def test_scummvm(monkeypatch):
    monkeypatch.setattr(starters, "SCUMMVM", shutil.which("scummvm", path="/usr/games:/usr/bin"))
    shutil.copytree(os.environ["OMK_SCUMMVM_GAME"], R / "scummvm/My game", ignore=shutil.ignore_patterns("*.scummvm"))
    put(R / "scummvm/Other/readme.txt")
    found = names()
    assert list(found) == ["Beneath a Steel Sky"]
    starters.fix(list(found.values()))
    made = R / "scummvm/My game/Beneath a Steel Sky.scummvm"
    assert re.match(r"^(?:[a-z0-9-]+:)?[a-z0-9-]+$", made.read_text().strip()) and not names()


@pytest.mark.skipif(not os.environ.get("BATOCERA_SOURCE"), reason="needs a copy of batocera.linux")
def test_launch_files_fit_batocera():
    """Every launch file has an ending its system accepts in that version of Batocera."""
    yaml = pytest.importorskip("yaml")
    source, accepts = Path(os.environ["BATOCERA_SOURCE"]), {}
    systems = yaml.safe_load((source / "package/batocera/emulationstation/batocera-es-system/es_systems.yml").read_text())
    for name, s in systems.items():
        accepts[name] = set(s.get("extensions") or ())
    ending = lambda e: next(iter(e)) if isinstance(e, dict) else str(e)
    for file in (source / "package/batocera").rglob("*.emulator.yml"):
        text = yaml.safe_load(file.read_text())
        cores = text.get("cores") if isinstance(text.get("cores"), dict) else {}
        for part in [text, *(c for c in cores.values() if isinstance(c, dict))]:
            for s in part.get("systems") or ():
                own = s.get("file_extensions") if isinstance(s, dict) else None
                accepts.setdefault(ending(s), set()).update(map(ending, own or part.get("file_extensions") or text.get("file_extensions") or ()))
    checked = 0
    for r in starters.RULES:
        for name in r["systems"]:
            if name in systems and accepts.get(name):
                assert Path(r["title"]).suffix[1:] in accepts[name], (name, r["title"])
                checked += 1
    print(checked, file=sys.stderr)
    assert checked >= 10 or not any(accepts.values())


def test_scummvm_without_dummy_video(box, monkeypatch, tmp_path):
    """Batocera 44's SDL has no "dummy" driver, and ScummVM stops when it's asked for one it doesn't have."""
    game = R / "scummvm/My game"
    put(game / "sky.dsk")
    fake = put(tmp_path / "scummvm", f'#!/bin/sh\n[ "$SDL_VIDEODRIVER" = dummy ] && {{ echo "Could not initialize SDL: dummy not available!" >&2; exit 1; }}\necho "sky:sky   Beneath a Steel Sky (v0.0372 CD/DOS)   {game}"\n')
    fake.chmod(0o755)
    monkeypatch.setattr(starters, "SCUMMVM", str(fake))
    monkeypatch.delenv("SDL_VIDEODRIVER")
    assert [n for _, n, _ in starters.ask_scummvm(game)] == ["Beneath a Steel Sky (v0.0372 CD/DOS)"]
