# SPDX-License-Identifier: GPL-2.0-or-later
"""Why won't this game start? Looks for the usual causes. It only reads, apart from putting back an emulator choice."""
import ast
import functools
import hashlib
import os
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import arcade
import core
import discs
import laserdisc
import patches

BIOS = os.environ.get("OMK_BIOS_TOOL", "/usr/bin/batocera-systems")
LOGS = [core.USERDATA / "system/logs" / f"es_launch_{x}.log" for x in ("stderr", "stdout")]
WHOLE = core.USERDATA / "system/logs/batocera-launch.log"
KEPT_LOGS = core.DATA / "last-game"
INFO = Path(os.environ.get("OMK_CORE_INFO", "/usr/share/libretro/info"))
REFUSED = {"MissingEmulator": "Its emulator isn't in this Batocera.", "UnknownEmulator": "It doesn't know the emulator this game is set to.",
           "MissingCore": "The core this game is set to isn't in this Batocera.", "InvalidConfiguration": "Something in the game's settings or launch file isn't right.",
           "BadCommandLineArguments": "It didn't know what to start.", "UnexpectedEmulatorExit": "The emulator stopped unexpectedly."}
CRASHES = {4, 6, 7, 8, 11}      # the signals of a program that broke, not of one that was closed
# what Batocera looks for before it starts DuckStation
PS1 = {f"scph{n}.bin" for n in ("100", "101", "102a", "102b", "1000", "1001", "1002", "3000", "3500", "5500", "5501", "5502", "5552", "7000", "7001",
                                "7002", "7003", "7501", "7502", "9002")} | {"psxonpsp660.bin", "ps1_rom.bin"}
ARCADE = ("mame", "fbneo", "neogeo", "naomi", "naomi2", "atomiswave", "cps1", "cps2", "cps3", "model2", "model3", "hikaru", "triforce")
# the time and place in front of a line, as Batocera 42 and 44 write them
STAMP = re.compile(r"^\[?(?:\d{4}-\d\d-\d\d )?\d\d:\d\d:\d\d\S*\s+(?:\[?[A-Z]+\s*\]?\s+\([^)]*\):?\S*\s*)?")
MARKS = re.compile(r"^(?:\[(?:stderr|stdout|(?:libretro )?(?:ERROR|WARN|WARNING|INFO))\]:?\s*)+")
# what RetroArch says after the real reason, and what cores say while all is well
VAGUE = re.compile(r"Failed to load content\W*$|Fatal error received in", re.I)
CHATTER = re.compile(r"\[Environ\]|GET_VARIABLE|not implemented", re.I)
WORRY = re.compile(r"\b(error|failed|cannot|can't|couldn't|unable|missing|not found|no such file|invalid|unsupported|exception)\b", re.I)


# what a game someone copied in can look like when Batocera doesn't accept it for that system
ODD = {".7z", ".zip", ".rar", ".iso", ".cue", ".bin", ".img", ".mdf", ".nrg", ".ccd", ".gdi", ".cdi", ".chd", ".cso", ".ciso", ".pbp", ".ecm", ".m3u", ".rvz", ".wbfs", ".gcm", ".nkit",
       ".z64", ".n64", ".v64", ".nes", ".fds", ".sfc", ".smc", ".gb", ".gbc", ".gba", ".nds", ".3ds", ".cia", ".cci", ".md", ".gen", ".smd", ".sms", ".gg", ".pce", ".pkg", ".nsp", ".xci"}
NOT_GAMES = (".txt", ".xml", ".srm", ".sav", ".cfg", ".old", ".dat", ".png", ".jpg")
NO_GAMES = {"library", "recordings", "imageviewer", "screenshots"}    # lists of Batocera's own pictures and videos


