# SPDX-License-Identifier: GPL-2.0-or-later
"""The system software of the PS3 and PS Vita. The player supplies Sony's files. Omakasera only finds them, and has the emulators install them."""
import hashlib
import json
import re
import shutil

import core
import patches
import sony
import starters
import tools

BIOS, SEEN = core.USERDATA / "bios", core.DATA / "firmware.json"
VITA = core.SAVES / "psvita"
# the two Vita files, as in Batocera's own list: what each one leaves behind once it's installed
PARTS = {"psvita": ("PSVUPDAT.PUP", "f2c7b12fe85496ec88a0391b514d6e3b", "vs0/vsh"), "psvita-fonts": ("PSP2UPDAT.PUP", "59dcf059d3328fb67be7e51f8aa33418", "sa0/data/font")}
TITLES = {"ps3": "PS3 firmware", "psvita": "PS Vita firmware", "psvita-fonts": "PS Vita fonts"}


def found():
    """{"ps3", "psvita" or "psvita-fonts": file} from where people put them, whatever the file's name."""
    out, seen = {}, patches.load(SEEN)
    places = [(BIOS, 2), (core.ROMS / "ps3", 1), (core.ROMS / "psvita", 1), (core.CONTENT, 3)]
    for place, depth in places:
        for folder, files in core.walk(place, depth) if place.is_dir() else ():
            for f in files:
                if f.lower().endswith(".pup") and (kind := what(folder / f, seen)):
                    if kind == "ps3" and kind in out and (version(folder / f) or 0) <= (version(out[kind]) or 0):
                        continue
                    out[kind] = folder / f
    return out


def what(path, seen):
    with path.open("rb") as f:
        head = f.read(48)
    if head[:5] != b"SCEUF" or len(head) < 48:
        return None
    if 0 < int.from_bytes(head[24:32], "big") < 64:
        return "ps3"
    key = sony.key(path)
    if key not in seen:                                        # both Vita files look alike, so it's their checksum or name
        with path.open("rb") as f:
            sums = hashlib.file_digest(f, "md5").hexdigest()
        seen[key] = next((k for k, (_, md5, _) in PARTS.items() if md5 == sums), None) or ("psvita-fonts" if path.name.upper().startswith("PSP2") else "psvita")
        core.write_atomic(SEEN, json.dumps(seen).encode())
    return seen[key]


def version(path):
    """The version a PS3 file has inside. It's in the open part at the start."""
    with path.open("rb") as f:
        head = f.read(48)
        table = f.read(min(int.from_bytes(head[24:32], "big"), 64) * 32)
        for i in range(0, len(table) - 31, 32):
            if int.from_bytes(table[i:i + 8], "big") == 0x100:
                f.seek(int.from_bytes(table[i + 8:i + 16], "big"))
                m = re.match(rb"\d+\.\d+", f.read(32))
                return float(m[0]) if m else None
    return None


def installed():
    file = sony.RPCS3 / "dev_flash/vsh/etc/version.txt"
    m = re.search(r"^release:0*(\d+\.\d+?)0*:", file.read_text(errors="replace"), re.M) if file.is_file() else None
    return float(m[1]) if m else None


def there(kind):
    folder = VITA / PARTS[kind][2]
    return folder.is_dir() and any(folder.iterdir())


