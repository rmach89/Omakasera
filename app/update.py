# SPDX-License-Identifier: GPL-2.0-or-later
"""Looks for a newer release when the app opens, and installs it when the player says so. The same as TPak2Game."""
import contextlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

import core

RELEASES = "https://github.com/rmach89/Omakasera/releases/latest/download/"
SETTINGS = core.DATA / "settings.json"


def version():
    try:
        return (core.HERE / "version.txt").read_text().strip()
    except OSError:
        return "0"


def as_numbers(text):
    return tuple(int(n) for n in text.split(".")) if re.fullmatch(r"\d+(\.\d+){1,3}", text) else ()


def download(name, limit, timeout):
    request = urllib.request.Request(RELEASES + name, headers={"User-Agent": "omakasera/" + version()})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        data = reply.read(limit + 1)
    if len(data) > limit:
        raise OSError("the download is too big")
    return data


def newer_version():
    """The latest release's number when it's newer than this, unless the player skipped it. Only for a copy installed
    from GitHub: BUA and SBUA have their own Updater, and their add-ons must leave updating to it."""
    try:
        if (core.HERE / "installed-from").read_text().strip() != "github":
            return None
        latest = download("version.txt", 100, 8).decode("ascii").strip()
    except (OSError, ValueError):
        return None                                            # offline, or no release yet
    return latest if as_numbers(latest) > as_numbers(version()) and latest != skipped() else None


def skipped():
    with contextlib.suppress(OSError, ValueError, AttributeError):
        return json.loads(SETTINGS.read_text()).get("skip_update")
    return None


def skip(number):
    core.write_atomic(SETTINGS, json.dumps({"skip_update": number}).encode())


def install():
    """Install the latest release over this one, with that release's own installer."""
    try:
        data = download("omakasera.tar.gz", 30_000_000, 60)
    except (OSError, ValueError) as e:
        core.log(f"update: {e!r}")
        raise core.Problem("The update couldn't be downloaded. Check that this computer is online.") from None
    with tempfile.TemporaryDirectory() as folder:
        try:
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                for item in archive:                           # plain files in our own folder, nothing else
                    if item.isfile() and re.fullmatch(r"omakasera/(app/)?[\w.-]+", item.name):
                        dest = Path(folder) / item.name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(archive.extractfile(item).read())
            script = Path(folder) / "omakasera/install.sh"
            if not script.is_file():
                raise tarfile.TarError("no installer in it")
        except (tarfile.TarError, OSError, EOFError) as e:
            core.log(f"update: {e!r}")
            raise core.Problem("The update is damaged, so nothing was changed. Try again later.") from None
        run = subprocess.run(["bash", str(script)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, env=os.environ | {"OMAKASERA_UPDATING": "1"})
    core.log(f"update: {run.stdout.strip()[-500:]}")
    if run.returncode:
        raise core.Problem(f"The update couldn't be installed. Details are in {core.LOG}.")
