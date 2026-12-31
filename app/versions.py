# SPDX-License-Identifier: GPL-2.0-or-later
"""The same game twice, such as the USA and Japan copies: all but one get Batocera's own "hidden" mark. No file is changed, moved or deleted.
The game menu keeps its lists in memory and writes them back, so it's asked for them, and told what to change, instead of editing gamelist.xml."""
import contextlib
import copy
import json
import os
import re
import time
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

import core
import doctor

CALM = 20                       # seconds the menu gets to read its lists again before it's asked something

NAMES = {"us": "USA", "eu": "Europe", "jp": "Japan", "wr": "World", "uk": "UK", "au": "Australia", "ca": "Canada", "fr": "France", "de": "Germany", "es": "Spain",
         "it": "Italy", "nl": "Netherlands", "se": "Sweden", "no": "Norway", "dk": "Denmark", "fi": "Finland", "pt": "Portugal", "pl": "Poland", "gr": "Greece",
         "ru": "Russia", "br": "Brazil", "kr": "Korea", "cn": "China", "tw": "Taiwan", "hk": "Hong Kong", "as": "Asia"}
PLACES = {name.lower(): code for code, name in NAMES.items()} | {"united kingdom": "uk", "scandinavia": "se", "latin america": "es"}
CAPITALS = {code.upper(): code for code in NAMES if code != "wr"} | {"GB": "uk", "JP": "jp", "U": "us", "E": "eu", "J": "jp", "W": "wr", "F": "fr", "G": "de", "S": "es", "I": "it", "K": "kr"}
SEVERAL = {"UE": ("us", "eu"), "JU": ("jp", "us"), "JE": ("jp", "eu"), "JUE": ("jp", "us", "eu")}
SPEAKS = {"us": "en", "eu": "en", "wr": "en", "uk": "en", "au": "en", "ca": "en", "jp": "ja", "se": "sv", "dk": "da", "gr": "el", "br": "pt", "kr": "ko", "cn": "zh", "tw": "zh", "hk": "zh", "as": "zh"}
TONGUES = {"en", "ja", "fr", "de", "es", "it", "nl", "pt", "sv", "no", "da", "fi", "pl", "ru", "ko", "zh", "el", "cs", "hu", "tr", "ca", "hr"}
FIRST = {"us": ("us", "wr", "ca", "uk", "eu", "au"), "eu": ("eu", "wr", "uk", "au", "us", "ca"), "jp": ("jp", "wr", "as", "us", "eu")}
VERSION = re.compile(r"(?:rev(?:ision)?[ .]?|prg ?|v(?:er(?:sion)?)?[ .]?)(\d{1,2}(?:\.\d+)*|[a-z])([a-z]?)", re.I)
DISC = re.compile(r"(?:disc|disk|cd|dvd|side|tape|cart|part|gd-rom)\b.*|(?:disc|disk|cd|dvd)\d+.*", re.I)
# says nothing about which game it is: checks, languages counted, and extras of the console it runs on
PLAIN = re.compile(r"!|m\d{1,2}|(?:cgb ?\+ ?)?(?:sgb|cgb|gb|ndsi|dsi)[ -](?:enhanced|compatible)|rumble version|[a-z]{4}[-_ ]?\d{3}\.?\d{2}", re.I)
# what the menu knows by itself. Anything else in a game's entry is lost unless it's sent along
KNOWN = set("path name hidden sortname desc emulator core image video marquee thumbnail fanart titleshot manual magazine map bezel cartridge boxart boxback wheel mix rating "
            "releasedate developer publisher family genre genres arcadesystemname players favorite kidgame playcount lastplayed crc32 md5 gametime lang region cheevosHash "
            "cheevosId id multidisk parent defaultversion hash".split())


