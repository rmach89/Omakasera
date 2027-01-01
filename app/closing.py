# SPDX-License-Identifier: GPL-2.0-or-later
"""Hotkey + Start closes everything. The first press does what it always did; when that doesn't help, pressing it again makes the game or app close.
It goes in Batocera's own button files (.keys), which it reads at the start of each game. Batocera's batocera-es-swissknife --emukill can force too, but it
kills one process a second, which takes a minute for Steam or a desktop, gives them no chance to save, and leaves out Windows games.

Called by Batocera's button program: closing.py press [what the button did before]. And by the uninstaller: closing.py off"""
import base64
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import core

ANY = core.CONFIGS / "evmapy/any.keys"                         # for all systems, and added to what a game or system has of its own
THEIRS = Path(os.environ.get("OMK_EVMAPY", "/usr/share/evmapy"))
STATE = Path(os.environ.get("OMK_RUN", "/var/run")) / "omakasera-closing.json"
MAPS = Path(os.environ.get("OMK_EVMAPY_RUN", "/var/run/evmapy"))    # what the button program does in this game, a file for each controller
PROC = Path("/proc")
SOON, LATE = 2, 60              # a second press counts when it's this many seconds after the first
GENTLE, HARD = 10, 5            # how long programs get to save and stop, and then to be gone
BUTTONS = ["hotkey", "start"]


def available():
    """Batocera 41 is the first with hotkeygen, and with one way to close things."""
    return bool(shutil.which("hotkeygen") and shutil.which("batocera-es-swissknife"))


# ---------------------------------------------------------------- the button files
def command(before=None):
    """What the button program runs. It waits for a command to end, so this goes to the background. If the app is gone, Batocera's own way is left."""
    was = " " + base64.urlsafe_b64encode(json.dumps(before).encode()).decode() if before else ""   # packed, or "pkill -f steam" would find this too
    return f"python3 {core.HERE / 'closing.py'} press{was} || hotkeygen --send exit &"


def ours(action):
    return action.get("type") == "exec" and isinstance(action.get("target"), str) and "closing.py press" in action["target"]


def before(action):
    """What one of our buttons did before: [type, target], or None when it was added."""
    m = re.search(r"closing\.py press ([\w=-]+) \|\|", action["target"])
    return json.loads(base64.urlsafe_b64decode(m[1])) if m else None


def closers(data):
    """The actions for Hotkey + Start in a button file."""
    for who, actions in data.items():
        if who.startswith("actions_player") and isinstance(actions, list):
            for a in actions:
                if isinstance(a, dict) and isinstance(a.get("trigger"), list) and sorted(map(str, a["trigger"])) == BUTTONS and a.get("type") in ("key", "exec") and a.get("target"):
                    yield a


def read(file):
    """A button file, or None when Batocera can't read it either."""
    try:
        data = json.loads(Path(file).read_text())
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def has_net(data):
    return any(map(ours, closers({"actions_player1": data.get("actions_player1")})))


def files():
    """Every button file that's the player's or an add-on's: (file, what it's for)."""
    titles = core.system_titles()
    for f in sorted(ANY.parent.glob("*.keys")):
        yield f, "All games" if f == ANY else f"All of {titles.get(f.stem, f.stem)}"
    for folder, names in core.walk(core.ROMS):
        for n in names:
            if n == "padto.keys":
                yield folder / n, core.nice(folder.name)
            elif n.endswith(".keys") and n != "Omakasera.sh.keys" and (folder / n[:-5]).exists():
                yield folder / n, core.nice(n[:-5]).removesuffix(".sh")