def scan():
    """[{"kind", "name", "line", "state": "new" (can be installed), "wait" (Batocera does it when a game starts), "gone"}]. What's in order isn't listed."""
    here, out, files = core.systems(), [], found()
    has = lambda s: s in here and here[s][0].is_dir() and any(not p.name.startswith("_") and p.suffix.lower() in here[s][1] for p in here[s][0].iterdir())
    headless = starters.TOOLBOX.joinpath("ps3.toolbox").is_file()   # Batocera 44 and newer install it without a window, and can download it
    if "ps3" in here:
        now, file = installed(), files.get("ps3")
        new = version(file) if file else None
        if file and (now is None or new and new > now) and (headless or now is None):
            placed = file == BIOS / "PS3UPDAT.PUP"
            text = f"Version {new:.2f}" if new else "Ready"
            if headless or not placed:
                out.append({"kind": "ps3", "name": TITLES["ps3"], "line": f"{text}. " + ("Ready to install" if headless else "It has to be in the bios folder"), "state": "new", "path": file})
            else:
                out.append({"kind": "ps3", "name": TITLES["ps3"], "line": f"{text}. It's installed when you start a PS3 game", "state": "wait", "path": file})
        elif not file and now is None and has("ps3") and not headless:
            out.append({"kind": "ps3", "name": TITLES["ps3"], "line": "Not installed, and PS3 games need it", "state": "gone", "path": None})
    if "psvita" in here:
        for kind in PARTS:
            if there(kind):
                continue
            if kind in files:
                out.append({"kind": kind, "name": TITLES[kind], "line": "Ready to install", "state": "new", "path": files[kind]})
            elif has("psvita"):
                out.append({"kind": kind, "name": TITLES[kind], "line": "Not installed, and PS Vita games need it", "state": "gone", "path": None})
    return out


HOW = {"ps3": "Download the system software from Sony's PS3 support page, on a computer. The file is called PS3UPDAT.PUP.",
       "psvita": "It's Sony's own file, called PSVUPDAT.PUP. Batocera's wiki page about PS Vita says where to get it.", "psvita-fonts": "It's Sony's own file, called PSP2UPDAT.PUP. Batocera's wiki page about PS Vita says where to get it."}


def install(items, say, stop):
    core.check_idle()
    said = [(ps3 if i["kind"] == "ps3" else vita)(i, say, stop) for i in items if i["state"] == "new"]
    return "|".join(said)


def ps3(one, say, stop):
    file, target = one["path"], BIOS / "PS3UPDAT.PUP"
    if file != target:
        with core.change("PS3 firmware file") as this:
            if target.exists():
                this.keep(target)
            this.move(file, target)
    if not starters.TOOLBOX.joinpath("ps3.toolbox").is_file():
        return "The PS3 firmware is where it belongs. The next PS3 game you start installs it first, which takes a few minutes. Then start the game again."
    if shutil.disk_usage(core.USERDATA).free < 1 << 30:
        raise core.Problem("There isn't enough room. This needs about 1 GB free.")
    say("Installing the PS3 firmware...")
    before = installed()
    # it can end with an error after a good install, so what counts is the version that's there now
    tools.run([sony.BIN / "rpcs3", "--headless", "--installfw", target], None, stop, {"XDG_CONFIG_HOME": str(core.CONFIGS), "XDG_CACHE_HOME": str(core.USERDATA / "system/cache")})
    now = installed()
    if now is None or now == before:
        raise core.Problem("Stopped." if stop.is_set() else "RPCS3 couldn't install it. The file may be damaged. Copy or download it again.")
    return f"PS3 firmware {now:.2f} is installed."


def vita(one, say, stop):
    program = sony.BIN / "vita3k/Vita3K"
    if not program.exists() or not sony.VITA_CONF.is_file():
        raise core.Problem("Start any PS Vita game once first, so Vita3K makes its settings. Then try again.")
    if shutil.disk_usage(core.USERDATA).free < 1 << 30:
        raise core.Problem("There isn't enough room. This needs about 1 GB free.")
    say(f"Installing the {one['name']}...")
    tools.run([program, "-c", sony.VITA_CONF, "--firmware", one["path"]], lambda n: say(f"Installing the {one['name']}... {n}%"), stop,
              {"XDG_CONFIG_HOME": str(core.CONFIGS), "XDG_DATA_HOME": str(core.SAVES), "XDG_CACHE_HOME": str(core.USERDATA / "system/cache")})
    if not there(one["kind"]):
        raise core.Problem("Stopped." if stop.is_set() else "Vita3K couldn't install it. The file may be damaged. Copy or download it again.")
    return f"The {one['name']} {'are' if one['kind'].endswith('fonts') else 'is'} installed."
