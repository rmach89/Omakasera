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
import xml.etree.ElementTree as ET

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

import core  # noqa: E402
import discs  # noqa: E402
import gameid  # noqa: E402
import textures  # noqa: E402
import update  # noqa: E402
import wiiu  # noqa: E402

INK, CREAM, GOLD, MUTED = (255, 255, 255), (255, 240, 205), (255, 200, 70), (206, 216, 240)
EDGE, WOOD, NAVY, WELL = (22, 12, 8), (150, 78, 34), (18, 44, 92), (10, 26, 60)
RED, GREEN, BLUE, YELLOW = (214, 40, 34), (30, 150, 74), (34, 96, 206), (240, 180, 30)
MINT, ORANGE = (150, 255, 176), (255, 190, 104)
LIT = {"e": RED, "s": YELLOW}
FONT_DIRS = ("/usr/share/fonts/dejavu", "/usr/share/fonts/truetype/dejavu")
SHARE = "the network share"


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def shade(c, k):
    return mix(c, INK, min(1, k - 1)) if k > 1 else tuple(int(v * k) for v in c)


class App:
    def __init__(self, screen):
        self.screen = screen
        self.fonts, self.plates, self.buttons = {}, {}, []
        self.pages = []         # {"title", "note", "make": fn -> items, "items", "sel", "top"}; none: the home screen
        self.home = 0
        self.dialog = None      # {"title", "text", "options": [(label, fn)], "sel"}
        self.busy, self.result, self.worker = None, None, None
        self.toast, self.toast_until = None, 0
        self.found, self.waiting, self.have, self.wiiu, self.past = [], [], [], None, []
        self.games = {}
        self.running, self.dirty = True, True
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
        self.backdrop = self.sunburst(w, h)
        with contextlib.suppress(pygame.error, OSError):
            self.icon = pygame.image.load(str(core.HERE / "icon.png")).convert_alpha()

    @staticmethod
    def sunburst(w, h):
        img = pygame.Surface((w, h))
        img.fill((14, 52, 122))
        cx, cy, far = w / 2, h * .62, w + h
        for i in range(0, 48, 2):
            a, b = i * math.tau / 48, (i + 1) * math.tau / 48
            pygame.draw.polygon(img, (26, 84, 172), [(cx, cy), (cx + far * math.cos(a), cy + far * math.sin(a)),
                                                     (cx + far * math.cos(b), cy + far * math.sin(b))])
        dark = pygame.Surface((32, 18))                        # darker towards the edges, so text stays readable
        for y in range(18):
            for x in range(32):
                d = math.hypot((x - 15.5) / 16, (y - 9.5) / 9.5)
                v = int(255 * max(.3, .84 - .42 * d))
                dark.set_at((x, y), (v, v, v))
        img.blit(pygame.transform.smoothscale(dark, (w, h)), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        return img.convert()

    # ------------------------------------------------------------- background work
    def load(self):
        core.make_folders()
        self.found = discs.scan()
        self.games = {s: gameid.library(s) for s in textures.SYSTEMS}
        self.rescan()

    def rescan(self):
        self.waiting, self.have = textures.scan(self.games)
        self.wiiu = wiiu.scan()
        self.past = core.history()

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
        self.result, self.busy = None, None
        self.fresh()
        if error:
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
                self.rescan()

        self.job(work, lambda: got["text"] and self.say(got["text"]), busy)

    def show(self, title, note, make):
        self.pages.append({"title": title, "note": note, "make": make, "items": make(), "sel": 0, "top": 0})

    def offer_update(self):
        """When a newer release was found, ask as soon as nothing else is on screen."""
        if not self.newer or self.busy or self.dialog or self.pages:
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
        wii = len(w["move"]) or (len(w["ready"]) if not w["linked"] else 0)
        n = lambda k, one, many: f"{k} {one if k == 1 else many}"
        return [
            ("Multi-disc games", "Several discs, one game",
             (n(ready, "game to fix", "games to fix"), True) if ready else
             (n(len(self.found), "needs a look", "need a look"), True) if self.found else ("All good", False), self.open_discs),
            ("HD texture packs", "PS2, GameCube and Wii",
             (n(packs, "pack to add", "packs to add"), True) if packs else
             (n(len(self.have), "pack in use", "packs in use"), False) if self.have else ("How to add one", False), self.open_textures),
            ("Wii U updates & DLC", "One folder, no installing",
             (n(wii, "to set up", "to set up"), True) if wii else
             (n(len(w["ready"]), "ready", "ready"), False) if w["ready"] else ("How to add them", False), self.open_wiiu),
            ("Undo", "Put the last change back",
             (n(len(self.past), "change", "changes"), False) if self.past else ("Nothing to undo", False), self.open_undo),
        ]

    # ------------------------------------------------------------- multi-disc games
    def open_discs(self):
        self.show("Multi-disc games", "Your disc files aren't changed. Saves, settings and artwork come along.", self.disc_items)

    def disc_items(self):
        picked = [f for f in self.found if f["on"]]
        items = []
        if picked:
            items.append({"label": f"Fix {len(picked)} game{'s' if len(picked) > 1 else ''}", "go": True,
                          "act": lambda: self.do(lambda: discs.fix(picked), "Making playlists...", True)})
        for f in self.found:
            items.append({"label": f["name"], "line": f["why"], "tag": discs.WANTED[f["system"]], "tick": None if f.get("stuck") else f["on"],
                          "warn": not f["on"], "act": lambda f=f: self.toggle_disc(f)})
        return items or [{"label": "Nothing to fix", "line": "Every multi-disc game Omakasera found already has its playlist.", "tick": None}]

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
        items.append({"label": "Where do packs go?", "line": "Folders and how it works", "help": True, "act": lambda: self.tell(
            "Where packs go", "Download a texture pack made for your game and copy it, still zipped, to one of these folders on "
            f"{SHARE}:|updates_dlc/ps2-content/textures|updates_dlc/gamecube-content/textures|updates_dlc/wii-content/textures|"
            "Then open this screen again. Packs only work with the standalone PCSX2 and Dolphin emulators.")})
        items.append({"label": "Look again", "line": "After copying something in", "help": True, "act": lambda: self.do(lambda: None, "Looking...")})
        return items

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

    # ------------------------------------------------------------- Wii U
    def open_wiiu(self):
        self.show("Wii U updates & DLC", "They stay in updates_dlc/wiiu-content, and Cemu uses them from there", self.wiiu_items)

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
        items.append({"label": "Where do they go?", "line": "Folders and how it works", "help": True, "act": lambda: self.tell(
            "Where updates and DLC go", f"Copy each one's folder to {SHARE}:|updates_dlc/wiiu-content/updates|updates_dlc/wiiu-content/dlc|"
            "It's the folder that has code, content and meta in it. Then open this screen again. Nothing is copied into Cemu, so it doesn't take space twice.")})
        items.append({"label": "Look again", "line": "After copying something in", "help": True, "act": lambda: self.do(lambda: None, "Looking...")})
        return items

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
    def act(self, a):
        self.dirty = True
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
        if not self.pages:
            if a in ("left", "right"):
                self.home ^= 1
            elif a in ("up", "down"):
                self.home ^= 2
            elif a == "ok":
                self.cards()[self.home][3]()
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
    def font(self, size, bold=False):
        px = max(9, round(size * self.s))
        if (px, bold) not in self.fonts:
            path = next((f"{d}/DejaVuSans-Bold.ttf" for d in FONT_DIRS if os.path.exists(f"{d}/DejaVuSans-Bold.ttf")), None)
            title = str(core.HERE / "title.ttf")
            self.fonts[px, bold] = pygame.font.Font(title if bold and os.path.exists(title) else path, px)
        return self.fonts[px, bold]

    def box(self, x, y, w, h):
        s = self.s
        return pygame.Rect(round(x * s), round(y * s), round(w * s), round(h * s))

    def width(self, text, size, bold=False):
        return self.font(size, bold).size(text)[0] / self.s

    def fit(self, text, size, w, bold=False):
        if self.width(text, size, bold) <= w:
            return text
        while text and self.width(text + "…", size, bold) > w:
            text = text[:-1]
        return text.rstrip() + "…"

    def text(self, text, x, y, size=16, color=INK, bold=False, w=None, align="left"):
        if w:
            text = self.fit(text, size, w, bold)
        font = self.font(size, bold)
        img = font.render(text, True, color)
        px = x * self.s - (img.get_width() / 2 if align == "center" else img.get_width() if align == "right" else 0)
        pos, d = (round(px), round(y * self.s)), max(1, round(size * self.s / 14))
        self.screen.blit(font.render(text, True, EDGE), (pos[0] + d, pos[1] + d))
        self.screen.blit(img, pos)

    def wrap(self, text, size, w):
        lines = []
        for part in text.split("|"):
            line = ""
            for word in part.split():
                trial = f"{line} {word}".strip()
                if line and self.width(trial, size) > w:
                    lines.append(line)
                    line = word
                else:
                    line = trial
            lines.append(line)
        return lines

    def plate(self, color, x, y, w, h, r=12, edge=EDGE, border=3, wood=False):
        rc = self.box(x, y, w, h)
        key = (color, rc.size, r, edge, border, wood)
        if key not in self.plates:
            if len(self.plates) > 120:
                self.plates.clear()
            W, H = rc.size
            b, rad = max(1, round(border * self.s)), round(r * self.s)
            if wood:                                           # noise stretched along the grain
                rnd = random.Random(W * 7 + H)
                rows = max(4, H // max(2, round(3 * self.s)))
                grain = pygame.Surface((max(3, W // 160 + 2), rows))
                for gy in range(rows):
                    base = rnd.uniform(.74, 1.12)
                    for gx in range(grain.get_width()):
                        grain.set_at((gx, gy), shade(color, base * rnd.uniform(.94, 1.06)))
                face = pygame.transform.smoothscale(grain, (W, H)).convert_alpha()
            else:
                ramp = pygame.Surface((1, 4))
                for i, k in enumerate((1.22, 1.04, .92, .76)):
                    ramp.set_at((0, i), shade(color, k))
                face = pygame.transform.smoothscale(ramp, (W, H)).convert_alpha()
            hole = pygame.Surface((W, H), pygame.SRCALPHA)
            pygame.draw.rect(hole, (255, 255, 255, 255), (b, b, W - 2 * b, H - 2 * b), border_radius=max(0, rad - b))
            face.blit(hole, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            out = pygame.Surface((W, H), pygame.SRCALPHA)
            pygame.draw.rect(out, edge, (0, 0, W, H), border_radius=rad)
            out.blit(face, (0, 0))
            line = max(1, round(1.5 * self.s))
            pygame.draw.rect(out, shade(color, 1.5), (rad, b, max(1, W - 2 * rad), line))
            self.plates[key] = out
        self.screen.blit(self.plates[key], rc)
        return rc

    def rivet(self, x, y):
        c, r = (round(x * self.s), round(y * self.s)), max(2, round(5 * self.s))
        pygame.draw.circle(self.screen, EDGE, c, r + max(1, round(self.s)))
        pygame.draw.circle(self.screen, (150, 150, 156), c, r)
        pygame.draw.circle(self.screen, (240, 240, 244), (c[0] - r // 3, c[1] - r // 3), max(1, r // 2))

    def tick(self, x, y, on, size=26):
        self.plate(GREEN if on else WELL, x, y, size, size, 6, border=2)
        if on:
            p = [((x + size * a) * self.s, (y + size * b) * self.s) for a, b in ((.24, .52), (.43, .72), (.78, .28))]
            pygame.draw.lines(self.screen, INK, False, p, max(2, round(size * .14 * self.s)))

    def pill(self, text, right, y, color, size=13):
        w = self.width(text, size, True) + 22
        self.plate(color, right - w, y, w, 26, 13, border=2)
        self.text(text, right - w / 2, y + 13 - size * .62, size, INK, True, align="center")
        return w

    def hints(self, items):
        self.plate(WOOD, 16, self.H - 50, self.W - 32, 40, 12, wood=True)
        x, y = 38, self.H - 30
        for which, key, label, action in items:
            start = x
            if which in LIT:                                   # lit by position, so it's right for any pad's letters
                for name, dx, dy in (("n", 0, -8), ("s", 0, 8), ("w", -8, 0), ("e", 8, 0)):
                    c, on = (round((x + 8 + dx) * self.s), round((y + dy) * self.s)), name == which
                    pygame.draw.circle(self.screen, EDGE, c, round((6 if on else 4.4) * self.s))
                    pygame.draw.circle(self.screen, LIT[name] if on else (120, 110, 110), c, round((4.6 if on else 3) * self.s))
                x += 28
            self.text(key, x, y - 7, 11, CREAM)
            x += self.width(key, 11) + 8
            self.text(label, x, y - 10, 16, INK, True)
            x += self.width(label, 16, True) + 30
            self.buttons.append((self.box(start, y - 19, x - start - 14, 38), lambda a=action: self.act(a)))

    def draw(self):
        self.screen.blit(self.backdrop, (0, 0))
        self.buttons = []
        self.draw_page(self.pages[-1]) if self.pages else self.draw_home()
        if self.toast:
            w = min(self.W - 60, self.width(self.toast, 16) + 48)
            self.plate(GREEN, (self.W - w) / 2, self.H - 100, w, 40, 20, edge=INK)
            self.text(self.toast, self.W / 2, self.H - 89, 16, INK, w=w - 30, align="center")
        if self.dialog or self.busy:
            veil = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
            veil.fill((4, 8, 24, 170))
            self.screen.blit(veil, (0, 0))
            self.buttons = []
        if self.busy:
            w = max(320, self.width(self.busy, 20, True) + 70)
            self.plate(WOOD, (self.W - w) / 2, self.H / 2 - 40, w, 80, 16, wood=True, border=4)
            self.text(self.busy, self.W / 2, self.H / 2 - 13, 20, CREAM, True, align="center")
        elif self.dialog:
            self.draw_dialog()
        pygame.display.flip()

    def draw_home(self):
        big = min(172, self.H * .29)
        px = round(big * self.s)
        if hasattr(self, "icon"):
            key = ("icon", px)
            if key not in self.plates:
                self.plates[key] = pygame.transform.smoothscale(self.icon, (px, px))
            self.screen.blit(self.plates[key], (round(30 * self.s), round(16 * self.s)))
        x = big + 54
        self.text("Omakasera", x, 38, 44, CREAM, True)
        self.text(core.TAGLINE, x, 94, 21, GOLD, True)
        self.text("Pick a job. Changed your mind? Undo it.", x, 128, 15, MUTED, w=self.W - x - 20)
        top, gap = big + 34, 16
        w, h = (self.W - 60 - gap) / 2, (self.H - top - 64 - gap) / 2
        for i, (name, line, (status, alert), fn) in enumerate(self.cards()):
            cx, cy = 30 + (i % 2) * (w + gap), top + (i // 2) * (h + gap)
            on = i == self.home
            rc = self.plate(WOOD if not on else (184, 98, 42), cx, cy, w, h, 14, edge=GOLD if on else EDGE, border=5 if on else 4, wood=True)
            for rx, ry in ((14, 14), (w - 14, 14), (14, h - 14), (w - 14, h - 14)):
                self.rivet(cx + rx, cy + ry)
            self.text(name, cx + 32, cy + h * .15, 23, CREAM, True, w=w - 60)
            self.text(line, cx + 32, cy + h * .15 + 33, 14, INK, w=w - 60)
            if self.wiiu is not None:
                pw = self.width(status, 14, True) + 22
                self.pill(status, cx + 30 + pw, cy + h - 42, RED if alert else NAVY, 14)
            self.buttons.append((rc, lambda i=i, fn=fn: (setattr(self, "home", i), fn())))
        self.hints([("e", "Enter", "Open", "ok"), ("s", "Esc", "Quit", "back")])

    def draw_page(self, page):
        self.plate(WOOD, 16, 12, self.W - 32, 72, 14, wood=True, border=4)
        self.rivet(32, 28), self.rivet(self.W - 32, 28)
        self.text(page["title"], 50, 20, 27, CREAM, True, w=self.W - 100)
        self.text(page["note"], 50, 55, 14, INK, w=self.W - 100)
        items, row, y0 = page["items"], 60, 94
        fits = max(1, int((self.H - y0 - 58) // row))
        page["top"] = max(0, min(max(page["top"], page["sel"] - fits + 1), page["sel"], max(0, len(items) - fits)))
        for i, it in enumerate(items[page["top"]:page["top"] + fits], page["top"]):
            y, on = y0 + (i - page["top"]) * row, i == page["sel"]
            color = GREEN if it.get("go") else BLUE if on else NAVY
            rc = self.plate(color, 24, y, self.W - 60, row - 6, 12, edge=GOLD if on else EDGE, border=4 if on else 3)
            self.buttons.append((rc, lambda i=i: (page.update(sel=i), self.act("ok"))))
            if it.get("go"):
                self.text(it["label"], self.W / 2 - 6, y + 15, 20, INK, True, align="center")
                continue
            x, right = 46, self.W - 54
            if it.get("tick") is not None:
                self.tick(44, y + 14, it["tick"])
                x = 84
            if it.get("tag"):
                right -= self.pill(it["tag"], right, y + 14, RED if it["tag"] == "Undo" else (70, 84, 120)) + 12
            if it.get("new"):
                right -= self.pill("Add", right, y + 14, GREEN) + 12
            self.text(it["label"], x, y + 7, 17, MUTED if it.get("dim") else CREAM if it.get("help") else INK, True, w=right - x)
            self.text(it.get("line", ""), x, y + 31, 13, ORANGE if it.get("warn") else MUTED, w=right - x)
        if len(items) > fits:
            h = self.H - y0 - 64
            self.plate(WELL, self.W - 28, y0, 12, h, 6, border=2)
            self.plate(GOLD, self.W - 28, y0 + h * page["top"] / len(items), 12, max(20, h * fits / len(items)), 6, border=2)
        self.hints([("e", "Enter", "Choose", "ok"), ("s", "Esc", "Back", "back")])

    def draw_dialog(self):
        d = self.dialog
        w = min(self.W - 40, 700)
        lines, title = self.wrap(d["text"], 16, w - 72), self.wrap(d["title"], 22, w - 72)
        h = 34 + len(title) * 30 + len(lines) * 24 + 86
        x, y = (self.W - w) / 2, max(6, (self.H - h) / 2)
        self.plate(WOOD, x, y, w, h, 18, wood=True, border=5)
        for rx, ry in ((18, 18), (w - 18, 18), (18, h - 18), (w - 18, h - 18)):
            self.rivet(x + rx, y + ry)
        ty = y + 24
        for line in title:
            self.text(line, self.W / 2, ty, 22, GOLD, True, w=w - 60, align="center")
            ty += 30
        ty += 6
        self.plate(NAVY, x + 22, ty - 6, w - 44, len(lines) * 24 + 14, 10)
        for line in lines:
            self.text(line, self.W / 2, ty + 1, 16, GOLD if line.startswith("updates_dlc/") else INK, w=w - 56, align="center")
            ty += 24
        n = len(d["options"])
        bw = min(210, (w - 60 - 12 * (n - 1)) / n)
        bx = (self.W - n * bw - 12 * (n - 1)) / 2
        for i, (label, fn) in enumerate(d["options"]):
            on = i == d["sel"]
            rc = self.plate(BLUE if on else (70, 84, 120), bx, y + h - 62, bw, 42, 21, edge=GOLD if on else EDGE, border=4 if on else 3)
            size = next((s for s in (17, 15, 13) if self.width(label, s, True) <= bw - 20), 12)
            self.text(label, bx + bw / 2, y + h - 41 - size * .64, size, INK, True, w=bw - 14, align="center")
            self.buttons.append((rc, lambda i=i: (d.update(sel=i), self.act("ok"))))
            bx += bw + 12


class Pads:
    """Gamepads the way they're set up in Batocera, else through SDL's own list. By position rather than letter."""
    BUTTONS = {0: "back", 1: "ok", 9: "l1", 10: "r1", 11: "up", 12: "down", 13: "left", 14: "right"}
    PLAIN = {0: "back", 1: "ok", 4: "l1", 5: "r1"}
    NAMES = {"b": "back", "a": "ok", "pageup": "l1", "pagedown": "r1", "up": "up", "down": "down", "left": "left", "right": "right"}
    FILES = ("/tmp/es_input_players.cfg", str(core.CONFIGS / "emulationstation/es_input.cfg"), "/usr/share/emulationstation/es_input.cfg")

    def __init__(self):
        from pygame._sdl2 import controller
        self.lib, self.open, self.maps, self.axes = controller, {}, {}, {}
        controller.init()
        pygame.joystick.init()
        self.held, self.next = None, 0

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
            elif e.type == pygame.KEYDOWN and e.key in KEYS:
                app.act(KEYS[e.key])
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                app.click(e.pos)
            elif e.type == pygame.MOUSEWHEEL and app.pages:
                app.act("up" if e.y > 0 else "down")
            elif e.type in (pygame.WINDOWEXPOSED, pygame.WINDOWFOCUSGAINED):
                app.dirty = True
            elif pads and (a := pads.handle(e)):
                app.act(a)
        if pads and (a := pads.repeat()):
            app.act(a)
        if app.result:
            app.finish_job()
        app.offer_update()
        if app.toast and time.time() > app.toast_until:
            app.toast, app.dirty = None, True
        if app.dirty:
            app.dirty = False
            app.draw()
        clock.tick(30)
    if app.worker and app.worker.is_alive():                   # closed from outside: let a change finish first
        app.busy, app.dialog = "Finishing...", None
        app.draw()
        app.worker.join()
    pygame.quit()
    if app.again:
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])


if __name__ == "__main__":
    sys.exit(main())
