# SPDX-License-Identifier: GPL-2.0-or-later
"""The video Batocera plays when it starts. Batocera does that itself: it picks a random .mp4 from /userdata/splash. Omakasera shows
which ones there are to get, plays one before the player decides, and puts it there. None come with the app: the list and the videos
come from the same relay as the reports, which reads them from github.com/rmach89/batosplash."""
import contextlib
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import core
import report

FOLDER, PREVIEW = core.USERDATA / "splash", core.DATA / "preview"
SCRIPT = Path(os.environ.get("OMK_SPLASH_SCRIPT", "/etc/init.d/S28splash"))
BOOT = Path(os.environ.get("OMK_BOOT_CONF", "/boot/batocera-boot.conf"))
SAID = core.DATA / "mpv.log"                                   # what the player had to say, for when it doesn't work
BIGGEST = 200_000_000
SHORT = {"DBZ", "EDM", "GPU", "UFO", "DC", "TV"}               # words that stay in capitals
OFFLINE = "The splash videos can't be reached right now. Check that this computer is online, or try again later."


def available():
    """Some small boards only show a picture at the start."""
    try:
        return "mp4" in SCRIPT.read_text(errors="replace")
    except OSError:
        return True


def trouble():
    """Why Batocera wouldn't play any of them, or None."""
    if FOLDER.is_symlink():
        return "The splash folder is a link, and Batocera doesn't look through that one"
    with contextlib.suppress(OSError):
        if not re.search(r"^ *splash\.screen\.enabled *= *1 *$", BOOT.read_text(errors="replace"), re.M):
            return "They're off. Set splash.screen.enabled=1 in /boot/batocera-boot.conf"
    return None


def title(name):
    """(what to call it, who made it, or "")"""
    text = re.sub(r"(\.?mp4)+$", "", name, flags=re.I).strip(" -")
    if own := re.fullmatch(r"splash (\d.*)", text):
        return f"Batocera {own[1]}'s own" if own[1][-1].isdigit() else f"Batocera {own[1]}", ""
    text, by = re.subn(r"\s*by\s*Snakervill\s*$", "", text, flags=re.I)
    text = re.sub(r"^batocera\s+(- )?", "", text, flags=re.I).replace("_S", "s")
    words = [w.capitalize() if w.isalpha() and w.isupper() and w not in SHORT else w for w in text.split()]
    text = " ".join(words)
    return (text[:1].upper() + text[1:] or name), "Snakervill" if by else ""


def order(name):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", title(name)[0].lower())]


def scan():
    """The ones Batocera chooses from. It doesn't follow links, so those don't count."""
    try:
        found = [p for p in FOLDER.iterdir() if p.suffix.lower() == ".mp4" and p.is_file() and not p.is_symlink()]
    except OSError:
        return []
    return [{"name": p.name, "path": p, "size": p.stat().st_size} for p in sorted(found, key=lambda p: order(p.name))]


def ask(what):
    return urllib.request.urlopen(urllib.request.Request(f"{report.RELAY}omakasera/splash/{what}", headers={
        "User-Agent": core.SLUG, "X-Omakasera": "artwork-1"}), timeout=30)


def offers():
    """What there is to get: [{"name", "size", "sha"}]. The same video under two names is listed once."""
    try:
        with ask("list") as reply:
            listed = json.loads(reply.read(2_000_000))["items"]
        found = {}
        for v in sorted(listed, key=lambda v: len(v["path"]), reverse=True):
            if re.fullmatch(r"[^/\\.\0][^/\\\0]*\.mp4", v["path"], re.I) and 0 < int(v["size"]) <= BIGGEST and re.fullmatch(r"[0-9a-f]{40}", v["sha"]):
                found.setdefault(v["sha"], {"name": v["path"], "size": int(v["size"]), "sha": v["sha"]})
    except (OSError, ValueError, KeyError, TypeError) as e:
        core.log(f"splash: {e!r}")
        raise core.Problem(OFFLINE) from None
    return sorted(found.values(), key=lambda v: order(v["name"]))


def tidy():
    shutil.rmtree(PREVIEW, ignore_errors=True)


