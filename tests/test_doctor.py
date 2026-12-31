import hashlib
import os
import subprocess
from pathlib import Path

import app
import core
import doctor
import pygame
import pytest
import report
from conftest import put
from test_app import wait

LOGS, SHOTS = doctor.LOGS[0].parent, os.environ.get("OMK_SHOTS")
CHECKER = '''#!/usr/bin/env python3
import sys
from os.path import isfile, exists
systems = {
    "psx": { "name": "PSX", "biosFiles": [ { "md5": ["%s", "0"], "file": "bios/scph5501.bin" }, { "md5": "1", "file": "bios/scph5500.bin" } ] },
    "saturn": { "name": "Saturn", "biosFiles": [ { "md5": "2", "file": "bios/sega_101.bin" }, { "md5": "3", "file": "bios/saturn_bios.bin" }, { "md5": "4", "file": "bios/mpr.ic1" } ] },
    "nes": { "name": "NES", "biosFiles": [ { "md5": "5", "file": "bios/a.rom", "emulator": "libretro", "core": "fceumm" }, { "md5": "6", "file": "bios/b.zip", "emulator": "libretro", "core": "other" } ] },
}
for s in systems:
    if sys.argv[2] in s:
        print(">", s)
        for f in systems[s]["biosFiles"]:
            if not exists("%s/" + f["file"]):
                print("MISSING", f["md5"] if isinstance(f["md5"], str) else " or ".join(f["md5"]), f["file"])
'''


@pytest.fixture(autouse=True)
def batocera(monkeypatch, tmp_path):
    tool = put(tmp_path / "batocera-systems", CHECKER % (hashlib.md5(b"us bios").hexdigest(), core.USERDATA))
    tool.chmod(0o755)
    monkeypatch.setattr(doctor, "BIOS", str(tool))
    monkeypatch.setattr(doctor, "INFO", tmp_path / "info")
    menu = core.SHARE / "es_systems.cfg"
    menu.write_text(menu.read_text().replace('<core default="true">pcsx_rearmed</core></cores></emulator>',
                    '<core default="true">pcsx_rearmed</core></cores></emulator><emulator name="duckstation"><cores><core>duckstation</core></cores></emulator>'))


def game(system, name="Game.chd"):
    path = put(core.ROMS / system / name, b"MComprHD" + bytes(4) + (5).to_bytes(4, "big") + bytes(24) + (200).to_bytes(8, "big") + bytes(300) if name.endswith("chd") else b"x")
    os.utime(path, (1e9, 1e9))
    return path


def said(system, path):
    return {o["name"]: o for o in doctor.look(system, path)}


def started(path, out="", err="", new=False, folder=LOGS):
    """The logs of one start, as Batocera 42 or 44 writes them."""
    if new:
        first = f"[2026-12-29 10:00:00] [DEBUG  ] (batocera_launch.launch:launch:54): Arguments: Arguments(system='psx', rom=PosixPath({str(path)!r}))\n"
        put(folder / "batocera-launch.log", first + out)
    else:
        first = f"2026-12-29 10:00:00,123 DEBUG (emulatorlauncher.py:402):runCommand command: ['retroarch', {str(path)!r}]\n"
        (folder / "batocera-launch.log").unlink(missing_ok=True)
    put(folder / "es_launch_stdout.log", first + ("" if new else out)), put(folder / "es_launch_stderr.log", err)


OLD, NEW = "2026-12-29 10:00:09,1 DEBUG (emulatorlauncher.py:505):launch ", "[2026-12-29 10:00:09] [DEBUG  ] (batocera_launch.launch:launch:87): "


