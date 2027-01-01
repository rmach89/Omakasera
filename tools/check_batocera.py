#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Looks in a copy of batocera.linux for every name the app relies on. usage: check_batocera.py /path/to/batocera.linux"""
import re
import sys
import urllib.request
from pathlib import Path

CODE = {"pcsx2_texture_replacements": "PS2 texture option", "hires_textures": "GameCube and Wii texture option", "GamePaths": "Cemu's folder list",
        "-controller": "N64 layout option", "mupen64plus_LoadHiResTextures": "N64 texture option", "mesen_hdpacks": "NES texture option",
        "azahar_custom_textures": "3DS texture option", "duckstation_custom_textures": "PS1 texture option", "SaveFilePath": "melonDS's save folder",
        "saves/duckstation/memcards": "DuckStation's memory cards", "format == 1000": "Mupen64Plus' save names", "SAVES / \"dolphin-emu\"|SAVES / 'dolphin-emu'": "Dolphin's save folder",
       
        "/usr/bin/azahar": "Azahar", "/userdata/system/configs/ppsspp/PSP": "PPSSPP's folder", "/usr/bin/melonDS": "melonDS", "/usr/bin/duckstation-qt": "DuckStation", "/usr/pcsx2/bin/pcsx2-qt": "PCSX2", "gameStart": "scripts around games", "Arcade only|dats/*": "FBNeo's list of games", "mame2003-plus.xml.gz": "MAME 2003-Plus' list of games",
        "TARGET_DIR)/usr/bin/mame/mame": "MAME", "/usr/bin/hypseus|'hypseus'": "Hypseus", "PS3UPDAT.PUP": "the place of the PS3 firmware", "chdman": "chdman", "Exiting configgen with status|Exiting batocera-launch with status": "how a game ended",
        "terminated by signal": "whether an emulator crashed", "No PSX1 BIOS found": "the BIOS files DuckStation wants", "/usr/share/libretro/info": "the descriptions of the cores",
        "mcpx_1.0.bin": "xemu's files", "../../../bios/ps2": "PCSX2's BIOS folder", "'Textures'|\"Textures\"": "PCSX2's texture folder"}


# Names that came later than Batocera 38, the oldest one the app runs on. The app does without them there.
SINCE = {"Dolphin's save folder": 41, "MAME 2003-Plus' list of games": 39, "PCSX2's BIOS folder": 41, "wine-bottles in batocera-wine": 39, "3DS texture option": 42, "Azahar": 42,
         "whether an emulator crashed": 42, '"SAVEDIR" in batocera-wine': 42}
BEFORE = {"citra_custom_textures": "Citra's texture option", "3ds/citra-emu|\"3ds\" / \"citra-emu\"": "Citra's folder"}

MENU = "https://raw.githubusercontent.com/batocera-linux/batocera-emulationstation"


def menu(root):
    """What hiding other versions of a game asks of EmulationStation, in the version this Batocera has."""
    text = (root / "package/batocera/emulationstation/batocera-emulationstation/batocera-emulationstation.mk").read_text()
    version = re.search(r"^BATOCERA_EMULATIONSTATION_VERSION\s*=\s*(\w+)", text, re.M)[1]
    for path, names in (("services/HttpServerThread.cpp", ("/addgames/", "/systems/(/?.*)/games)", "/runningGame")), ("MetaData.cpp", ('"hidden"',)), ("FileData.cpp", ('MetaDataId::Hidden) == "true"',))):
        with urllib.request.urlopen(f"{MENU}/{version}/es-app/src/{path}", timeout=60) as r:
            source = r.read().decode(errors="replace")
        yield from (f"{n} in the menu's {path}" for n in names if n not in source)


def main(root):
    text = []
    number = int(re.search(r"BATOCERA_SYSTEM_VERSION\s*=\s*(\d+)", (root / "package/batocera/core/batocera-system/batocera-system.mk").read_text())[1])
    for folder in ("python-src", "package/batocera/core/batocera-configgen", "package/batocera/emulators"):
        for path in (root / folder).rglob("*") if (root / folder).is_dir() else ():
            if path.suffix in (".py", ".yml", ".mk", ".patch") and path.is_file():
                text.append(path.read_text(errors="replace"))
    text = "\n".join(text)
    missing = [what for names, what in (CODE | (BEFORE if number < 42 else {})).items() if not any(n in text for n in names.split("|"))]
    checker = root / "package/batocera/core/batocera-scripts/scripts/batocera-systems"
    if checker.exists() and not re.search(r"^systems = \{$", checker.read_text(), re.M):
        missing.append("the list in the BIOS checker")
    for path, what in (("package/batocera/core/batocera-scripts/scripts/batocera-services", "batocera-services"),
                       ("package/batocera/core/batocera-scripts/scripts/batocera-systems", "the BIOS checker"),
                       ("package/batocera/emulationstation/batocera-emulationstation/controllers/es_input.cfg", "the list of controllers")):
        if not (root / path).exists():
            missing.append(what)
    wine = next(root.glob("package/batocera/*/batocera-wine/batocera-wine"), None)
    script = wine.read_text() if wine else ""
    missing += [f"{what} in batocera-wine" for what in ('"tricks"', '"SAVEDIR"', "wine-bottles", "autorun.cmd") if what not in script]
    if number >= 44:
        for name, parts in (("ps3.toolbox", ("def unsquashfs(", "def build_dev_hdd0(", "def create_squashfs(", "def scan_groups(")),
                            ("ps4.toolbox", ("class PkgReader", "class PkgSource", "def process_group(", "def format_version(", "class Progress"))):
            text_ = (root / "package/batocera/core/batocera-desktopapps/toolbox" / name)
            missing += [f"{part} in {name}" for part in parts if text_.exists() and part not in text_.read_text()]
            tool = root / "package/batocera/core/batocera-desktopapps/toolbox" / name
            if not tool.exists() or '"--keep"' not in tool.read_text():
                missing.append(f"the right-click tool {name}, with its --keep option")
    swiss, hot = (next((p for p in root.glob(g) if p.is_file()), None) for g in ("package/batocera/core/batocera-scripts/scripts/batocera-es-swissknife", "package/batocera/utils/hotkeygen/**/hotkeygen.py"))
    if number >= 41:
        if not swiss or "--emupid" not in swiss.read_text():
            missing.append("--emupid in batocera-es-swissknife, for Hotkey + Start")
        if not hot or not re.search(r"""["']--send["']""", hot.read_text()):
            missing.append("hotkeygen --send, for Hotkey + Start")
        if not re.search(r"evmapy/any\.keys|EVMAPY / ['\"]any\.keys", text):
            missing.append("the button file for all games, for Hotkey + Start")
    dolphin = root / "package/batocera/emulators/dolphin-emu/dolphin-emu.mk"
    if dolphin.exists() and "USE_MGBA=OFF" not in dolphin.read_text():
        print("::notice::Dolphin may now have its Game Boy Advance part, so GBA games in GameCube games could be possible.")
    player = root / "package/batocera/core/batocera-splash/scripts/Ssplash-mpv"
    script = player.read_text() if player.exists() else ""
    missing += [f"{what} in the splash video script" for what in ("SPLASH_DIR=/userdata/splash", "mp4", "splash.screen.enabled", "/usr/bin/mpv") if what not in script]
    missing += menu(root)
    missing = [what for what in missing if number >= SINCE.get(what, 0)]
    for what in missing:
        print(f"::error::Not found in this Batocera any more: {what}")
    print("Everything is still there." if not missing else "")
    return bool(missing)


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