def read(name):
    """What a file name says: {"key": the game itself, "regions", "tongues", "rev", "disc"}. A tag it doesn't know, like Beta or a translation,
    makes it another game, so that it's never taken for a copy."""
    stem = unicodedata.normalize("NFKC", Path(name).stem)
    regions, tongues, rev, disc, other = set(), set(), (), "", []
    for bracket, tag in re.findall(r"([\(\[])([^\)\]]*)[\)\]]", stem):
        parts = [p.strip() for p in tag.split(",") if p.strip()]
        langs = [re.sub(r"-\w+$", "", p.strip()).lower() for p in re.split(r"[,+]", tag) if p.strip()]
        if bracket == "(" and parts and all(p.lower() in PLACES or p in CAPITALS or p in SEVERAL for p in parts):
            for p in parts:
                regions.update(SEVERAL.get(p) or [PLACES.get(p.lower()) or CAPITALS[p]])
        elif bracket == "(" and langs and set(langs) <= TONGUES:
            tongues.update(langs)
        elif m := VERSION.fullmatch(tag.strip()):
            number = [int(n) for n in m[1].split(".")] if m[1][0].isdigit() else [ord(m[1].lower()) - 96]
            rev = tuple(number + ([ord(m[2].lower()) - 96] if m[2] else []))
        elif DISC.fullmatch(tag.strip()):
            disc = f"{disc} {tag.strip().lower()}".strip()
        elif not parts or all(PLAIN.fullmatch(p) for p in parts) or bracket == "[" and re.fullmatch(r"[CS]|[A-Z0-9]{3}[A-Z]\d{2}", tag):
            pass
        else:
            other.append(re.sub(r"\W+", " ", tag.lower()).strip())
    return {"key": (plain(re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", stem)), tuple(sorted(other))), "regions": regions, "tongues": tongues, "rev": rev, "disc": disc}


def plain(title):
    title = re.sub(r"^(.*?), (the|a|an)\b", r"\2 \1", title.strip().lower())        # "Legend of Zelda, The"
    # accents go, but not the marks that make another Japanese letter
    title = "".join(c for c in unicodedata.normalize("NFKD", title) if not "\u0300" <= c <= "\u036f")
    return re.sub(r"[^\w!?+&]", "", unicodedata.normalize("NFC", title)).replace("_", "")


def folder_of(path, home, key):
    """The folder it's in, apart from ones that only repeat the game's name or its country."""
    with contextlib.suppress(ValueError):
        return tuple(p.lower() for p in path.relative_to(home).parts[:-1] if read(p + ".x")["key"][0] != key[0] and p.lower() not in PLACES and p.upper() not in CAPITALS)
    return ()


# ---------------------------------------------------------------- what the menu knows
def calm():
    """While the menu reads its lists again they're gone for a moment, and asking for them then could make it crash."""
    time.sleep(max(0, min(CALM, core.RELOADED[0] + CALM - time.time())))


def ask(system):
    """The menu's own list of a system's games, without what's inside a playlist. None when it doesn't answer or doesn't show that system."""
    status, data = core.menu_read(f"/systems/{urllib.parse.quote(system)}/games")
    if status != 200:
        return None if status is None else []
    try:
        return [g for g in json.loads(data.decode(errors="replace"), strict=False) if isinstance(g, dict) and g.get("path")]
    except (ValueError, TypeError) as e:
        core.log(f"games of {system}: {e!r}")
        return []


def lists():
    """{system: its games}. Arcade games are left out: their copies differ in more than the country, and Batocera groups those itself from version 45."""
    out = {}
    for system, (folder, _) in core.systems().items():
        if system in doctor.ARCADE or not folder.is_dir():
            continue
        games = ask(system)
        if games is None:
            break
        if games:
            out[system] = games
    return out


# ---------------------------------------------------------------- which are the same game
def countries():
    """The country to keep first, from Batocera's language, and the language to go with it."""
    tongue, _, place = core.conf_all().get("system.language", "en_US").partition("_")
    first = "jp" if tongue == "ja" else "us" if place.upper() in ("US", "CA", "") else "eu"
    return first, tongue


def number(game, key):
    with contextlib.suppress(ValueError):
        return int(game.get(key) or 0)
    return 0


def told(v):
    rev = f", v{'.'.join(map(str, v['rev']))}" if v["rev"] else ""
    return (" + ".join(NAMES[r] for r in sorted(v["regions"], key=list(NAMES).index)) or "the unlabeled one") + rev


def covers(a, b):
    """Whether a has every disc that b has. A playlist has them all."""
    return a["discs"] >= b["discs"] or any(Path(g["path"]).suffix.lower() == ".m3u" for g in a["games"])


def leaving(group):
    """The versions that would be hidden. Never a favorite, and never one with a disc that the others lack."""
    stay = [group["versions"][i] for i in group["stay"]]
    return [v for v in group["versions"] if v not in stay and not v["favorite"] and any(covers(s, v) for s in stay)]


def scan(found, first=None, tongue=None):
    """[{"system", "name", "versions", "stay": which stay, "on", "why"}] of games that are there in several versions."""
    if first is None:
        first, tongue = countries()
    out, here = [], core.systems()
    for system, games in found.items():
        home, groups = here[system][0], {}
        for g in games:
            path = Path(g["path"])
            # with a parent, Batocera groups it itself
            if g.get("hidden") == "true" or g.get("parent") or not os.path.lexists(path):
                continue
            said = read(path.name)
            if said["key"][0]:
                groups.setdefault(said["key"], []).append((g, said, folder_of(path, home, said["key"])))
        for files, sure in joined(groups):
            versions = {}
            for g, said, folder in files:
                v = versions.setdefault((frozenset(said["regions"]), said["rev"], frozenset(said["tongues"]), folder, said["key"]), said | {"games": [], "discs": set(), "folder": folder})
                v["games"].append(g)
                v["discs"].add(said["disc"])
            one = judge(system, list(versions.values()), sure, first, tongue)
            if one and leaving(one):
                out.append(one)
    names = core.system_titles()
    return sorted(out, key=lambda o: (names.get(o["system"], o["system"]).lower(), o["name"].lower()))


def joined(groups):
    """The groups, and those that go by another name in another country: the scraper gave them one number, and no country is there twice."""
    by = {}
    for key, files in groups.items():
        numbers = {number(g, "scraperId") for g, *_ in files}
        if len(numbers) == 1 and (n := numbers.pop()) > 0 and all(said["regions"] for _, said, _ in files):
            by.setdefault((n, key[1]), []).append(key)
    used = set()
    for keys in by.values():
        places = [set().union(*(said["regions"] for _, said, _ in groups[k])) for k in keys]
        if len(keys) > 1 and sum(map(len, places)) == len(set().union(*places)):
            used.update(keys)
            yield [f for k in keys for f in groups[k]], False
    yield from ((files, True) for key, files in groups.items() if key not in used and len(files) > 1)


def judge(system, versions, sure, first, tongue):
    if len(versions) < 2:
        return None
    for v in versions:
        v["favorite"] = any(g.get("favorite") == "true" for g in v["games"])
        v["played"] = max((number(g, "gametime"), number(g, "playcount")) for g in v["games"])

    def rank(v):
        speaks = v["tongues"] or {SPEAKS.get(r, r) for r in v["regions"]}
        order = FIRST[first]
        at = min((order.index(r) if r in order else 1.5 if SPEAKS.get(r, r) == tongue else len(order) for r in v["regions"]), default=99)
        return bool(v["regions"]) and tongue not in speaks, at
    liked, played = [v for v in versions if v["favorite"]], [v for v in versions if any(v["played"])]
    why = ""
    if liked:
        stay, why = liked, "your favorite"
    elif played:
        stay, why = [max(played, key=lambda v: v["played"])], "which you played"
    else:
        best = min(map(rank, versions))
        newest = max(v["rev"] for v in versions if rank(v) == best)
        stay = [v for v in versions if rank(v) == best and v["rev"] == newest]
    doubt = ""
    if not sure:
        doubt = "Other names, but the scraper says it's one game"
    elif any(not v["regions"] for v in versions) and any(v["regions"] for v in versions):
        doubt = "One doesn't say its country"
    elif len({v["folder"] for v in versions}) > 1:
        doubt = "They're in different folders"
    elif any(v not in stay for v in played):
        doubt = "You played more than one"
    return {"system": system, "name": core.nice(Path(stay[0]["games"][0]["path"]).name), "versions": versions, "stay": [versions.index(v) for v in stay], "on": not doubt, "why": why, "doubt": doubt}


def line(group):
    gone = leaving(group)
    short = lambda some: ", ".join(dict.fromkeys(told(v) for v in some))
    text = f"Keeps {short([v for v in group['versions'] if v not in gone])}{', ' + group['why'] if group['why'] else ''}. Hides {short(gone)}"
    return f"{group['doubt']}. {text}" if group["doubt"] and not group["on"] else text


# ---------------------------------------------------------------- telling the menu
def mark(system, paths, hidden):
    """Set or take away the hidden mark of some games, all at once. The menu writes it to its list itself."""
    home, wanted = core.systems()[system][0], set(paths)
    names = {g["path"]: g.get("name") or "" for g in ask(system) or [] if g["path"] in wanted}
    if not names:
        return set()
    old = {}
    with contextlib.suppress(OSError, ET.ParseError):
        for g in ET.parse(home / "gamelist.xml").getroot().iter("game"):
            path = (g.findtext("path") or "").strip()
            old[f"{home}/{path[2:]}" if path.startswith("./") else path] = g
    root = ET.Element("gameList")
    for path, name in names.items():
        before = old.get(path)
        game = ET.SubElement(root, "game", dict(before.attrib) if before is not None else {})
        # the menu skips "false", because that's what it starts from, so another word that isn't "true" takes the mark away
        for tag, text in (("path", path), ("name", name), ("hidden", "true" if hidden else "0")):
            ET.SubElement(game, tag).text = text
        game.extend(copy.deepcopy(x) for x in (before if before is not None else ()) if x.tag not in KNOWN)
    core.menu_call(f"/addgames/{urllib.parse.quote(system)}", ET.tostring(root, encoding="utf-8"), "application/xml", timeout=120)
    return {g["path"] for g in ask(system) or [] if g["path"] in names and (g.get("hidden") == "true") == hidden}


def hide(groups, found):
    """Hide the other versions of these games. found is what lists() gave, and is kept up to date."""
    core.check_idle()
    gone = {}
    for group in groups:
        gone.setdefault(group["system"], []).extend(g["path"] for v in leaving(group) for g in v["games"])
    count = sum(map(len, gone.values()))
    if not count:
        return "Nothing to hide"
    calm()
    with core.change(f"Hide {count} other version{'s' if count > 1 else ''} of games") as this:
        for system, paths in gone.items():
            this.note(do="hide", value={"system": system, "paths": paths})
            if mark(system, paths, True) != set(paths):
                raise core.Problem("Batocera's game list didn't take all of it, so everything was put back.")
    note(found, gone, "true")
    return f"{count} {'are' if count > 1 else 'is'} hidden. Nothing was deleted"


def show(value):
    """Undo. A game that's gone by now doesn't matter."""
    if core.menu_call("/isIdle", timeout=5) is None:
        raise core.Problem("Batocera's game list doesn't answer now. Try again later.")
    calm()
    there = {p for p in value["paths"] if os.path.lexists(p)}
    if there - mark(value["system"], there, False):
        raise core.Problem("Batocera's game list didn't take all of it. Try again later.")
    SHOWN.append(value)


core.UNDOERS["hide"] = show
SHOWN = []                      # what undo brought back since the lists were read


def note(found, paths, mark_):
    for system, some in paths.items():
        some = set(some)
        for g in found.get(system, ()):
            if g["path"] in some:
                g["hidden"] = mark_


def catch_up(found):
    while SHOWN:
        value = SHOWN.pop()
        note(found, {value["system"]: value["paths"]}, "false")
