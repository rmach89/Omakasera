#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Omakasera: the window. Works with a gamepad, keyboard or mouse."""
import contextlib
import math
import os
import random
import re
import sys
import threading
import time
import traceback
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# while a splash video plays over the window, the controller still has to reach it, and it has to be there again after
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")

import pygame  # noqa: E402

import core  # noqa: E402
import discs  # noqa: E402
import closing  # noqa: E402
import doctor  # noqa: E402
import helping  # noqa: E402
import pads  # noqa: E402
import patches  # noqa: E402
import report  # noqa: E402
import saves  # noqa: E402
import carts  # noqa: E402
import drive  # noqa: E402
import playdisc  # noqa: E402
import moves  # noqa: E402
import packs  # noqa: E402
import sony  # noqa: E402
import arcade  # noqa: E402
import firmware  # noqa: E402
import winparts  # noqa: E402
import images  # noqa: E402
import tools  # noqa: E402
import slot2  # noqa: E402
import splash  # noqa: E402
import starters  # noqa: E402
import textures  # noqa: E402
import update  # noqa: E402
import versions  # noqa: E402
import threeds  # noqa: E402
import wiiu  # noqa: E402

INK, CREAM, GOLD, MUTED = (255, 255, 255), (255, 236, 196), (255, 214, 64), (176, 188, 230)
EDGE, WOOD, NIGHT, WELL = (10, 6, 10), (150, 78, 34), (8, 6, 26), (24, 20, 58)
CYAN, PINK, GREEN, RED, ORANGE = (64, 224, 255), (255, 62, 165), (90, 240, 130), (255, 70, 60), (255, 176, 84)
LIT = {"e": RED, "s": GOLD}
FONT_DIRS = ("/usr/share/fonts/dejavu", "/usr/share/fonts/truetype/dejavu")
SHARE = "the network share"
LETTERS = ("1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm,.?")
# drawn dot by dot: "." is empty, a letter is a colour
DOTS = {".": None, "w": INK, "g": (150, 160, 190), "d": (64, 72, 110), "c": CYAN, "p": PINK, "y": GOLD, "r": RED, "n": GREEN, "o": ORANGE, "k": (20, 16, 40)}
PICTURES = {
    "discs": ("....gggggg......", "..ggwwwwggg.....", ".gwwwcccwwwg....", ".gwwcccccwwg....", "gwwwcckkccwwgggg", "gwwcckwwkccwwwgg", "gwwcckwwkccwwwwg", "gwwwcckkccwwpwwg",
              ".gwwcccccwwppwwg", ".gwwwcccwwgpkkwg", "..ggwwwwgggkwkpg", "....gggggwgpkkwg", "......gwwwwppwwg", ".......gwwwwwwg.", "........ggwwgg..", "..........gg...."),
    "starters": ("................", ".dddddddddddddd.", ".dkkkkkkkkkkkkd.", ".dknnkkkkkkkkkd.", ".dkknnkkkkkkkkd.", ".dkkknnkkkkkkkd.", ".dkknnkkkkkkkkd.", ".dknnkkcccckkkd.",
                 ".dkkkkkkkkkkkkd.", ".dddddddddddddd.", "......gggg......", "....gggggggg....", "..wwwwwwwwwwww..", ".wgwgwgwgwgwgww.", ".wwgwgwgwgwgwgw.", ".wwwwwwwwwwwwww."),
    "textures": ("dddddddddddddddd", "dccccccccccccccd", "dcccccccccyyyccd", "dccccccccyyyyycd", "dccccccccyyyyycd", "dccccwcccyyyyycd", "dcccwwwcccyyyccd", "dccwwggwcccccccd",
                 "dcwwgggggcccwccd", "dcwgggggggcwwwcd", "dngggggggggwggwd", "dnngggggggggggnd", "dnnnnnnnnnnnnnnd", "dnnnnnnnnnnnnnnd", "dddddddddddddddd", "................"),
    "slot2": ("..dddddddddddd..", "..dkkkkkkkkkkd..", "..dknnnnnnnnkd..", "..dknnnnnnnnkd..", "..dkkkkkkkkkkd..", "..dddddddddddd..", ".gggggggggggggg.", ".dddddddddddddd.",
              ".dkdkkkkkkkkdcd.", ".dddkccccccckdd.", ".dkdkkkkkkkkdcd.", ".dddddddddddddd.", "....nnnnnnnn....", "....nwwwwwwn....", "....nnnnnnnn....", "................"),
    "wiiu": (".......nn.......", ".......nn.......", ".......nn.......", "....nnnnnnnn....", ".....nnnnnn.....", "......nnnn......", ".......nn.......", "................",
             "gg............gg", "gwg..........gwg", "gwwgggggggggggwg", "gwwwwwwwwwwwwwwg", "gwwccwwwwwwwppwg", "gwwccwwwwwwwppwg", "gggggggggggggggg", "................"),
    "pads": ("................", "................", "................", "..gggg....gggg..", ".gwwwwggggwwwwg.", "gwwwwwwwwwwwwwwg", "gwwkwwwwwwwwcwwg", "gwkkkwwddwwywrwg",
             "gwwkwwwwwwwwnwwg", "gwwwwwwwwwwwwwwg", "gwwwwggggggwwwwg", "gwwwg......gwwwg", ".ggg........ggg.", "................", "................", "................"),
    "hacks": ("................", ".dddddddddddd...", ".dnnnnnnnnnnd...", ".dnwwwwwwwwnd...", ".dnwkkkkkkwnd...", ".dnwwwwwwwwnd...", ".dnwkkkkwwwnd...", ".dnwwwwwwwwnyy..",
              ".dnnnnnnnnnyyyy.", ".dddddddddyygyyy", "..d.d.d.d.yyyyyy", "...........yyyy.", "..........yy.yy.", "................", "................", "................"),
    "splash": ("................", "kwwkkwwkkwwkkwwk", "wwkkwwkkwwkkwwkk", "dddddddddddddddd", "dkkkkkkkkkkkkkkd", "dkkkkkkkkkkkkkkd", "dkkkkpkkkkkkkkkd", "dkkkkpppkkkkkkkd",
               "dkkkkpppppkkkkkd", "dkkkkpppppkkkkkd", "dkkkkpppkkkkkkkd", "dkkkkpkkkkkkkkkd", "dkkkkkkkkkkkkkkd", "dkkkkkkkkkkkkkkd", "dddddddddddddddd", "................"),
    "closing": ("................", "......rrrr......", "......rrrr......", "...rr.rrrr.rr...", "..rrr.rrrr.rrr..", ".rrr..rrrr..rrr.", ".rrr..rrrr..rrr.", ".rrr..rrrr..rrr.",
                ".rrr...rr...rrr.", ".rrr........rrr.", ".rrr........rrr.", "..rrr......rrr..", "..rrrrr..rrrrr..", "...rrrrrrrrrr...", ".....rrrrrr.....", "................"),
    "undo": ("................", ".....y..........", "....yy..........", "...yyyyyyyy.....", "..yyyyyyyyyyy...", "...yyyyyyyyyyy..", "....yy....yyyy..", ".....y.....yyy..",
             "............yyy.", "............yyy.", "...........yyyy.", "..........yyyy..", "...yyyyyyyyyyy..", "...yyyyyyyyyy...", "................", "................"),
    "help": ("................", ".....pppppp.....", "....pppppppp....", "...ppp....ppp...", "...ppp....ppp...", "..........ppp...", ".........ppp....", "........ppp.....",
             ".......ppp......", ".......pp.......", ".......pp.......", "................", ".......pp.......", ".......pp.......", "................", "................"),
}


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def swapped_buttons():
    """EmulationStation's "switch A/B buttons": normally the bottom button chooses and the right one goes back, like in the menu."""
    try:
        text = (core.CONFIGS / "emulationstation/es_settings.cfg").read_text(errors="replace")
    except OSError:
        return False
    return any('name="InvertButtons"' in tag and 'value="true"' in tag for tag in re.findall(r"<bool\b[^>]*>", text))


def plain(text):
    """A file name from an old Windows disk can have bytes that aren't letters in UTF-8, and those can't be drawn."""
    return text if text.isascii() else text.encode("utf-8", "replace").decode("utf-8")


def shade(c, k):
    return mix(c, (255, 255, 255), min(1, k - 1)) if k > 1 else tuple(int(v * k) for v in c)


