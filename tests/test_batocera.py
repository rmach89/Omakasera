"""What's different in each Batocera version. With BATOCERA_SOURCE, a copy of batocera.linux, it's compared with the real thing."""
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import app
import core
import doctor
import helping
import moves
import pygame
import pytest
import saves
import splash
import starters
import textures
import threeds
import winparts
from conftest import put
from test_app import wait

S, R = core.SAVES, core.ROMS
SOURCE = Path(os.environ.get("BATOCERA_SOURCE", "/none"))
TOP = Path(core.__file__).parents[1]
ALL = (38, 39, 40, 41, 42, 43, 44, 45)


def on(number):
    put(core.VERSION, f"{number} 2025/01/06 12:00\n")


@pytest.mark.parametrize("text,number", (("41 2025/01/06 12:00", 41), ("43.1 2026/05/30", 43), ("45-dev-1a2b3c4 2026/12/01", 45), ("45dev-1a2b", 45), ("", 999), ("dev", 999)))
def test_which_one(text, number):
    put(core.VERSION, text)
    assert core.batocera() == number


def test_not_there_counts_as_new():
    assert core.batocera() == 999 and not core.citra()


@pytest.mark.parametrize("number", ALL)
def test_3ds_textures(number):
    on(number)
    old = number < 42
    put(R / "3ds/Island.3ds", bytes(0x100) + b"NCSD" + bytes(4) + (0x0004000000112233).to_bytes(8, "little") + bytes(32))
    put(core.content_folder("3ds", "textures") / "pack/0004000000112233/tex1_64x64_0123456789ABCDEF_13.png")
    (pack,), _ = textures.scan(textures.libraries())
    textures.add(pack, pack["games"])
    assert (S / f"3ds/{'citra' if old else 'azahar'}-emu/load/textures/0004000000112233/tex1_64x64_0123456789ABCDEF_13.png").exists()
    here = core.conf_all()
    assert here[f"3ds.{'citra' if old else 'azahar'}_custom_textures"] == "1-normal" and f"3ds.{'azahar' if old else 'citra'}_custom_textures" not in here
    core.undo(core.history()[0]["file"])
    assert not any("custom_textures" in k for k in core.conf_all())


@pytest.mark.parametrize("number", ALL)
def test_ds_saves(number):
    on(number)
    game, folder = put(R / "nds/Dogs.nds"), S / ("melonds" if number < 41 else "nds")
    core.conf_edit({"nds.emulator": "melonds", "nds.core": "melonds"})
    assert saves.place("nds", game) == folder / "Dogs.sav"
    put(S / "nds/Dogs.dsv", saves.dress(S / "Dogs.dsv", b"\4" * 8192))
    one, = moves.scan()
    moves.use(one)
    assert (folder / "Dogs.sav").read_bytes() == b"\4" * 8192 and moves.scan() == []


@pytest.mark.parametrize("number", ALL)
def test_scummvm_saves(number):
    """Batocera 40 and 41 leave the folder to ScummVM itself, which looks one deeper."""
    on(number)
    deep, flat = S / "scummvm/saves/monkey.s01", S / "scummvm/monkey.s01"
    now, other = (deep, flat) if number in (40, 41) else (flat, deep)
    put(now, b"new")
    assert moves.scan() == []
    now.unlink(), put(other, b"a")
    one, = moves.scan()
    moves.use(one)
    assert now.read_bytes() == b"a" and other.exists() and moves.scan() == []


@pytest.mark.parametrize("number", ALL)
def test_ps2_bios(number):
    on(number)
    put(core.USERDATA / ("bios/mine.bin" if number < 39 else "bios/ps2/mine.bin"), bytes(4 << 20))
    assert doctor.own_bios("ps2", "pcsx2")[2]


@pytest.mark.parametrize("number", ALL)
def test_windows_of_a_game(number):
    """Batocera 38 makes it in the saves, newer ones in system/wine-bottles."""
    on(number)
    game = R / "windows/Quest.pc"
    place = S / "windows/wine-tkg" if number < 39 else core.USERDATA / "system/wine-bottles/windows/wine-tkg"
    put(place / "Quest.pc.wine/drive_c/x")
    assert winparts.bottle(game) == place / "Quest.pc.wine"


