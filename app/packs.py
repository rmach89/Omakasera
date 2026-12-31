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
import zipfile
from pathlib import Path

import core
import gameid
import textures

API, SITE = "https://api.github.com/repos/", "https://github.com/"
PNG = r"-gliden64-png(-hd)?\.zip(\.\d{3})?"                    # the kind Batocera's N64 emulators load, in the size meant for HD
# (the pack, who made it, system, what it's for, the maker's page, which of its files). What it's for is the name inside an N64
# game, the first three letters of a GameCube or Wii ID, for every region, or the SHA-1 of a NES game.
MADE = (("SM64 Reloaded", "GhostlyDark", "n64", "SUPER MARIO 64", "GhostlyDark/SM64-Reloaded", PNG),
        ("OoT Reloaded", "GhostlyDark", "n64", "THE LEGEND OF ZELDA", "GhostlyDark/OoT-Reloaded", PNG),
        ("MM Reloaded", "GhostlyDark", "n64", "ZELDA MAJORA'S MASK", "GhostlyDark/MM-Reloaded", PNG),
        ("MK64 Reloaded", "GhostlyDark", "n64", "MARIOKART64", "GhostlyDark/MK64-Reloaded", PNG),
        ("SSB Reloaded", "GhostlyDark", "n64", "SMASH BROTHERS", "GhostlyDark/SSB-Reloaded", PNG),
        ("BK Reloaded", "GhostlyDark", "n64", "Banjo-Kazooie", "GhostlyDark/BK-Reloaded", PNG),
        ("BT Reloaded", "GhostlyDark", "n64", "BANJO TOOIE", "GhostlyDark/BT-Reloaded", PNG),
        ("RE2 Reloaded", "GhostlyDark", "n64", "Resident Evil II", "GhostlyDark/RE2-Reloaded", r"-png-hd\.zip(\.\d{3})?"),
        ("Super Mario Sunshine UHD", "qashto and razius", "gamecube", "GMS", "qashto/Super_Mario_Sunshine_UHD_Texture_Pack", r"^GMS\.7z"),
        ("Kirby Air Ride UHD", "qashto", "gamecube", "GKY", "qashto/Kirby_Air_Ride_UHD_Texture_Pack", r"^GKY\.7z"),
        ("MKWii Reloaded", "GhostlyDark", "wii", "RMC", "GhostlyDark/MKWii-Reloaded", r"-dds\.7z"),
        ("Contra 80s", "Tastic", "nes", "c9ea66bb7cb30ad5343f1721b1d4d3219859319b", "TasticHacks/Contra80s", r"^Contra80s\.zip"))
BIG = 1_000_000_000
DOLPHIN = ("gamecube", "wii")


def wanted(system, what, games):
    """(the game here that a pack is for, the ID its textures go under), or (None, None)"""
    for g in games:
        if system == "nes":
            with contextlib.suppress(OSError, EOFError, zipfile.BadZipFile, zipfile.zlib.error, NotImplementedError, RuntimeError):
                if what in gameid.nes_hashes(g["path"]):
                    return g, g["id"]
        elif g["id"] == what:
            return g, what
        elif len(what) == 3 and system in DOLPHIN and g["id"].startswith(what):
            # Dolphin doesn't look at a folder for every region when there's one with the whole ID
            return g, g["id"] if textures.has(system, g["id"]) or textures.has(system, g["id"], True) else what
    return None, None


def offers():
    """The packs for games that are here: [{"pack", "maker", "system", "id", "page", "files", "game", "have"}]"""
    out, games = [], {}
    for pack, maker, system, what, page, files in MADE:
        if system not in core.systems():
            continue
        if system not in games:
            games[system] = textures.LIBRARY.setdefault(system, []) or gameid.library(system)
            textures.LIBRARY[system] = games[system]
        own, game = wanted(system, what, games[system])
        if own:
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
    whole = [p for p in parts if not re.search(r"\.\d{3}$", p[0])]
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
    ending = ".7z" if found["parts"][0][0].endswith(".7z") else ".zip"
    need = found["size"] * (7 if ending == ".7z" else 2) + 1_000_000_000    # the archive, what's in it, and some air
    if shutil.disk_usage(folder).free < need:
        raise core.Problem(f"There isn't enough room. This needs {core.size_text(need)} free while it works.")
    for old in folder.glob(".download-*"):                     # what a power cut left behind
        old.unlink(missing_ok=True)
    part = folder / f".download-{int(time.time())}{ending}"
    try:
        fetch(found, part, say, stop)
        say("Looking inside...")
        inside = textures.look(offer["system"], part, [offer["id"]])
        # these packs are for one game, so where the textures start says more than what the maker called the folders
        where = inside and (inside["games"].get(offer["id"]) if offer["system"] == "n64" else inside["root"])
        if where is None:
            raise core.Problem("The pack isn't put together the way Omakasera knows, so nothing was changed.")
        pack = inside | {"system": offer["system"], "path": str(part), "titles": {offer["id"]: offer["game"]}}
        say("Unpacking...")
        return textures.add(pack, {offer["id"]: where}, lambda n: say(f"Unpacking... {n}%"))
    finally:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
        with contextlib.suppress(core.Problem, OSError):       # it's a file name nobody will see again
            forget(part)


def forget(part):
    for key in [k for k in textures.remembered() if k.startswith(f"{Path(part).name}|")]:
        textures.remember(key, None)
