import os
import sys
import tempfile
from pathlib import Path

BOX = Path(tempfile.mkdtemp())
EMULATORS = {"n64": ("mupen64plus", "glide64mk2"), "nds": ("libretro", "melonds"), "psx": ("libretro", "pcsx_rearmed"), "nes": ("libretro", "fceumm")}
os.environ |= {"OMK_USERDATA": str(BOX / "userdata"), "OMK_ES_SHARE": str(BOX / "es"), "OMK_MENU": "http://127.0.0.1:9", "SDL_VIDEODRIVER": "dummy",
               "OMK_BIN": str(BOX / "bin"), "OMK_RUN": str(BOX / "run"), "OMK_VERSION": str(BOX / "batocera.version")}
sys.path.insert(0, str(Path(__file__).parents[1] / "app"))
import shutil  # noqa: E402

import core  # noqa: E402
import pytest  # noqa: E402

ES = {"psx": ".cue .chd .m3u .pbp", "saturn": ".cue .chd .m3u", "ps2": ".iso .chd .m3u .cso", "gamecube": ".iso .rvz .m3u .ciso",
      "wii": ".iso .rvz .wbfs", "wiiu": ".wua .rpx", "dreamcast": ".gdi .chd .m3u", "n64": ".z64 .n64 .v64 .zip", "nes": ".nes .zip",
      "psp": ".iso .cso", "3ds": ".3ds .cci", "nds": ".nds", "snes": ".sfc .smc .zip", "gba": ".gba .zip",
      "quake": ".quake", "quake3": ".quake3", "doom3": ".d3", "halflife": ".game", "openjazz": ".game", "corsixth": ".game", "fallout1-ce": ".f1ce",
      "mohaa": ".mohaa", "jknight": ".jedi", "cgenius": ".cgenius", "theforceengine": ".tfe", "eduke32": ".eduke32", "raze": ".raze", "uqm": ".game",
      "easyrpg": ".easyrpg .zip", "sonicretro": ".son .scd", "lindbergh": ".game", "scummvm": ".scummvm .squashfs", "dos": ".pc .dos .zip",
      "windows": ".pc .wine .exe", "ps3": ".ps3 .psn .squashfs", "ps4": ".ps4 .zar"}


@pytest.fixture(autouse=True)
def box():
    shutil.rmtree(BOX, ignore_errors=True)
    (BOX / "es").mkdir(parents=True)
    (BOX / "es/es_systems.cfg").write_text("<systemList>" + "".join(
        f"<system><name>{n}</name><path>/userdata/roms/{n}</path><extension>{e}</extension>"
        + (f'<emulators><emulator name="{EMULATORS[n][0]}"><cores><core>other</core><core default="true">{EMULATORS[n][1]}</core></cores></emulator></emulators>' if n in EMULATORS else "")
        + "</system>" for n, e in ES.items()) + "</systemList>")
    for n in ES:
        (core.ROMS / n).mkdir(parents=True)
    core.CONF.parent.mkdir(parents=True)
    core.CONF.write_text('## a comment\nglobal.hud=none\npsx["Quest (USA) (Disc 1).chd"].core=duckstation\nps2.ratio=16/9\n')
    core.make_folders()
    return BOX


def tree(folder):
    """Every file under folder with its contents, to compare before and after."""
    folder = Path(folder)
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def put(path, data=b"x"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path
