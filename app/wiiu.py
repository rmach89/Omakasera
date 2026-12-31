# SPDX-License-Identifier: GPL-2.0-or-later
"""Wii U updates and DLC, the way the Switch add-on does it: they stay in updates_dlc/wiiu-content, and Cemu reads
them there. Cemu looks for games, updates and DLC in every folder on its list, so ours only has to be on it."""
import json
import os
import re
import struct
import xml.dom.minidom as minidom
import xml.etree.ElementTree as ET
from pathlib import Path

import core

GAMES = core.ROMS / "wiiu"
CONTENT = core.CONTENT / "wiiu-content"
PLACES = {"update": CONTENT / "updates", "dlc": CONTENT / "dlc"}
SETTINGS = core.CONFIGS / "cemu/settings.xml"
CACHE = core.SAVES / "wiiu/title_list_cache.xml"
SEEN = core.DATA / "wiiu-seen.json"
KINDS = {0x00050000: "game", 0x0005000E: "update", 0x0005000C: "dlc"}


def read_title(folder):
    """{"id", "kind", "name", "version"} of a folder with code, content and meta in it, or an encrypted one with title.tmd."""
    folder = Path(folder)
    inside = {p.name.lower(): p for p in folder.iterdir()}
    if {"code", "content", "meta"} <= set(inside):
        meta = next((p for p in inside["meta"].iterdir() if p.name.lower() == "meta.xml"), None)
        if not meta:
            return None
        try:
            root = ET.parse(meta).getroot()
            number = int((root.findtext("title_id") or "0").strip(), 16)
        except (ET.ParseError, ValueError, OSError) as e:
            core.log(f"{meta}: {e!r}")
            return None
        name = " ".join((root.findtext("longname_en") or root.findtext("shortname_en") or "").split())
        version = (root.findtext("title_version") or "").strip()
    elif "title.tmd" in inside:
        with inside["title.tmd"].open("rb") as f:
            data = f.read(0x1DE)
        if len(data) < 0x1DE:
            return None
        number, version, name = struct.unpack(">Q", data[0x18C:0x194])[0], str(struct.unpack(">H", data[0x1DC:0x1DE])[0]), ""
    else:
        return None
    kind = KINDS.get(number >> 32)
    return kind and {"id": f"{number:016X}", "kind": kind, "name": name, "version": version, "path": str(folder)}


def titles(folder, depth=5, above=()):
    """Every title in a folder, also through links, as Cemu sees them. A link that leads back up is left out."""
    folder, found = Path(folder), []
    if not folder.is_dir() or depth < 0:
        return found
    here = f"{core.real(folder)}/".replace("//", "/")
    if any(a.startswith(here) for a in above):
        return found
    try:
        title = read_title(folder)
        if title:
            return [title]
        for sub in sorted(folder.iterdir()):
            if sub.is_dir() and not sub.name.startswith("."):
                found += titles(sub, depth - 1, (*above, here))
    except OSError as e:
        core.log(f"{folder}: {e!r}")
    return found


def label(t, names):
    return t["name"] or names.get(t["id"][8:]) or core.nice(Path(t["path"]).name)


def scan():
    """{"move": in the wrong place, "ready": where Cemu reads them, "linked": whether Cemu knows the folder}."""
    games, content = titles(GAMES), titles(CONTENT)
    names = {t["id"][8:]: t["name"] for t in games + content if t["name"]}
    move, ready = [], []
    for t in games + content:
        if t["kind"] == "game":
            continue
        t["label"] = label(t, names)
        (ready if Path(t["path"]).is_relative_to(PLACES[t["kind"]]) else move).append(t)
    ready = list({core.real(t["path"]): t for t in reversed(ready)}.values())[::-1]
    known = {core.real(t["path"]) for t in ready}              # linked in the right place already
    move = list({r: t for t in move if (r := core.real(t["path"])) not in known}.values())
    for t in ready:
        newer = [o for o in ready if o["id"] == t["id"] and version(o) > version(t)]
        t["older"] = bool(newer)
    refresh(ready)
    return {"move": move, "ready": ready, "linked": linked()}


def version(t):
    return int(t["version"]) if t["version"].isdigit() else 0


def refresh(ready=None):
    """When there are new files, drop Cemu's list of titles, so it looks before it starts a game instead of after."""
    if ready is None:
        ready = [t for t in titles(CONTENT) if t["kind"] != "game"]
    now = sorted(f"{t['path']}|{t['id']}|{t['version']}" for t in ready)
    try:
        before = json.loads(SEEN.read_text())
    except (OSError, ValueError):
        before = []
    if now != before:
        CACHE.unlink(missing_ok=True)
        core.write_atomic(SEEN, json.dumps(now).encode())


# ---------------------------------------------------------------- Cemu's list of folders
def _paths(doc):
    return [e for g in doc.getElementsByTagName("GamePaths") for e in g.getElementsByTagName("Entry")]


def _text(node):
    return "".join(c.data for c in node.childNodes if c.nodeType == c.TEXT_NODE).strip()


def linked():
    try:
        return str(CONTENT) in [_text(e).rstrip("/") for e in _paths(minidom.parse(str(SETTINGS)))]
    except Exception:                                          # no file yet, or one Batocera will rewrite
        return False


def _save(doc):
    core.write_atomic(SETTINGS, "\n".join(s for s in doc.toprettyxml().splitlines() if s.strip()).encode("utf-8"))


def link():
    """Put our folder on Cemu's list. Batocera rewrites the first entry at every start and leaves the others."""
    try:
        doc = minidom.parse(str(SETTINGS))
        root = doc.documentElement
    except Exception:
        if SETTINGS.exists() and SETTINGS.stat().st_size:
            raise core.Problem("Cemu's settings file is damaged. Start a Wii U game once, then try again.") from None
        doc = minidom.Document()
        root = doc.appendChild(doc.createElement("content"))
    group = next(iter(doc.getElementsByTagName("GamePaths")), None) or root.appendChild(doc.createElement("GamePaths"))
    entries = group.getElementsByTagName("Entry")
    for path in ([] if entries else [str(GAMES)]) + [str(CONTENT)]:
        entry = group.appendChild(doc.createElement("Entry"))
        entry.appendChild(doc.createTextNode(path))
    _save(doc)
    CACHE.unlink(missing_ok=True)


def unlink(_=None):
    try:
        doc = minidom.parse(str(SETTINGS))
    except Exception:
        return
    for e in _paths(doc):
        if _text(e).rstrip("/") == str(CONTENT):
            e.parentNode.removeChild(e)
    _save(doc)
    CACHE.unlink(missing_ok=True)


core.UNDOERS["cemu"] = unlink


def fix(found):
    """Move everything to its place and make sure Cemu looks there. Returns a line about it."""
    core.check_idle()
    n = len(found["move"])
    title = f"Wii U: {n} update{'s' if n != 1 else ''} and DLC sorted" if n else "Wii U: updates and DLC switched on"
    with core.change(title) as this:
        for t in found["move"]:
            place = PLACES[t["kind"]]
            name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", t["label"]).strip(" .") or t["id"]
            stem = f"{name} [{t['id']}]" + (f" [v{t['version']}]" if t["version"] else "")
            dest = next(p for i in range(1, 1000) if not os.path.lexists(p := place / (stem + (f" ({i})" if i > 1 else ""))))
            this.put(t["path"], dest)
        if not linked():
            this.note(do="cemu", value=str(CONTENT))
            link()
    refresh()
    return f"{n} moved. Cemu uses them from there" if n else "Cemu now uses your updates and DLC"


