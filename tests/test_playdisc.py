"""Playing from the disc: the emulators are stand-ins that write down what they were started with."""
import subprocess
from pathlib import Path

import core
import drive
import fakedisc
import playdisc
import pytest
import slot2
from conftest import put, tree
from test_own_games import image, insert

PSX = fakedisc.iso({"SYSTEM.CNF": b"BOOT = cdrom:\\SLUS_005.94;1\r\n"})
PS2 = fakedisc.iso({"SYSTEM.CNF": b"BOOT2 = cdrom0:\\SLUS_200.02;1\r\n"})
PROGRAMS = {"psx": "usr/bin/duckstation-qt", "ps2": "usr/pcsx2/bin/pcsx2-qt"}


@pytest.fixture(autouse=True)
def machine(box, monkeypatch):
    es = box / "es/es_systems.cfg"
    text = es.read_text().replace(".cue .chd .m3u .pbp", ".cue .chd .m3u .pbp .iso", 1)
    text = text.replace('<emulator name="libretro"><cores><core>other</core><core default="true">pcsx_rearmed</core></cores></emulator>',
                        '<emulator name="libretro"><cores><core default="true">pcsx_rearmed</core></cores></emulator><emulator name="duckstation"><cores><core>duckstation</core></cores></emulator>')
    text = text.replace("<name>ps2</name>", '<name>ps2</name><emulators><emulator name="pcsx2"><cores><core default="true">pcsx2</core></cores></emulator></emulators>')
    es.write_text(text)
    monkeypatch.setattr(playdisc, "ROOT", box)
    monkeypatch.setattr(playdisc, "WAIT", 0)
    monkeypatch.setattr(drive, "BLOCK", box / "block")
    monkeypatch.setattr(drive, "DEV", box / "dev")
    monkeypatch.setattr(core, "check_idle", lambda: None)
    for p in PROGRAMS.values():
        put(box / p, f'#!/bin/bash\nprintf "%s\\n" "$@" > {box}/said\n').chmod(0o755)
    return box


def play(box, system, *before, emulator=None):
    """What Batocera does: its hook, the emulator, its hook."""
    rom = str(playdisc.entry(system))
    playdisc.start(system, emulator or playdisc.HOW[system][0], rom)
    (box / "said").unlink(missing_ok=True)
    subprocess.run([box / PROGRAMS[system], *before, rom], check=True)
    playdisc.stop()
    return (box / "said").read_text().splitlines() if (box / "said").exists() else None


def message():
    return playdisc.MESSAGE.read_text() if playdisc.MESSAGE.exists() else ""


@pytest.mark.parametrize("system, disc, before, wanted", [
    ("psx", PSX, ("-batch", "-nogui", "--"), ["-batch", "-nogui", "--", "/dev/sr0"]),
    ("ps2", PS2, ("-nogui",), ["-nogui", "-disc", "/dev/sr0"])])
def test_the_emulator_gets_the_drive(machine, monkeypatch, system, disc, before, wanted):
    insert(machine, monkeypatch, image(disc), dvd=system == "ps2")
    was, conf = (machine / PROGRAMS[system]).read_bytes(), core.CONF.read_text()
    playdisc.switch(system, True)
    assert dict(playdisc.scan())[system] and slot2.HOOK.exists()
    assert core.emulator_of(system, playdisc.entry(system).name)[0] == playdisc.HOW[system][0]
    assert "* Play current disc" in (core.ROMS / system / "gamelist.xml").read_text()
    size = sum(len(x) for x in tree(core.USERDATA).values())
    assert play(machine, system, *before) == wanted and message() == ""
    assert sum(len(x) for x in tree(core.USERDATA).values()) - size < 1000                  # nothing was copied
    assert (machine / PROGRAMS[system]).read_bytes() == was and not playdisc.real(machine / PROGRAMS[system]).exists()
    playdisc.switch(system, False)
    assert not dict(playdisc.scan())[system] and not slot2.HOOK.exists() and core.CONF.read_text() == conf
    core.undo(core.history()[0]["file"])
    assert dict(playdisc.scan())[system] and slot2.HOOK.exists()
    core.undo(core.history()[0]["file"])
    assert not playdisc.entry(system).exists() and not slot2.HOOK.exists() and core.CONF.read_text() == conf


def test_it_says_why_not(machine, monkeypatch):
    playdisc.switch("psx", True), playdisc.switch("ps2", True)
    assert play(machine, "psx", "--") is None and "No disc drive" in message()
    insert(machine, monkeypatch, image(PS2), dvd=True)
    assert play(machine, "psx", "--") is None
    assert message() == "This is a PlayStation 2 disc, and you chose PS1. Choose Play current disc under PlayStation 2."
    (machine / "dev/sr0").write_bytes(image(fakedisc.iso({"VIDEO_TS": b""}, b"")))
    assert play(machine, "ps2") is None and "isn't a game disc" in message()
    monkeypatch.setattr(drive, "loaded", lambda n: False)
    assert play(machine, "ps2") is None and "no disc in the drive" in message()
    playdisc.MESSAGE.unlink()
    play(machine, "psx", "--", emulator="libretro")
    assert "only works with duckstation" in message()


def test_other_games_and_a_crash(machine, monkeypatch):
    insert(machine, monkeypatch, image(PSX))
    playdisc.switch("psx", True)
    own = machine / PROGRAMS["psx"]
    was = own.read_bytes()
    playdisc.start("psx", "duckstation", str(core.ROMS / "psx/Other.chd"))
    assert own.read_bytes() == was
    playdisc.start("psx", "duckstation", str(playdisc.entry("psx")))                        # and nobody calls stop
    playdisc.start("psx", "duckstation", str(core.ROMS / "psx/Other.chd"))
    assert own.read_bytes() == was
    from test_slot2 import DS, GBA
    put(DS), put(GBA)
    slot2.link(DS, GBA), slot2.link(DS, None)
    assert slot2.HOOK.exists()                                 # still needed for discs


def test_only_where_it_can_work(machine):
    es = machine / "es/es_systems.cfg"
    es.write_text(es.read_text().replace("<core>duckstation</core>", "<core>duckstation-legacy</core>"))
    assert dict(playdisc.scan()) == {"ps2": False}
    (machine / PROGRAMS["ps2"]).unlink()
    assert playdisc.scan() == []


def test_the_sign_is_not_a_game():
    import doctor
    import patches
    put(core.ROMS / "psx/Play current disc.iso"), put(core.ROMS / "psx/Real.chd")
    assert [Path(g).name for g in doctor.games("psx")] == ["Real.chd"] and [g.name for g in patches.games("psx")] == ["Real.chd"]
