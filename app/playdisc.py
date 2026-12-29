#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""PS1 and PS2 games straight from the disc in the drive, without copying anything. The player gets one more game in the list.
Its file is only a sign: when Batocera starts it, its own hook for games (system/scripts) puts a small helper in the emulator's
place that gives it the drive instead. The emulator is back in its place when the game ends."""
import contextlib
import os
import subprocess
import sys
import time
from pathlib import Path

import core
import drive
import slot2
import starters

NAME = "Play current disc"
ROOT = Path(os.environ.get("OMK_ROOT", "/"))
WAIT = 20                                                      # seconds a drive gets to notice its disc
# system: (emulator, core, its program, what goes in the place of the game's file)
HOW = {"psx": ("duckstation", "duckstation", ("usr/bin/duckstation-qt", "usr/bin/duckstation-nogui"), ()),
       "ps2": ("pcsx2", "pcsx2", ("usr/pcsx2/bin/pcsx2-qt",), ("-disc",))}
SHORT = {"psx": "PS1", "ps2": "PS2"}
MESSAGE = core.DATA / "playdisc-message"


def entry(system):
    return core.systems()[system][0] / f"{NAME}.iso"


def program(system):
    return next((p for x in HOW[system][2] if (p := ROOT / x).exists() or real(p).exists()), None)


def real(program_):
    return program_.with_name(program_.name + ".batocera")


def scan():
    """[(system, whether it's on)] where it can work: Batocera's older DuckStation can't use a drive on Linux."""
    here = core.systems()
    return [(s, entry(s).exists()) for s, how in HOW.items()
            if s in here and (entry(s).exists() or ".iso" in here[s][1] and how[:2] in core.emulators(s) and program(s))]


def switch(system, on):
    core.check_idle()
    file, emulator = entry(system), HOW[system]
    with core.change(f"Play {SHORT[system]} discs from the drive: {'on' if on else 'off'}") as this:
        this.note(do="playdisc", value=system)                 # undone last, once the file is there or gone
        prefix = core.game_prefix(system, file.name)
        this.conf({f"{prefix}.emulator": emulator[0] if on else None, f"{prefix}.core": emulator[1] if on else None})
        if on:
            this.write(file, f"Omakasera: starting this plays the {SHORT[system]} disc in the drive.\n".encode())
            starters.name_it(this, system, file, f"* {NAME}")
        else:
            this.keep(file)
    slot2.connect()
    core.menu_call("/reloadgames")
    return f"{NAME} is in your {SHORT[system]} games" if on else f"{NAME} is gone from your {SHORT[system]} games"


core.UNDOERS["playdisc"] = lambda _: slot2.connect()


def wanted():
    with contextlib.suppress(core.Problem):
        return any(entry(s).exists() for s in HOW if s in core.systems())
    return False


slot2.OTHERS.append(wanted)


# ---------------------------------------------------------------- while a game runs
def find(system):
    """The drive with a disc for this system, or what to tell the player."""
    names, end = drive.drives(), time.monotonic() + WAIT
    if not names:
        raise core.Problem("No disc drive was found. Plug it in, then try again.")
    while not (ready := [n for n in names if drive.loaded(n)]):
        if time.monotonic() > end:
            raise core.Problem(f"There's no disc in the drive. Put a {SHORT[system]} disc in, then try again.")
        time.sleep(.5)
    other = None
    for name in ready:
        disc = drive.look(name)
        if disc["system"] == system or not disc["system"] and not disc["no"]:
            return f"/dev/{name}"
        other = disc
    kind = drive.SYSTEMS.get(other["system"])
    raise core.Problem((f"This is a {kind} disc" if kind else "This isn't a game disc for it") + f", and you chose {SHORT[system]}." + (
        f" Choose {NAME} under {kind}." if other["system"] in HOW else ""))


def start(system, emulator, rom):
    stop()
    if Path(rom).name != entry(system).name:
        return
    own = program(system)
    if emulator != HOW[system][0] or not own:
        tell(f"{NAME} only works with {HOW[system][0]}. Set the emulator for it back to that.")
        return
    try:
        device, words = find(system), HOW[system][3]
        swap = f'for a in "$@"; do [ "$a" = {slot2.quoted(rom)} ] && set -- "$@" {" ".join((*words, device))} || set -- "$@" "$a"; shift; done\nexec "{real(own)}" "$@"\n'
        core.log(f"play disc: {system} from {device}")
    except core.Problem as e:
        tell(str(e))
        swap = "exit 0\n"                                      # back to the menu, which then shows why
    own.rename(real(own))
    own.write_text(f"#!/bin/bash\n# Put here by Omakasera while a game runs from a disc. The emulator itself is {real(own).name}.\n{swap}")
    own.chmod(0o755)


def tell(text):
    core.log(f"play disc: {text}")
    core.write_atomic(MESSAGE, text.encode())


def stop():
    for how in HOW.values():
        for x in how[2]:
            if real(ROOT / x).exists():
                real(ROOT / x).replace(ROOT / x)


def after():
    """Say why it didn't start, once the menu is back."""
    if MESSAGE.exists():
        text = MESSAGE.read_text()
        MESSAGE.unlink()
        subprocess.Popen([sys.executable, __file__, "say", text], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


if __name__ == "__main__":                                     # hook gameStart system emulator core rom
    try:
        if sys.argv[1:2] == ["hook"] and len(sys.argv) >= 7:
            event, system, emulator, _, rom = sys.argv[2:7]
            if event == "gameStart":
                start(system, emulator, rom)
            else:
                stop()
                after()
        elif sys.argv[1:2] == ["say"]:
            time.sleep(3)
            core.menu_call("/messagebox", sys.argv[2].encode())
        elif sys.argv[1:2] == ["connect"]:
            stop()
            slot2.stop()
            slot2.connect()
    except Exception as e:                                     # other games must start whatever happens here
        core.log(f"play disc: {e!r}")
        with contextlib.suppress(OSError):
            stop()
