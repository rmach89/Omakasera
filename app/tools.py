# SPDX-License-Identifier: GPL-2.0-or-later
"""Free programs by others that read cartridges and discs: they come with the app, and are only run."""
import hashlib
import io
import os
import platform
import re
import select
import shutil
import signal
import subprocess
import time
import zipfile

import core

HOME = core.DATA / "tools"
# (folder, ((file that comes with the app, SHA-256), ...)). Whose they are is in helpers-licenses.txt
FLASHGBX = ("flashgbx-5.2.1", (
    ("flashgbx-5.2.1-py3-none-any.whl", "46fe0768684228afb5aa30fc00926e1c6b4b798b23e3cfab4c7f026e01206077"),
    ("pyserial-3.5-py2.py3-none-any.whl", "c4451db6ba391ca6ca299fb3ec7bae67a5c55dde170964c7a14ceefec02f2cf0"),
    ("reedsolo-1.7.0-py3-none-any.whl", "2b6a3e402a1ee3e1eea3f932f81e6c0b7bbc615588074dca1dbbcdeb055002bd"),
    ("python_dateutil-2.9.0.post0-py2.py3-none-any.whl", "a8b2bc7bffae282281c8140a97d3aa9c14da0b136dfe83f850eea9a5f7470427"),
    ("six-1.17.0-py2.py3-none-any.whl", "4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274"),
    ("packaging-26.4-py3-none-any.whl", "81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2")))
REDUMPERS = {"x86_64": ("redumper-b793-linux-x64.zip", "0557530580dd6c757dc5cb7e6baee1751f98c50470341e04507eb22c06bcb6bb"),
             "aarch64": ("redumper-b793-linux-arm64.zip", "ce4b48875e6126a9d3870f069ee50afcb0baf46ca7d80377347765d0873acde9")}


def redumper():
    """The reader for CDs, or None when there is none for this computer."""
    file = REDUMPERS.get(platform.machine())
    return ("redumper-b793", (file,)) if file else None


def unpack(tool):
    """The tool's folder. The first time, it's unpacked from the files that come with the app."""
    home = HOME / tool[0]
    if home.is_dir():
        return home
    new = HOME / f".{tool[0]}.new"
    shutil.rmtree(new, ignore_errors=True)
    for name, wanted in tool[1]:
        data = (core.HERE / name).read_bytes() if (core.HERE / name).is_file() else b""
        if hashlib.sha256(data).hexdigest() != wanted:
            raise core.Problem("A part of Omakasera is missing or damaged. Install it again, then try once more.")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(new)
    for file in new.rglob("bin/*"):
        file.chmod(0o755)
    for old in HOME.glob(f"{tool[0].split('-')[0]}-*"):        # from an earlier version of the app
        shutil.rmtree(old, ignore_errors=True)
    new.replace(home)
    return home


def run(command, say=None, stop=None, env=None, until=None):
    """(exit code, everything it said). say gets the percentage; when stop is set, or it said what until looks for, it's asked to end."""
    p = subprocess.Popen([str(c) for c in command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         env=os.environ | (env or {}), start_new_session=True)
    said, asked = bytearray(), 0
    try:
        while True:
            if not asked and (stop and stop.is_set() or until and re.search(until, said)):
                p.send_signal(signal.SIGTERM if until else signal.SIGINT)
                asked = time.monotonic()
            if asked and time.monotonic() - asked > 20:
                p.kill()
            if select.select([p.stdout], [], [], .3)[0]:
                data = os.read(p.stdout.fileno(), 65536)
                if not data:
                    break
                said += data
                if say and (found := re.findall(rb"(\d{1,3})(?:[.,]\d+)? ?% complete", said[-400:]) or re.findall(rb"(\d{1,3})(?:[.,]\d+)? ?%", said[-400:])):
                    say(min(100, int(found[-1])))
                if len(said) > 4_000_000:
                    del said[:2_000_000]
    finally:
        if p.poll() is None and not asked:
            p.stdout.close()
        code = p.wait()
    text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", said.decode("utf-8", "replace")).replace("\r", "\n")
    core.log(f"{command[0]}: exit {code}: {' / '.join(x.strip() for x in text.splitlines()[-12:] if x.strip())[-900:]}")
    return code, text


def clean(name):
    """A name for a game that every kind of drive takes. "disc 2" at the end becomes what the multi-disc fixer looks for."""
    name = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", name)).strip(" .")[:120].strip(" .")
    return re.sub(r"[\s(\[]+(?:disc|disk|cd)\s*(\d)[)\]]?$", r" (Disc \1)", name, flags=re.I)


def free(folder, name, end):
    """folder/name+end, or with a number when there's something else there."""
    return next(p for n in range(1, 100) if not (p := folder / f"{name}{f' ({n})' if n > 1 else ''}{end}").exists())