class App:
    def __init__(self, screen):
        self.screen = screen
        self.fonts, self.plates, self.buttons = {}, {}, []
        self.pages = []         # {"title", "note", "make": fn -> items, "items", "sel", "top"}; none: the home screen
        self.home, self.born, self.tick_no = 0, time.time(), 0
        self.writer = None      # the on-screen keyboard: {"title", "ask", "text", "key", "done"}
        self.dialog = None      # {"title", "text", "options": [(label, fn)], "sel"}
        self.busy, self.result, self.worker = None, None, None
        self.toast, self.toast_until = None, 0
        self.found, self.waiting, self.have, self.wiiu, self.past, self.pads = [], [], [], None, [], []
        self.ports, self.packages, self.cias, self.slots = [], [], [], []
        self.sony, self.xbox, self.big, self.loose, self.firmware, self.wingames = [], [], [], [], [], []
        self.hacks, self.saves, self.moves, self.readers, self.drives, self.gbx, self.direct = [], [], [], [], [], None, []
        self.hangs = []                                        # what Hotkey + Start can't close for sure
        self.splash, self.player, self.ended = None, None, None                  # the splash videos that are in, and the one that's being shown
        self.stop, self.can_stop = threading.Event(), False
        self.games = {}
        self.lists, self.copies, self.country = {}, [], None    # the menu's lists, games in several versions, and whose to keep
        self.running, self.dirty = True, True
        self.ok, self.back = ("e", "s") if swapped_buttons() else ("s", "e")
        self.version = f"v{update.version()}"
        self.newer, self.again = None, False                   # a newer release; whether to open again after closing
        threading.Thread(target=lambda: setattr(self, "newer", update.newer_version()), daemon=True).start()
        self.resize()
        self.job(self.load, None, "Looking at your games...")

    def resize(self):
        w, h = self.screen.get_size()
        self.s = min(w / 960, h / 600) if h > 600 else min(w / 720, h / 520)   # bigger text on small screens
        self.W, self.H = w / self.s, h / self.s
        self.fonts.clear()
        self.plates.clear()
        self.words = {}
        with contextlib.suppress(pygame.error, OSError):
            self.icon = pygame.image.load(str(core.HERE / "icon.png")).convert_alpha()
        self.top, self.low = 104, self.H - 54                  # the lit sign above the screen, and the buttons below it
        self.backdrop, self.glass = self.cabinet(w, h)
        rnd = random.Random(7)
        self.stars = [(rnd.uniform(30, self.W - 30), rnd.uniform(self.top + 12, self.horizon() - 6), rnd.uniform(0, 6)) for _ in range(46)]

    def horizon(self):
        return self.top + (self.low - self.top) * .6

    def cabinet(self, w, h):
        """The arcade cabinet with its dark screen, and the scanlines and curved glass that go over everything on it."""
        img = pygame.Surface((w, h))
        img.fill(EDGE)
        hole = self.box(20, self.top, self.W - 40, self.low - self.top)
        self.screen_box = hole
        dark = pygame.Surface((1, 6))
        for i, c in enumerate(((10, 6, 34), (16, 8, 48), (34, 10, 66), (58, 12, 78), (18, 8, 44), (8, 6, 26))):
            dark.set_at((0, i), c)
        img.blit(pygame.transform.smoothscale(dark, hole.size), hole)
        # the sun going down behind the grid
        cx, hy, r = hole.centerx, round(self.horizon() * self.s), round(66 * self.s)
        sun = pygame.Surface((2 * r, r), pygame.SRCALPHA)
        pygame.draw.circle(sun, (255, 255, 255, 255), (r, r), r)
        glow = pygame.Surface((1, 3))
        for i, c in enumerate(((255, 200, 70), (255, 96, 110), (190, 40, 150))):
            glow.set_at((0, i), c)
        sun.blit(pygame.transform.smoothscale(glow, (2 * r, r)), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        for i in range(5):
            gap = max(1, round((1.5 + i) * self.s))
            pygame.draw.rect(sun, (0, 0, 0, 0), (0, round(r * (.42 + i * .125)), 2 * r, gap))
        sun.set_alpha(80)
        img.blit(sun, (cx - r, hy - r))
        for i in range(-16, 17):                               # the lines that run towards you
            pygame.draw.aaline(img, (110, 26, 120), (cx + i * 24 * self.s, hy), (cx + i * 150 * self.s, hole.bottom))
        img.blit(self.wood(w, round(self.top * self.s)), (0, 0))
        img.blit(self.wood(w, h - hole.bottom), (0, hole.bottom))
        for x in (0, hole.right):
            img.blit(self.wood(hole.x if not x else w - hole.right, hole.h), (x, hole.y))
        pygame.draw.rect(img, EDGE, hole.inflate(round(8 * self.s), round(8 * self.s)), round(5 * self.s), border_radius=round(14 * self.s))
        glass = pygame.Surface(hole.size, pygame.SRCALPHA)
        for y in range(0, hole.h, max(3, round(3 * self.s))):
            pygame.draw.line(glass, (0, 0, 0, 62), (0, y), (hole.w, y), max(1, round(self.s)))
        edge = pygame.Surface((24, 16), pygame.SRCALPHA)
        for y in range(16):
            for x in range(24):
                d = max(abs(x - 11.5) / 11.5, abs(y - 7.5) / 7.5)
                edge.set_at((x, y), (0, 0, 0, int(130 * max(0, d - .72) / .28)))
        glass.blit(pygame.transform.smoothscale(edge, hole.size), (0, 0))
        return img.convert(), glass

    def wood(self, w, h, color=WOOD):
        rnd = random.Random(w * 7 + h)
        rows = max(4, h // max(2, round(3 * self.s)))
        grain = pygame.Surface((max(3, w // 160 + 2), rows))
        for y in range(rows):
            base = rnd.uniform(.5, .95)
            for x in range(grain.get_width()):
                grain.set_at((x, y), shade(color, base * rnd.uniform(.94, 1.06)))
        return pygame.transform.smoothscale(grain, (max(1, w), max(1, h)))

    # ------------------------------------------------------------- background work
    def load(self):
        core.make_folders()
        carts.tidy()                                           # what a power cut left behind
        splash.tidy()
        self.found = discs.scan()
        self.ports = starters.scan()
        self.games = textures.libraries()
        self.lists = versions.lists()
        self.rescan()

    def rescan(self):
        self.waiting, self.have = textures.scan(self.games)
        self.wiiu = wiiu.scan()
        self.cias = threeds.scan() if threeds.available() else []
        self.slots = slot2.scan() if slot2.available() else []
        self.packages = starters.packages()
        self.hacks, self.saves, self.moves = patches.scan(), saves.scan(), moves.scan()
        self.readers, self.drives, self.gbx = carts.scan(), drive.drives(), carts.gbxcart()
        self.direct = playdisc.scan()
        self.sony, self.firmware = sony.scan(), firmware.scan()
        self.loose, self.wingames = images.xbox_folders(), winparts.games()
        self.xbox, self.big = images.xbox(), images.scan()
        self.past, self.splash = core.history(), splash.scan() if splash.available() else None
        self.hangs = closing.scan()
        self.find_copies()
        self.pads, self.can_pair = pads.scan(), pads.can_pair()

    def find_copies(self):
        versions.catch_up(self.lists)
        self.country = self.country or versions.countries()
        self.copies = versions.scan(self.lists, *self.country)

    def job(self, fn, done=None, busy="One moment..."):
        self.busy, self.dirty = busy, True

        def run():
            error = None
            try:
                fn()
            except core.Problem as e:
                error = str(e)
            except OSError as e:
                core.log(f"gui: {e!r}")
                error = f"The drive refused that: {e.strerror or e}."
            except Exception as e:
                core.log(f"gui: {type(e).__name__}: {e}")
                error = f"Something unexpected went wrong. Details are in {core.LOG}."
            self.result = (error, done)

        self.worker = threading.Thread(target=run)
        self.worker.start()

    def finish_job(self):
        error, done = self.result
        self.result, self.busy, self.can_stop = None, None, False
        self.fresh()
        if error and error.startswith("Stopped."):             # the player's own choice, so nothing went wrong
            self.tell("Stopped", error.removeprefix("Stopped.").strip() or "You stopped it.")
        elif error:
            self.tell("That didn't work", error)
        elif done:
            done()
        self.dirty = True

    def fresh(self):
        for page in self.pages:
            page["items"] = page["make"]()
            page["sel"] = max(0, min(page["sel"], len(page["items"]) - 1))

    def say(self, text):
        self.toast, self.toast_until, self.dirty = text, time.time() + 5, True

    def tell(self, title, text):
        self.dialog = {"title": title, "text": text, "options": [("OK", None)], "sel": 0}

    def ask(self, title, text, *options, sel=0):
        self.dialog = {"title": title, "text": text, "options": list(options), "sel": sel}

    def do(self, fn, busy, rescan_discs=False):
        """Run a change, look again, then say how it went."""
        got = {}

        def work():
            try:
                got["text"] = fn()
            finally:
                if rescan_discs:
                    self.found = discs.scan()
                    self.ports = starters.scan()
                self.rescan()

        self.job(work, lambda: got["text"] and self.say(got["text"]), busy)

    def show(self, title, note, make):
        self.pages.append({"title": title, "note": note, "make": make, "items": make(), "sel": 0, "top": 0})

    def offer_update(self):
        """When a newer release was found, ask as soon as nothing else is on screen."""
        if not self.newer or self.busy or self.player or self.dialog or self.pages or self.writer:
            return
        new, self.newer = self.newer, None

        def done():
            self.again, self.running = True, False

        self.ask(f"Update {core.NAME}?", f"Version {new} is out. You have {update.version()}. The app closes and opens again when it's done. "
                 "What you've set up and your undo history stay.",
                 ("Update", lambda: self.job(update.install, done, "Updating...")), ("Later", None), ("Skip this one", lambda: update.skip(new)))
        self.dirty = True

    # ------------------------------------------------------------- the home screen
    def cards(self):
        ready = sum(f["on"] for f in self.found)
        packs = sum(1 for p in self.waiting if not p["problem"])
        w = self.wiiu or {"move": [], "ready": [], "linked": True}
        wii = (len(w["move"]) or (len(w["ready"]) if not w["linked"] else 0)) + sum(c["state"] == "new" for c in self.cias + self.sony)
        ready_too = len(w["ready"]) + sum(c["state"] == "in" for c in self.cias + self.sony)
        linked, match = sum(bool(g["gba"]) for g in self.slots), sum(bool(g["good"]) for g in self.slots)
        todo = sum(p["state"] in ("new", "wrong", "helper") for p in self.pads)
        ports = len(self.ports) + sum(p["new"] for p in self.packages)
        hacks = sum(not p["made"] and not p["problem"] for p in self.hacks) + sum(s["state"] == "new" for s in self.saves + self.moves)
        hacks += sum(not g["have"] and not g["why"] for d in self.readers for g in d["games"])
        return [
            ("discs", "Disc games", "Several discs become one game, Xbox discs start, and big games take less room.",
             (f"{ready + len(self.xbox)} TO FIX", True) if ready + len(self.xbox) else (f"{len(self.found)} TO CHECK", True) if self.found else ("ALL GOOD", False), self.open_discs),
            ("starters", "PC games & ports", "Games you copied in that don't show up, like DOS, ScummVM or Quake. It makes the launch files.",
             (f"{ports} TO SET UP", True) if ports else ("ALL GOOD", False), self.open_ports),
            ("textures", "HD texture packs", "Sharper N64, NES, PlayStation, GameCube, Wii, PSP and 3DS games. Drop a pack in, press a button.",
             (f"{packs} TO ADD", True) if packs else (f"{len(self.have)} IN USE", False) if self.have else ("ADD ONE", False), self.open_textures),
            ("wiiu", "Updates & DLC", f"For Wii U, {'3DS, ' if threeds.available() else ''}PS3, {'PS4, ' if sony.has_ps4() else ''}Vita and PSP games. Copy them to one folder, press a button.",
             (f"{wii} TO SET UP", True) if wii else (f"{ready_too} READY", False) if ready_too else ("ADD SOME", False), self.open_wiiu),
            ("slot2", "GBA games in DS games", "Bring Pokemon from your GBA games to your DS games, like on the first Nintendo DS.",
             (f"{linked} IN", False) if linked else (f"{match} MATCH" + ("ES" if match > 1 else ""), False) if match else ("HAVE A LOOK", False), self.open_slot2),
            ("hacks", "Your own games", "Copy your cartridges and discs. Also fan translations, ROM hacks and saves.",
             (f"{hacks} TO DO", True) if hacks else ("ADD SOME", False), self.open_hacks),
            ("pads", "Controllers", "Original controllers on raphnet adapters, Steam Controllers, and the Switch 2 GameCube one.",
             (f"{todo} TO SET UP", True) if todo else (f"{len(self.pads)} READY", False) if self.pads else ("PLUG ONE IN", False), self.open_pads),
            *([("splash", "Splash videos", "The video that plays when Batocera starts. Watch them here and pick yours.",
                (f"{len(self.splash)} IN", False) if self.splash else ("PICK ONE", False), self.open_splash)] if self.splash is not None else []),
            *([("closing", "Hotkey + Start", "Makes sure it closes every game and app, also one that hangs.", (f"{len(self.hangs)} TO FIX", True), self.open_closing)] if self.hangs else []),
            ("undo", "Undo", "Puts your last change back the way it was.", (f"{len(self.past)} SAVED", False) if self.past else ("NOTHING YET", False), self.open_undo),
            ("help", "Help", "How everything works, and a way to reach the developer.", ("HOW TO", False), self.open_help),
        ]

    # ------------------------------------------------------------- multi-disc games
    def open_discs(self):
        self.show("Disc games", "Saves, settings and artwork come along", self.disc_items)

    def disc_items(self):
        picked = [f for f in self.found if f["on"]]
        items = []
        if picked:
            items.append({"label": f"Fix {len(picked)} game{'s' if len(picked) > 1 else ''}", "go": True,
                          "act": lambda: self.do(lambda: discs.fix(picked), "Making playlists...", True)})
        for f in self.found:
            items.append({"label": f["name"], "line": f["why"], "tag": discs.WANTED[f["system"]], "tick": None if f.get("stuck") else f["on"],
                          "warn": not f["on"], "act": lambda f=f: self.toggle_disc(f)})
        swap = {"label": helping.SWAP[0], "line": helping.SWAP[1], "help": True, "act": lambda: self.show_steps(*helping.SWAP)}
        for g in self.xbox:
            items.append({"label": g["name"], "line": "A full disc copy, which xemu can't start. This makes it ready", "tag": "Xbox", "warn": True, "act": lambda g=g: self.ask_xbox(g)})
        for g in self.loose:
            items.append({"label": g["name"], "line": "Loose files, which xemu can't start. This makes a disc of them", "tag": "Xbox", "warn": True, "act": lambda g=g: self.ask_xbox(g)})
        if self.big:
            items.append({"label": "Save drive space", "line": f"{len(self.big)} disc game{'s' if len(self.big) > 1 else ''}, {core.size_text(sum(g['size'] for g in self.big))} now", "help": True,
                          "act": lambda: self.show("Save drive space", "They become .chd files, which play the same", self.big_items)})
        return (items or [{"label": "Nothing to fix", "line": "No disc games here that need something.", "tick": None}]) + [swap]

    def ask_xbox(self, g):
        got = {}

        def go(keep):
            self.slowly(lambda say, stop: got.update(text=(images.build_xbox if "top" in g else images.fix_xbox)(g, keep, say, stop)), lambda: self.say(got["text"]), "Making it ready...")
        self.ask("Make it ready for xemu?", f"{g['name']}, {core.size_text(g['size'])}|" + ("It becomes one .iso file" if "top" in g else "The new file is usually smaller") + ". Keep the original too, so Undo can bring it back, or delete it to save room? "
                 "It's only deleted after the new one was checked.", ("Keep it", lambda: go(True)), ("Delete it", lambda: go(False)), ("Cancel", None))

    def big_items(self):
        picked, names = [g for g in self.big if g["on"]], core.system_titles()
        items = [{"label": f"Shrink {len(picked)}", "go": True, "act": lambda: self.ask_shrink(picked)}] if picked else []
        for g in self.big:
            items.append({"label": g["name"], "line": core.size_text(g["size"]), "tag": names.get(g["system"], g["system"]), "tick": g["on"], "act": lambda g=g: g.update(on=not g["on"])})
        return items or [{"label": "All done", "line": "No more games to shrink", "tick": None}]

    def ask_shrink(self, picked):
        got = {}
        self.ask("Shrink them?", f"{len(picked)} game{'s' if len(picked) > 1 else ''}, {core.size_text(sum(g['size'] for g in picked))} now. Big games can take half an hour each. Back stops it.|"
                 "Each new file is compared with the original, byte for byte. Only then the original is deleted, and Undo can't bring it back.",
                 ("Shrink", lambda: self.slowly(lambda say, stop: got.update(text=images.shrink(picked, say, stop)), lambda: self.tell("Save drive space", got["text"]), "Shrinking...")), ("Cancel", None))

    def toggle_disc(self, f):
        if f.get("stuck"):
            self.tell(f["name"], f"{f['why']}. Put the missing disc back, or delete the playlist: {f['playlist']}")
            return
        flip = lambda: (f.update(on=not f["on"]), self.fresh())
        if not f["on"] and "missing" in f["why"]:
            self.ask("Fix it without every disc?", f"{f['why']}. The game will stop when it asks for that one.", ("Fix it anyway", flip), ("Leave it", None), sel=1)
        elif not f["on"] and "check" in f["why"]:
            names = " / ".join(os.path.basename(d) for d in f["discs"])
            self.ask("Is this one game?", names, ("Yes, one game", flip), ("No", None))
        else:
            flip()

    # ------------------------------------------------------------- PC games and ports
    def open_ports(self):
        self.show("PC games & ports", "Copied in, but not ready to play yet. Undo puts everything back.", self.port_items)

    def port_items(self):
        picked, items, titles = [p for p in self.ports if p["on"]], [], core.system_titles()
        if picked:
            items.append({"label": f"Set up {len(picked)} game{'s' if len(picked) > 1 else ''}", "go": True,
                          "act": lambda: self.do(lambda: starters.fix(picked), "Setting up...", True)})
        for p in self.ports:
            act = (lambda p=p: self.pick_start(p)) if p["choices"] else (lambda p=p: (p.update(on=not p["on"]), self.fresh()))
            items.append({"label": p["name"], "line": p["why"], "tag": titles.get(p["system"], p["system"]), "tick": p["on"], "warn": not p["on"], "act": act})
        for k in self.packages:
            n = k["count"]
            items.append({"label": f"Turn {n} package{'s' if n > 1 else ''} into games", "line": f"{core.size_text(k['size'])} of .pkg files, with Batocera's own tool",
                          "tag": titles.get(k["system"], k["system"]), "new": k["new"], "act": lambda k=k: self.ask_packages(k)})
        if not items:
            items.append({"label": "Nothing to set up", "line": "Every game Omakasera knows about can be started.", "tick": None})
        if self.wingames:
            items.append({"label": "Windows games: parts and saves" if winparts.can_keep() else "Windows games: parts",
                          "line": "For a game that won't start" + (", or to keep its saves safe" if winparts.can_keep() else ""), "help": True,
                          "act": lambda: self.browse("Which game?", [("windows", "Windows")], lambda s: self.wingames, lambda s, g: self.open_windows(g))})
        items.append({"label": "What does it find?", "line": "Where games go, and which ones", "help": True, "act": lambda: self.tell(
            "What it finds", f"Copy a game's whole folder into its system's folder in roms on {SHARE}, then look again.|"
            "DOS, Windows, ScummVM, EasyRPG, PS3 and PS4 folders, Lindbergh|Quake 1 to 3, Doom 3, Half-Life, Duke Nukem 3D, Blood, Shadow Warrior|"
            "Laserdisc games like Dragon's Lair|Fallout 1 and 2, Jedi Knight, Medal of Honor, Descent, Keen, Jazz Jackrabbit|Sonic Mania, Sonic 3 A.I.R., Sonic 1, 2 and CD, Theme Hospital, and more")})
        items.append({"label": "Look again", "line": "After copying something in", "help": True, "act": lambda: self.do(lambda: None, "Looking...", True)})
        return items

    def open_windows(self, game):
        got = {}

        def look():
            got.update(uses=winparts.uses(game), added=winparts.added(game), saves=winparts.save_folders(game), kept=winparts.kept(game), ready=winparts.bottle(game))

        def items():
            out = []
            if not got["ready"]:
                return [{"label": "Start the game once first", "line": "Batocera makes its Windows then, even if the game itself doesn't start", "tick": None}]
            for part, title in got["uses"]:
                there = part in got["added"]
                out.append({"label": title, "line": "Added" if there else "Try this one last. Batocera's own .NET usually does" if part == "dotnet48" else "The game uses this. Batocera's own version of it is often enough", "tag": "PART", "tick": there,
                            **({} if there else {"act": lambda part=part, title=title: self.ask_part(game, part, title, look)})})
            if len(got["uses"]) < len(winparts.PARTS):
                out.append({"label": "Add another part", "line": "If a guide for the game names one", "help": True, "act": lambda: self.show("Which part?", game.stem, lambda: [
                    {"label": title, "line": part, "act": lambda part=part, title=title: self.ask_part(game, part, title, look)} for part, title, _ in winparts.PARTS if part not in dict(got["uses"])])})
            if not winparts.can_keep():
                return out
            if got["kept"]:
                out.append({"label": "Its saves are kept safe", "line": got["kept"].rsplit("/", 1)[-1] + ", in saves/windows", "tag": "SAVES", "tick": True})
            for place, size in got["saves"][:8] if not got["kept"] else ():
                out.append({"label": place.rsplit("/", 1)[-1], "line": f"{core.size_text(size)} in {place.rsplit('/', 2)[-2]}. Choose the one with its saves", "tag": "SAVES",
                            "act": lambda place=place: self.ask_keep(game, place, look)})
            if not got["kept"] and not got["saves"]:
                out.append({"label": "No saves found", "line": "Save in the game once, then look here again. Some games save in their own folder, which is safe already", "tick": None})
            return out
        self.job(look, lambda: self.show(game.stem, "Parts of Windows it uses" + (", and where it saves" if winparts.can_keep() else ""), items), "Looking at the game...")

    def ask_part(self, game, part, title, look):
        got = {}

        def done():
            self.back_to(game.stem)
            self.job(look, None, "One moment...")
            self.tell(title, got["text"])
        self.ask(f"Add {title}?", "Batocera's own winetricks downloads it from Microsoft or its maker, only for this game. Back stops it.|"
                 "Undo can't take it out." + (" If the game gets worse, delete its folder in system/wine-bottles, but move its saves out first." if game.suffix.lower() == ".pc" else ""),
                 ("Add it", lambda: self.slowly(lambda say, stop: got.update(text=winparts.add(game, part, title, say, stop)), done, f"Adding {title}...")), ("Cancel", None))

    def ask_keep(self, game, place, look):
        def go():
            text = winparts.keep_saves(game, place)
            look()
            return text
        self.ask("Keep these saves safe?", f"{place.rsplit('/', 1)[-1]}|They move to saves/windows at the next start, where backups and other versions of Wine find them. The game notices nothing.",
                 ("Yes", lambda: self.do(go, "One moment...")), ("Cancel", None))

    def pick_start(self, p):
        def choose(ops, label):
            self.pages.pop()
            p.update(ops=ops, on=True, why=f"Your pick: {label}")

        items = [{"label": label, "line": "The likeliest one" if not i and p["system"] in ("dos", "windows") else "", "act": lambda o=ops, n=label: choose(o, n)}
                 for i, (label, ops) in enumerate(p["choices"])]
        if p["on"]:
            items.append({"label": "Leave this game alone", "line": "", "help": True, "act": lambda: (self.pages.pop(), p.update(on=False))})
        self.show("What starts it?" if p["system"] in ("dos", "windows") else "Which one is it?", p["name"], lambda: items)

    def ask_packages(self, k):
        def go(keep):
            def progress(line):
                self.busy, self.dirty = self.fit(line, 13, self.W - 140, "pixel"), True
            self.do(lambda: starters.convert(k["system"], keep, progress), "Starting Batocera's tool...", True)

        self.ask("Turn packages into games?", "This runs the tool from Batocera's right-click menu. It can take a while, and needs about twice the packages' size as free space. "
                 "By itself it deletes the packages when it's done. Keep them, and you can undo it.",
                 ("Keep packages", lambda: go(True)), ("Delete them after", lambda: self.ask("Delete the packages after?", "Each one is deleted once its game is made. This can't be undone.",
                                                                                               ("Delete them after", lambda: go(False)), ("Cancel", None), sel=1)), ("Cancel", None))

    # ------------------------------------------------------------- texture packs
    def open_textures(self):
        self.show("HD texture packs", "Packs you downloaded: a .zip, .7z or unpacked folder", self.texture_items)

    def texture_items(self):
        items = []
        for p in self.waiting:
            name = textures.SYSTEMS[p["system"]]
            if p["problem"]:
                items.append({"label": p["name"], "line": p["problem"], "tag": name, "warn": True,
                              "act": lambda p=p: self.tell(p["name"], f"{p['problem']}. Check that it's in the right folder and finished copying.")})
            else:
                who = ", ".join(p["titles"].values()) or "Pick the game it's for"
                items.append({"label": p["name"], "line": f"For {who}" if p["titles"] else who, "tag": name, "new": True, "act": lambda p=p: self.ask_add(p)})
        for h in self.have:
            items.append({"label": h["title"], "line": f"{h['game']}  -  {'Off' if h['off'] else 'On'}", "tag": textures.SYSTEMS[h["system"]],
                          "tick": not h["off"], "act": lambda h=h: self.ask_have(h)})
        items.append({"label": "Get packs from the internet", "line": "From the pages of the people who made them", "help": True, "act": self.open_packs})
        items.append({"label": "Where do packs go?", "line": "Folders and how it works", "help": True, "act": lambda: self.tell(
            "Where packs go", "Download a texture pack made for your game and copy it, still zipped, to one of these folders on "
            f"{SHARE}:|updates_dlc/n64-content/textures|updates_dlc/ps2-content/textures|and so on, for nes, psx, psp, 3ds, gamecube and wii.|"
            "N64 and NES games are set to an emulator that shows packs, with the same saves.")})
        items.append({"label": "Look again", "line": "After copying something in", "help": True, "act": lambda: self.do(lambda: None, "Looking...")})
        return items

    def open_packs(self):
        got = {}

        def done():
            def items():
                return [{"label": o["game"], "line": f"{o['pack']}, by {o['maker']}", "tag": textures.SYSTEMS[o["system"]], "tick": o["have"],
                         "act": lambda o=o: self.pick_pack(o)} for o in got["offers"]] or [
                    {"label": "None for your games yet", "line": f"It knows {len(packs.MADE)} packs, for " + ", ".join(dict.fromkeys(textures.SYSTEMS[p[2]] for p in packs.MADE)), "tick": None}]
            self.show("Get packs", "Straight from the maker's own page", items)
        self.job(lambda: got.update(offers=packs.offers()), done, "Looking at your games...")

    def pick_pack(self, o):
        got = {}

        def done():
            new = got["new"]
            text = f"{o['pack']} {new['version']}, made by {o['maker']}|{core.size_text(new['size'])} from {packs.link(o['page']).removeprefix('https://')}"
            text += "|It replaces the pack that game has now. Undo brings the old one back." if o["have"] else ""
            text += "|This is a big one: it wants 8 GB of memory, and the first start can take minutes." if new["size"] > packs.BIG else ""
            self.ask(f"Get textures for {o['game']}?", text, ("Get it", lambda: (self.back_to("HD texture packs"), self.fetch_pack(o, new))), ("Cancel", None))
        self.job(lambda: got.update(new=packs.newest(o)), done, "Asking the maker's page...")

    def fetch_pack(self, o, new):
        got = {}
        self.slowly(lambda say, stop: got.update(text=packs.bring(o, new, say, stop)), lambda: self.say(got["text"]), "Downloading...")

    def ask_add(self, p):
        size = f"{p['count']:,} textures, {core.size_text(p['size'])}"
        if not p["games"]:
            self.pick_game(p)
            return
        who = ", ".join(p["titles"].values())
        same = [g for g in p["games"] if textures.has(p["system"], g)]
        text = f"{size}. " + ("It replaces the pack that game has now. Undo brings the old one back." if same else "It's switched on for you.")
        own = {g["id"] for g in self.games.get(p["system"], [])}
        if not any(g in own or any(o.startswith(g) for o in own if len(g) == 3) for g in p["games"]):
            text += f" You don't seem to have this version of the game ({', '.join(p['games'])}). If yours is from another region, pick your game instead."
        self.ask(f"Add textures for {who}?", text, ("Add it", lambda: self.add(p, p["games"])), ("Pick another game", lambda: self.pick_game(p)), ("Cancel", None))

    def add(self, p, games):
        def progress(percent):
            self.busy, self.dirty = f"Unpacking... {percent}%", True
        self.do(lambda: textures.add(p, games, progress), "Adding the pack...")

    def pick_game(self, p):
        seen, items = set(), []
        for g in self.games.get(p["system"], []):
            if g["id"] not in seen:
                seen.add(g["id"])
                items.append({"label": g["name"], "line": g["id"], "act": lambda g=g: self.picked(p, g)})
        if not items:
            self.tell("No games found", f"No {textures.SYSTEMS[p['system']]} game on this computer could be recognized, so there's nothing to put this pack on.")
            return
        self.show("Which game is it for?", p["name"], lambda: items)

    def picked(self, p, g):
        self.pages.pop()
        inside = next(iter(p["games"].values())) if len(p["games"]) == 1 else p["root"]
        p["titles"] = {g["id"]: g["name"]}
        self.add(p, {g["id"]: inside})

    def ask_have(self, h):
        flip = ("Turn on", True) if h["off"] else ("Turn off", False)
        self.ask(h["title"], "Compare it with the original look, or free up the space.",
                 (flip[0], lambda: self.do(lambda: textures.switch(h, flip[1]), "One moment...")),
                 ("Delete it", lambda: self.ask("Delete this pack?", f"The textures for {h['title']} are deleted for good. This can't be undone.",
                                                ("Delete", lambda: self.do(lambda: textures.remove(h) or "The pack is deleted", "Deleting...")), ("Keep it", None), sel=1)),
                 ("Cancel", None))

    # ------------------------------------------------------------- a GBA game in a DS game's second slot
    def open_slot2(self):
        self.show("GBA games in DS games", "Like the second slot of the first Nintendo DS", self.slot2_items)

    def slot2_items(self):
        items = []
        if not slot2.available():
            items.append({"label": "Not on this computer", "line": "Batocera has no melonDS here, the emulator that can do this.", "tick": None})
        elif lacking := slot2.missing_bios():
            items.append({"label": "DS system files are missing", "line": f"bios folder: {', '.join(lacking)}", "warn": True, "act": lambda: self.tell(
                "DS system files", f"melonDS needs these in the bios folder on {SHARE}:|{', '.join(lacking)}|They come from your own Nintendo DS. Omakasera can't supply them.")})
        elif not self.slots:
            items.append({"label": "No DS games found", "line": "They go in roms/nds, as .nds files", "tick": None})
        else:
            for g in self.slots:
                line = f"With {core.nice(g['gba'].name)}" if g["gba"] else f"Goes with {core.nice(g['good'][0][0].name)}" if g["good"] else "Second slot empty"
                items.append({"label": g["name"], "line": line, "tick": bool(g["gba"]), "new": bool(g["good"] and not g["gba"]), "act": lambda g=g: self.pick_cartridge(g)})
        items.append({"label": "What is this for?", "line": "Pokemon, Mega Man, Advance Wars and more", "help": True, "act": lambda: self.tell(
            "The second slot", "Some DS games look for a GBA game in the second slot. Pokemon Diamond, Pearl, Platinum, HeartGold and SoulSilver can bring Pokemon over from "
            "your GBA games. Mega Man ZX and Advance Wars: Dual Strike have extras.|Your GBA save is only read, so nothing leaves it. Both games usually have to be from the same region.")})
        return items

    def pick_cartridge(self, g):
        good, items = dict(g["good"]), []
        if g["gba"]:
            items.append({"label": "Take the cartridge out", "line": core.nice(g["gba"].name), "act": lambda: self.put_cartridge(g, None)})
        for gba in sorted(slot2.cartridges(), key=lambda p: p not in good):
            items.append({"label": core.nice(gba.name), "line": good.get(gba, ""), "new": gba in good, "act": lambda gba=gba: self.ask_cartridge(g, gba)})
        if not items:
            self.tell("No GBA games found", "They go in roms/gba, as .gba files or in a .zip.")
            return
        self.show("Which cartridge goes in?", g["name"], lambda: items)

    def ask_cartridge(self, g, gba):
        if core.emulator_of("nds", g["ds"].name)[0] == "melonds":
            self.put_cartridge(g, gba)
            return
        self.ask("Play it in melonDS?", f"{g['name']} will start in melonDS from now on, the emulator that can do this. Its normal save comes along. "
                 "Save states don't, so save inside the game first.", ("Yes", lambda: self.put_cartridge(g, gba)), ("Cancel", None))

    def put_cartridge(self, g, gba):
        self.pages.pop()
        self.do(lambda: slot2.link(g["ds"], gba) or (f"{core.nice(gba.name)} is in" if gba else "The slot is empty"), "One moment...")

    # ------------------------------------------------------------- cartridges, discs, hacks, translations and saves
    def open_hacks(self):
        self.show("Your own games", "From cartridges, discs, patches and other devices", self.hack_items)

    def hack_items(self):
        items = self.reader_items()
        if self.moves:
            new = sum(m["state"] == "new" for m in self.moves)
            items.insert(0, {"label": "Saves in another emulator", "line": f"{len(self.moves)} game{'s have' if len(self.moves) > 1 else ' has'} a save where the emulator doesn't look",
                             "tag": "SAVE", "new": bool(new), "act": self.open_moves})
        if self.copies:
            n = len(self.copies)
            items.insert(bool(self.moves), {"label": "The same game twice", "line": f"{n} game{'s are' if n > 1 else ' is'} here in several versions. Hide all but one", "tag": "GAMES", "act": self.open_copies})
        for p in self.hacks:
            line = p["problem"] or (f"Made: {Path(p['made']).stem}" if p["made"] else f"For {core.nice(p['game'][1].name)}" if p["game"] else "Choose which game it's for")
            items.append({"label": p["name"], "line": line, "tag": "PATCH", "tick": bool(p["made"]), "warn": bool(p["problem"]), "new": not p["made"] and not p["problem"],
                          **({} if p["problem"] else {"act": lambda p=p: self.pick_patch(p)})})
        for s in self.saves:
            line = s["why"] or (f"For {core.nice(s['game'][1].name)}" if s["game"] else "Choose which game it's for")
            items.append({"label": s["name"], "line": line, "tag": "SAVE", "tick": s["state"] == "in", "warn": s["state"] == "bad", "new": s["state"] == "new",
                          **({"act": lambda s=s: self.pick_save(s)} if s["state"] == "new" else {})})
        items.append({"label": "Where do patches and saves go?", "line": "Folders and which kinds", "help": True, "act": lambda: self.tell(
            "Where patches and saves go", f"Copy them to updates_dlc on {SHARE}:|patches: .ips, .bps, .ups, .xdelta or .ppf, zipped is fine|saves: .sav or .srm, for GB, GBA, NES, SNES and DS, "
            "and PS1 memory cards|Name a save like its game and it's found by itself.")})
        items.append({"label": "Look again", "line": "After copying something in, or changing the cartridge", "help": True, "act": lambda: self.do(lambda: None, "Looking...")})
        return items

    def open_copies(self):
        self.show("The same game twice", "Hides the other versions. Nothing is deleted", self.copy_items)

    def copy_items(self):
        picked, names, items = [c for c in self.copies if c["on"]], core.system_titles(), []
        count = sum(len(v["games"]) for c in picked for v in versions.leaving(c))
        if picked:
            items.append({"label": f"Hide {count}", "go": True, "act": lambda: self.ask_hide(picked, count)})
        if self.copies:
            items.append({"label": f"Keep {versions.NAMES[self.country[0]]} first", "line": "Choose this for another country", "help": True, "act": self.next_country})
        for c in self.copies:
            items.append({"label": c["name"], "line": versions.line(c), "tag": names.get(c["system"], c["system"]), "tick": c["on"], "warn": not c["on"], "act": lambda c=c: self.pick_version(c)})
        return items or [{"label": "All done", "line": "No game is in your list twice", "tick": True}]

    def next_country(self):
        order, own = ["us", "eu", "jp"], versions.countries()
        first = order[(order.index(self.country[0]) + 1) % 3]
        self.country = own if own[0] == first else (first, "ja" if first == "jp" else "en")
        self.copies = versions.scan(self.lists, *self.country)

    def pick_version(self, c):
        def choose(**new):
            self.pages.pop()
            c.update(new)
        items = [{"label": f"Keep {versions.told(v)}", "line": ", ".join(Path(g["path"]).name for g in v["games"]), "tick": i in c["stay"] and c["on"],
                  "act": lambda i=i: choose(stay=[i], on=bool(versions.leaving(c | {"stay": [i]})), why="your pick")} for i, v in enumerate(c["versions"])]
        self.show("Which one stays?", c["name"], lambda: items + [{"label": "Keep them all", "line": "Leave this game alone", "help": True, "act": lambda: choose(on=False)}])

    def ask_hide(self, picked, count):
        self.ask(f"Hide {count} version{'s' if count > 1 else ''}?", "They go out of your game list, and the files stay where they are. Undo brings them back.|"
                 "To see them for a moment, turn on Show hidden files in Batocera's own menu.",
                 ("Hide", lambda: self.do(lambda: versions.hide(picked, self.lists), "Hiding...")), ("Cancel", None))

    def open_moves(self):
        self.show("Saves in another emulator", "Save states stay behind: they only work in the emulator that made them", self.move_items)

    def move_items(self):
        items, names = [], core.system_titles()
        for m in self.moves:
            a, b = m["from"].name, m["to"].name
            line = {"new": f"{'Newer' if m['to'].files else 'Only'} in {a}. It starts in {b} now", "older": f"Also in {a}, but older. It starts in {b} now",
                    "first": f"In {a}. Save once in {b} first, so it makes a memory card"}[m["state"]]
            items.append({"label": m["name"], "line": line, "tag": names.get(m["system"], m["system"]).upper()[:14], "new": m["state"] == "new", "warn": m["state"] == "first",
                          **({} if m["state"] == "first" else {"act": lambda m=m: self.ask_move(m)})})
        return items or [{"label": "All done", "line": "Every game has the save you chose", "tick": True}]

    def ask_move(self, m):
        a, b = m["from"], m["to"]
        places = [str(p.relative_to(core.USERDATA)) for p in moves.targets(m)]
        text = f"{a.name}: {moves.told(a)}|" + (f"{b.name}: {moves.told(b)}|" if b.files else f"{b.name}: none yet|")
        text += f"A copy would go to {places[0]}{f' and {len(places) - 1} more' if len(places) > 1 else ''}. The one in {a.name} stays." if places else ""
        text += "|Controller Pak saves aren't copied. TPak2Game is for those." if m["system"] == "n64" else ""

        def go(fn):
            self.back_to("Saves in another emulator")
            self.do(lambda: fn(m), "One moment...")
        self.ask(f"Which save for {m['name']}?" if b.files else f"Copy the save for {m['name']}?", text,
                 (f"Use {a.name}'s" if b.files else "Copy it", lambda: go(moves.use)), (f"Keep {b.name}'s" if b.files else "Not this one", lambda: go(moves.keep)), ("Cancel", None),
                 sel=1 if m["state"] == "older" else 0)

    def reader_items(self):
        items = []
        for d in self.readers:
            new = sum(not g["have"] and not g["why"] for g in d["games"])
            line = d["note"] or (f"{new} new of {len(d['games'])} game{'s' if len(d['games']) > 1 else ''}" if d["games"] else "No game in it. Plug it in again with a cartridge in")
            items.append({"label": f"Cartridges on your {d['reader']}", "line": line, "tag": "CARTRIDGE", "new": bool(new), "warn": bool(d["note"]),
                          "act": lambda where=d["where"]: self.open_reader(where)})
        if self.gbx:
            items.append({"label": "Read a cartridge", "line": "With the GBxCart RW that's plugged in", "tag": "CARTRIDGE", "act": self.ask_gbx})
        for name in self.drives:
            items.append({"label": "Copy a disc", "line": "PS1, PS2, Saturn, Mega CD, PC Engine CD and more", "tag": "DISC", "act": lambda name=name: self.open_disc(name)})
        for s, on in self.direct:
            if on or self.drives:
                short = playdisc.SHORT[s]
                items.append({"label": f"Play {short} discs from the drive", "line": f"{playdisc.NAME} is in your {short} games" if on else f"Adds {playdisc.NAME} to your {short} games. Nothing is copied",
                              "tag": "DISC", "tick": on, "act": lambda s=s, on=on: self.do(lambda: playdisc.switch(s, not on), "One moment...")})
        if not items:
            items.append({"label": "Copy a cartridge or a disc", "line": "Which readers and drives work", "help": True, "act": lambda: self.tell(
                "Copy your own games", "Plug one of these in, then choose Look again:|A CD or DVD drive|An OSCR's SD card, a Joey Jr, a Retrode2 or a GBxCart RW|"
                "The game goes to its system's folder in roms.")})
        return items

    def slowly(self, fn, done, busy, look=None):
        """A job that takes a while and that Back can stop. fn gets a way to say how far it is, and the stop sign.
        look: what to look at again after it, instead of everything."""
        def say(text):
            if not self.stop.is_set():
                self.busy, self.dirty = text, True

        def work():
            try:
                fn(say, self.stop)
            finally:
                if look:                                       # no return in here: that would swallow what went wrong
                    look()
                else:
                    say("Looking...")
                    self.found = discs.scan()
                    self.rescan()
        self.stop.clear()
        self.job(work, done, busy)
        self.can_stop = True

    def name_it(self, text, then):
        def go(new):
            new = tools.clean(new)
            if new:
                then(new.title().replace("'S", "'s") if new.islower() else new)
            else:
                self.say("It needs a name")
        self.writer = {"title": "Name the game", "ask": "For a game on several discs, end with: disc 1", "text": text, "key": (0, 0), "done": go}

    def open_reader(self, where):
        def items():
            games = next((d["games"] for d in self.readers if d["where"] == where), [])
            titles, new = core.system_titles(), [g for g in games if not g["have"] and not g["why"]]
            out = []
            if len(new) > 1:
                out.append({"label": f"Copy all {len(new)} new games", "line": "With their saves, where you have none yet", "go": True, "act": lambda: self.ask_all(new)})
            for g in games:
                line = g["why"] or (f"In your list as {core.nice(Path(g['have']).name)}" if g["have"] else core.size_text(g["size"]) + (", with a save" if g["save"] else ""))
                out.append({"label": g["name"], "line": line, "tag": titles.get(g["system"], g["system"]), "tick": bool(g["have"]), "warn": bool(g["why"]),
                            "new": not g["have"] and not g["why"], **({} if g["why"] else {"act": lambda g=g: self.ask_cart(g, g["name"])})})
            return out or [{"label": "No game in the reader", "line": "Put a cartridge in, plug the reader in again, then look again.", "tick": None}]
        note = next((d["note"] for d in self.readers if d["where"] == where), "")
        self.show("Your cartridges", note or "The cartridge is only read, never written to.", items)

    def ask_cart(self, g, name):
        names = core.system_titles()
        self.ask("Copy this game?", f"{name}|For {names.get(g['system'], g['system'])}, {core.size_text(g['size'])}" + (", with its save." if g["save"] else "."),
                 ("Copy it", lambda: self.copy_cart(g, name)), ("Change the name", lambda: self.name_it(name, lambda new: self.ask_cart(g, new))), ("Cancel", None))

    def copy_cart(self, g, name):
        got = {}

        def done():
            text = {True: "The game's own checksum is right.", False: "Careful: the game's checksum isn't right. If it doesn't work, clean the cartridge's contacts and copy it again. "
                    "Some later prints and homemade cartridges never add up.", None: "Start it to check that it works."}[got["right"]]
            text += {"placed": "|Its save came along.", "same": "|You already have its save.", "other": "|Its save is a kind Omakasera can't use yet, so that stays on the reader."}.get(got["save"], "")
            if got["save"] == "there":
                self.ask(f"{core.nice(name)} is ready", f"{text}|You already have a save for it. Use the cartridge's instead? Undo brings yours back.",
                         ("Keep mine", None), ("Use the cartridge's", lambda: self.do(lambda: carts.swap_save(g, got["game"]), "One moment...")))
            else:
                self.tell(f"{core.nice(name)} is ready", text)
        self.slowly(lambda say, stop: got.update(carts.bring(g, name, say, stop)), done, "Reading the game...")

    def ask_all(self, new):
        got = {}

        def done():
            n, bad = got["all"]
            text = f"{n} of {len(new)} games are in your list now."
            self.tell("Copied", text + (f"|These don't add up. Clean their contacts and read them again: {', '.join(bad[:6])}{' and more' if len(bad) > 6 else ''}" if bad else ""))
        self.ask("Copy them all?", f"{len(new)} games, {core.size_text(sum(g['size'] for g in new))}. Saves you already have here stay as they are.",
                 ("Copy them", lambda: self.slowly(lambda say, stop: got.update(all=carts.bring_all(new, say, stop)), done, "Reading the games...")), ("Cancel", None))

    def ask_gbx(self):
        def go(advance):
            got = {}
            self.slowly(lambda say, stop: got.update(game=carts.flashgbx(advance, self.gbx, say, stop)), lambda: self.ask_cart(got["game"], got["game"]["name"]), "Reading the game...")
        self.ask("Which kind of cartridge?", "Put it in the reader first. It's only read, never written to.",
                 ("Game Boy", lambda: go(False)), ("Game Boy Advance", lambda: go(True)), ("Cancel", None))

    def open_disc(self, name):
        got = {}

        def done():
            disc = got["disc"]
            if disc["no"]:
                self.tell("This disc can't be copied", disc["no"])
            else:
                self.which_disc(disc)
        self.job(lambda: got.update(disc=drive.look(name)), done, "Looking at the disc...")

    def which_disc(self, disc):
        def of(system):
            if disc["name"]:
                self.ask_disc(disc, system, disc["name"])
            else:
                self.name_it("", lambda new: self.ask_disc(disc, system, new))
        if disc["system"]:
            of(disc["system"])
        else:
            items = [{"label": n, "line": "", "act": lambda s=s: (self.pages.pop(), of(s))} for s, n in drive.systems()]
            self.show("Which system is it from?", "Omakasera can't tell from the disc", lambda: items)

    def ask_disc(self, disc, system, name):
        got = {}

        def done():
            self.tell(f"{core.nice(name)} is ready", "|".join(got["notes"] or ["Start it to check that it works."]))
        self.ask("Copy this disc?", f"{name}|{drive.SYSTEMS[system]}{', ' + disc['code'] if disc['code'] else ''}|It can take half an hour. Back stops it.",
                 ("Copy it", lambda: self.slowly(lambda say, stop: got.update(drive.bring(disc, system, name, say, stop)), done, "Reading the disc...")),
                 ("Change the name", lambda: self.name_it(name, lambda new: self.ask_disc(disc, system, new))), ("Cancel", None))

    def pick_patch(self, p):
        if p["game"]:
            self.ask_patch(p, *p["game"], True)
        else:
            names = core.system_titles()
            self.browse("Which system is it for?", [(s, names.get(s, s)) for s in patches.systems()], patches.games, lambda s, g: self.check_patch(p, s, g))

    def check_patch(self, p, system, game):
        got = {}
        self.job(lambda: got.update(fits=patches.fits(p, system, game)), lambda: self.ask_patch(p, system, game, got["fits"]), "Comparing...")

    def ask_patch(self, p, system, game, fits):
        sure = {True: "It's the right version of the game.", False: "Careful: the patch's notes list another version of this game, so it may not work."}.get(
            fits, "Omakasera will check whether it fits." if p["kind"] not in (".ips", ".ebp", ".ppf") else "This kind of patch can't always tell whether it fits, so try the game afterwards.")

        def progress(text):
            self.busy, self.dirty = text, True
        self.ask("Make the patched game?", f"{patches.title(p, game)}|{sure}|{core.nice(game.name)} stays as it is.",
                 ("Make it", lambda: (self.back_to("Your own games"), self.do(lambda: f"{patches.make(p, system, game, progress)} is ready", "Patching..."))), ("Cancel", None))

    def pick_save(self, s):
        if s["game"]:
            self.ask_save(s, *s["game"])
        else:
            names = core.system_titles()
            self.browse("Which system is it from?", [(x, names.get(x, x)) for x in s["systems"]], saves.games, lambda x, g: self.ask_save(s, x, g))

    def ask_save(self, s, system, game):
        place = saves.place(system, game)
        there = place and place.exists()
        self.ask("Use this save?", f"For {core.nice(game.name)}. " + ("The save it has now is put aside, and Undo brings it back." if there else "It has no save yet."),
                 ("Use it", lambda: (self.back_to("Your own games"), self.do(lambda: saves.bring(s, system, game), "One moment..."))), ("Cancel", None), sel=1 if there else 0)

    def back_to(self, title):
        while self.pages and self.pages[-1]["title"] != title:
            self.pages.pop()

    def browse(self, title, systems, games, then):
        """Choose a system, then a game, which can be found by typing a part of its name."""
        def of(system, name):
            found = games(system)

            def page(some, note):
                items = [{"label": core.nice(g.name), "line": g.name, "act": lambda g=g: then(system, g)} for g in some]
                if len(found) > 12:
                    items.insert(0, {"label": "Find by name", "line": f"{len(found)} games", "help": True, "act": lambda: search()})
                self.show("Which game?", note, lambda: items or [{"label": "No games here", "line": "", "tick": None}])

            def search():
                def go(text):
                    some = [g for g in found if all(w in g.name.lower() for w in text.lower().split())]
                    if some:
                        page(some, f"{name}: {text}")
                    else:
                        self.say("No game has that in its name")
                self.writer = {"title": "Find a game", "ask": "A part of its name", "text": "", "key": (0, 0), "done": go}
            page(found, name)
        if len(systems) == 1:
            of(*systems[0])
        elif systems:
            items = [{"label": name, "line": "", "act": lambda s=s, name=name: of(s, name)} for s, name in systems]
            self.show(title, "", lambda: items)
        else:
            self.tell("No games found", "There's no game here that this could be for.")

    # ------------------------------------------------------------- why won't it start?
    def open_doctor(self):
        got = {}

        def done():
            names, start = got["systems"], got["last"]
            last = start and (start["system"], start["game"])
            if last:
                self.ask("Which game?", f"The last one you started was {core.nice(last[1].name)}." + (f"|{start['trouble'][0]}." if start["trouble"] else ""), ("That one", lambda: self.examine(*last)),
                         ("Another one", lambda: self.browse("Which system?", names, doctor.games, self.examine)), ("Cancel", None))
            else:
                self.browse("Which system?", names, doctor.games, self.examine)
        self.job(lambda: got.update(systems=doctor.systems(), last=doctor.last_start()), done, "Looking at your games...")

    def examine(self, system, game):
        got = {}

        def progress(text):
            self.busy, self.dirty = text, True

        def done():
            items = [{"label": o["name"], "line": o["line"], "warn": o["bad"], "tag": o.get("tag") or ("PROBLEM" if o["bad"] else "MAYBE"),
                      "act": (lambda o=o: self.do(o["fix"], "One moment...") or self.pages.pop()) if o["fix"] else (lambda o=o: self.tell(o["name"], o["line"]))} for o in got["found"]]
            if not any(o["bad"] for o in got["found"]):
                items.insert(0, {"label": "The game's files look fine", "line": "Try another emulator: hold the button on the game, then its advanced options.", "tick": True})
            if game.suffix.lower() == ".chd" and not any(o["bad"] for o in got["found"]):
                items.append({"label": "Check the whole disc", "line": "Reads every byte, which takes a few minutes", "act": lambda: self.do(lambda: doctor.whole_disc(game), "Reading the whole disc...")})
            items.append({"label": "Send to the developer", "line": "If this doesn't help", "help": True, "act": self.open_report})
            self.show(core.nice(game.name), "What could keep it from starting", lambda: items)
        self.job(lambda: got.update(found=doctor.look(system, game, self.ports, progress)), done, "Checking...")

    # ------------------------------------------------------------- updates and DLC
    def open_wiiu(self):
        self.show("Updates & DLC", "Omakasera has each emulator put them where they belong", self.wiiu_items)

    def cia_items(self):
        new = [c for c in self.cias if c["state"] == "new"]
        what = {"update": "Update", "dlc": "DLC"}
        lines = {"new": "Ready to install", "in": "Installed", "older": "A newer one is installed", "bad": "Not a 3DS update or DLC, or not finished copying"}

        def progress(text):
            self.busy, self.dirty = self.fit(text, 13, self.W - 140, "pixel"), True
        if new:
            yield {"label": f"Install {len(new)} for 3DS", "go": True, "act": lambda: self.do(lambda: threeds.install(new, progress), "Installing...")}
        for c in self.cias:
            yield {"label": c["label"], "line": lines[c["state"]], "tag": f"3DS {what[c['kind']]}", "tick": c["state"] == "in", "warn": c["state"] == "bad"}

    def wiiu_items(self):
        w, items = self.wiiu or {"move": [], "ready": [], "linked": True}, []
        what = {"update": "Update", "dlc": "DLC"}
        if w["move"] or (w["ready"] and not w["linked"]):
            n = len(w["move"])
            items.append({"label": f"Move {n} to the right place" if n else "Use them in Cemu", "go": True,
                          "act": lambda: self.do(lambda: wiiu.fix(w), "Setting up...")})
        for t in w["move"]:
            place = "games folder" if str(wiiu.GAMES) in t["path"] else "wrong folder"
            items.append({"label": t["label"], "line": f"{what[t['kind']]}, in the {place} now", "tag": what[t["kind"]], "warn": True})
        for t in w["ready"]:
            version = f"Version {t['version']}" if t["version"] else "Ready"
            items.append({"label": t["label"], "line": version + (" (older than another one here, not used)" if t["older"] else ""),
                          "tag": what[t["kind"]], "tick": w["linked"] and not t["older"]})
        items += self.cia_items()
        new = [s for s in self.sony if s["state"] == "new"]
        if new:
            names = " and ".join(", ".join(sony.SYSTEMS[k] for k in sony.SYSTEMS if any(s["system"] == k for s in new)).rsplit(", ", 1))
            items.append({"label": f"Install {len(new)} for {names}", "go": True, "act": lambda: self.ask_sony(new)})
        for s in self.sony:
            items.append({"label": s["label"], "line": (f"Version {s['version']}. " if s["version"] else "") + s["why"], "tag": f"{sony.SYSTEMS[s['system']]} {what[s['kind']]}",
                          "tick": s["state"] == "in", "warn": s["state"] == "bad"})
        ready = [f for f in self.firmware if f["state"] == "new"]
        for f in self.firmware:
            act = (lambda: self.ask_firmware(ready)) if f["state"] == "new" else (lambda f=f: self.tell(f["name"], firmware.HOW[f["kind"]] + f"|Copy it to the bios folder on {SHARE}, then look again.")) if f["state"] == "gone" else None
            items.append({"label": f["name"], "line": f["line"], "tag": "FIRMWARE", "new": f["state"] == "new", "warn": f["state"] == "gone", "tick": True if f["state"] == "wait" else None, **({"act": act} if act else {})})
        items.append({"label": "Where do they go?", "line": "Folders and how it works", "help": True, "act": lambda: self.tell(
            "Where updates and DLC go", f"In updates_dlc on {SHARE}, each system has a folder, such as wiiu-content or psp-content. "
            "Inside are updates and dlc.|Wii U: the folder with code, content and meta in it|" + ("3DS: decrypted .cia|" if threeds.available() else "") + f"PS3{' and PS4' if sony.has_ps4() else ''}: .pkg|PS Vita: .zip or .vpk|PSP: the folder with the game's ID as its name, or a zip of it|"
            "Xbox 360 and Switch have managers of their own.")})
        items.append({"label": "Look again", "line": "After copying something in", "help": True, "act": lambda: self.do(lambda: None, "Looking...")})
        return items

    def ask_firmware(self, ready):
        got = {}
        self.ask("Install it?", " and ".join(f["name"] for f in ready) + "|The emulator does this itself. It takes a few minutes, and Undo can't take it out.",
                 ("Install", lambda: self.slowly(lambda say, stop: got.update(text=firmware.install(ready, say, stop)), lambda: self.tell("Firmware", got["text"]), "Installing...")), ("Cancel", None))

    def ask_sony(self, new):
        got = {}
        big = any(s["system"] == "ps4" and s["kind"] == "update" or s["system"] == "ps3" for s in new)
        self.ask("Install them?", f"{len(new)} file{'s' if len(new) > 1 else ''}, {core.size_text(sum(os.path.getsize(s['path']) for s in new))}. Back stops it." +
                 ("|An update for a PS3 or PS4 game can become part of the game itself, and Undo can't take that out. Keep the file if you may want the old version back." if big else ""),
                 ("Install", lambda: self.slowly(lambda say, stop: got.update(text=sony.install(new, say, stop)), lambda: self.tell("Updates & DLC", got["text"]), "Installing...")), ("Cancel", None))

    # ------------------------------------------------------------- controllers
    def open_pads(self):
        self.show("Controllers", "Plug one in, then choose it. Others already work by themselves.", self.pad_items)

    def pad_items(self):
        items = []
        for p in self.pads:
            tick = {"ready": True, "ours": True, "yours": True}.get(p["state"])
            items.append({"label": p["label"] + (f" x{p['count']}" if p["count"] > 1 else ""), "line": p["why"], "tick": tick,
                          "tag": {"new": "SET UP", "wrong": "FIX", "helper": "SET UP"}.get(p["state"], ""), "hot": True,
                          "warn": p["state"] in ("wrong", "unknown", "helper"), "act": lambda p=p: self.pick_pad(p)})
        if not self.pads:
            items.append({"label": "Nothing to set up", "line": "No raphnet adapter or Steam Controller is plugged in.", "tick": None})
        if self.can_pair:
            items.append({"label": "Pair a Switch 2 GameCube controller", "line": "Wireless. Experimental", "act": self.ask_switch2})
        items.append({"label": "Look again", "line": "After plugging something in", "help": True, "act": lambda: self.do(lambda: None, "Looking...")})
        items.append({"label": "What works?", "line": "Adapters and controllers", "help": True, "act": lambda: self.tell(
            "What works",
            "raphnet's USB adapters for NES, SNES, N64, GameCube, Saturn, Dreamcast, PlayStation, Wii Classic, 3DO, Jaguar and Vectrex controllers, "
            "and Valve's 2015 and 2026 Steam Controllers, and Nintendo's GameCube controller for the Switch 2, wireless. Other controllers are set up in the main menu, under Controller Settings.")})
        return items

    def ask_switch2(self):
        got = {}
        self.ask("Pair it?", "This is new, and nobody has tried it with a real controller yet. It has no rumble, and one works at a time. A small helper runs in the background, and Undo turns it off.|"
                 "Choose Pair, then hold the small Sync button until the lights move. You may have to pair it with your Switch 2 again later.",
                 ("Pair", lambda: self.slowly(lambda say, stop: got.update(text=pads.pair_switch2(say, stop)), lambda: self.tell("Controllers", got["text"] + "."), "Starting Bluetooth...")), ("Not now", None))

    def pick_pad(self, p):
        state, label = p["state"], p["label"]
        if state in ("ready", "asleep"):
            self.tell(label, p["why"] + ".")
        elif state == "unknown":
            self.tell(label, "Omakasera doesn't know this one yet. Set it up in the main menu under Controller Settings, and send a report from Help so it can be added.")
        elif state == "helper":
            self.ask("Use the helper?", "This Batocera's Linux has no driver for the 2026 Steam Controller, so it only acts as a mouse. Batocera 44 has one, and updating "
                     "is the better way. Until then, a small helper can make it a gamepad. It's new, and runs in the background while it's on.",
                     ("Turn it on", lambda: self.do(pads.turn_on_helper, "Starting the helper...")), ("Not now", None))
        elif state in ("yours", "ours"):
            self.ask("Set it up again?", ("You set this one up yourself. This replaces your buttons, and Undo brings them back." if state == "yours" else
                                          "It's set up already. Do it again to choose another hotkey or controller."),
                     ("Set it up again", lambda: self.which_pad(p)), ("Leave it", None), sel=1)
        else:
            self.which_pad(p)

    def which_pad(self, p):
        if p["family"] == "GC and N64":
            self.ask("Which controller is in it?", "This adapter takes both, and their buttons are different.",
                     ("N64", lambda: self.pad_hotkey(p, "N64")), ("GameCube", lambda: self.pad_hotkey(p, "GC")))
        else:
            self.pad_hotkey(p, p["family"])

    def pad_hotkey(self, p, kind):
        choices = pads.HOTKEYS.get(kind, ())
        go = lambda hotkey: self.pad_n64(p, hotkey) if kind == "N64" else self.set_pad(p, kind, hotkey, 0)
        if not choices:
            go(None)
            return
        self.ask("Pick a hotkey", f"This controller has no Select button. Hotkey + Start closes a game, so one button has to do both jobs. {choices[0][0]} is used least.",
                 *[(name, lambda h=h: go(h)) for name, h in choices], ("None", lambda: go("none")))

    def pad_n64(self, p, hotkey):
        n = max(2, p["count"])
        self.ask("Use it in N64 games?", f"Batocera has an N64 layout that puts the C buttons and Z in the right place. It goes by player, so it's turned on for players 1 to {n}. "
                 "Say no if you play N64 games with another kind of controller.",
                 ("Yes", lambda: self.set_pad(p, "N64", hotkey, n)), ("No", lambda: self.set_pad(p, "N64", hotkey, 0)))

    def set_pad(self, p, kind, hotkey, n64):
        got = {}

        def work():
            got["text"] = pads.set_up(p, kind, hotkey, n64)
            self.rescan()

        self.job(work, lambda: self.tell("It's set up", ("Press a button on it to connect it again" if p["family"] == "Switch 2" and p["device"]["bus"] == 5 else "Unplug it and plug it back in") + ", so the menu picks it up."
                 + (" This adapter's buttons are only known from Windows so far. If one is wrong, please send a report from Help." if p.get("untried") else "")), "Setting it up...")

    # ------------------------------------------------------------- help, and reaching the developer
    def open_help(self):
        self.show("Help", "Choose something to see the steps", self.help_items)

    def help_items(self):
        items = [{"label": "Send to the developer", "line": "Something is wrong, or you tried something and it works", "go2": True, "act": self.open_report},
                 {"label": "Why won't this game start?", "line": "Checks a game for the usual causes", "act": self.open_doctor},
                 {"label": "Check my arcade games", "line": "Finds the ones that can't start, and why", "act": self.open_arcade}]
        items += [{"label": name, "line": line, "act": lambda t=(name, line, steps): self.show_steps(*t)} for name, line, steps in helping.topics()]
        return items + [{"label": f"Omakasera {update.version()}" + (f" on Batocera {core.batocera()}" if core.batocera() < 999 else ""), "line": "github.com/rmach89/Omakasera", "help": True, "act": lambda: self.tell(
            "About", "Omakase means \"I'll leave it to you\". Unofficial, and not made by the Batocera team. Free software, GPL-2.0-or-later. "
            "Controller buttons partly from SDL's community database and Linux's open drivers.")}]

    # ------------------------------------------------------------- arcade games
    def open_arcade(self):
        got = {}

        def done():
            found, fine = got["found"]
            ready = [g for g in found if g["fix"]]

            def fix(some):
                self.slowly(lambda say, stop: got.update(text=arcade.fix_all(some)), after, "Fixing...")

            def fix_ready():
                stay = [g for g in ready if not g.get("far")]
                note = arcade.staying(ready)
                if not (warning := arcade.leaving(ready)):
                    return self.ask(f"Fix {len(ready)} game{'s' if len(ready) > 1 else ''}?", note, ("Fix", lambda: fix(ready)), ("Cancel", None)) if note else fix(ready)
                warning = f"{note}|{warning}" if note else warning
                self.ask(f"Fix {len(ready)} game{'s' if len(ready) > 1 else ''}?", warning + (f"|The other {len(stay)} stay{'s' if len(stay) == 1 else ''} on {'its' if len(stay) == 1 else 'their'} drive." if stay else ""), *([(f"Fix only {len(stay)}", lambda: fix(stay))] if stay else []),
                         (f"Fix {'all ' if len(ready) > 1 else ''}{len(ready)}", lambda: fix(ready)), ("Cancel", None), sel=0 if stay else 1)

            def about(g):
                text = f"{g['path'].name}: {g['name']}|{re.sub(r' ?Choose this to [^.]*[.]', '', g['line'])}"
                if g["fix"]:
                    warning, note = arcade.leaving([g]), arcade.staying([g])
                    self.ask(g["title"], text + "".join(f"|{x}" for x in (note, warning) if x), ("Fix it", lambda: fix([g])), ("Cancel", None), sel=1 if warning else 0)
                else:
                    self.tell(g["title"], text)

            def after():
                self.pages.pop()
                self.tell("Arcade games", got["text"] + ". Undo puts each one back.")

            def items():
                out = [{"label": f"Fix {len(ready)} game{'s' if len(ready) > 1 else ''}", "line": "The ones that only need a setting, a name or another folder", "go": True,
                        "act": fix_ready}] if ready else []
                out += [{"label": g["title"], "line": f"{g['name']}. {re.sub(r' ?Choose this to [^.]*[.]', '', g['line'])}", "tag": "Can be fixed" if g["fix"] else "", "warn": g["bad"], "act": lambda g=g: about(g)} for g in found]
                return out or [{"label": "Every game has what it needs" if fine else "No arcade games to check", "line": "" if fine else "They go in the mame, fbneo or neogeo folder, as .zip", "tick": bool(fine) or None}]
            self.show("Arcade games", f"{fine} {'is' if fine == 1 else 'are'} fine" + (f", {len(found)} need{'s' if len(found) == 1 else ''} a look" if found else ""), items)
        self.slowly(lambda say, stop: got.update(found=arcade.look(say, stop)), done, "Reading the lists...")

    def show_steps(self, name, line, steps):
        items = []
        for i, step in enumerate(steps, 1):
            tip = step.startswith("Tip:")
            step = step.removeprefix("Tip:").strip()
            items.append({"text": step[0].upper() + step[1:], "mark": "TIP" if tip else str(i)})
        self.show(name, line, lambda: items)

    def open_report(self):
        got = {}

        def done():
            if got["ready"]:
                self.show("Send to the developer", "What is it about?", self.report_items)
            else:
                self.tell("Not available yet", f"Reports from Omakasera can't be received yet. Until then, you can write one at {report.ISSUES}.")

        self.job(lambda: got.update(ready=report.ready()), done, "Checking...")

    def report_items(self):
        return [{"label": name, "line": line, "act": lambda n=name: self.report_kind(n)} for name, line in report.PROBLEMS]

    def report_kind(self, name):
        self.ask(name, "What do you want to tell?", ("It doesn't work", lambda: self.report_words(name, None)),
                 ("It works!", lambda: self.report_words(name, True)), ("Cancel", None))

    def report_words(self, name, worked):
        problem = report.title(name, worked)
        self.writer = {"title": problem, "ask": "What happened? What did you expect?" if worked is None else "What did you try it with?", "text": "", "key": (0, 0),
                       "done": lambda text: self.report_check(problem, text)}

    def report_check(self, problem, text):
        got = {}

        def done():
            lines = report.preview(problem, report.hide_private(text, report.private_values()), got["found"]).split("\n")
            items = [{"label": "Send", "go": True, "act": lambda: self.report_send(problem, text, got["found"])}]
            items += [{"text": line or " ", "mark": "", "plain": True} for part in lines for line in self.wrap(part, 12, self.W - 110)][:900]
            self.show("Check it first", "All of this becomes public on GitHub. Names, logins and addresses are hidden.", lambda: items)

        self.job(lambda: got.update(found=report.collect()), done, "Collecting...")

    def report_send(self, problem, text, found):
        got = {}

        def done():
            self.pages = self.pages[:1]
            self.tell("Thank you!", f"It was sent as number {got['sent'][0]}. Answers show up at {report.ISSUES}/{got['sent'][0]}")

        self.job(lambda: got.update(sent=report.send(problem, text, found)), done, "Sending...")

    # the on-screen keyboard
    def keys(self):
        return [list(row) for row in LETTERS] + [["Space", "Delete", "Done"]]

    def write_act(self, a):
        w, rows = self.writer, self.keys()
        r, c = w["key"]
        if a in ("up", "down"):
            r2 = (r + (1 if a == "down" else -1)) % len(rows)
            c = min(2, c // 4) if r2 == 4 and r != 4 else min(9, c * 4) if r == 4 and r2 != 4 else c
            w["key"] = (r2, c)
        elif a in ("left", "right"):
            w["key"] = (r, (c + (1 if a == "right" else -1)) % len(rows[r]))
        elif a == "ok":
            self.type_key(rows[r][c])
        elif a == "l1":
            self.type_key("Delete")
        elif a == "back":
            self.writer = None

    def type_key(self, key):
        w = self.writer
        if key == "Done":
            self.writer = None
            w["done"](w["text"].strip())
        elif key == "Delete":
            w["text"] = w["text"][:-1]
        elif len(w["text"]) < report.MAX_DETAILS:
            w["text"] += " " if key == "Space" else key

    def typed(self, e):
        """A real keyboard writes straight into it."""
        self.dirty = True
        if e.key == pygame.K_ESCAPE:
            self.writer = None
        elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.type_key("Done")
        elif e.key == pygame.K_BACKSPACE:
            self.type_key("Delete")
        elif e.unicode and e.unicode.isprintable():
            self.type_key(e.unicode)

    # ------------------------------------------------------------- splash videos
    def open_splash(self):
        self.show("Splash videos", "Batocera plays one when it starts. With several, it picks one at random", self.splash_items)

    def look_splash(self):
        self.splash, self.past = splash.scan(), core.history()

    def splash_items(self):
        items, why = [], splash.trouble()
        if why:
            items.append({"label": "Batocera won't play them", "line": why, "warn": True, "act": lambda: self.tell("Batocera won't play them", why + ".")})
        items.append({"label": "Get more splash videos" if self.splash else "Get a splash video", "go2": True, "act": self.open_videos,
                      "line": f"Below are only the {len(self.splash)} you have. This lists all there are" if self.splash else "Watch it first, then decide"})
        for v in self.splash or []:
            name, by = splash.title(v["name"])
            items.append({"label": name, "line": (f"By {by}, " if by else "") + core.size_text(v["size"]), "tick": True, "act": lambda v=v, name=name: self.pick_mine(v, name)})
        if not self.splash:
            items.append({"label": "None of your own yet", "line": "Batocera plays the one that comes with it", "tick": None})
        return items

    def pick_mine(self, v, name):
        self.ask(name, "Batocera can play this one when it starts.", ("Watch", lambda: self.watch(v["path"], lambda: self.pick_mine(v, name))),
                 ("Take it out", lambda: self.slowly(lambda say, stop: self.say(splash.remove(v)), None, "One moment...", self.look_splash)), ("Cancel", None))

    def open_videos(self):
        got = {}

        def ready():
            new = sum(not had for had in got["had"])
            got["offers"] = [o for _, o in sorted(zip(got["had"], got["offers"]), key=lambda pair: pair[0])]    # the new ones first, and they stay put while this is open
            self.show("Get a splash video", f"{len(got['offers'])} to choose from" + ("" if new == len(got["offers"]) else f". The {new} you don't have come first" if new else ". You have them all"), items)

        def items():
            out, new = [], [o for o in got["offers"] if not splash.here(o, self.splash or [])]
            if len(new) > 1:
                out.append({"label": f"Download all {len(new)}" + ("" if len(new) == len(got["offers"]) else " you don't have"), "line": core.size_text(sum(o["size"] for o in new)), "go": True,
                            "act": lambda: self.ask_videos(new)})
            for o in got["offers"]:
                name, by = splash.title(o["name"])
                out.append({"label": name, "line": (f"By {by}, " if by else "") + core.size_text(o["size"]), "tick": bool(splash.here(o, self.splash or [])),
                            "act": lambda o=o, name=name: self.pick_video(o, name)})
            return out or [{"label": "None right now", "line": "Look again later", "tick": None}]
        def look():
            got["offers"] = splash.offers()
            got["had"] = [bool(splash.here(o, self.splash or [])) for o in got["offers"]]
        self.job(look, ready, "Getting the list...")

    def ask_videos(self, new):
        got = {}

        def done():
            n, bad, why = got["all"]
            text = f"{n} {'video is' if n == 1 else 'videos are'} in."
            if bad:
                text += f"|{len(bad)} didn't come in right: {', '.join(bad[:6])}{' and more' if len(bad) > 6 else ''}. Try again later."
            if why and why != "Stopped.":
                text += f"|{why}"
            self.tell("Stopped" if why == "Stopped." else "Not all of them" if why or bad else "All in", text + ("|Choose Download all again to go on with the rest." if why else ""))
        self.ask("Download them all?", f"{len(new)} videos, {core.size_text(sum(o['size'] for o in new))}. Back stops it and keeps the ones that are in.|"
                 "Batocera then picks one at random each time it starts. One Undo takes these out again.",
                 ("Download", lambda: self.slowly(lambda say, stop: got.update(all=splash.add_all(new, say, stop)), done, "Getting the videos...", self.look_splash)), ("Cancel", None))

    def pick_video(self, o, name, seen=None):
        """seen: what was shown, once it was watched."""
        mine = splash.here(o, self.splash or [])
        if mine:
            self.pick_mine(mine, name)
            return
        got, text = {}, f"{core.size_text(o['size'])} to download. Watch plays it straight from the internet."
        if seen:
            long = seen.path and splash.seconds(seen.path)             # not known when it was closed halfway
            text = (f"It's {long} seconds long. " if long else "") + "Batocera's menu opens when the video ends, or after 90 seconds."
        text += "|You have others in, so Batocera picks one of them each time." if self.splash else ""

        def watch():
            def after():
                self.pick_video(o, name, got["showing"])
            self.slowly(lambda say, stop: got.update(showing=splash.show(o, say, stop)), lambda: setattr(self, "player", (got["showing"], after)),
                        "Getting the video...", self.look_splash)
        self.ask(f"Use {name}?" if seen else name, text, *[("Use it", lambda: self.slowly(lambda say, stop: self.say(splash.add(o, say, stop)), None, "Getting the video...", self.look_splash)),
                                                          ("Watch again" if seen else "Watch", watch)][::1 if seen else -1], ("Cancel", None))

    def watch(self, path, after):
        """Show a video that's here on the whole screen. after: what to ask when it's done."""
        showing = splash.Showing()
        try:
            showing.path, showing.player = path, splash.play(path)
        except core.Problem as e:
            self.tell("That didn't work", str(e))
        else:
            self.player = (showing, after)

    def watched(self):
        """Called all the time while a video plays."""
        showing, after = self.player
        if showing.player.poll() is None:
            self.ended = None
            return
        self.ended = self.ended or time.time()
        if not (showing.path or showing.trouble or showing.closed.is_set() or showing.player.returncode) and time.time() - self.ended < 1:
            return                                             # the last bit is still coming in
        ours, code = showing.closed.is_set() or showing.player.returncode == splash.CLOSED, showing.player.returncode
        showing.closed.set()
        self.player, self.ended, self.dirty = None, None, True
        if code and not ours:                                  # closed by us, it ends with a number too
            core.log(f"mpv ended with {code}: {splash.said()}")
            self.tell("That didn't work", "Batocera's video player closed with an error. Send a report from Help, and the reason goes along.")
        elif showing.trouble and not ours:
            self.tell("That didn't work", showing.trouble)
        elif not ours and showing.cut_short():
            core.log(f"mpv ended after {time.time() - showing.began:.0f} seconds, {'with' if showing.path else 'without'} the whole video: {splash.said()}")
            self.tell("It stopped too early", "The video ended before its end. Try again, or press Use it, which downloads all of it first.")
        else:
            after()

    # ------------------------------------------------------------- Hotkey + Start
    def open_closing(self):
        self.show("Hotkey + Start", "Press it once to close as usual, and again to make it close", self.closing_items)

    def closing_items(self):
        if not self.hangs:
            return [{"label": "Hotkey + Start closes everything", "line": "If something stays open, wait 3 seconds and press it again", "tick": True}]
        items = [{"label": "Make everything close", "go": True, "act": self.ask_closing}]
        return items + [{"label": h["name"], "line": h["line"], "warn": True} for h in self.hangs]

    def ask_closing(self):
        broken = any(h["kind"] == "broken" for h in self.hangs)
        self.ask("Fix Hotkey + Start?", "The first press closes a game as it does now. If it's still there after 3 seconds, press it again, and it's made to close. What you didn't save is lost then.|"
                 "This changes Batocera's button files, not your games. " + ("Damaged ones are put aside. " if broken else "") + "Undo puts them back.",
                 ("Fix", lambda: self.do(lambda: closing.fix(self.hangs), "Fixing...")), ("Cancel", None))

    # ------------------------------------------------------------- undo
    def open_undo(self):
        self.show("Undo", "Goes back one change at a time, newest first", self.undo_items)

    def undo_items(self):
        items = []
        for i, h in enumerate(self.past):
            when = time.strftime("%b %d, %H:%M", time.localtime(h["time"]))
            items.append({"label": h["title"], "line": when, "tag": "Undo" if not i else "", "dim": bool(i),
                          "act": (lambda h=h: self.ask("Undo this?", h["title"], ("Undo", lambda: self.undo(h)), ("Cancel", None))) if not i else
                          (lambda: self.say("Undo the newest one first"))})
        return items or [{"label": "Nothing to undo", "line": "Everything Omakasera changes shows up here.", "tick": None}]

    def undo(self, h):
        def work():
            core.check_idle()
            left = core.undo(h["file"])
            core.menu_call("/reloadgames")
            return " ".join(left) or "It's back the way it was"
        self.do(work, "Putting it back...", True)

    # ------------------------------------------------------------- input
    def safely(self, fn, *args):
        """Something nobody thought of shouldn't close the app: say so, and write down what it was."""
        try:
            return fn(*args)
        except Exception:
            core.log(f"gui: {traceback.format_exc()}")
            self.tell("That didn't work", f"Something unexpected went wrong. Details are in {core.LOG}.")

    def act(self, a):
        self.dirty = True
        if self.player:
            if a in ("ok", "back"):
                self.player[0].close()
            return
        if self.busy and self.can_stop and a == "back" and not self.stop.is_set():
            self.stop.set()
            self.busy = "Stopping..."
        if self.busy or not a:
            return
        if self.dialog:
            d, n = self.dialog, len(self.dialog["options"])
            if a in ("left", "up"):
                d["sel"] = (d["sel"] - 1) % n
            elif a in ("right", "down"):
                d["sel"] = (d["sel"] + 1) % n
            elif a in ("ok", "back"):
                self.dialog = None
                fn = d["options"][d["sel"]][1] if a == "ok" else None
                if fn:
                    fn()
            return
        if self.writer:
            self.write_act(a)
            return
        if not self.pages:
            if a in ("up", "down"):
                self.home = (self.home + (1 if a == "down" else -1)) % len(self.cards())
            elif a == "ok":
                self.cards()[self.home][4]()
            elif a == "back":
                self.running = False
            return
        page = self.pages[-1]
        n = len(page["items"])
        step = {"up": -1, "down": 1, "l1": -6, "r1": 6}.get(a)
        if step:
            page["sel"] = (page["sel"] + step) % n if abs(step) == 1 else max(0, min(n - 1, page["sel"] + step))
        elif a == "ok":
            fn = page["items"][page["sel"]].get("act")
            if fn:
                fn()
                self.fresh()
        elif a == "back":
            self.pages.pop()

    def click(self, pos):
        for rect, fn in reversed(self.buttons):
            if rect.collidepoint(pos):
                self.dirty = True
                if not self.busy:
                    fn()
                return

    # ------------------------------------------------------------- drawing
    def font(self, size, kind=""):
        """kind: "pixel" for headings, "label" for names, "" for reading."""
        px = max(9, round(size * self.s))
        if (px, kind) not in self.fonts:
            own = str(core.HERE / f"{kind}.ttf")
            path = own if kind and os.path.exists(own) else next((f"{d}/DejaVuSans-Bold.ttf" for d in FONT_DIRS if os.path.exists(f"{d}/DejaVuSans-Bold.ttf")), None)
            self.fonts[px, kind] = pygame.font.Font(path, px)
        return self.fonts[px, kind]

    def box(self, x, y, w, h):
        s = self.s
        return pygame.Rect(round(x * s), round(y * s), round(w * s), round(h * s))

    def width(self, text, size, kind=""):
        return self.font(size, kind).size(plain(text))[0] / self.s

    def fit(self, text, size, w, kind=""):
        if self.width(text, size, kind) <= w:
            return text
        dots = "..." if kind else "…"
        while text and self.width(text + dots, size, kind) > w:
            text = text[:-1]
        return text.rstrip() + dots

    def text(self, text, x, y, size=16, color=INK, kind="", w=None, align="left", shadow=EDGE):
        text = plain(text)
        if kind == "label" and any(ord(c) > 0x24F for c in text):    # the pixel letters are Latin only
            kind, size = "", size * .66
        key = (text, size, color, kind, w, shadow)
        if key not in self.words:
            if len(self.words) > 500:
                self.words.clear()
            shown = self.fit(text, size, w, kind) if w else text
            font, d = self.font(size, kind), max(1, round(size * self.s / 13))
            face = font.render(shown, kind != "pixel", color)
            img = pygame.Surface((face.get_width() + d, face.get_height() + d), pygame.SRCALPHA)
            img.blit(font.render(shown, kind != "pixel", shadow), (d, d))
            img.blit(face, (0, 0))
            self.words[key] = img
        img = self.words[key]
        px = x * self.s - (img.get_width() / 2 if align == "center" else img.get_width() if align == "right" else 0)
        self.screen.blit(img, (round(px), round(y * self.s)))

    def wrap(self, text, size, w, kind=""):
        lines = []
        for part in text.split("|"):
            line = ""
            for word in part.split():
                while self.width(word, size, kind) > w:        # a long path
                    cut = next(n for n in range(len(word), 0, -1) if n == 1 or self.width(word[:n], size, kind) <= w)
                    if line:
                        lines.append(line)
                        line = ""
                    lines.append(word[:cut])
                    word = word[cut:]
                trial = f"{line} {word}".strip()
                if line and self.width(trial, size, kind) > w:
                    lines.append(line)
                    line = word
                else:
                    line = trial
            lines.append(line)
        return lines

    def frame(self, x, y, w, h, color, fill=None, border=2.5, glow=False):
        """A box with stepped corners, the way old consoles drew them."""
        rc = self.box(x, y, w, h)
        key = ("frame", rc.size, color, fill, border, glow)
        if key not in self.plates:
            if len(self.plates) > 160:
                self.plates.clear()
            b = max(2, round(border * self.s))
            pad = 3 * b if glow else 0
            img = pygame.Surface((rc.w + 2 * pad, rc.h + 2 * pad), pygame.SRCALPHA)
            if glow:
                for i, a in ((3, 26), (2, 46), (1, 80)):
                    pygame.draw.rect(img, (*color, a), (pad - i * b, pad - i * b, rc.w + 2 * i * b, rc.h + 2 * i * b), border_radius=2 * b)
            W, H, o = rc.w, rc.h, pad
            for grow, c in ((0, color), (b, (*(fill or WELL), 255))):
                g = grow
                pygame.draw.rect(img, c, (o + 2 * b, o + g, W - 4 * b, H - 2 * g))
                pygame.draw.rect(img, c, (o + b + g, o + b, W - 2 * b - 2 * g, H - 2 * b))
                pygame.draw.rect(img, c, (o + g, o + 2 * b, W - 2 * g, H - 4 * b))
            self.plates[key] = (img, pad)
        img, pad = self.plates[key]
        self.screen.blit(img, (rc.x - pad, rc.y - pad))
        return rc

    def picture(self, name, x, y, size):
        px = max(1, round(size * self.s / 16))
        key = ("dots", name, px)
        if key not in self.plates:
            img = pygame.Surface((16 * px, 16 * px), pygame.SRCALPHA)
            for j, row in enumerate(PICTURES[name]):
                for i, c in enumerate(row):
                    if DOTS[c]:
                        img.fill(DOTS[c], (i * px, j * px, px, px))
            self.plates[key] = img
        self.screen.blit(self.plates[key], (round(x * self.s), round(y * self.s)))

    def tick(self, x, y, on, size=26):
        self.frame(x, y, size, size, GREEN if on else (96, 104, 150), (14, 60, 40) if on else NIGHT, 2)
        if on:
            p = [((x + size * a) * self.s, (y + size * b) * self.s) for a, b in ((.26, .52), (.44, .72), (.76, .3))]
            pygame.draw.lines(self.screen, GREEN, False, p, max(2, round(size * .13 * self.s)))

    def tag(self, text, right, y, color, size=9):
        w = self.width(text, size, "pixel") + 18
        self.frame(right - w, y, w, 24, color, shade(color, .3), 2)
        self.text(text, right - w / 2, y + 12 - size * .5, size, INK, "pixel", align="center")
        return w

    def moving(self):
        """Seconds since the start, for everything that blinks or moves."""
        return time.time() - self.born

    def behind(self):
        """The cabinet, the stars and the grid that rolls towards you."""
        self.screen.blit(self.backdrop, (0, 0))
        t, hole = self.moving(), self.screen_box
        for x, y, phase in self.stars:
            v = .35 + .65 * abs(math.sin(t * .8 + phase))
            d = max(1, round(1.6 * self.s))
            self.screen.fill(tuple(int(c * v) for c in (170, 190, 255)), (round(x * self.s), round(y * self.s), d, d))
        top = self.horizon() * self.s
        depth = hole.bottom - top
        for i in range(9):
            k = ((i + t * .45) % 9) / 9
            y = round(top + depth * k ** 2.4)
            c = tuple(int(v * (.25 + .6 * k)) for v in (190, 44, 170))
            pygame.draw.line(self.screen, c, (hole.x, y), (hole.right - 1, y), max(1, round(self.s * (.7 + k))))

    def marquee(self):
        """The lit sign on top, with its running lights."""
        w, h, t = self.W - 40, self.top - 20, self.moving()
        self.frame(20, 8, w, h, GOLD, (46, 12, 66), 3)
        px = round((h - 14) * self.s)
        if hasattr(self, "icon"):
            key = ("icon", px)
            if key not in self.plates:
                self.plates[key] = pygame.transform.smoothscale(self.icon, (px, px))
            self.screen.blit(self.plates[key], (round(34 * self.s), round(15 * self.s)))
        mid = 34 + h + (w - h - 20) / 2
        room = w - h - 60
        size = next((n for n in (40, 36, 32, 28, 24) if self.width("OMAKASERA", n, "pixel") <= room), 20)
        for dx, dy, c in ((-1.5, 0, PINK), (1.5, 0, CYAN)):
            self.text("OMAKASERA", mid + dx, 8 + h / 2 - size * .78 + dy, size, c, "pixel", align="center")
        self.text("OMAKASERA", mid, 8 + h / 2 - size * .78, size, CREAM, "pixel", align="center")
        self.text("LEAVE IT TO ME", mid, 8 + h / 2 + size * .46, 11, GOLD, "pixel", align="center")
        n = int(w // 26)
        for i in range(n):
            for y, k in ((8, i), (8 + h, -i)):
                on = int(t * 6 + k) % 3 == 0
                c = (round((20 + 13 + i * (w - 26) / max(1, n - 1)) * self.s), round(y * self.s))
                pygame.draw.circle(self.screen, EDGE, c, max(2, round(4.4 * self.s)))
                pygame.draw.circle(self.screen, (255, 244, 190) if on else (150, 86, 20), c, max(2, round(3.2 * self.s)))

    def hints(self, items):
        """The arcade buttons under the screen, lit by position so it's right for any pad's letters."""
        x, y = 40, self.H - 26
        for which, name, label, action in items:
            start, color, down = x, LIT[which], 0
            c, r = (round((x + 15) * self.s), round((y + down) * self.s)), 15 * self.s
            pygame.draw.circle(self.screen, EDGE, (c[0], c[1] + round(2 * self.s)), round(r + 2 * self.s))
            pygame.draw.circle(self.screen, shade(color, .5), (c[0], c[1] + round(1.5 * self.s)), round(r))
            pygame.draw.circle(self.screen, color, c, round(r - 2 * self.s))
            pygame.draw.circle(self.screen, shade(color, 1.55), (c[0] - round(4 * self.s), c[1] - round(5 * self.s)), round(3.4 * self.s))
            x += 40
            self.text(label, x, y - 7, 13, CREAM, "pixel")
            x += self.width(label, 13, "pixel") + 10
            self.text(name, x, y - 6, 11, (222, 190, 150))
            x += self.width(name, 11) + 34
            self.buttons.append((self.box(start, y - 20, x - start - 24, 40), lambda a=action: self.act(a)))
        # the arrows of the D-pad, for people who don't know which way things go
        px, py = self.W - 58, y
        for dx, dy in ((0, 0), (0, -10), (0, 10), (-10, 0), (10, 0)):
            self.screen.fill((36, 30, 34), self.box(px + dx - 5.4, py + dy - 5.4, 10.8, 10.8))
        self.text("MOVE", px - 20, y - 5, 10, CREAM, "pixel", align="right")

    def draw(self):
        self.buttons = []
        self.behind()
        self.screen.set_clip(self.screen_box)
        if self.pages:
            self.draw_page(self.pages[-1])
        else:
            self.draw_home()
        if self.writer:
            self.buttons = []
            self.dim()
            self.draw_writer()
        if self.toast:
            w = min(self.W - 90, self.width(self.toast, 15) + 48)
            self.frame((self.W - w) / 2, self.low - 52, w, 38, GREEN, (10, 48, 34), 2.5, glow=True)
            self.text(self.toast, self.W / 2, self.low - 43, 15, INK, w=w - 30, align="center")
        if self.dialog or self.busy:
            self.dim()
            self.buttons = []
        if self.busy:
            w = max(300, self.width(self.busy, 13, "pixel") + 70)
            y = (self.top + self.low) / 2
            self.frame((self.W - w) / 2, y - 42, w, 84, CYAN, NIGHT, 3, glow=True)
            self.text(self.busy, self.W / 2, y - 18, 13, INK, "pixel", align="center")
            for i in range(8):                                 # a row of lights while it works
                on = int(self.moving() * 8) % 8 >= i
                self.screen.fill(CYAN if on else (34, 44, 90), self.box(self.W / 2 - 68 + i * 17, y + 12, 13, 9))
        elif self.dialog:
            self.draw_dialog()
        self.screen.set_clip(None)
        self.screen.blit(self.glass, self.screen_box)
        self.marquee()
        if self.busy:
            if self.can_stop and not self.stop.is_set():
                self.hints([(self.back, "Esc", "STOP", "back")])
        elif self.dialog or self.pages or self.writer:
            self.hints([(self.ok, "Enter", "PRESS" if self.writer else "SELECT", "ok"), (self.back, "Esc", "BACK", "back")])
        else:
            self.hints([(self.ok, "Enter", "SELECT", "ok"), (self.back, "Esc", "QUIT", "back")])
            self.text(self.version, self.W - 78 - self.width("MOVE", 10, "pixel") - 24, self.H - 31, 10, CREAM, "pixel", align="right")
        pygame.display.flip()

    def dim(self):
        key = ("dim", self.screen_box.size)
        if key not in self.plates:
            veil = pygame.Surface(self.screen_box.size, pygame.SRCALPHA)
            veil.fill((4, 2, 18, 178))
            self.plates[key] = veil
        self.screen.blit(self.plates[key], self.screen_box)

    def draw_home(self):
        cards, t = self.cards(), self.moving()
        x0, y0, room = 38, self.top + 40, self.low - self.top - 74
        wide = self.W - 76
        side = min(270, wide * .34)
        w, row = wide - side - 16, min(56, room / len(cards))
        self.text("SELECT A JOB", x0 + 4, self.top + 17, 11, CYAN, "pixel")
        for i, (pic, name, line, (status, alert), fn) in enumerate(cards):
            y, on = y0 + i * row, i == self.home
            color = GOLD if on else (74, 66, 140)
            rc = self.frame(x0, y, w, row - 6, color, (70, 22, 92) if on else (16, 12, 44), 3 if on else 2, glow=on)
            self.buttons.append((rc, lambda i=i, fn=fn: (setattr(self, "home", i), fn())))
            size = row - 20
            real = max(1, size * self.s // 16) * 16 / self.s     # pictures only grow in whole dots
            self.picture(pic, x0 + 14 + (size - real) / 2, y + (row - 6 - real) / 2, real + .01)
            right = x0 + w - 12
            if self.wiiu is not None:
                right -= self.tag(status, right, y + (row - 30) / 2, RED if alert else (92, 100, 170), 8) + 10
            shift = 3 * abs(math.sin(t * 4)) if on else 0
            self.text(name, x0 + size + 26 + shift, y + (row - 6) / 2 - 14, 26, INK if on else CREAM, "label", w=right - x0 - size - 28)
        # the cabinet's little instruction card for what's selected
        pic, name, line, _, _ = cards[self.home]
        sx, h = x0 + w + 16, row * len(cards) - 6
        self.frame(sx, y0, side, h, PINK, NIGHT, 2.5)
        big = min(120, h * .4)
        self.picture(pic, sx + (side - big) / 2, y0 + 18 + 3 * math.sin(t * 2), big)
        y = y0 + big + 34
        for part in self.wrap(name.upper(), 11, side - 24, "pixel"):
            self.text(part, sx + side / 2, y, 11, GOLD, "pixel", align="center")
            y += 17
        y += 6
        for part in self.wrap(line, 13, side - 28):
            if y < y0 + h - 34:
                self.text(part, sx + side / 2, y, 13, INK, align="center")
            y += 18

    def draw_page(self, page):
        self.text(self.fit(page["title"].upper(), 17, self.W - 90, "pixel"), 42, self.top + 17, 17, GOLD, "pixel")
        self.text(page["note"], 42, self.top + 42, 13, INK, w=self.W - 90)
        items, y0, bottom = page["items"], self.top + 68, self.low - 14
        tall = [self.height(it) for it in items]
        top, sel = page["top"], page["sel"]
        top = min(top, sel)
        while sum(tall[top:sel + 1]) > bottom - y0 and top < sel:
            top += 1
        while top and sum(tall[top - 1:]) <= bottom - y0:
            top -= 1
        page["top"], y, last = top, y0, len(items)
        for i in range(top, len(items)):
            if y + tall[i] > bottom + 4:
                last = i
                break
            self.draw_row(page, i, y, tall[i])
            y += tall[i]
        if top or last < len(items):
            h = bottom - y0
            self.frame(self.W - 46, y0, 14, h, (74, 66, 140), NIGHT, 2)
            self.screen.fill(GOLD, self.box(self.W - 42, y0 + 4 + (h - 8) * top / len(items), 6, max(14, (h - 8) * (last - top) / len(items))))

    def height(self, it):
        if it.get("plain"):
            return 18
        return len(self.wrap(it["text"], 15, self.W - 170)) * 21 + 20 if "text" in it else 58

    def draw_row(self, page, i, y, h):
        it, on = page["items"][i], i == page["sel"]
        full = self.W - 96
        if it.get("plain"):
            self.text(it["text"], 46, y, 12, INK if on else MUTED)
            return
        if "text" in it:
            self.frame(40, y, full, h - 6, GOLD if on else (74, 66, 140), (16, 12, 44), 2)
            self.text(it["mark"], 66, y + 13, 14 if len(it["mark"]) < 3 else 9, CYAN if it["mark"] == "TIP" else GOLD, "pixel", align="center")
            for n, line in enumerate(self.wrap(it["text"], 15, self.W - 170)):
                self.text(line, 94, y + 8 + n * 21, 15, INK)
            return
        green = it.get("go")
        color = GOLD if on else GREEN if green else CYAN if it.get("go2") else (74, 66, 140)
        rc = self.frame(40, y, full, h - 6, color, (12, 78, 50) if green else (70, 22, 92) if on else (16, 12, 44), 3 if on else 2, glow=on)
        self.buttons.append((rc, lambda: (page.update(sel=i), self.act("ok"))))
        if green:
            self.text(it["label"].upper(), 40 + full / 2, y + (h - 6) / 2 - 7, 14, INK, "pixel", align="center")
            return
        x, right = 58, 40 + full - 12
        if it.get("tick") is not None:
            self.tick(54, y + 13, it["tick"])
            x = 92
        if it.get("tag"):
            hot = it.get("hot") or it["tag"] == "Undo"
            right -= self.tag(it["tag"].upper(), right, y + 14, RED if hot else (92, 100, 170), 8) + 10
        if it.get("new"):
            right -= self.tag("ADD", right, y + 14, GREEN, 8) + 10
        self.text(it["label"], x, y + 3, 25, MUTED if it.get("dim") else CYAN if it.get("help") or it.get("go2") else INK, "label", w=right - x)
        self.text(it.get("line", ""), x, y + 30, 12, ORANGE if it.get("warn") else MUTED, w=right - x)

    def draw_dialog(self):
        d = self.dialog
        w = min(self.W - 70, 720)
        lines, title = self.wrap(d["text"], 15, w - 60), self.wrap(d["title"], 15, w - 60, "pixel")
        h = 40 + len(title) * 22 + len(lines) * 21 + 74
        x, y = (self.W - w) / 2, max(self.top + 8, (self.top + self.low - h) / 2)
        self.frame(x, y, w, h, PINK, NIGHT, 3, glow=True)
        ty = y + 22
        for line in title:
            self.text(line, self.W / 2, ty, 15, GOLD, "pixel", align="center")
            ty += 22
        ty += 8
        for line in lines:
            self.text(line, self.W / 2, ty, 15, CYAN if line.startswith("updates_dlc/") else INK, align="center")
            ty += 21
        n = len(d["options"])
        size = next((s for s in (12, 11, 10, 9, 8) if all(self.width(o[0].upper(), s, "pixel") + 26 <= (w - 40) / n - 10 for o in d["options"])), 8)
        bw = min(230, (w - 40 - 10 * (n - 1)) / n)
        bx = (self.W - n * bw - 10 * (n - 1)) / 2
        for i, (label, fn) in enumerate(d["options"]):
            on = i == d["sel"]
            rc = self.frame(bx, y + h - 60, bw, 42, GOLD if on else (92, 100, 170), (112, 28, 96) if on else (22, 18, 58), 3 if on else 2, glow=on)
            self.text(label.upper(), bx + bw / 2, y + h - 39 - size * .5, size, INK, "pixel", w=bw - 12, align="center")
            self.buttons.append((rc, lambda i=i: (d.update(sel=i), self.act("ok"))))
            bx += bw + 10

    def draw_writer(self):
        w = self.writer
        x, y, wide = 40, self.top + 14, self.W - 80
        high = self.low - self.top - 28
        self.frame(x, y, wide, high, PINK, NIGHT, 3)
        self.text(self.fit(w["title"].upper(), 12, wide - 40, "pixel"), x + 20, y + 16, 12, GOLD, "pixel")
        self.text(w["ask"], x + 20, y + 38, 13, INK, w=wide - 40)
        self.frame(x + 18, y + 60, wide - 36, 74, CYAN, (10, 14, 40), 2)
        lines = self.wrap(w["text"] + ("_" if int(self.moving() * 2) % 2 else " "), 14, wide - 64)[-3:]
        for i, line in enumerate(lines):
            self.text(line, x + 32, y + 68 + i * 20, 14, INK)
        rows = self.keys()
        ky, step = y + 144, (high - 154) / 5
        for r, row in enumerate(rows):
            kw = (wide - 36) / len(row)
            for c, k in enumerate(row):
                on = w["key"] == (r, c)
                rc = self.frame(x + 18 + c * kw, ky + r * step, kw - 6, step - 6, GOLD if on else (74, 66, 140), (112, 28, 96) if on else (22, 18, 58), 2.5 if on else 2)
                self.text(k.upper() if len(k) > 1 else k, x + 18 + c * kw + kw / 2 - 3, ky + r * step + (step - 6) / 2 - 6, 11 if len(k) > 1 else 13, INK, "pixel", align="center")
                self.buttons.append((rc, lambda r=r, c=c: (w.update(key=(r, c)), self.type_key(self.keys()[r][c]))))


class Pads:
    """Gamepads the way they're set up in Batocera, else through SDL's own list. By position rather than letter: the
    bottom button chooses and the right one goes back, as in Batocera's menu, unless they're switched there."""
    BUTTONS = {0: "ok", 1: "back", 9: "l1", 10: "r1", 11: "up", 12: "down", 13: "left", 14: "right"}
    PLAIN = {0: "ok", 1: "back", 4: "l1", 5: "r1"}
    NAMES = {"b": "ok", "a": "back", "pageup": "l1", "pagedown": "r1", "up": "up", "down": "down", "left": "left", "right": "right"}
    FILES = ("/tmp/es_input_players.cfg", str(core.CONFIGS / "emulationstation/es_input.cfg"), "/usr/share/emulationstation/es_input.cfg")

    def __init__(self):
        from pygame._sdl2 import controller
        self.lib, self.open, self.maps, self.axes = controller, {}, {}, {}
        controller.init()
        pygame.joystick.init()
        self.held, self.next = None, 0
        self.swap = {"ok": "back", "back": "ok"} if swapped_buttons() else {}

    @classmethod
    def batocera_map(cls, guid):
        plain = lambda text: text[:4] + "0000" + text[8:]      # newer SDL puts a checksum of the name in there
        for file in cls.FILES:
            try:
                configs = list(ET.parse(file).getroot().iter("inputConfig"))
            except (OSError, ET.ParseError):
                continue
            for config in configs:
                if plain(config.get("deviceGUID", "")) != plain(guid):
                    continue
                found = {}
                for item in config.iter("input"):
                    action, kind = cls.NAMES.get(item.get("name")), item.get("type")
                    if action and kind in ("button", "hat"):
                        found[kind, int(item.get("id" if kind == "button" else "value", -1))] = action
                if {"ok", "back"} <= set(found.values()):
                    return found
        return None

    def add(self, index):
        try:
            js = pygame.joystick.Joystick(index)
            own = self.batocera_map(js.get_guid())
            mapped = not own and self.lib.is_controller(index)
            self.open[js.get_instance_id()] = (self.lib.Controller(index) if mapped else js, mapped)
            self.maps[js.get_instance_id()] = own
        except (pygame.error, ValueError, AttributeError) as e:
            core.log(f"pad {index}: {e}")

    def handle(self, e):
        own, mapped = self.maps.get(getattr(e, "instance_id", None)), self.open.get(getattr(e, "instance_id", None), (None, False))[1]
        if e.type == pygame.JOYDEVICEADDED:
            self.add(e.device_index)
        elif e.type == pygame.JOYDEVICEREMOVED:
            self.open.pop(e.instance_id, None)
            self.held = None
        elif e.type in (pygame.JOYBUTTONUP, pygame.CONTROLLERBUTTONUP):
            self.held = None
        elif e.type == pygame.JOYBUTTONDOWN and own:
            return self.press(own.get(("button", e.button)))
        elif e.type == pygame.JOYHATMOTION and own:
            return self.press(own.get(("hat", {(0, 1): 1, (1, 0): 2, (0, -1): 4, (-1, 0): 8}.get(tuple(e.value)))))
        elif e.type == pygame.CONTROLLERBUTTONDOWN:
            return self.press(self.BUTTONS.get(e.button))
        elif e.type == pygame.JOYBUTTONDOWN and not mapped:
            return self.press(self.PLAIN.get(e.button))
        elif e.type == pygame.JOYHATMOTION and not mapped:
            return self.press({(0, 1): "up", (0, -1): "down", (-1, 0): "left", (1, 0): "right"}.get(tuple(e.value)))
        elif e.type == pygame.JOYAXISMOTION and e.axis in (0, 1):
            old = self.axes.get((e.instance_id, e.axis), 0)
            new = 0 if abs(e.value) < .4 else old if abs(e.value) < .6 else (1 if e.value > 0 else -1)
            self.axes[e.instance_id, e.axis] = new
            if new != old:
                return self.press({(0, -1): "left", (0, 1): "right", (1, -1): "up", (1, 1): "down"}.get((e.axis, new)))
        return None

    def press(self, action):
        action = self.swap.get(action, action)
        self.held = action if action in ("up", "down") else None
        self.next = time.time() + .4
        return action

    def repeat(self):
        if self.held and time.time() >= self.next:
            self.next = time.time() + .09
            return self.held
        return None


KEYS = {pygame.K_UP: "up", pygame.K_DOWN: "down", pygame.K_LEFT: "left", pygame.K_RIGHT: "right", pygame.K_PAGEUP: "l1",
        pygame.K_PAGEDOWN: "r1", pygame.K_RETURN: "ok", pygame.K_KP_ENTER: "ok", pygame.K_SPACE: "ok",
        pygame.K_ESCAPE: "back", pygame.K_BACKSPACE: "back"}


def main():
    pygame.display.init()
    pygame.font.init()
    pygame.display.set_caption(core.NAME)
    size = re.fullmatch(r"(\d+)x(\d+)", os.environ.get("OMK_WINDOW", ""))
    screen = pygame.display.set_mode(tuple(map(int, size.groups())) if size else (0, 0), 0 if size else pygame.FULLSCREEN)
    pygame.key.set_repeat(400, 90)
    try:
        pads = Pads()
    except (ImportError, pygame.error) as e:
        core.log(f"no gamepad support: {e}")
        pads = None
    app, clock = App(screen), pygame.time.Clock()
    while app.running:
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                app.running = False
            elif e.type == pygame.KEYDOWN and app.writer and not app.busy and e.key not in (pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT):
                app.safely(app.typed, e)
            elif e.type == pygame.KEYDOWN and e.key in KEYS:
                app.safely(app.act, KEYS[e.key])
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                app.safely(app.click, e.pos)
            elif e.type == pygame.MOUSEWHEEL and app.pages:
                app.act("up" if e.y > 0 else "down")
            elif e.type in (pygame.WINDOWEXPOSED, pygame.WINDOWFOCUSGAINED):
                app.dirty = True
            elif pads and (a := pads.handle(e)):
                app.safely(app.act, a)
        if pads and (a := pads.repeat()):
            app.safely(app.act, a)
        if app.result:
            app.safely(app.finish_job)
        if app.player:
            app.safely(app.watched)
        app.offer_update()
        if app.toast and time.time() > app.toast_until:
            app.toast, app.dirty = None, True
        app.tick_no += 1
        if not app.player and (app.dirty or not app.tick_no % 2):                   # the lights and the grid keep moving
            app.dirty = False
            app.draw()
        clock.tick(30)
    if app.player:
        app.player[0].close()
    if app.worker and app.worker.is_alive():                   # closed from outside: let a change finish first
        if app.can_stop:
            app.stop.set()
        app.busy, app.dialog = "Finishing...", None
        app.draw()
        app.worker.join()
    splash.tidy()
    pygame.quit()
    if app.again:
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])


if __name__ == "__main__":
    sys.exit(main())
