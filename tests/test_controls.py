"""Opened from Ports with a controller: the same buttons as in Batocera's menu, and every screen opens."""
import os
from types import SimpleNamespace

import app
import core
import pygame
import pytest
from conftest import put
from test_app import wait

GUID = "03000000c82d00000631000014010000"
PROFILE = f"""<inputList><inputConfig type="joystick" deviceName="8BitDo" deviceGUID="{GUID}">
<input name="b" type="button" id="0" value="1"/><input name="a" type="button" id="1" value="1"/>
<input name="up" type="hat" id="0" value="1"/><input name="down" type="hat" id="0" value="4"/></inputConfig></inputList>"""
BOTTOM, RIGHT, UP, DOWN = 0, 1, (0, 1), (0, -1)
SETTINGS = core.CONFIGS / "emulationstation/es_settings.cfg"


def controller(monkeypatch, tmp_path, kind):
    """One set up in Batocera, one only SDL knows, or one nobody knows."""
    pygame.init()
    monkeypatch.setattr(app.Pads, "FILES", (str(put(tmp_path / "es_input.cfg", PROFILE)),))
    pads = app.Pads()
    pads.open[5], pads.maps[5] = (None, kind == "sdl"), app.Pads.batocera_map(GUID) if kind == "batocera" else None
    assert kind != "batocera" or pads.maps[5]

    def press(a, what):
        if isinstance(what, tuple):
            e = SimpleNamespace(type=pygame.JOYHATMOTION, instance_id=5, value=what)
        else:
            e = SimpleNamespace(type=pygame.CONTROLLERBUTTONDOWN if kind == "sdl" else pygame.JOYBUTTONDOWN, instance_id=5, button=what)
        a.act(pads.handle(e))
    return press


@pytest.mark.parametrize("kind", ("batocera", "sdl", "unknown"))
@pytest.mark.parametrize("menu", (None, "false", "true"))
def test_buttons_are_the_menus(monkeypatch, tmp_path, kind, menu):
    if menu:
        put(SETTINGS, f'<?xml version="1.0"?>\n<config>\n\t<bool name="Debug" value="true" />\n\t<bool name="InvertButtons" value="{menu}" />\n</config>\n')
    press = controller(monkeypatch, tmp_path, kind)
    choose, back = (RIGHT, BOTTOM) if menu == "true" else (BOTTOM, RIGHT)
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    hints, draw = [], a.hints
    monkeypatch.setattr(a, "hints", lambda items: (hints.append(items), draw(items)))
    press(a, choose), a.draw()
    assert a.running and a.pages[-1]["title"] == "Disc games"
    where = {"SELECT": choose, "BACK": back}
    assert {i[2]: {"s": BOTTOM, "e": RIGHT}[i[0]] for i in hints[-1]} == where    # what's on the screen is what the buttons do
    press(a, back)
    assert a.running and not a.pages
    press(a, back)
    assert not a.running


def test_every_screen_opens(monkeypatch, tmp_path):
    """With a game in every list whose file name isn't proper UTF-8, which made drawing fail."""
    bad = os.fsdecode(b"Caf\xe9")
    for n in (f"psx/{bad} (Disc 1).chd", f"psx/{bad} (Disc 2).chd", f"n64/{bad}.z64", f"nds/{bad}.nds", f"gba/{bad}.gba", f"ps2/{bad}.iso"):
        put(core.ROMS / n)
    put(core.ROMS / f"windows/{bad}/game.exe", b"MZ"), put(core.USERDATA / f"splash/{bad}.mp4"), put(core.CONTENT / f"patches/{bad}.ips", b"PATCHEOF")
    monkeypatch.setattr(app.splash, "ask", lambda what: (_ for _ in ()).throw(OSError("offline")))
    press = controller(monkeypatch, tmp_path, "batocera")
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    titles = []
    for n in range(len(a.cards())):
        press(a, BOTTOM), wait(a)
        assert a.running and len(a.pages) == 1, a.cards()[n][1]
        titles.append(a.pages[0]["title"])
        for _ in a.pages[0]["items"]:
            press(a, DOWN), a.draw()
        i = -1
        while (i := i + 1) < len(a.pages[0]["items"]):              # each thing on it opens or asks something, and Back leaves it alone
            a.pages[0]["sel"] = i
            if not a.pages[0]["items"][i].get("go"):
                press(a, BOTTOM), wait(a)
            for _ in range(5):
                if a.writer or a.dialog or len(a.pages) > 1:
                    press(a, RIGHT), wait(a)
            assert a.running and len(a.pages) == 1 and not a.dialog, (titles[-1], i)
        press(a, RIGHT)
        assert a.running and not a.pages
        press(a, DOWN), a.draw()
    assert "Splash videos" in titles and len(titles) == 10


def test_something_unexpected_does_not_close_it():
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    a.safely(lambda: 1 / 0), a.draw()
    assert a.running and "unexpected" in a.dialog["text"] and "ZeroDivisionError" in core.LOG.read_text()