def each(system):
    """What's in the folder with an ending Batocera lists for the system, and what looks like a game with a wrong one. A game's own
    data files don't count."""
    folder, good = core.systems()[system]
    if system in NO_GAMES or not folder.is_dir():
        return
    discs = ".cue" in good
    for here, files in core.walk(folder):
        if any(p.suffix.lower() in good for p in (here, *here.parents) if p != folder and p.is_relative_to(folder)):
            continue                                           # inside a folder that is a game
        used = set()
        for f in files:
            if f.lower().endswith((".cue", ".gdi")):
                used |= {n.lower() for n in parts(here / f)}
        left = [f for f in files if f.lower() not in used and not f.lower().endswith(NOT_GAMES)]
        right = [f for f in left if Path(f).suffix.lower() in good]
        if here == folder or here.parent == folder and not right:    # with a game that's fine, or deeper down, the others are a game's own files
            right += [f for f in left if f not in right and Path(f).suffix.lower() in ODD and (discs or not f.lower().endswith((".bin", ".img")))]
        yield from (here / f for f in right)
        yield from (d for d in sorted(here.iterdir()) if d.is_dir() and d.suffix.lower() in good)


def games(system):
    return sorted(each(system), key=lambda p: p.name.lower())


def systems():
    """Only the ones with a game in them."""
    names, found = core.system_titles(), []
    for s in core.systems():
        try:
            if next(each(s), None):
                found.append(s)
        except OSError as e:                                   # a folder on a drive that isn't there now
            core.log(f"{s}: {e!r}")
    return sorted(((s, names.get(s, s)) for s in found), key=lambda x: x[1].lower())


def tail(file, size=2 << 20):
    try:
        with file.open("rb") as f:
            f.seek(max(0, file.stat().st_size - size))
            return f.read().decode(errors="replace")
    except OSError:
        return ""


def last_start():
    """The newest start of a game, from Batocera's own logs: {"system", "game", "folder" with the logs, "errors": the text of the error log,
    "trouble": (what happened, a line about it, whether that line is all there is to say) or None, "ended": whether it surely ended as it should}. Opened from Ports, Omakasera is itself the
    last thing that was started, and Batocera only keeps one log, so last.sh keeps the one before."""
    here = core.systems()
    for folder in (LOGS[0].parent, KEPT_LOGS):
        errors, out, whole = (folder / f.name for f in (*LOGS, WHOLE))
        said = tail(out)
        # Batocera 44 and newer also write everything to a log of their own; the other one stops after 300 lines
        if whole.is_file() and whole.stat().st_mtime >= max((f.stat().st_mtime for f in (out, errors) if f.is_file()), default=0) - 5:
            said = tail(whole) + said
        wrong = tail(errors)
        for m in re.finditer(rf"""(['"])({re.escape(str(core.ROMS))}/[^\n]+?)\1""", said + wrong):
            path = Path(m[2])
            if path.name == "Omakasera.sh":
                break
            system = next((s for s, (home, _) in here.items() if path != home and path.is_relative_to(home)), None)
            if system and path.exists():
                return {"system": system, "game": path, "folder": folder, "errors": wrong, "trouble": (went := trouble(said, wrong)),
                        "ended": not went and bool(re.search(r"Exiting (?:configgen|batocera-launch) with status 0\b", said))}
    return None


def last_played():
    last = last_start()
    return last and (last["system"], last["game"])


def complaint(text, game, ended=False):
    """The line of an emulator's error log that says most: one that names the game, or else the last one that isn't vague. Emulators
    grumble about small things too, so of a start that ended as it should only a line about the game or its BIOS counts."""
    lines = [MARKS.sub("", STAMP.sub("", line).strip()) for line in text.splitlines()]
    lines = [x for x in lines if WORRY.search(x) and not CHATTER.search(x)]
    clear = [x for x in lines if not VAGUE.search(x)]
    own = [x for x in clear if game.stem.lower() in x.lower()]
    if ended:
        clear = lines = [x for x in clear if re.search(r"\b(bios|firmware)\b", x, re.I)]
    return next((some[-1][:160] for some in (own, clear, lines) if some), None)


