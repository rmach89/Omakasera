"""The same game in several versions, hidden through a stand-in for EmulationStation that keeps its lists in memory, as the real one does."""
import contextlib
import hashlib
import json
import os
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import app
import core
import pygame
import pytest
import versions
from conftest import put, tree
from test_app import wait

R = core.ROMS


class Menu:
    def __init__(self):
        self.games, self.running, self.deaf, self.calls = {}, None, False, []

    def read(self):
        self.games = {s: {} for s in core.systems()}
        for s, games in self.games.items():
            for f in sorted((R / s).rglob("*")):
                if f.is_file() and f.suffix not in (".xml", ".png"):
                    games[str(f)] = {"name": f.stem}
            with contextlib.suppress(OSError):
                self.load(s, (R / s / "gamelist.xml").read_text())

    def load(self, system, text):
        for g in ET.fromstring(text).iter("game"):
            path = g.findtext("path").replace("./", f"{R / system}/", 1) if g.findtext("path").startswith("./") else g.findtext("path")
            if path in self.games[system]:
                here = self.games[system][path]
                for tag in [t for t in here if t.startswith("?")]:
                    del here[tag]                              # like the real one, it forgets what it doesn't know
                for x in g:
                    if x.tag not in versions.KNOWN:
                        here["?" + x.tag] = ET.tostring(x, encoding="unicode").strip()
                    elif x.tag != "path" and x.text not in (None, "false"):
                        here["scraperId" if x.tag == "id" else x.tag] = x.text

    def save(self, system):
        root = ET.Element("gameList")
        for path, g in self.games[system].items():
            if set(g) - {"name"}:
                node = ET.SubElement(root, "game")
                ET.SubElement(node, "path").text = path.replace(f"{R / system}/", "./", 1)
                for k, v in g.items():
                    if k.startswith("?"):
                        node.append(ET.fromstring(v))
                    else:
                        ET.SubElement(node, "id" if k == "scraperId" else k).text = v
        (R / system / "gamelist.xml").write_text(ET.tostring(root, encoding="unicode"))

    def answer(self, path, body):
        self.calls.append(path)
        _, first, system, *_ = (path + "//").split("/")
        if path == "/runningGame":
            return (200, json.dumps({"path": self.running}, indent=4)) if self.running else (201, "{}")
        if first == "systems" and self.games.get(system):
            return 200, json.dumps([{"id": hashlib.md5(p.encode()).hexdigest(), "path": p, **g} for p, g in self.games[system].items()])
        if first == "addgames":
            if not self.deaf:
                self.load(system, body)
                self.save(system)
            return 200, "OK"
        return (404, "") if first == "systems" else (200, "")


