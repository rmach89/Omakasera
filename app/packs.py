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
BANANA_API, BANANA = "https://gamebanana.com/apiv11/", "https://gamebanana.com/"
PNG = r"-gliden64-png(-hd)?\.zip(\.\d{3})?"                    # the kind Batocera's N64 emulators load, in the size meant for HD
MESK, TITAN = r"\.HD\.DDS\.BC3\.Normal\.rar", "YanSGod/AoT-3DS-HD-Textures"
# (the pack, who made it, system, what it's for, the maker's page, which of its files). What it's for is the name inside an N64
# game, a game's ID (or several, when the maker says it works in more regions), the first three letters of a GameCube or Wii ID, for
# every region, or the SHA-1 of a NES game. A page is one on GitHub, or the number of one on GameBanana.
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
        ("Contra 80s", "Tastic", "nes", "c9ea66bb7cb30ad5343f1721b1d4d3219859319b", "TasticHacks/Contra80s", r"^Contra80s\.zip"),
        ("GoldenEye 007 HD", "intermissionfb", "n64", "GOLDENEYE", "GhostlyDark/GoldenEye-007-HD", PNG),
        ("Lylat Reloaded", "MaddiAddi and team", "n64", "STARFOX64", 9614, r"^lylat_reloaded\w*\.(rar|zip)"),
        ("Shadow the Hedgehog HD", "CYB3RTR0N", "gamecube", "GUP", 166202, r"^shadow_the_hedgehog_hd\w*\.zip"),
        ("Sonic Heroes AI HD", "ChaotixSoda", "gamecube", "G9S", 615525, r"^sonic_heroes_ai_hd_textures\w*\.7z"),
        ("Super Paper Mario HD", "Sup3rBosseur", "wii", "R8PP01", 538043, r"^r8pp01_razius_ai\w*\.rar"),
        ("Sonic Unleashed HD Overhaul", "GabiShy", "wii", "RSVE8P", 361737, r"^hd_overhaul\w*\.7z"),
        ("Faithful UHD Fortune Street", "ItsPancho8", "wii", "ST7", 691121, r"^faithful_uhd_fortune_street\w*\.zip"),
        ("Bloody Roar 4 HD", "MESKH4H4", "ps2", "SLUS-20795", "MESKH4H4/Bloody-Roar-4", MESK),
        ("InuYasha: Feudal Combat HD", "MESKH4H4", "ps2", "SLUS-21193", "MESKH4H4/InuYasha-Feudal-Combat", MESK),
        ("Galactic Wrestling HD", "MESKH4H4", "ps2", "SLUS-20822", "MESKH4H4/Galactic-Wrestling-Featuring-Ultimate-Muscle", MESK),
        ("Ben 10: Alien Force HD", "Atreus171", "ps2", "SLUS-21815", "Atreus171/Ben10-Alien-Force-PS2-HD-Textures", r"^Ben10-Alien-Force-PS2-HD-Textures-v[\d.]+\.zip"),
        ("Shinobi HD Texture Pack 1", "TheRealAfsan", "ps2", "SLUS-20459", "TheRealAfsan/Shinobi-PS2-HD-Texture-Pack-1", r"^Shinobi-HD-Texture-Pack-v[\d.]+\.zip"),
        ("Haunting Ground HD Remaster", "Soul Tear", "ps2", "SLUS-21075", 707252, r"^slus-21075\w*\.7z"),
        ("Creature from the Krusty Krab HD", "Peso-Imogen", "ps2", "SLUS-21391", 404286, r"^spongebob_-_creature_from_the_krusty_krab\w*\.zip"),
        ("GTA Vice City Stories HD", "Kayako", "ps2", "SLUS-21590", 599727, r"^slus-21590\w*\.zip"),
        ("Persona 2: Innocent Sin HD UI", "Karasu, ryuubu and others", "psp", "ULUS10584", 308752, r"^ulus10584\w*\.zip"),
        ("Persona 2: Eternal Punishment HD", "Rarno", "psp", "ULJM06081", 355619, r"^uljm06081\w*\.rar"),
        ("Ben 10: Cosmic Destruction HD", "SHANTHU2007K", "psp", "ULES01471", 734443, r"^ben_10_ultimate_alien_cosmic_destruction\w*\.zip"),
        ("SmackDown! vs. Raw 2006 HD", "SHANTHU2007K", "psp", "ULUS10050", 739002, r"^wwe_smackdown_vs_raw_2006\w*\.zip"),
        ("ACNL 4K TrueShade", "ThisStombi", "3ds", ("0004000000086300", "0004000000086400"), 494239, r"^acnl_4k_texture_pack\w*\.zip"),
        ("Kirby Triple Deluxe in HD", "ShadowThenHedHog", "3ds", "000400000010BF00", 626409, r"^kirby_td_in_hd\w*\.zip"),
        ("Paper Jam 4x", "zillaHD", "3ds", "0004000000132700", 679668, r"^0004000000132700\w*\.7z"),
        ("PLvPW HD, menus only", "Eldritchdraaks", "3ds", "0004000000100700", 601858, r"^plvpw_hd_texture_pack_ui_only\w*\.zip"),
        ("Shin Megami Tensei IV HD", "AspenVesper", "3ds", "00040000000E5C00", 651730, r"^smt_iv_hd\w*\.zip"),
        ("Radiant Historia HD", "Serbagz", "3ds", "00040000001C8F00", 373806, r"^radiant_historia_hd_texture_pack\w*\.rar"),
        ("Etrian Odyssey Nexus HD Portraits", "rikimtasu", "3ds", ("00040000001D4E00", "00040000001D5200"), 40630, r"^hd_portaitsver\w*\.7z"),
        ("Sonic Generations HD", "pancharubin", "3ds", "0004000000062300", 619599, r"^sonic_generations_hd_textures\w*\.zip"),
        ("Yo-kai Watch 2 Upscaled HD", "UH06", "3ds", "00040000001B2700", 420384, r"^psychicspecters\w*\.7z"),
        ("5X Redrawn UI", "blivveries", "3ds", ("0004000000055D00", "0004000000055E00"), 578206, r"^pokemon_xy_5x_gui\w*\.zip"),
        ("Dragon Quest VIII HD, menus only", "Magic Banana", "3ds", ("000400000018F100", "000400000018F200"), 489556, r"^dq8-4xhd_ui-only\w*\.zip"),
        ("SoniPro HD", "CyberTokyo", "3ds", "00040000000FA600", 712346, r"^sonipro\w*\.zip"),
        ("Attack on Titan HD", "YanSGod", "3ds", "00040000000DF800", TITAN, r"-HD-00040000000DF800\.zip"),
        ("Attack on Titan CHAIN HD", "YanSGod", "3ds", "0004000000134500", TITAN, r"-HD-0004000000134500\.zip"),
        ("Attack on Titan 2 HD", "YanSGod", "3ds", "00040000001AA200", TITAN, r"-HD-00040000001AA200\.zip"))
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
        for own, game in (wanted(system, one, games[system]) for one in ([what] if isinstance(what, str) else what)):
            if not own:
                continue
            have = textures.has(system, game) or textures.has(system, game, True)
            out.append({"pack": pack, "maker": maker, "system": system, "id": game, "page": page, "files": files, "game": own["name"], "have": have})
    return out