def trouble(said, wrong):
    """How a start went wrong, from what Batocera's launcher wrote. None when it ended as it should, or when that isn't known."""
    if m := re.findall(r"^[\s|]*(?:[\w.]+\.)?BatoceraException: (.+)$", wrong, re.M):
        return "Batocera couldn't start it last time", f"It said: {m[-1].strip()}", True
    if m := re.findall(rf"^[\s|]*(?:[\w.]+\.)?({'|'.join(REFUSED)})(?:: (.+))?$", wrong, re.M):
        return "Batocera couldn't start it last time", REFUSED[m[-1][0]] + (f" It said: {m[-1][1].strip()}" if m[-1][1] else ""), True
    if re.search(r"(?:configgen|batocera-launch) exception", wrong):
        return "Batocera couldn't start it last time", "Its own launcher stopped with an error. That's no fault of the game.", False
    ended = re.findall(r"Exiting (?:configgen|batocera-launch) with status (-?\d+)", said)
    signal = re.findall(r"terminated by signal \([^)\n]*?(\d+)\)", said)
    code = int(ended[-1]) if ended else 0
    if signal and int(signal[-1]) in CRASHES or code - 128 in CRASHES or -code in CRASHES:      # up to Batocera 41 it says -11 and no more
        return "The emulator crashed last time", "Some emulators also do that when you close a game. If you didn't close it, try another emulator for this game.", False
    if code:
        return "It ended with an error last time", f"The emulator gave error {code}. If you closed the game yourself, that means nothing.", False
    return None


def parts(sheet):
    text = Path(sheet).read_text(errors="replace")
    if str(sheet).lower().endswith(".gdi"):
        return [a or b for a, b in re.findall(r'^[ \t]*\d+[ \t]+\d+[ \t]+\d+[ \t]+\d+[ \t]+(?:"([^"]+)"|(\S+))', text, re.M)]
    return [a or b for a, b in re.findall(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))', text, re.M | re.I)]


def damaged(path):
    """What's wrong with one file, or None."""
    ending, size = path.suffix.lower(), path.stat().st_size
    if not size:
        return None if ending in (".game", ".m3u") or size == 0 and ending not in (".iso", ".chd", ".zip", ".7z", ".bin", ".rvz") else "It's empty, so copying it didn't work."
    if ending in (".part", ".crdownload", ".download", ".tmp", ".!qb"):
        return "It's an unfinished download."
    short = "It's shorter than it should be, so it wasn't copied or downloaded completely."
    with path.open("rb") as f:
        head = f.read(0x9000)
        if ending in (".iso", ".chd", ".bin", ".rvz", ".z64", ".gba", ".nds", ".3ds") and size > 1 << 20 and not (head + f.read((1 << 20) - len(head))).strip(b"\0"):
            return "It starts with nothing but zeros, so it wasn't copied or downloaded completely."
    little = lambda at, n=4: int.from_bytes(head[at:at + n], "little")
    if ending == ".chd":
        if head[:8] != b"MComprHD":
            return "It isn't a real .chd file."
        if int.from_bytes(head[12:16], "big") == 5:
            if int.from_bytes(head[40:48], "big") >= size:
                return short
            if any(head[104:124]):
                return "It only holds the differences to another .chd, and needs that one too."
    elif ending == ".iso" and head[0x8001:0x8006] == b"CD001" and little(0x8050) * 2048 > size + (1 << 20):
        return short
    elif ending == ".rvz" and head[:3] != b"RVZ":
        return "It isn't a real .rvz file."
    elif ending == ".nds" and size < little(0x80) <= 512 << 20:
        return short
    elif ending in (".3ds", ".cci") and head[0x100:0x104] == b"NCSD":
        if little(0x104) * 0x200 > size and little(0x120 + 0) * 0x200 + little(0x124) * 0x200 > size:
            return short
        with path.open("rb") as f:
            f.seek(little(0x120) * 0x200 + 0x188)
            flags = f.read(8)
        if len(flags) == 8 and not flags[7] & 4:
            return f"It's encrypted, and {'Citra' if core.citra() else 'Azahar'} needs a decrypted copy."
    elif ending == ".zip":
        try:
            with zipfile.ZipFile(path) as z:
                if any(i.flag_bits & 1 for i in z.infolist()):
                    return "It has a password."
                if bad := z.testzip():
                    return f"It's damaged: {Path(bad).name} inside it can't be read."
        except zipfile.BadZipFile:
            return "It isn't a complete .zip, so it wasn't copied or downloaded completely."
        except (NotImplementedError, OSError, RuntimeError):   # packed in a way this Python can't read
            return None
    elif ending == ".7z":
        try:
            if core.seven("t", "-p", str(path), timeout=900).returncode > 1:
                return "It's damaged, or has a password."
        except (OSError, subprocess.TimeoutExpired):
            return None
    return None