@pytest.fixture
def menu(monkeypatch):
    m = Menu()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, text = m.answer(self.path, self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
            self.send_response(status), self.send_header("Content-Length", str(len(text.encode()))), self.end_headers(), self.wfile.write(text.encode())
        do_POST = do_GET

        def log_message(self, *a):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(core, "MENU", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(versions, "CALM", 0)
    versions.SHOWN.clear()
    yield m
    server.shutdown(), server.server_close()


def games(menu, *names, system="snes", **extra):
    for n in names:
        put(R / system / n)
    menu.read()
    for n, more in extra.items():
        menu.games[system][str(R / system / names[int(n[1:])])] |= more
    return versions.lists()


def result(found, *who):
    """[(kept, hidden, ticked)] as file names."""
    out = []
    for g in versions.scan(found, *who):
        gone = versions.leaving(g)
        names = lambda some: sorted(os.path.basename(x["path"]) for v in some for x in v["games"])
        out.append((names([v for v in g["versions"] if v not in gone]), names(gone), g["on"]))
    return out


def test_countries_and_versions(menu):
    found = games(menu, "Quest (USA).sfc", "Quest (Japan).sfc", "Quest (Europe) (En,Fr,De).sfc", "Alone (Japan).sfc", "Kart (USA).sfc", "Kart (USA) (Rev 1).sfc",
                  "Legend of Bob, The (E) [!].smc", "The Legend of Bob (J).smc")
    assert result(found) == [(["Kart (USA) (Rev 1).sfc"], ["Kart (USA).sfc"], True), (["Legend of Bob, The (E) [!].smc"], ["The Legend of Bob (J).smc"], True),
                             (["Quest (USA).sfc"], ["Quest (Europe) (En,Fr,De).sfc", "Quest (Japan).sfc"], True)]
    assert ["Quest (Japan).sfc"] in [r[0] for r in result(found, "jp", "ja")] and result(found, "eu", "en")[2][0] == ["Quest (Europe) (En,Fr,De).sfc"]
    core.conf_edit({"system.language": "fr_FR"})
    assert versions.countries() == ("eu", "fr") and result(found)[2][0] == ["Quest (Europe) (En,Fr,De).sfc"]


def test_not_the_same_game(menu):
    """Hacks, translations, betas and sequels never count as a copy, and nothing is guessed when two are equally good."""
    found = games(menu, "Quest (USA).sfc", "Quest (USA) (Beta).sfc", "Quest (Japan) [T+Eng1.0_Someone].sfc", "Quest 2 (Japan).sfc", "Quest! (Japan).sfc", "Quest+ (Japan).sfc",
                  "Quest (USA) (Virtual Console).sfc", "Quest Hard Mode.sfc", "Twin (USA).sfc", "Twin (USA).zip", "Star (Germany).sfc", "Star (Italy).sfc",
                  "ガンバ (Japan).sfc", "カンハ (USA).sfc")
    assert result(found) == []


def test_every_disc_stays(menu):
    found = games(menu, "Q (USA) (Disc 1).chd", "Q (USA) (Disc 2).chd", "Q (Japan) (Disc 1).chd", "Q (Japan) (Disc 2).chd",
                  "Half (USA) (Disc 1).chd", "Half (Japan) (Disc 1).chd", "Half (Japan) (Disc 2).chd", "List (USA).m3u", "List (Japan) (Disc 1).chd", system="psx")
    assert result(found) == [(["List (USA).m3u"], ["List (Japan) (Disc 1).chd"], True),
                             (["Q (USA) (Disc 1).chd", "Q (USA) (Disc 2).chd"], ["Q (Japan) (Disc 1).chd", "Q (Japan) (Disc 2).chd"], True)]


def test_favorites_and_played(menu):
    found = games(menu, "A (USA).sfc", "A (Japan).sfc", "B (USA).sfc", "B (Japan).sfc", "C (USA).sfc", "C (Japan).sfc", "D (USA).sfc", "D (Japan).sfc",
                  _1={"favorite": "true"}, _3={"playcount": "4", "gametime": "900"}, _4={"playcount": "1"}, _5={"playcount": "1", "gametime": "50"}, _7={"hidden": "true"})
    assert result(found) == [(["A (Japan).sfc"], ["A (USA).sfc"], True), (["B (Japan).sfc"], ["B (USA).sfc"], True), (["C (Japan).sfc"], ["C (USA).sfc"], False)]
    group = versions.scan(found)[0]
    group["stay"] = [next(i for i, v in enumerate(group["versions"]) if v["regions"] == {"us"})]
    assert versions.leaving(group) == []                       # a favorite stays, whatever is picked


def test_unsure_ones_have_no_tick(menu):
    found = games(menu, "A.sfc", "A (Japan).sfc", "B (USA).sfc", "old/B (Japan).sfc", "USA/C (USA).sfc", "Japan/C (Japan).sfc",
                  "Star Fox (USA).sfc", "Starwing (Europe).sfc", "Red (USA).sfc", "Blue (USA).sfc", _6={"scraperId": "7"}, _7={"scraperId": "7"}, _8={"scraperId": "8"}, _9={"scraperId": "8"})
    ticks = {tuple(r[0] + r[1]): r[2] for r in result(found)}
    assert ticks == {("A.sfc", "A (Japan).sfc"): False, ("B (USA).sfc", "B (Japan).sfc"): False, ("C (USA).sfc", "C (Japan).sfc"): True,
                     ("Star Fox (USA).sfc", "Starwing (Europe).sfc"): False}


def test_arcade_is_left_alone(menu, monkeypatch):
    here = core.systems() | {"mame": (R / "mame", {".zip"})}
    monkeypatch.setattr(core, "systems", lambda: here)
    assert "mame" not in games(menu, "Q (USA).zip", "Q (Japan).zip", system="mame")


def test_hide_and_undo(menu):
    put(R / "snes/gamelist.xml", '<gameList><game id="5"><path>./Q (Japan).sfc</path><name>Quest</name><playcount>1</playcount><own>mine</own><scrap name="ScreenScraper" date="1"/></game></gameList>')
    found = games(menu, "Q (USA).sfc", "Q (Japan).sfc", "Other (USA).sfc", _0={"playcount": "9"})
    menu.games["snes"][str(R / "snes/Q (Japan).sfc")]["playcount"] = "2"      # newer than what's in the file
    before = {k: v for k, v in tree(R).items() if not k.endswith(".xml")}
    groups = versions.scan(found)
    assert versions.hide(groups, found) == "1 is hidden. Nothing was deleted" and versions.scan(found) == []
    lists = (R / "snes/gamelist.xml").read_text()
    entry = next(g for g in ET.fromstring(lists).iter("game") if g.findtext("path") == "./Q (Japan).sfc")
    assert entry.findtext("hidden") == "true" and entry.findtext("playcount") == "2" and entry.findtext("own") == "mine" and entry.find("scrap") is not None
    assert lists.count("<hidden>true") == 1 and {k: v for k, v in tree(R).items() if not k.endswith(".xml")} == before
    assert core.undo(core.history()[0]["file"]) == []
    versions.catch_up(found)
    assert "<hidden>true" not in (R / "snes/gamelist.xml").read_text() and len(versions.scan(found)) == 1 and not core.history()


def test_undo_when_a_game_or_the_menu_is_gone(menu, monkeypatch):
    found = games(menu, "Q (USA).sfc", "Q (Japan).sfc", "Q (Europe).sfc")
    versions.hide(versions.scan(found), found)
    (R / "snes/Q (Japan).sfc").unlink()
    menu.read()
    here = core.MENU
    monkeypatch.setattr(core, "MENU", "http://127.0.0.1:9")
    with pytest.raises(core.Problem):
        core.undo(core.history()[0]["file"])
    assert len(core.history()) == 1                            # it can be tried again
    monkeypatch.setattr(core, "MENU", here)
    core.undo(core.history()[0]["file"])
    assert "<hidden>true" not in (R / "snes/gamelist.xml").read_text()


def test_a_menu_that_does_not_listen(menu):
    found = games(menu, "Q (USA).sfc", "Q (Japan).sfc")
    menu.deaf = True
    with pytest.raises(core.Problem):
        versions.hide(versions.scan(found), found)
    assert not core.history() and len(versions.scan(found)) == 1


def test_no_menu():
    assert versions.lists() == {}


def test_the_menu_gets_time_to_read_its_lists(menu, monkeypatch):
    naps = []
    monkeypatch.setattr(versions, "CALM", 20)
    monkeypatch.setattr(time, "sleep", naps.append)
    core.menu_call("/reloadgames")
    versions.calm()
    assert 19 < naps[0] <= 20
    core.RELOADED[0] = 0


def test_opened_from_ports(menu):
    """Then the menu says that a game is running: Omakasera itself."""
    menu.running = "/userdata/roms/ports/Omakasera.sh"
    core.check_idle()
    menu.running = "/userdata/roms/snes/Q (USA).sfc"
    with pytest.raises(core.Problem):
        core.check_idle()


def test_by_controller(menu):
    pygame.init()
    games(menu, "Super Quest (USA).sfc", "Super Quest (Japan).sfc", "Super Quest (Europe).sfc", "Kart Star (Europe).sfc", "Kart Star (Japan) (Rev 1).sfc", "Moon Tale.sfc", "Moon Tale (Japan).sfc")
    for size in ((640, 480), (1920, 1080)):
        a = app.App(pygame.display.set_mode(size))
        wait(a)
        a.open_hacks(), a.draw()
        assert a.pages[-1]["items"][0]["label"] == "The same game twice"
        shot = lambda name: pygame.image.save(a.screen, f"{os.environ['OMK_SHOTS']}/{name}-{size[0]}.png") if "OMK_SHOTS" in os.environ else None
        a.act("ok"), a.draw(), shot("copies")
        assert [i["label"] for i in a.pages[-1]["items"]] == ["Hide 3", "Keep USA first", "Kart Star", "Moon Tale", "Super Quest"]
        a.act("down"), a.act("ok"), a.act("ok")
        assert a.pages[-1]["items"][1]["label"] == "Keep Japan first" and a.pages[-1]["items"][2]["line"] == "Keeps Japan, v1. Hides Europe"
        a.act("ok"), a.act("down"), a.act("down"), a.act("ok"), a.draw(), shot("pick")
        a.act("down"), a.act("ok"), a.draw()
        assert a.pages[-1]["title"] == "The same game twice" and a.pages[-1]["items"][0]["label"] == "Hide 4"
        a.act("up"), a.act("up"), a.act("up"), a.act("ok"), a.draw(), shot("ask")
    a.act("ok"), wait(a)
    assert a.toast == "4 are hidden. Nothing was deleted" and a.pages[-1]["items"][0]["label"] == "All done"
    assert not any(i["label"] == "The same game twice" for i in a.hack_items())      # nothing to do, so it isn't listed
    a.undo(a.past[0]), wait(a)
    assert len(a.copies) == 3 and (R / "snes/gamelist.xml").read_text().count("<hidden>true") == 0