@pytest.mark.parametrize("new", (False, True))
def test_how_the_last_start_went(new):
    path = game("psx", "It's a Game.chd")
    stamp, launcher = (NEW, "batocera-launch") if new else (OLD, "configgen")
    end = lambda n: f"{stamp}Exiting {launcher} with status {n}\n"
    started(path, end(0), new=new)
    assert doctor.last_played() == ("psx", path) and doctor.last_start()["trouble"] is None
    started(path, f"{stamp}Emulator terminated by signal (Segmentation fault: 11)\n" + end(0), new=new)
    assert "The emulator crashed last time" in said("psx", path)
    started(path, end(139), new=new)
    assert "The emulator crashed last time" in said("psx", path)
    started(path, f"{stamp}Emulator terminated by signal (Killed: 9)\n" + end(0), new=new)        # how Batocera itself closes one
    assert doctor.last_start()["trouble"] is None
    started(path, end(1), new=new)
    assert "error 1." in said("psx", path)["It ended with an error last time"]["line"]
    trace = f"{stamp.replace('DEBUG', 'ERROR')}{launcher} exception\n"
    lead, home = ("    | ", "batocera_launch.exceptions.") if new else ("", "configgen.exceptions.")
    started(path, end(250), f"{trace}{lead}Traceback (most recent call last):\n{lead}{home}BatoceraException: No PSX1 BIOS found\n", new)
    names = said("psx", path)
    assert names["Batocera couldn't start it last time"]["line"] == "It said: No PSX1 BIOS found" and "What the emulator said last time" not in names
    started(path, end(205), f"{trace}{lead}{home}MissingCore\n", new)
    assert "core" in said("psx", path)["Batocera couldn't start it last time"]["line"]
    started(path, end(1), f"{trace}{lead}KeyError: 'x'\n", new)
    assert "launcher" in said("psx", path)["Batocera couldn't start it last time"]["line"]
    started(path, end(1), f"{stamp.replace('DEBUG', 'ERROR')}all is well\nFailed to open the disc\n", new)
    assert said("psx", path)["What the emulator said last time"]["line"] == "Failed to open the disc"
    started(path, end(0), f"{stamp.replace('DEBUG', 'ERROR')}all is well\n", new)                # "ERROR" is only how the launcher marks that log
    assert not any("last time" in n for n in said("psx", path))
    assert not any("last time" in n for n in said("psx", game("psx", "Other.chd")))


def test_what_the_emulator_said():
    """Lines from a real Batocera 44."""
    head = "[2026-12-31 15:44:02] [ERROR  ] (emulator:_read:12): [stderr] [ERROR] "
    path = put(core.ROMS / "nes/cabal2.nes")
    real = f"{head}[MAME 2003+] Game driver not found for cabal2!\n{head}[Core] Something else is missing.\n{head}[Content] Failed to load content.\n"
    assert doctor.complaint(real, path) == "[MAME 2003+] Game driver not found for cabal2!"
    assert doctor.complaint(real, Path("other.zip")) == "[Core] Something else is missing."
    assert doctor.complaint(f"{head}[Content] Failed to load content.\n", path) == "[Content] Failed to load content."
    fine = f"{head}[Environ] GET_VARIABLE: fceumm_hdpacks - Not implemented.\n"
    assert doctor.complaint(fine, path) is None
    started(path, NEW + "Exiting batocera-launch with status 0\n", fine + f"{head}[Audio] Failed to set the rate.\n", True)
    assert not any("last time" in n for n in said("nes", path))
    started(path, NEW + "Exiting batocera-launch with status 0\n", f"{head}[Core] Firmware is missing: x.bin\n", True)
    assert said("nes", path)["What the emulator said last time"]["line"] == "[Core] Firmware is missing: x.bin"


def test_an_old_log_of_a_newer_batocera_is_left_out():
    path, old = game("psx"), game("psx", "Old.chd")
    started(path, OLD + "Exiting configgen with status 0\n")
    os.utime(put(LOGS / "batocera-launch.log", f"rom=PosixPath('{old}')\n{NEW}Exiting batocera-launch with status 139\n"), (1e9, 1e9))
    assert doctor.last_start()["game"] == path and doctor.last_start()["trouble"] is None


def test_opened_from_ports():
    """Omakasera's own start takes away the log of the game before it."""
    keep = lambda: subprocess.run([Path(doctor.__file__).with_name("last.sh")], env={**os.environ, "OMK_LOGS": str(LOGS), "OMK_KEPT": str(doctor.KEPT_LOGS)}, check=True)
    path, me = game("psx"), put(core.ROMS / "ports/Omakasera.sh")
    for new in (True, False):
        started(path, (NEW + "Exiting batocera-launch" if new else OLD + "Exiting configgen") + " with status 139\n", "Failed badly\n", new)
        keep()
        for own in (me, None):                                 # None: Batocera writes that log late
            started(me, new=new) if own else [put(LOGS / f, "") for f in ("es_launch_stdout.log", "es_launch_stderr.log")]
            last = doctor.last_start()
            assert last["game"] == path and last["folder"] == doctor.KEPT_LOGS and "crashed" in last["trouble"][0]
        started(me, new=new)
        keep()
        assert doctor.last_start()["game"] == path
        assert any("Failed badly" in log["text"] for log in report.collect()["logs"])
    assert not (doctor.KEPT_LOGS / "batocera-launch.log").exists()


def test_the_service_and_installer_know_it():
    top = Path(doctor.__file__).parents[1]
    service, install = (top / "app/service.sh").read_text(), (top / "install.sh").read_text()
    assert 'ln -sfn "$APP/last.sh" "$LAST"' in service and '"$HOOK" "$LAST"' in service
    assert " last.sh " in install and install.count("/var/run/emulationstation/scripts/game-end/omakasera.sh") == 1
    assert os.access(top / "app/last.sh", os.X_OK)