def scan():
    """What to change: [{"file", "name", "line", "kind"}]. Empty when it's all done."""
    if not available():
        return []
    found, net = [], False
    for file, name in files():
        try:
            data = read(file)
        except OSError as e:
            core.log(f"{file}: {e!r}")
            continue
        if data is None:
            found.append({"file": file, "name": name, "kind": "broken", "line": "Its button file is damaged, which can keep it from starting"})
            continue
        own = list(closers(data))
        net |= file == ANY and has_net(data)
        # Batocera 41 does what every file says, newer ones only what the first one says
        if core.batocera() >= 42 and any(not ours(a) for a in own):
            a = next(a for a in own if not ours(a))
            keys = [str(k).removeprefix("KEY_").removeprefix("LEFT").title() for k in as_list(a["target"])]
            found.append({"file": file, "name": name, "kind": "own", "line": f"Only presses {' + '.join(keys)}, and that can fail" if a["type"] == "key" else "Runs a command of its own, and that can fail"})
    if not net:
        found.insert(0, {"file": ANY, "name": "Games and apps that hang", "kind": "net", "line": "Batocera asks them to close, and nothing happens if they don't listen"})
    return found


def as_list(x):
    return x if isinstance(x, list) else [x]


def pack(data):
    return json.dumps(data, indent=4, ensure_ascii=False).encode() + b"\n"


def wrap(data):
    for a in closers(data):
        if not ours(a):
            a["type"], a["target"] = "exec", command([a["type"], a["target"]])


def fix(found):
    with core.change("Hotkey + Start closes everything") as this:
        for f in sorted(found, key=lambda f: f["kind"] != "broken"):
            if f["kind"] == "broken":
                this.keep(f["file"])
                continue
            # the damaged one may just have been put aside
            data = (read(f["file"]) if f["file"].exists() else {}) or {}
            wrap(data)
            if f["kind"] == "net" and not has_net(data):
                data.setdefault("actions_player1", []).append({"trigger": BUTTONS, "type": "exec", "target": command(), "description": "Exit emulator"})
            this.write(f["file"], pack(data))
    return "Done. It works from the next game on"


def off():
    """Before the app is removed: every button does again what it did."""
    for file, _ in files():
        with contextlib.suppress(OSError, ValueError):
            data, changed = read(file), False
            for actions in (data or {}).values():
                for a in [a for a in actions if isinstance(a, dict) and ours(a)] if isinstance(actions, list) else ():
                    changed = True
                    if was := before(a):
                        a["type"], a["target"] = was
                    else:
                        actions.remove(a)
            if changed and file == ANY and not any(data.values()):
                file.unlink()
            elif changed:
                core.write_atomic(file, pack(data))


# ---------------------------------------------------------------- the button itself
def stat(pid):
    """(parent, when it started), or None when it's gone."""
    with contextlib.suppress(OSError, ValueError, IndexError):
        parts = (PROC / str(pid) / "stat").read_text(errors="replace").rpartition(")")[2].split()
        if parts[0] not in "ZX":
            return int(parts[1]), int(parts[19])
    return None