@functools.lru_cache(2)
def _known_bios(tool, _):
    try:
        for node in ast.parse(Path(tool).read_text(errors="replace")).body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "systems":
                return ast.literal_eval(node.value)
    except (OSError, ValueError, SyntaxError) as e:
        core.log(f"{tool}: {e!r}")
    return {}


def known_bios(system):
    """{file: its entries} from the list inside Batocera's checker. It's only read, never run. Empty when it's written another way."""
    out = {}
    try:
        for entry in _known_bios(BIOS, Path(BIOS).stat().st_mtime_ns)[system]["biosFiles"]:
            out.setdefault(entry["file"], []).append(entry)
    except (OSError, KeyError, TypeError, AttributeError):
        return {}
    return out


def core_asks(name):
    """{file: whether the core can't do without} from the description that comes with a RetroArch core."""
    try:
        text = (INFO / f"{name}_libretro.info").read_text(errors="replace")
    except OSError:
        return {}
    said = dict(re.findall(r'^\s*(firmware\d+_(?:path|opt))\s*=\s*"?([^"\n]*?)"?\s*$', text, re.M))
    return {f"bios/{v}": said.get(k.replace("_path", "_opt"), "").lower() == "false" for k, v in said.items() if k.endswith("_path") and v}


def own_bios(system, emulator):
    """For emulators that don't start at all without one: (its name, what it needs, whether that's there). None for others."""
    folder = core.USERDATA / "bios"
    if emulator == "duckstation":
        names = {f.name.lower() for f in folder.iterdir()} if folder.is_dir() else set()
        return "DuckStation", "a PS1 BIOS in the bios folder, such as scph5501.bin", bool(names & PS1)
    if emulator == "pcsx2":
        place = "bios/ps2" if core.batocera() >= 39 else "bios"
        there = (core.USERDATA / place).iterdir() if (core.USERDATA / place).is_dir() else ()
        return "PCSX2", f"a PS2 BIOS in {place}", any(f.is_file() and 4 << 20 <= f.stat().st_size <= 8 << 20 for f in there)
    if emulator == "xemu" and system == "xbox":
        gone = [n for n in ("mcpx_1.0.bin", "Complex_4627.bin") if not (folder / n).is_file()]
        return "xemu", f"{' and '.join(gone)} in the bios folder", not gone
    return None