def test_a_crash_before_42():
    """It only gives the number of the signal, with a minus."""
    for code in (-11, -6):
        assert doctor.trouble(f"Exiting configgen with status {code}", "")[0] == "The emulator crashed last time"
    assert doctor.trouble("Exiting configgen with status -1", "")[0] == "It ended with an error last time"


def test_only_what_it_can_do(monkeypatch, tmp_path):
    monkeypatch.setattr(starters, "TOOLBOX", tmp_path / "toolbox")
    monkeypatch.setattr(threeds, "AZAHAR", tmp_path / "azahar")
    monkeypatch.setattr(winparts, "TOOL", str(put(tmp_path / "batocera-wine", "tricks")))
    on(41)
    put(R / "windows/My Quest.pc/autorun.cmd", 'CMD="quest.exe"\n')
    put(R / "windows/My Quest.pc/quest.exe")
    put(core.USERDATA / "system/wine-bottles/windows/wine-tkg/My Quest.pc.wine/drive_c/users/root/Documents/Quest/a.sav")
    pygame.init()
    a = app.App(pygame.display.set_mode((1280, 720)))
    wait(a)

    def words():
        return " ".join(c[2] for c in a.cards()), {name: (line, " ".join(steps)) for name, line, steps in helping.topics()}

    def quest():
        a.pages.clear()
        a.open_windows(R / "windows/My Quest.pc")
        wait(a)
        return [x["label"] for x in a.pages[-1]["items"]]
    cards, topics = words()
    assert "For Wii U, PS3, Vita and PSP games" in cards
    assert "Turn PS3 or PS4 packages into games" not in topics and "Install a 3DS update or DLC" not in topics and "saves" not in " ".join(topics["Help a Windows game along"])
    assert quest() == ["Add another part"]
    a.open_help()
    assert any("on Batocera 41" in x["label"] for x in a.pages[-1]["items"])
    a.pages.clear(), a.open_wiiu()
    next(x for x in a.pages[-1]["items"] if x["label"] == "Where do they go?")["act"]()
    assert "3DS" not in a.dialog["text"] and "PS4" not in a.dialog["text"] and "in it|PS3: .pkg|PS Vita" in a.dialog["text"]
    on(44)
    put(tmp_path / "toolbox/ps4.toolbox"), put(tmp_path / "azahar"), put(tmp_path / "batocera-wine", "tricks SAVEDIR")
    cards, topics = words()
    assert "For Wii U, 3DS, PS3, PS4, Vita and PSP games" in cards and len(topics) == len(helping.TOPICS)
    assert "Quest" in quest()


@pytest.mark.parametrize("number,says", ((37, "needs 38 or newer"), (36, "needs 38 or newer"), (38, ""), (41, ""), (45, "")))
def test_the_installer_looks_first(number, says, tmp_path):
    """Only its check: with no tools in the path it stops right after."""
    on(number)
    text = (TOP / "install.sh").read_text()
    check = text[text.index("    BATOCERA=$("):text.index("    need python3")]
    done = subprocess.run(["bash", "-c", 'fail() { echo "$1"; exit 1; }\n' + check], capture_output=True, text=True, env=os.environ)
    assert done.returncode == bool(says) and says in done.stdout


@pytest.mark.parametrize("number", ALL)
def test_splash_videos_on_or_off(number, monkeypatch, tmp_path):
    """Up to Batocera 40 they play unless it says 0. From 41 on, only when it says 1."""
    on(number)
    for text, plays in (("#splash.screen.enabled=1\n", number < 41), ("splash.screen.enabled=0\n", False), ("splash.screen.enabled=1\n", True)):
        monkeypatch.setattr(splash, "BOOT", put(tmp_path / "boot.conf", text))
        assert (splash.trouble() is None) == plays