def launcher():
    """(process, when it started) of Batocera's launcher, which is there as long as a game is. None when there's none."""
    with contextlib.suppress(OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        said = subprocess.run(["batocera-es-swissknife", "--emupid"], capture_output=True, text=True, timeout=5).stdout
        pid = int(said.split()[0])
        if pid > 1 and (s := stat(pid)):
            return pid, s[1]
    return None


def prefix(pid):
    with contextlib.suppress(OSError):
        return next((v for v in (PROC / str(pid) / "environ").read_bytes().split(b"\0") if v.startswith(b"WINEPREFIX=") and len(v) > 11), None)
    return None


def family(top):
    """{process: when it started} of everything the launcher started, but not itself. Windows programs leave the family, so they're found by their Windows."""
    every = {int(p.name): s for p in PROC.iterdir() if p.name.isdigit() and (s := stat(p.name))}
    mine, me = set(), os.getpid()
    while me in every and me not in mine:
        mine.add(me)
        me = every[me][0]
    found, left = {}, [top]
    while left:
        parent = left.pop()
        for pid, (p, began) in every.items():
            if p == parent and pid not in mine and pid not in found:
                found[pid] = began
                left.append(pid)
    windows = {w for pid in found if (w := prefix(pid))}
    if windows:
        found |= {pid: began for pid, (_, began) in every.items() if pid not in mine and pid != top and prefix(pid) in windows}
    return found


def alive(top):
    s = stat(top[0])
    return bool(s) and s[1] == top[1]


def force(top):
    """Ask everything to stop, which lets emulators write their saves, and then make it. The launcher goes on, so that it can put the screen back as it was."""
    seen = {}
    for sig, wait in ((signal.SIGTERM, GENTLE), (signal.SIGKILL, HARD)):
        seen |= family(top[0])
        for pid, began in seen.items():
            if (s := stat(pid)) and s[1] == began:
                with contextlib.suppress(OSError):
                    os.kill(pid, sig)
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if not alive(top) and not any((s := stat(p)) and s[1] == b for p, b in seen.items()):
                return
            time.sleep(.2)
    if alive(top):
        core.log("closing: the launcher itself hangs")
        os.kill(top[0], signal.SIGTERM)


def press(keys):
    """Press keys as a keyboard would."""
    from evdev import UInput, ecodes
    codes = [ecodes.ecodes[k] for k in keys]
    with UInput({ecodes.EV_KEY: codes}, name="omakasera keyboard") as board:
        time.sleep(.4)                                         # until the game has noticed it
        for n in (1, 0):
            for code in codes:
                board.write(ecodes.EV_KEY, code, n)
                board.syn()
            time.sleep(.3)


def playing(top):
    """(system, emulator) of the game that's running."""
    args = [os.fsdecode(a) for a in (PROC / str(top[0]) / "cmdline").read_bytes().split(b"\0")]
    of = dict(zip(args, args[1:]))
    system = of.get("-system", "")
    return system, of.get("-emulator") or core.emulator_of(system)[0]


def alone(top):
    """Batocera 41 has no button for all systems: in Ports, nothing closes an app without a button file. Whether this is one of those."""
    with contextlib.suppress(OSError, ValueError, TypeError, KeyError):
        maps = [json.loads(f.read_text())["actions"] for f in MAPS.glob("*.json")]
        mine = [(actions, a) for actions in maps for a in actions if ours(a)]
        same = lambda a, b: sorted(as_list(a.get("trigger"))) == sorted(as_list(b.get("trigger")))
        return "sh" in playing(top) and bool(mine) and not any(same(a, b) and not ours(b) for actions, a in mine for b in actions)
    return False


def usual(top):
    """What Batocera itself would do in this game: [type, target]. Our button comes before the one that comes with a system."""
    with contextlib.suppress(OSError, ValueError, TypeError):
        system, emulator = playing(top)
        for file in (*(THEIRS / f"{name}.keys" for name in (f"{system}.{emulator}", system, emulator, "any") if name), core.CONFIGS / "hotkeys.keys"):
            if file.is_file() and (a := next(closers(read(file) or {}), None)):
                return [a["type"], a["target"]]
    return None


def pressed(was=None):
    """The button was pressed. was: what it did before it was ours."""
    top, now = launcher(), time.monotonic()
    last = {}
    with contextlib.suppress(OSError, ValueError):
        last = json.loads(STATE.read_text())
    if top and last.get("game") == list(top) and 0 <= (ago := now - last["at"]) <= LATE:
        if ago < SOON or last["forced"]:
            return
        note(top, now, True)
        core.log("closing: pressed twice, so it's made to close")
        force(top)
        return
    if top:
        note(top, now, False)
    if core.batocera() < 42 and not (top and alone(top)):      # there, the buttons of other files work as well
        return
    kind, target = was or top and usual(top) or ("key", ["KEY_EXIT"])
    if kind == "exec":
        for line in as_list(target):
            os.system(line)
    elif as_list(target) == ["KEY_EXIT"]:
        subprocess.run(["hotkeygen", "--send", "exit"], check=True)
    else:
        press(as_list(target))


def note(top, now, forced):
    with contextlib.suppress(OSError):
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({"game": top, "at": now, "forced": forced}))


if __name__ == "__main__":
    if sys.argv[1:] == ["off"]:
        off()
    elif sys.argv[1:2] == ["press"]:
        try:
            pressed(json.loads(base64.urlsafe_b64decode(sys.argv[2])) if sys.argv[2:] else None)
        except Exception as e:
            core.log(f"closing: {e!r}")
            sys.exit(1)                                        # then Batocera's own way is used
