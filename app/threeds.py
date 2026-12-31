# SPDX-License-Identifier: GPL-2.0-or-later
"""3DS updates and DLC: .cia files wait in updates_dlc/3ds-content, and Azahar's own installer puts them in."""
import os
import subprocess
from pathlib import Path

import core
import gameid

CONTENT = core.CONTENT / "3ds-content"
KINDS = {0x0004000E: "update", 0x0004008C: "dlc"}
INSTALLED = core.SAVES / "3ds/azahar-emu/sdmc/Nintendo 3DS" / ("0" * 32) / ("0" * 32) / "title"
AZAHAR = Path(os.environ.get("OMK_BIN", "/usr/bin")) / "azahar"


def read_tmd(data):
    """(title ID, version) out of a title's list of contents."""
    skip = {0x10000: 0x240, 0x10001: 0x140, 0x10002: 0x80, 0x10003: 0x240, 0x10004: 0x140, 0x10005: 0x80}.get(int.from_bytes(data[:4], "big"))
    if not skip or len(data) < skip + 0x9E:
        return None
    return int.from_bytes(data[skip + 0x4C:skip + 0x54], "big"), int.from_bytes(data[skip + 0x9C:skip + 0x9E], "big")


def read_cia(path):
    with Path(path).open("rb") as f:
        head = f.read(0x20)
        size, chain, ticket = (int.from_bytes(head[a:a + 4], "little") for a in (0, 8, 12))
        if size != 0x2020:
            return None
        at = 0
        for part in (size, chain, ticket):
            at += -(-part // 64) * 64
        f.seek(at)
        return read_tmd(f.read(0x400))


def home(number):
    return INSTALLED / f"{number >> 32:08x}" / f"{number & 0xFFFFFFFF:08x}"


def installed(number):
    """The version that's in Azahar now, or None."""
    for file in sorted((home(number) / "content").glob("*.tmd"), reverse=True):
        if found := read_tmd(file.read_bytes()):
            return found[1]
    return None


def scan():
    """[{"path", "id", "kind", "version", "label", "state"}], state being new, in or older."""
    out, names = [], None
    for file in sorted(core.everything(CONTENT)) if CONTENT.is_dir() else ():
        if file.suffix.lower() != ".cia" or not file.is_file() or "textures" in file.relative_to(CONTENT).parts[:1]:
            continue
        found = None
        try:
            found = read_cia(file)
        except OSError as e:
            core.log(f"{file}: {e!r}")
        kind = found and KINDS.get(found[0] >> 32)
        if not kind:
            out.append({"path": str(file), "id": None, "kind": "update", "version": 0, "label": core.nice(file.name), "state": "bad"})
            continue
        if names is None:
            names = {g["id"][8:]: g["name"] for g in gameid.library("3ds")}
        now = installed(found[0])
        state = "new" if now is None or now < found[1] else "in" if now == found[1] else "older"
        out.append({"path": str(file), "id": found[0], "kind": kind, "version": found[1], "state": state,
                    "label": names.get(f"{found[0] & 0xFFFFFFFF:08X}") or core.nice(file.name)})
    return out


def available():
    return AZAHAR.exists()


def install(items, progress=lambda text: None):
    core.check_idle()
    items = sorted((i for i in items if i["state"] == "new"), key=lambda i: i["version"])
    data = core.SAVES / "3ds"
    env = os.environ | {"XDG_CONFIG_HOME": str(core.CONFIGS), "XDG_DATA_HOME": str(data), "XDG_CACHE_HOME": str(core.USERDATA / "system/cache")}
    done, failed = 0, []
    with core.change(f"3DS: {items[0]['label']}" if len(items) == 1 else f"3DS: {len(items)} updates and DLC") as this:
        for i in items:
            progress(f"{i['label']}...")
            place = home(i["id"])
            if place.exists():
                this.keep(place)
            this.tree(place)
            run = subprocess.run([str(AZAHAR), "-i", i["path"]], env=env, stdin=subprocess.DEVNULL, capture_output=True)
            text = (run.stdout + run.stderr).decode(errors="replace").strip()
            if run.returncode or installed(i["id"]) is None:
                core.log(f"azahar -i {i['path']}: {run.returncode} {text[-600:]}")
                failed.append((i, "encrypted" in text.lower()))
                core.undo_steps(this, 2 if this.steps[-2:-1] and this.steps[-2].get("src") == str(place) else 1)
            else:
                done += 1
        if not done:
            raise core.Problem("Azahar can't install this one because it's encrypted. It needs a decrypted copy." if failed[0][1] else
                               "Azahar couldn't install it. The file may be damaged or unfinished.")
    return f"{done} installed" + (f", {len(failed)} refused by Azahar" if failed else "")