GAME = "\t<game id=\"1\">\n\t\t<path>./Quake.sh</path>\n\t\t<name>Qu\u00e4ke &amp; co</name>\n\t</game>\n"


@pytest.mark.parametrize("text", (None, "", '<?xml version="1.0"?>\n<gameList />\n', f'<?xml version="1.0"?>\n<!-- mine -->\n<gameList>\n{GAME}</gameList>\n', f"<gameList>{GAME.strip()}</gameList>"))
def test_the_ports_list_without_xmlstarlet(text, tmp_path):
    """Only its own entry comes and goes. Batocera has no xmlstarlet: BUA brings one."""
    whole = (TOP / "install.sh").read_text()
    assert "xmlstarlet ed" not in whole and "need xmlstarlet" not in whole
    part = whole[whole.index("list_edit() {"):whole.index("close_app() {")]
    file = tmp_path / "gamelist.xml"
    if text is not None:
        put(file, text)
    run = lambda what: subprocess.run(["bash", "-c", f'LIST="{file}"\n{part}\n{what}'], capture_output=True, text=True).returncode
    names = lambda: [g.findtext("path") for g in ET.parse(file).getroot().iter("game")]
    others = ["./Quake.sh"] if text and "Quake" in text else []
    assert run("listed") == 1
    assert run("list_edit add") == 0 and run("list_edit add") == 0 and run("listed") == 0
    assert names() == [*others, "./Omakasera.sh"] and (not others or GAME.strip() in file.read_text())
    assert run("list_edit remove") == 0 and run("listed") == 1 and names() == others
    if text and text.endswith("</gameList>\n"):
        assert file.read_text() == text


def test_a_damaged_ports_list_is_left_alone(tmp_path):
    whole = (TOP / "install.sh").read_text()
    part, file = whole[whole.index("list_edit() {"):whole.index("close_app() {")], put(tmp_path / "gamelist.xml", "<gameList><game>")
    assert subprocess.run(["bash", "-c", f'LIST="{file}"\n{part}\nlist_edit add'], capture_output=True).returncode == 1 and file.read_text() == "<gameList><game>"


# ---------------------------------------------------------------- the real ones
@pytest.mark.skipif(not SOURCE.is_dir(), reason="set BATOCERA_SOURCE to a copy of batocera.linux")
def test_as_in_the_source():
    """Every difference the app goes by, looked up in Batocera's own code."""
    put(core.VERSION, re.search(r"BATOCERA_SYSTEM_VERSION\s*=\s*(\d+)", (SOURCE / "package/batocera/core/batocera-system/batocera-system.mk").read_text())[1])

    def code(emulator):
        found = [f for f in (SOURCE / "package/batocera").rglob(f"{emulator}*enerator.py")]
        found += [f for f in (SOURCE / "python-src").rglob("*.py") if emulator in str(f.relative_to(SOURCE)) and "/tests/" not in str(f)]
        assert found, emulator
        return "\n".join(f.read_text() for f in found)
    assert core.citra() == any((SOURCE / "package/batocera/emulators").rglob("citra.mk")) and core.citra() != any((SOURCE / "package/batocera/emulators").rglob("azahar.mk"))
    assert (core.melonds_saves().name == "melonds") == ("SaveFilePath=/userdata/saves/melonds" in code("melonds"))
    assert (moves.scummvm_folders()[0].name == "saves") == ("--savepath" not in code("scummvm"))
    flat = '"Bios", "../../../bios")' in code("pcsx2")
    assert doctor.own_bios("ps2", "pcsx2")[1] == ("a PS2 BIOS in bios" if flat else "a PS2 BIOS in bios/ps2")
    wine = next((SOURCE / "package/batocera").glob("*/batocera-wine/batocera-wine")).read_text()
    assert ("SAVEDIR" in wine) == (core.batocera() >= 42)
    assert ("wine-bottles" in wine) == (core.batocera() >= 39)
    assert any((SOURCE / "package/batocera").rglob("ps4.toolbox")) == (core.batocera() >= 44)