def link(page):
    """Where a pack comes from, for the player to read."""
    return f"{BANANA}mods/{page}" if isinstance(page, int) else SITE + page


def on_github(page):
    with ask(f"{API}{page}/releases/latest") as reply:
        release = json.loads(reply.read(4_000_000))
    return str(release["tag_name"]), sorted((a["name"], a["browser_download_url"], int(a["size"]), (a.get("digest") or "").removeprefix("sha256:"))
                                            for a in release["assets"]), f"{SITE}{page}/releases/download/"


def on_gamebanana(page, files):
    """The same for GameBanana, where a page keeps its older files: only the newest one that fits counts."""
    with ask(f"{BANANA_API}Mod/{page}/DownloadPage") as reply:
        listed = json.loads(reply.read(4_000_000))["_aFiles"]
    fits = sorted((f for f in listed if re.search(files + "$", f["_sFile"])), key=lambda f: int(f["_tsDateAdded"]))[-1:]
    when = time.strftime("%Y-%m-%d", time.gmtime(int(fits[0]["_tsDateAdded"]))) if fits else ""
    return when, [(f["_sFile"], f["_sDownloadUrl"], int(f["_nFilesize"]), f.get("_sMd5Checksum") or "") for f in fits], f"{BANANA}dl/"


def ask(address, start=0):
    headers = {"User-Agent": core.SLUG} | ({"Range": f"bytes={start}-"} if start else {})
    return urllib.request.urlopen(urllib.request.Request(address, headers=headers), timeout=30)


