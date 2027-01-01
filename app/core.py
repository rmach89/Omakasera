# SPDX-License-Identifier: GPL-2.0-or-later
"""Omakasera: folders, settings, the game menu, and the history that makes every change undoable."""
import contextlib
import functools
import fcntl
import http.client
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

NAME, TAGLINE, SLUG = "Omakasera", "Leave the hard parts to me", "omakasera"
HERE = Path(__file__).resolve().parent
USERDATA = Path(os.environ.get("OMK_USERDATA", "/userdata"))
SHARE = Path(os.environ.get("OMK_ES_SHARE", "/usr/share/emulationstation"))
MENU = os.environ.get("OMK_MENU", "http://127.0.0.1:1234")
ROMS, SAVES, CONFIGS = USERDATA / "roms", USERDATA / "saves", USERDATA / "system/configs"
CONF = USERDATA / "system/batocera.conf"
DATA = USERDATA / "system/add-ons" / SLUG
HISTORY, KEPT = DATA / "history", DATA / "kept"
LOG = USERDATA / "system/logs" / f"{SLUG}.log"
VERSION = Path(os.environ.get("OMK_VERSION", "/usr/share/batocera/batocera.version"))
CONTENT = USERDATA / "updates_dlc"      # the same layout as the Switch add-on's updates_dlc/switch-content


class Problem(Exception):
    """Something to tell the player, in plain words."""


def batocera():
    """Which Batocera this is, such as 41. One that can't be read counts as a new one. What can be looked up, such as whether a
    program or an option is there, is looked up instead: this is only for what behaves differently without showing it."""
    with contextlib.suppress(OSError):
        if m := re.match(r"\s*(\d+)", VERSION.read_text(errors="replace")):
            return int(m[1])
    return 999


def citra():
    """Whether Citra plays 3DS games. Azahar took its place in Batocera 42."""
    return batocera() < 42


def melonds_saves():
    """Where the melonDS that isn't part of RetroArch keeps its saves."""
    return SAVES / ("nds" if batocera() >= 41 else "melonds")