def bios(system, emulator=None, name=None):
    """What's up with the BIOS files, from Batocera's own checker, for the emulator the game starts in:
    {"needed": missing, and the emulator asks for them, "gone": missing, "wrong": another version, "alone": what own_bios says}"""
    try:
        text = subprocess.run([BIOS, "--filter", system], capture_output=True, text=True, errors="replace", timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        text = ""
    block = re.search(rf"^> {re.escape(system)}$\n(.*?)(?=^> |\Z)", text, re.M | re.S)
    lacking = re.findall(r"(MISSING|UNTESTED)\s.*?((?:bios|saves|system|roms)/\S.*)$", block[1] if block else "", re.M)
    known, asks = known_bios(system), core_asks(name) if emulator == "libretro" and name else {}
    # the checker lists what any emulator of the system could use
    if emulator:
        def used(file):
            entries = known.get(file) or [{}]
            return any(e.get("emulator", emulator) == emulator and (not name or e.get("core", name) == name) for e in entries)
        lacking = [x for x in lacking if used(x[1])]
    if any(f in asks for f in known or [f for _, f in lacking]):
        lacking = [x for x in lacking if x[1] in asks]
    gone, alone = [f for k, f in lacking if k == "MISSING"], own_bios(system, emulator)
    return {"needed": [f for f in gone if asks.get(f)] if not alone else [], "gone": [f for f in gone if not asks.get(f)] if not alone else [],
            "wrong": [f for k, f in lacking if k == "UNTESTED"], "alone": alone, "known": known, "missing": gone}


def misnamed(files, known):
    """[(file, where it should be)] for missing BIOS files that are there under another name, or in another folder. Batocera knows them by checksum."""
    want = {}
    for f in files:
        for entry in known.get(f, ()):
            sums = entry.get("md5") or ()
            if "zippedFile" not in entry:
                want |= {s.lower(): f for s in ([sums] if isinstance(sums, str) else sums)}
    out, looked = {}, 0
    for folder, names in core.walk(core.USERDATA / "bios", 2) if want else ():
        for path in (folder / n for n in names):
            if len(out) == len(files) or looked >= 400:
                return list(out.items())
            try:
                if not 0 < path.stat().st_size <= 8 << 20:
                    continue
                looked += 1
                target = want.get(hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest())
            except OSError:
                continue
            if target and target not in out.values():
                out[path] = target
    return list(out.items())


def rename_bios(found):
    def go():
        with core.change("BIOS names") as this:
            for path, target in found:
                to = core.USERDATA / target
                if not to.exists():
                    to.parent.mkdir(parents=True, exist_ok=True)
                    this.copy(path, to)
        return "The BIOS files have the right names now"
    return go


def look(system, game, ports=(), progress=lambda text: None):
    """[{"bad": sure or maybe, "name", "line", "fix": None or a function}]"""
    game, out = Path(game), []
    folder, good = core.systems()[system]

    def say(bad, name, line, fix=None):
        out.append({"bad": bad, "name": name, "line": line, "fix": fix})

    if any(isinstance(x, Path) and (x == game or game in x.parents or x.is_relative_to(game)) for p in ports if p["system"] == system
           for ops in ([p["ops"]] + [c[1] for c in p["choices"] or ()]) for op in ops for x in op[1:]):
        say(True, "It isn't set up yet", "PC games & ports on the first screen can do that.")
    progress("Checking the files...")
    if game.is_file():
        ending = game.suffix.lower()
        if time.time() - game.stat().st_mtime < 30:
            say(True, "It's still being copied", "Wait until it's done, then try again.")
        if ending not in good:
            say(True, f"Batocera doesn't take {ending or 'this file'} here", "Unpack it first." if ending in (".rar", ".7z", ".zip") else f"It takes {', '.join(sorted(good)[:9])}")
        files = [game]
        if ending in (".cue", ".gdi", ".m3u"):
            names = discs.read_playlist(game)[0] if ending == ".m3u" else parts(game)
            for n in names:
                real = game.parent / n.replace("\\", "/")
                other = None if real.is_file() else discs.find_file(game.parent, n)
                if real.is_file():
                    files.append(real)
                elif other:
                    say(True, "A file name doesn't match", f"The game asks for {n}, but the file is called {other.name}.")
                else:
                    say(True, "A file is missing", f"{n} should be in the same folder.")
            if not names:
                say(True, "It doesn't list any files", f"{game.name} is empty or damaged.")
        for file in files:
            if why := damaged(file):
                say(True, "The file isn't right" if file == game else f"{file.name} isn't right", why)
        if ending == ".zip" and system in patches.CARTS and not any(o["bad"] for o in out):
            with zipfile.ZipFile(game) as z:
                if not any(n.lower().endswith(tuple(good)) for n in z.namelist()):
                    say(True, "There's no game in the .zip", "Its contents aren't something this system can play.")
    emulator, name = core.emulator_of(system, game.name)
    known = core.emulators(system)
    if known and emulator and not any(e == emulator and (not name or c == name) for e, c in known):
        def reset():
            with core.change(f"Usual emulator: {core.nice(game.name)}") as this:
                this.conf({f"{p}.{k}": None for p in (core.game_prefix(system, game.name), system) for k in ("emulator", "core") if f"{p}.{k}" in core.conf_all()})
            return "It uses Batocera's usual emulator now"
        say(True, "Its emulator isn't in this Batocera", f"It's set to {emulator}{f', {name}' if name else ''}. Choose this to use the usual one.", reset)
    progress("Checking the BIOS files...")
    files = bios(system, emulator, name)
    short = lambda some: f"{', '.join(some[:4])}{'...' if len(some) > 4 else ''}"
    needed, gone, alone = files["needed"], files["gone"], files["alone"]
    if found := misnamed([] if alone and alone[2] else files["missing"], files["known"]):
        say(bool(alone), "A BIOS file has the wrong name" if len(found) == 1 else "Some BIOS files have the wrong name",
            f"{found[0][0].name} is really {found[0][1].removeprefix('bios/')}. Choose this to add a copy with the right name.", rename_bios(found))
        needed, gone = ([f for f in some if f not in {to for _, to in found}] for some in (needed, gone))
    if alone and not alone[2] and not found:
        say(True, "It needs a BIOS that isn't there", f"{alone[0]} doesn't start without {alone[1]}. It has to come from your own console.")
    if needed:
        say(False, "Its emulator asks for a BIOS that isn't there", f"{short(needed)}{'. Which one can depend on where the game was sold' if len(needed) > 1 else ''}.")
    if gone:
        say(False, f"{len(gone)} BIOS file{'s aren' if len(gone) > 1 else ' isn'}'t there", f"Not every game needs them all: {short(gone)}")
    if files["wrong"]:
        say(False, "A BIOS file is another version", f"Batocera doesn't know this one: {short(files['wrong'])}")
    if shutil.disk_usage(core.USERDATA).free < 300_000_000:
        say(True, "The drive is full", "Emulators can't start or save without some free space.")
    for name, line in laserdisc.problems(system, game) if system in ("daphne", "singe") else ():
        say(True, name, line)
    if system in arcade.SYSTEMS and game.is_file() and game.suffix.lower() in arcade.ENDS and not any(o["bad"] for o in out):
        progress("Comparing with the emulators' lists...")
        found = arcade.judge(arcade.Lists(), system, game)
        if found and found["bad"] is not None:
            say(found["bad"], found["name"], found["line"], found["fix"])
        sure = found is not None
    else:
        sure = False
    if system in ARCADE and not out and not sure:
        say(False, "Arcade games must match the emulator", "The same game exists in many versions. Try another emulator in the game's advanced options.")
    last = last_start()
    if last and (last["system"], last["game"]) == (system, game):
        went = last["trouble"]
        if went:
            out.insert(0, {"bad": False, "name": went[0], "line": went[1], "fix": None, "tag": "LAST TIME"})
        if not (went and went[2]) and (line := complaint(last["errors"], game, last["ended"])):
            say(False, "What the emulator said last time", line)
    return sorted(out, key=lambda o: not o["bad"])


def whole_disc(game):
    """chdman reads every byte. This takes minutes."""
    done = subprocess.run(["chdman", "verify", "-i", str(game)], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
    core.log(f"chdman verify {game}: {done.returncode} {(done.stdout + done.stderr)[-300:]}")
    if done.returncode:
        raise core.Problem("The disc is damaged. Copy or download it again.")
    return "The whole disc is fine"