def get(offer, say, stop):
    """Download one to look at. Only one is kept, until the app closes, so choosing it afterwards doesn't download it again."""
    target = PREVIEW / offer["name"]
    if target.is_file():
        return target
    tidy()
    PREVIEW.mkdir(parents=True)
    part, got = PREVIEW / ".part", 0
    sum_ = hashlib.sha1(b"blob %d\0" % offer["size"], usedforsecurity=False)    # how GitHub names a file by what's in it
    try:
        with ask("file/" + urllib.parse.quote(offer["name"], safe="")) as reply, part.open("wb") as out:
            while piece := reply.read(1 << 18):
                if stop.is_set():
                    raise core.Problem("Stopped. Nothing was changed.")
                got += len(piece)
                if got > offer["size"]:
                    break
                out.write(piece)
                sum_.update(piece)
                say(f"Getting the video... {got * 100 // offer['size']}%")
    except urllib.error.URLError as e:
        core.log(f"splash: {offer['name']}: {e!r}")
        raise core.Problem(OFFLINE) from None
    except (ConnectionError, TimeoutError, core.http.client.HTTPException) as e:
        core.log(f"splash: {offer['name']} at {got}: {e!r}")
        raise core.Problem("The download didn't finish. Try again.") from None
    if sum_.hexdigest() != offer["sha"]:
        raise core.Problem("The download is damaged, so it wasn't used. Try again.")
    part.rename(target)
    return target


def add(offer, say, stop):
    if FOLDER.is_symlink():
        raise core.Problem(trouble() + ".")
    target = FOLDER / offer["name"]
    if target.exists():
        raise core.Problem("You already have that one.")
    video = get(offer, say, stop)
    with core.change(f"Splash video: {title(offer['name'])[0]}") as c:
        c.tree(target)
        FOLDER.mkdir(parents=True, exist_ok=True)
        shutil.move(video, target)
    name = title(offer["name"])[0]
    return f"{name} is in. Batocera picks one of your {len(scan())} at random" if len(scan()) > 1 else f"{name} plays when Batocera starts"


def remove(video):
    with core.change(f"Splash video out: {title(video['name'])[0]}") as c:
        c.keep(video["path"])
    return "It's out. Undo brings it back"


def seconds(path):
    """How long a video is, from the header every .mp4 has, or None."""
    with contextlib.suppress(OSError, struct.error, ZeroDivisionError), open(path, "rb") as f:
        end, at = os.path.getsize(path), 0
        while at < end:
            f.seek(at)
            size, kind = struct.unpack(">I4s", f.read(8))
            if size == 1:
                size = struct.unpack(">Q", f.read(8))[0]
            if kind == b"moov":
                head = f.read(8 + 32)                          # mvhd always comes first in it
                if head[4:8] != b"mvhd":
                    return None
                scale, length = struct.unpack(">IQ", head[28:40]) if head[8] else struct.unpack(">II", head[20:28])
                return round(length / scale)
            if size < 8:
                return None
            at += size
    return None


def play(path):
    """Show it on the whole screen with mpv, which Batocera itself plays it with. Any of the usual keys closes it."""
    # only options every mpv has: Batocera's is built without Lua, and one that goes with that, like --no-osc, keeps it from opening
    keys = core.DATA / "mpv-keys.conf"
    core.write_atomic(keys, b"".join(b"%s quit\n" % k for k in (b"ESC", b"ENTER", b"KP_ENTER", b"SPACE", b"BS", b"MBTN_LEFT")))
    try:
        with SAID.open("wb") as said:
            return subprocess.Popen([os.environ.get("OMK_MPV", "mpv"), "--no-config", "--msg-level=all=error", "--fullscreen", "--ontop", "--hwdec=auto-safe",
                                     f"--input-conf={keys}", str(path)], stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT)
    except OSError as e:
        core.log(f"mpv: {e!r}")
        raise core.Problem("The video player that comes with Batocera didn't open.") from None


def said():
    try:
        return SAID.read_text(errors="replace").strip()[-600:]
    except OSError:
        return ""