def newest(offer):
    """The newest version on the maker's page: {"version", "size", "parts": [(address, size, SHA-256 or MD5, or None)]}"""
    page, site = offer["page"], "GameBanana" if isinstance(offer["page"], int) else "GitHub"
    try:
        version, parts, home = on_gamebanana(page, offer["files"]) if site == "GameBanana" else on_github(page)
    except urllib.error.HTTPError as e:
        core.log(f"packs: {page}: {e!r}")
        raise core.Problem(f"{site} doesn't answer more questions for now. Try again in an hour." if e.code in (403, 429)
                           else f"The page of {offer['pack']} isn't there any more. Look for it at {link(page)}.") from None
    except (OSError, ValueError, KeyError, TypeError) as e:
        core.log(f"packs: {page}: {e!r}")
        raise core.Problem("The maker's page couldn't be reached. Check that this computer is online.") from None
    parts = [p for p in parts if re.search(offer["files"] + "$", p[0])]
    whole = [p for p in parts if not re.search(r"\.\d{3}$", p[0])]
    parts = whole[:1] or parts
    if not parts or not whole and [p[0][-3:] for p in parts] != [f"{n:03d}" for n in range(1, len(parts) + 1)] or any(not p[1].startswith(home) for p in parts):
        raise core.Problem(f"The newest version has no file that Batocera can use. Look at {link(page)}.")
    return {"version": version, "size": sum(p[2] for p in parts), "ending": re.search(r"\.\w+(?=\.\d{3}$|$)", parts[0][0])[0],
            "parts": [(p[1], p[2], p[3] if re.fullmatch(r"[0-9a-f]{32}|[0-9a-f]{64}", p[3]) else None) for p in parts]}


def fetch(found, target, say, stop):
    """Download into target. A big pack comes in parts, which simply follow each other. A lost connection goes on where it was."""
    done, total = 0, found["size"]
    with target.open("wb") as out:
        for address, size, digest in found["parts"]:
            sum_, got, tries = hashlib.md5(usedforsecurity=False) if digest and len(digest) == 32 else hashlib.sha256(), 0, 0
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
    ending = found["ending"]
    need = found["size"] * (2 if ending == ".zip" else 7) + 1_000_000_000    # the archive, what's in it, and some air
    if shutil.disk_usage(folder).free < need:
        raise core.Problem(f"There isn't enough room. This needs {core.size_text(need)} free while it works.")
    for old in folder.glob(".download-*"):                     # what a power cut left behind
        old.unlink(missing_ok=True)
    part = folder / f".download-{int(time.time())}{ending}"
    try:
        fetch(found, part, say, stop)
        say("Looking inside...")
        inside = textures.look(offer["system"], part, [offer["id"]])
        # these packs are for one game, so where the textures start says more than what the maker called the folders, unless there
        # are more textures next to the game's own folder: those are extras to choose from
        where, own = inside and inside["root"], inside and inside["games"].get(offer["id"])
        if offer["system"] == "n64" or own and not f"{where}/".startswith(f"{own}/"):
            where = own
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