def seven(*args, timeout=None):
    """Run 7z by its full path: Batocera 44's looks for the rest of itself next to the name it was called by. Raises OSError when
    7z itself doesn't work, so that a good archive isn't called damaged."""
    said = []

    def run(tool, args, wrong):
        try:
            done = subprocess.run([tool, *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)
        except FileNotFoundError:
            return None
        if done.returncode > 1 and re.search(wrong, done.stdout + done.stderr, re.I):
            said.append(f"{tool} doesn't work: {(done.stdout + done.stderr)[-300:]!r}")
            return None
        return done

    done = run(shutil.which("7z") or "/usr/bin/7z", args, rb"can't load|7z\.(so|dll)")
    small = shutil.which("7zr")                                # Batocera 41's 7z lacks half of itself. This one only reads .7z, without passwords
    if not done and small and next((a for a in args if str(a).lower().endswith((".7z", ".rar", ".zip", ".hdn"))), "").lower().endswith(".7z"):
        done = run(small, [a for a in args if a != "-p"], rb"unsupported (compression )?method")
    if not done:
        log(" ".join(said) or "there's no 7z")
        raise FileNotFoundError("7z")
    return done


def log(text):
    with contextlib.suppress(OSError):
        LOG.parent.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 500_000:
            LOG.replace(LOG.with_suffix(".old"))
        with LOG.open("a", encoding="utf-8", errors="replace") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")


def near(path):
    """The path itself, or the nearest folder above it that's there."""
    path = Path(path)
    return next(p for p in (path, *path.parents) if p.exists())


def drive(path):
    """Which drive something is on, or will be. For a link that's the drive it leads to."""
    return near(path).stat().st_dev


def real(path):
    return Path(os.path.realpath(path))


def write_atomic(path, data):
    """A linked file stays a link: what it leads to gets the new contents."""
    path = Path(path)
    if path.is_symlink():
        path = real(path)                                      # when its drive isn't there, this fails instead of making a folder in its place
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(f".{SLUG}-{os.getpid()}.new")
    try:
        with new.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            with contextlib.suppress(OSError):
                shutil.copymode(path, new)
        new.replace(path)
    finally:
        new.unlink(missing_ok=True)


def content_folder(system, kind):
    return CONTENT / f"{system}-content" / kind


FOLDERS = (*((s, "textures") for s in ("ps2", "gamecube", "wii", "n64", "nes", "psp", "3ds", "psx")),
           ("wiiu", "updates"), ("wiiu", "dlc"), ("3ds", "updates"), ("3ds", "dlc"), *((s, k) for s in ("ps3", "ps4", "psvita", "psp") for k in ("updates", "dlc")))


def make_folders():
    for folder in (*(content_folder(*f) for f in FOLDERS), CONTENT / "patches", CONTENT / "saves"):    # the last two don't say which system they're for
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:                                   # a link to a drive that isn't there now
            log(f"{folder}: {e!r}")


# ---------------------------------------------------------------- batocera.conf
def conf_edit(changes):
    """Set {key: value} in batocera.conf (None removes). Returns the old values."""
    with contextlib.ExitStack() as stack:
        with contextlib.suppress(OSError):                     # the lock batocera-settings-set uses
            lock = stack.enter_context(open("/var/run/knulli-settings-set.lock", "a"))
            fcntl.flock(lock, fcntl.LOCK_EX)
        raw = CONF.read_bytes() if CONF.exists() else b""
        lines = raw.split(b"\n")
        if lines and lines[-1] == b"":
            lines.pop()
        old = {}
        for key, value in changes.items():
            prefix = os.fsencode(key) + b"="
            hits = [i for i, line in enumerate(lines) if line.startswith(prefix)]
            old[key] = os.fsdecode(lines[hits[-1]][len(prefix):].strip()) if hits else None
            for i in reversed(hits):
                del lines[i]
            if value is not None:
                lines.append(prefix + os.fsencode(value))
        new = b"\n".join(lines) + b"\n"
        if new != raw:
            write_atomic(CONF, new)
        return old


def conf_all():
    try:
        lines = CONF.read_bytes().split(b"\n")
    except OSError:
        return {}
    pairs = (os.fsdecode(line).split("=", 1) for line in lines if b"=" in line and not line.startswith(b"#"))
    return {k: v.strip() for k, v in pairs}


def game_prefix(system, name):
    """How EmulationStation writes one game's settings: psx["Game.chd"]."""
    return f'{system}["{name.replace("=", "").replace("#", "")}"]'


# ---------------------------------------------------------------- systems and folders
def es_list():
    """EmulationStation's own list of systems. It's asked for a lot, so it's only read again after it changed."""
    user = CONFIGS / "emulationstation/es_systems.cfg"
    file = user if user.exists() else SHARE / "es_systems.cfg"
    s = file.stat()
    return _es_list(file, s.st_mtime_ns, s.st_size, s.st_ino)


@functools.lru_cache(2)
def _es_list(file, *_):
    return ET.parse(file).getroot()


def systems():
    """{name: (folder, {extensions})} from EmulationStation's own list."""
    found = {}
    try:
        root = es_list()
    except (OSError, ET.ParseError) as e:
        log(f"es_systems.cfg: {e}")
        raise Problem("The list of game systems couldn't be read.") from None
    for s in root.iter("system"):
        name, path = (s.findtext("name") or "").strip(), (s.findtext("path") or "").strip()
        if name:
            folder = Path(path) if path.startswith("/") and USERDATA == Path("/userdata") else ROMS / name
            found[name] = (folder, set((s.findtext("extension") or "").lower().split()))
    return found


def system_titles():
    """{name: what the menu calls it}."""
    try:
        root = es_list()
    except (OSError, ET.ParseError):
        return {}
    return {(s.findtext("name") or "").strip(): (s.findtext("fullname") or s.findtext("name") or "").strip() for s in root.iter("system")}


def emulators(system):
    """{(emulator, core): whether it's the usual one} that this Batocera has for a system, from EmulationStation's list."""
    try:
        root = es_list()
    except (OSError, ET.ParseError):
        return {}
    node = next((s for s in root.iter("system") if (s.findtext("name") or "").strip() == system), None)
    return {} if node is None else {(e.get("name"), (c.text or "").strip()): c.get("default") == "true" for e in node.iter("emulator") for c in e.iter("core")}


def emulator_of(system, file=None):
    """(emulator, core) a game starts in: its own setting, the system's, or Batocera's choice. A part is None when unknown."""
    conf, usual = conf_all(), next((k for k, v in emulators(system).items() if v), (None, None))
    for prefix in ([game_prefix(system, file)] if file else []) + [system]:
        emulator = conf.get(f"{prefix}.emulator")
        if emulator and emulator != "auto":
            return emulator, conf.get(f"{prefix}.core") or None
    return usual


def fresh(folder):
    """A check that lets each folder in only once, however it's linked, and no link that leads back up."""
    top = os.path.realpath(folder)
    seen = {top}

    def check(path, links=True):
        to = os.path.realpath(path)
        if to in seen or os.path.islink(path) and (not links or any((s + "/").startswith(to.rstrip("/") + "/") for s in (top, os.path.realpath(os.path.dirname(path))))):
            return False
        seen.add(to)
        return True
    return check


def there(folder, name):
    """False for a link whose drive or file is gone."""
    path = os.path.join(folder, name)
    return not os.path.islink(path) or os.path.exists(path)


def everything(folder):
    """Every file in a folder, also through links."""
    new = fresh(folder)
    for root, dirs, files in os.walk(folder, followlinks=True):
        dirs.sort(key=lambda d: (os.path.islink(os.path.join(root, d)), d))
        dirs[:] = [d for d in dirs if not d.startswith(f".{SLUG}") and new(os.path.join(root, d))]
        yield from (Path(root, f) for f in sorted(files) if there(root, f))


def walk(folder, depth=4, links=True):
    """Every folder with its files, skipping hidden and artwork folders. Linked folders count too, as in the menu, but only near the top:
    deeper down they're part of a game, and a Windows game has some that lead to the whole computer."""
    skip = {"images", "videos", "manuals", "media", "downloaded_images"}
    base, new = len(Path(folder).parts), fresh(folder)
    for root, dirs, files in os.walk(folder, followlinks=True):
        dirs[:] = sorted((d for d in dirs if not d.startswith(".") and d.lower() not in skip), key=lambda d: (os.path.islink(os.path.join(root, d)), d))
        dirs[:] = [d for d in dirs if new(os.path.join(root, d), links and len(Path(root).parts) - base < 2)]
        if len(Path(root).parts) - base >= depth:
            dirs[:] = []
        yield Path(root), sorted(f for f in files if not f.startswith(".") and f != "Play current disc.iso" and there(root, f))


# ---------------------------------------------------------------- the game menu
RELOADED = [0]                  # when the menu was last asked to read its lists again


def menu_call(path, body=None, kind="text/plain", timeout=20):
    """Ask EmulationStation something. Returns its status, or None when it isn't there."""
    if path == "/reloadgames":
        RELOADED[0] = time.time()
    return menu_read(path, body, kind, timeout)[0]


def menu_read(path, body=None, kind="text/plain", timeout=20):
    """The same, with what it answers: (status, bytes)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(MENU + path, body, {"Content-Type": kind}), timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (OSError, ValueError, http.client.HTTPException) as e:
        log(f"menu {path}: {e!r}")
        return None, b""


def check_idle():
    """Opened from Ports, Omakasera is itself the game that's running."""
    status, data = menu_read("/runningGame", timeout=3)
    if status == 200 and not re.search(rb'"path"\s*:\s*"[^"]*/Omakasera\.sh"', data):
        raise Problem("A game is running. Close it first, then try again.")


# ---------------------------------------------------------------- history
UNDOERS = {}                    # other parts of the app add the steps only they know


class Change:
    """One thing the player asked for. Each step is written down before it's done, so a power cut can be undone too."""

    def __init__(self, title):
        HISTORY.mkdir(parents=True, exist_ok=True)
        self.title, self.steps = title, []
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.file = next(f for n in range(1000) if not (f := HISTORY / f"{stamp}-{n:03d}.json").exists())

    def note(self, **step):
        self.steps.append(step)
        write_atomic(self.file, json.dumps({"title": self.title, "time": time.time(), "steps": self.steps}, indent=1).encode())

    def write(self, path, data, when=None):
        """A new file. Anything already there is put aside first. A linked file stays a link, and changes where it really is.
        when: the date it gets, for a save. The player goes on to use it, so undo only takes it away while it's unchanged."""
        path = Path(path)
        if path.is_symlink():
            path = real(path)
            if not path.parent.is_dir():
                raise Problem(f"{path.name} is on a drive that isn't there now.")
        if path.exists():
            self.keep(path)
        self.note(do="file", path=str(path), size=len(data), **({"mtime": int(when)} if when else {}))
        write_atomic(path, data)
        if when:
            os.utime(path, (when, when))

    def copy(self, src, dst):
        """A copy the player goes on to use (a save), so undo only takes it away while it's unchanged."""
        s = Path(src).stat()
        self.note(do="file", path=str(dst), size=s.st_size, mtime=int(s.st_mtime))
        shutil.copy2(src, dst)

    def move(self, src, dst):
        src, dst = Path(src), Path(dst)
        if os.path.lexists(dst):
            raise Problem(f"{dst.name} is already there.")
        self.note(do="move", src=str(src), dst=str(dst), **({"link": os.readlink(src)} if src.is_symlink() else {}))
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_symlink():                                   # only the link moves, and goes on leading to the same place
            os.symlink(os.path.join(os.path.realpath(src.parent), os.readlink(src)), dst)
            src.unlink()
        else:
            shutil.move(src, dst)

    def link(self, target, path):
        path = Path(path)
        if os.path.lexists(path):
            raise Problem(f"{path.name} is already there.")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.note(do="link", path=str(path))
        os.symlink(real(target), path)

    def put(self, src, dst):
        """Move something, or link to it when it's on another drive, so that nobody's main drive fills up."""
        src, dst = Path(src), Path(dst)
        if not src.is_symlink() and drive(src) != drive(dst.parent):
            n = len(self.steps)
            try:
                return self.link(src, dst)
            except OSError as e:                               # a drive without symlinks
                log(f"link {dst}: {e!r}")
                del self.steps[n:]
        self.move(src, dst)

    def keep(self, path):
        """Put aside, on the drive it's on."""
        path, home = Path(path), KEPT
        if not path.is_symlink() and drive(path) != drive(KEPT):
            top = real(path).parent
            while top != top.parent and drive(top.parent) == drive(path):
                top = top.parent
            home = top / f".{SLUG}-kept"
        self.move(path, home / self.file.stem / f"{len(self.steps)}-{path.name}")

    def tree(self, path):
        """A whole folder, or one file of a pack, is about to appear at path."""
        self.note(do="tree", path=str(path))

    def conf(self, changes):
        now = conf_all()
        changes = {k: v for k, v in changes.items() if now.get(k) != v}
        if changes:
            self.note(do="conf", old={k: now.get(k) for k in changes}, new=changes)
            conf_edit(changes)


def delete(path):
    """A file or a folder. Of a link only the link itself, never what it leads to."""
    path = Path(path)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def undo_steps(this, count):
    """Put back only the last steps of a change that goes on."""
    for _ in range(count):
        _undo_step(this.steps.pop(), [])
    if this.steps:
        write_atomic(this.file, json.dumps({"title": this.title, "time": time.time(), "steps": this.steps}, indent=1).encode())
    else:
        this.file.unlink(missing_ok=True)


def undo(file):
    """Put one change back, last step first. Returns what was left alone, and why."""
    file = Path(file)
    record, left = json.loads(file.read_text()), []
    for step in reversed(record["steps"]):
        try:
            _undo_step(step, left)
        except OSError as e:
            log(f"undo {step}: {e!r}")
            raise Problem(f"The drive refused that: {e.strerror or e}. Try again.") from None
    file.unlink()
    for home in {Path(s["dst"]).parent for s in record["steps"] if s["do"] == "move"} | {KEPT / file.stem}:
        if home.name == file.stem:
            with contextlib.suppress(OSError):
                home.rmdir()
                if home.parent != KEPT:
                    home.parent.rmdir()
    log(f"undone: {record['title']}")
    return left


def _undo_step(step, left):
    do = step["do"]
    if do == "file":
        path = Path(step["path"])
        if path.is_file():
            s = path.stat()
            if s.st_size == step["size"] and abs(int(s.st_mtime) - step.get("mtime", int(s.st_mtime))) <= 2:
                path.unlink()
            else:
                left.append(f"{path.name} was used since, so it stays.")
    elif do == "tree":
        delete(step["path"])
    elif do == "link":
        if os.path.islink(step["path"]):
            os.unlink(step["path"])
    elif do == "move":
        src, dst = Path(step["src"]), Path(step["dst"])
        if os.path.lexists(dst) and os.path.lexists(src):
            left.append(f"There's a new {src.name}, so the older one stays in {dst.parent}.")
        elif os.path.lexists(dst):
            src.parent.mkdir(parents=True, exist_ok=True)
            if "link" in step and dst.is_symlink():
                os.symlink(step["link"], src)
                dst.unlink()
            else:
                shutil.move(dst, src)
    elif do == "conf":
        now = conf_all()
        conf_edit({k: v for k, v in step["old"].items() if now.get(k) == step["new"][k]})
    elif do in UNDOERS:
        UNDOERS[do](step["value"])


def history():
    """Every change that can be undone, newest first."""
    found = []
    for file in sorted(HISTORY.glob("*.json"), reverse=True) if HISTORY.is_dir() else []:
        try:
            record = json.loads(file.read_text())
            if record["steps"]:
                found.append({"file": file, "title": record["title"], "time": record["time"]})
        except (OSError, ValueError, KeyError) as e:
            log(f"{file}: {e!r}")
    return found


@contextlib.contextmanager
def change(title):
    """Do something as one undoable change. If it fails halfway, what was done is put back."""
    this = Change(title)
    try:
        yield this
    except BaseException:
        if this.steps:
            undo(this.file)
        raise
    if this.steps:
        log(f"done: {title}")


def size_text(n):
    for unit in ("bytes", "KB", "MB"):
        if n < 1000:
            return f"{n:.0f} {unit}"
        n /= 1000
    return f"{n:.1f} GB"


def nice(name):
    """A file name without its extension and region tags."""
    stem = re.sub(r"\.(iso|chd|cue|rvz|gcz|ciso|cso|m3u|wbfs|gcm|wia|gdi|bin|img|z64|n64|v64|nes|unf|unif|3ds|cci|cxi|app|cia|nds|gba|gbc?|sfc|smc|md|gen|sms|gg|pce|pbp|7z|zip)$", "", Path(name).name, flags=re.I)
    return re.sub(r"\s*[\(\[][^)\]]*[\)\]]", "", stem).strip() or stem