def test_only_the_bios_files_its_emulator_uses(tmp_path):
    path = game("saturn")
    assert "3 BIOS files aren't there" in said("saturn", path)
    core.conf_edit({"saturn.emulator": "libretro", "saturn.core": "beetle-saturn"})
    info = put(tmp_path / "info/beetle-saturn_libretro.info", 'firmware_count = 2\nfirmware0_path = "sega_101.bin"\nfirmware0_opt = "false"\nfirmware1_path = "mpr.ic1"\nfirmware1_opt  = "true"\n')
    names = said("saturn", path)
    assert "sega_101.bin" in names["Its emulator asks for a BIOS that isn't there"]["line"] and names["1 BIOS file isn't there"]["line"].endswith("mpr.ic1")
    assert not any("saturn_bios" in o["line"] or o["bad"] for o in names.values())
    info.write_text('firmware0_path = "quite/another.bin"\nfirmware0_opt = "false"\n')               # it names none that Batocera knows, so that says nothing
    assert "3 BIOS files aren't there" in said("saturn", path)
    assert said("nes", game("nes", "a.nes"))["1 BIOS file isn't there"]["line"].endswith("a.rom")     # b.zip is for the other core


def test_emulators_that_need_one():
    path, need = game("psx"), "It needs a BIOS that isn't there"
    assert need not in said("psx", path)
    core.conf_edit({"psx.emulator": "duckstation", "psx.core": "duckstation", "ps2.emulator": "pcsx2", "ps2.core": "pcsx2", "xbox.emulator": "xemu", "xbox.core": "xemu"})
    assert said("psx", path)[need]["bad"]
    put(core.USERDATA / "bios/SCPH7502.BIN", b"another one")
    assert not said("psx", path) or need not in said("psx", path)
    ps2 = game("ps2")
    put(core.USERDATA / "bios/ps2/patches.zip")
    assert said("ps2", ps2)[need]["bad"]
    put(core.USERDATA / "bios/ps2/mine.bin", bytes(4 << 20))
    assert need not in said("ps2", ps2)
    put(core.USERDATA / "bios/mcpx_1.0.bin")
    assert doctor.own_bios("xbox", "xemu") == ("xemu", "Complex_4627.bin in the bios folder", False) and doctor.own_bios("chihiro", "xemu") is None


def test_a_bios_with_another_name():
    path = game("psx")
    core.conf_edit({"psx.emulator": "duckstation", "psx.core": "duckstation"})
    mine = put(core.USERDATA / "bios/PS1 (USA).bin", b"us bios")
    names = said("psx", path)
    fix = names["A BIOS file has the wrong name"]
    assert fix["bad"] and "PS1 (USA).bin is really scph5501.bin" in fix["line"] and "It needs a BIOS that isn't there" not in names
    fix["fix"]()
    right = core.USERDATA / "bios/scph5501.bin"
    assert right.read_bytes() == b"us bios" and mine.exists() and not any(o["bad"] for o in said("psx", path).values())
    core.undo(core.history()[0]["file"])
    assert mine.exists() and not right.exists()


@pytest.mark.skipif(not os.environ.get("BATOCERA_SOURCE"), reason="set BATOCERA_SOURCE to a copy of batocera.linux")
def test_batoceras_own_list(monkeypatch):
    monkeypatch.setattr(doctor, "BIOS", os.environ["BATOCERA_SOURCE"] + "/package/batocera/core/batocera-scripts/scripts/batocera-systems")
    assert "bios/scph5501.bin" in doctor.known_bios("psx") and "bios/mcpx_1.0.bin" in doctor.known_bios("xbox")


def test_by_controller():
    path = game("psx", "Some Game (USA).chd")
    core.conf_edit({"psx.emulator": "duckstation", "psx.core": "duckstation"})
    started(path, OLD + "Exiting configgen with status 250\n", "2026-12-29 10:00:09,1 ERROR (emulatorlauncher.py:481):launch configgen exception: \nconfiggen.exceptions.BatoceraException: No PSX1 BIOS found\n")
    pygame.init()
    for size in ((640, 480), (1920, 1080)):
        a = app.App(pygame.display.set_mode(size))
        wait(a)
        a.open_doctor(), wait(a), a.draw()
        assert "couldn't start it last time" in a.dialog["text"]
        if SHOTS:
            pygame.image.save(a.screen, f"{SHOTS}/ask-{size[0]}.png")
        a.act("ok"), wait(a), a.draw()
        assert a.pages[-1]["items"][0]["label"] == "It needs a BIOS that isn't there"
        assert a.pages[-1]["items"][1]["tag"] == "LAST TIME"
        if SHOTS:
            pygame.image.save(a.screen, f"{SHOTS}/why-{size[0]}.png")
