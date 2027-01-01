# SPDX-License-Identifier: GPL-2.0-or-later
"""The video Batocera plays when it starts. Batocera does that itself: it picks a random .mp4 from /userdata/splash. Omakasera shows
which ones there are to get, plays one before the player decides, and puts it there. None come with the app: the list and the videos
come from the same relay as the reports, which reads them from github.com/rmach89/batosplash."""
import contextlib
import functools
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import core
import report

FOLDER, PREVIEW = core.USERDATA / "splash", core.DATA / "preview"
SCRIPT = Path(os.environ.get("OMK_SPLASH_SCRIPT", "/etc/init.d/S28splash"))
BOOT = Path(os.environ.get("OMK_BOOT_CONF", "/boot/batocera-boot.conf"))
SAID = core.DATA / "mpv.log"                                   # what the player had to say, for when it doesn't work
CLOSED = 10                                                    # how the player ends when a key closed it, so that an end too early stands out
SPARE, PAUSE = 1 << 30, 3                                       # what stays free on the drive, and the seconds before trying again
BIGGEST = 200_000_000
SHORT = {"DBZ", "EDM", "GPU", "UFO", "DC", "TV"}               # words that stay in capitals
LOST = "The connection was lost before the whole video was in. Try again."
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
        said = re.findall(r"^ *splash\.screen\.enabled *= *([01]) *$", BOOT.read_text(errors="replace"), re.M)
        if "1" not in said if core.batocera() >= 41 else "0" in said:    # up to Batocera 40 they play unless it says 0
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
    return [{"name": p.name, "path": p, "size": p.stat().st_size, "when": p.stat().st_mtime_ns} for p in sorted(found, key=lambda p: order(p.name))]


def ask(what):
    return urllib.request.urlopen(urllib.request.Request(f"{report.RELAY}omakasera/splash/{what}", headers={
        "User-Agent": core.SLUG, "X-Omakasera": "artwork-1"}), timeout=30)


