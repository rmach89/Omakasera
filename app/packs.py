# SPDX-License-Identifier: GPL-2.0-or-later
"""Texture packs from the pages of the people who made them. Omakasera has no packs of its own and hosts none: it knows where
the maker publishes one, asks that page for the newest version, and fetches it when the player says so."""
import contextlib
import hashlib
import json
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

import core
import gameid
import textures

API, SITE = "https://api.github.com/repos/", "https://github.com/"
PNG = r"-gliden64-png(-hd)?\.zip(\.\d{3})?"                    # the kind Batocera's N64 emulators load, in the size meant for HD
# (the pack, who made it, system, the name inside the game, the maker's page, which of its files)
MADE = (("SM64 Reloaded", "GhostlyDark", "n64", "SUPER MARIO 64", "GhostlyDark/SM64-Reloaded", PNG),
        ("OoT Reloaded", "GhostlyDark", "n64", "THE LEGEND OF ZELDA", "GhostlyDark/OoT-Reloaded", PNG),
        ("MM Reloaded", "GhostlyDark", "n64", "ZELDA MAJORA'S MASK", "GhostlyDark/MM-Reloaded", PNG),
        ("MK64 Reloaded", "GhostlyDark", "n64", "MARIOKART64", "GhostlyDark/MK64-Reloaded", PNG),
        ("SSB Reloaded", "GhostlyDark", "n64", "SMASH BROTHERS", "GhostlyDark/SSB-Reloaded", PNG))
BIG = 1_000_000_000


def offers():
    """The packs for games that are here: [{"pack", "maker", "system", "id", "page", "files", "game", "have"}]"""
    out, games = [], {}
    for pack, maker, system, game, page, files in MADE:
        if system not in core.systems():
            continue
        if system not in games:
            games[system] = textures.LIBRARY.setdefault(system, []) or gameid.library(system)
            textures.LIBRARY[system] = games[system]
        if own := next((g for g in games[system] if g["id"] == game), None):
            have = textures.has(system, game) or textures.has(system, game, True)
            out.append({"pack": pack, "maker": maker, "system": system, "id": game, "page": page, "files": files, "game": own["name"], "have": have})
    return out


def ask(address, start=0):
    headers = {"User-Agent": core.SLUG} | ({"Range": f"bytes={start}-"} if start else {})
    return urllib.request.urlopen(urllib.request.Request(address, headers=headers), timeout=30)


def newest(offer):
    """The newest version on the maker's page: {"version", "size", "parts": [(address, size, SHA-256 or None)]}"""
    try:
        with ask(f"{API}{offer['page']}/releases/latest") as reply:
            release = json.loads(reply.read(4_000_000))
        parts = sorted((a["name"], a["browser_download_url"], int(a["size"]), a.get("digest") or "") for a in release["assets"]
                       if re.search(offer["files"] + "$", a["name"]))
        version = str(release["tag_name"])
    except urllib.error.HTTPError as e:
        core.log(f"packs: {offer['page']}: {e!r}")
        raise core.Problem("GitHub doesn't answer more questions for now. Try again in an hour." if e.code in (403, 429)
                           else f"The page of {offer['pack']} isn't there any more. Look for it at {SITE}{offer['page']}.") from None
    except (OSError, ValueError, KeyError, TypeError) as e:
        core.log(f"packs: {offer['page']}: {e!r}")
        raise core.Problem("The maker's page couldn't be reached. Check that this computer is online.") from None
    whole = [p for p in parts if p[0].endswith(".zip")]
    parts = whole[:1] or parts
    if not parts or not whole and [p[0][-3:] for p in parts] != [f"{n:03d}" for n in range(1, len(parts) + 1)] \
            or any(not p[1].startswith(f"{SITE}{offer['page']}/releases/download/") for p in parts):
        raise core.Problem(f"The newest version has no file that Batocera can use. Look at {SITE}{offer['page']}.")
    return {"version": version, "size": sum(p[2] for p in parts), "parts": [(p[1], p[2], p[3].removeprefix("sha256:") if p[3].startswith("sha256:") else None) for p in parts]}


def fetch(found, target, say, stop):
    """Download into target. A big pack comes in parts, which simply follow each other. A lost connection goes on where it was."""
    done, total = 0, found["size"]
    with target.open("wb") as out:
        for address, size, digest in found["parts"]:
            sum_, got, tries = hashlib.sha256(), 0, 0
            while got < size:
                try:
                    with ask(address, got) as reply:
                        if got and reply.status != 206:
                            raise core.Problem("The download broke off. Try again.")
                        while piece := reply.read(min(1 << 20, size - got)):
                            if stop.is_set():
                                raise core.Problem("Stopped. Nothing was changed.")
                            out.write(piece)
                            sum_.update(piece)
                            got, tries = got + len(piece), 0
                            say(f"Downloading... {(done + got) * 100 // total}%")
                    if got < size:
                        raise ConnectionError("ended early")
                except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
                    tries += 1
                    core.log(f"packs: {address} at {got}: {e!r}")
                    if tries > 5 or isinstance(e, urllib.error.HTTPError) and e.code in (403, 404, 410):
                        raise core.Problem("The download didn't finish. Check the internet connection, then try again.") from None
                    if stop.wait(min(20, 2 ** tries)):
                        raise core.Problem("Stopped. Nothing was changed.") from None
            if digest and sum_.hexdigest() != digest:
                raise core.Problem("The download is damaged, so it wasn't used. Try again.")
            done += got


def bring(offer, found, say, stop):
    """Download a pack, then add it like one the player copied in."""
    core.check_idle()
    folder = core.content_folder(offer["system"], "textures")
    folder.mkdir(parents=True, exist_ok=True)
    need = found["size"] * 2 + 1_000_000_000                   # the zip, what's in it, and some air
    if shutil.disk_usage(folder).free < need:
        raise core.Problem(f"There isn't enough room. This needs {core.size_text(need)} free while it works.")
    for old in folder.glob(".download-*"):                     # what a power cut left behind
        old.unlink(missing_ok=True)
    part = folder / f".download-{int(time.time())}.zip"
    try:
        fetch(found, part, say, stop)
        say("Looking inside...")
        inside = textures.look(offer["system"], part, [offer["id"]])
        if not inside or offer["id"] not in inside["games"]:
            raise core.Problem("The pack isn't put together the way Omakasera knows, so nothing was changed.")
        pack = inside | {"system": offer["system"], "path": str(part), "titles": {offer["id"]: offer["game"]}}
        return textures.add(pack, {offer["id"]: inside["games"][offer["id"]]}, lambda n: say(f"Unpacking... {n}%"))
    finally:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
        with contextlib.suppress(core.Problem, OSError):       # it's a file name nobody will see again
            forget(part)


def forget(part):
    for key in [k for k in textures.remembered() if k.startswith(f"{Path(part).name}|")]:
        textures.remember(key, None)
