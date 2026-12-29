#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Looks in a copy of batocera.linux for every name the app relies on. usage: check_batocera.py /path/to/batocera.linux"""
import sys
from pathlib import Path

CODE = {"pcsx2_texture_replacements": "PS2 texture option", "hires_textures": "GameCube and Wii texture option", "GamePaths": "Cemu's folder list",
        "-controller": "N64 layout option", "chdman": "chdman", "'Textures'|\"Textures\"": "PCSX2's texture folder"}


def main(root):
    text = []
    for folder in ("python-src", "package/batocera/core/batocera-configgen", "package/batocera/emulators"):
        for path in (root / folder).rglob("*") if (root / folder).is_dir() else ():
            if path.suffix in (".py", ".yml", ".mk") and path.is_file():
                text.append(path.read_text(errors="replace"))
    text = "\n".join(text)
    missing = [what for names, what in CODE.items() if not any(n in text for n in names.split("|"))]
    for path, what in (("package/batocera/core/batocera-scripts/scripts/batocera-services", "batocera-services"),
                       ("package/batocera/emulationstation/batocera-emulationstation/controllers/es_input.cfg", "the list of controllers")):
        if not (root / path).exists():
            missing.append(what)
    for what in missing:
        print(f"::error::Not found in this Batocera any more: {what}")
    print("Everything is still there." if not missing else "")
    return bool(missing)


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