def offers():
    """What there is to get: [{"name", "size", "sha", "names"}]. The same video under two names is listed once, with both in names."""
    try:
        with ask("list") as reply:
            listed = json.loads(reply.read(2_000_000))["items"]
        found = {}
        for v in sorted(listed, key=lambda v: len(v["path"]), reverse=True):
            if re.fullmatch(r"[^/\\.\0][^/\\\0]*\.mp4", v["path"], re.I) and 0 < int(v["size"]) <= BIGGEST and re.fullmatch(r"[0-9a-f]{40}", v["sha"]):
                found.setdefault(v["sha"], {"name": v["path"], "size": int(v["size"]), "sha": v["sha"], "names": []})["names"].append(v["path"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        core.log(f"splash: {e!r}")
        raise core.Problem(OFFLINE) from None
    return sorted(found.values(), key=lambda v: order(v["name"]))


@functools.lru_cache(maxsize=1000)
def checksum(path, size, when):
    """The way GitHub names a file by what's in it. when: so that a changed file is read again."""
    sum_ = hashlib.sha1(b"blob %d\0" % size, usedforsecurity=False)
    with contextlib.suppress(OSError), path.open("rb") as f:
        while piece := f.read(1 << 20):
            sum_.update(piece)
    return sum_.hexdigest()


def here(offer, have):
    """The one in have, from scan(), that is this video, also under another name. Only files of just its size are read."""
    same = [v for v in have if v["size"] == offer["size"]]
    return next((v for v in have if v["name"] == offer["name"]), None) or next((v for v in same if v["name"] in offer["names"]), None) \
        or next((v for v in same if checksum(v["path"], v["size"], v["when"]) == offer["sha"]), None)


def tidy():
    shutil.rmtree(PREVIEW, ignore_errors=True)


def starts_right_away(head):
    """Whether a video can play while it's still coming in: its index (moov) is before its pictures (mdat). None: too early to say."""
    at = 0
    while at + 16 <= len(head):
        size, kind, long = struct.unpack(">I4sQ", head[at:at + 16])
        if kind in (b"moov", b"mdat"):
            return kind == b"moov"
        at += long if size == 1 else size
        if size != 1 and size < 8:
            return False
    return None


class Showing:
    """A video on the screen, and the download that feeds it when it plays while it comes in."""

    def __init__(self):
        self.player, self.path, self.trouble, self.closed, self.began = None, None, None, threading.Event(), time.time()

    def close(self):
        self.closed.set()                                      # the download ends with it
        if self.player:
            self.player.terminate()

    def cut_short(self):
        """Once the player ended by itself: whether that was before the whole video was in, or before all of it was shown."""
        long = self.path and seconds(self.path)
        return not self.path or bool(long) and time.time() - self.began < long - 2


class Bad(core.Problem):
    """Something is wrong with this one video. Others can still be fine."""


def receive(offer, say, stop, piece_in=None):
    """Download one. Returns its place. Only the last one is kept, until the app closes, so choosing it afterwards doesn't download it again.
    piece_in: gets every piece as it comes in."""
    target = PREVIEW / offer["name"]
    tidy()
    PREVIEW.mkdir(parents=True)
    part, got = PREVIEW / f".part-{time.time_ns()}", 0
    sum_ = hashlib.sha1(b"blob %d\0" % offer["size"], usedforsecurity=False)    # how GitHub names a file by what's in it
    try:
        with part.open("xb") as out, ask("file/" + urllib.parse.quote(offer["name"], safe="")) as reply:
            while piece := reply.read1(1 << 18):
                if stop.is_set():
                    raise core.Problem("Stopped. Nothing was changed.")
                got += len(piece)
                if got > offer["size"]:
                    break
                out.write(piece)
                sum_.update(piece)
                say(f"Getting the video... {got * 100 // offer['size']}%")
                if piece_in:
                    piece_in(piece)
    except urllib.error.URLError as e:
        core.log(f"splash: {offer['name']}: {e!r}")
        if getattr(e, "code", 0) == 404:
            raise Bad("That video isn't there any more. Open the list again.") from None
        raise core.Problem(OFFLINE) from None
    except (ConnectionError, TimeoutError, core.http.client.HTTPException) as e:
        core.log(f"splash: {offer['name']} at {got}: {e!r}")
        raise core.Problem(LOST) from None
    if got < offer["size"]:
        raise core.Problem(LOST)
    if sum_.hexdigest() != offer["sha"]:
        raise Bad("The download is damaged, so it wasn't used. Try again.")
    part.replace(target)
    return target


def get(offer, say, stop):
    """The whole video, from the last preview when it's still there."""
    target = PREVIEW / offer["name"]
    return target if target.is_file() else receive(offer, say, stop)


def show(offer, say, stop):
    """Play one straight from the internet: it starts as soon as the first part is in. Some have their index at the end, and those
    have to come in first. Returns once it plays."""
    showing, target = Showing(), PREVIEW / offer["name"]
    if target.is_file():
        showing.path, showing.player = target, play(target)
        return showing
    plays, head = threading.Event(), bytearray()
    halt = SimpleNamespace(is_set=lambda: (showing.closed if plays.is_set() else stop).is_set())

    def feed(piece):
        if showing.player is None:
            if len(head) > 1 << 20:
                return
            head.extend(piece)
            if not starts_right_away(head):
                return
            showing.player, piece = play(None), bytes(head)
            plays.set()
        with contextlib.suppress(OSError, ValueError):         # the player was closed, or has all it needs
            left = memoryview(piece)
            while left:
                left = left[showing.player.feed.write(left):]

    def work():
        try:
            path = receive(offer, lambda text: None if plays.is_set() else say(text), halt, feed)
            if showing.player is None:
                showing.player = play(path)
            showing.path = path
        except Exception as e:
            if not halt.is_set():                              # closing it is no error
                core.log(f"splash: {offer['name']}: {e!r}")
            showing.trouble = str(e) if isinstance(e, core.Problem) else f"Something went wrong. Details are in {core.LOG}."
        finally:
            if showing.player and showing.player.feed:
                showing.player.feed.close()
            plays.set()
    threading.Thread(target=work, daemon=True).start()
    plays.wait()
    if not showing.player:
        raise core.Problem(showing.trouble)
    return showing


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


def add_all(offers, say, stop):
    """All of these, as one change. Stopping, or losing the connection, keeps the ones that are in, and the next time only gets the rest.
    Returns (how many are in, the ones that were no good, why it ended early or None)."""
    if FOLDER.is_symlink():
        raise core.Problem(trouble() + ".")
    need, done, bad, why = sum(o["size"] for o in offers), 0, [], None
    free = shutil.disk_usage(core.near(FOLDER)).free
    if free < need + SPARE:
        raise core.Problem(f"They take {core.size_text(need)}, and {core.size_text(free)} is free. Batocera needs some of that too, so choose the ones you like instead.")
    with core.change("Splash videos: Download all") as c:
        for i, offer in enumerate(offers, 1):
            target = FOLDER / offer["name"]
            if target.exists():
                continue
            tell, before = lambda text, i=i: say(f"Video {i} of {len(offers)}... {text.split()[-1]}"), len(c.steps)
            try:
                for left in (2, 1, 0):
                    try:
                        video = get(offer, tell, stop)
                        break
                    except Bad:
                        raise
                    except core.Problem:                       # a short hiccup shouldn't end a long download
                        if not left or stop.wait(PAUSE):
                            raise
                c.tree(target)
                FOLDER.mkdir(parents=True, exist_ok=True)
                shutil.move(video, target)
                done += 1
            except Bad:
                bad.append(title(offer["name"])[0])
            except (core.Problem, OSError) as e:               # not out of here, or the change takes back the ones that are in
                if len(c.steps) > before:
                    core.undo_steps(c, 1)
                if isinstance(e, OSError):
                    core.log(f"splash: {offer['name']}: {e!r}")
                why = "Stopped." if stop.is_set() else str(e) if isinstance(e, core.Problem) else f"The drive refused that: {e.strerror or e}."
                break
    tidy()
    return done, bad, why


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


def play(path=None):
    """Show a video on the whole screen with mpv, which Batocera itself plays it with. Any of the usual keys closes it. Without a path it
    plays what's written to its feed, and waits when that comes in too slowly."""
    # only options every mpv has: Batocera's is built without Lua, and one that goes with that, like --no-osc, keeps it from opening
    keys = core.DATA / "mpv-keys.conf"
    core.write_atomic(keys, b"".join(b"%s quit %d\n" % (k, CLOSED) for k in (b"ESC", b"ENTER", b"KP_ENTER", b"SPACE", b"BS", b"q", b"MBTN_LEFT", b"CLOSE_WIN")))
    # A video that's still coming in has its own pipe, not stdin: when mpv tries a screen without a desktop, it can close that by mistake
    ours = theirs = None
    try:
        if not path:
            theirs, ours = os.pipe()
        with SAID.open("wb") as said:
            player = subprocess.Popen([os.environ.get("OMK_MPV", "mpv"), "--no-config", "--msg-level=all=error", "--fullscreen", "--ontop", "--hwdec=auto-safe", "--audio-fallback-to-null=yes",
                                       "--input-default-bindings=no",
                                       f"--input-conf={keys}", *([str(path)] if path else ["--cache=yes", f"fd://{theirs}"])],
                                      stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT, pass_fds=() if path else (theirs,))
    except OSError as e:
        core.log(f"mpv: {e!r}")
        if ours is not None:
            os.close(ours)
        raise core.Problem("The video player that comes with Batocera didn't open.") from None
    finally:
        if theirs is not None:
            os.close(theirs)
    player.feed = ours if ours is None else open(ours, "wb", buffering=0)
    return player


def said():
    try:
        return SAID.read_text(errors="replace").strip()[-600:]
    except OSError:
        return ""
