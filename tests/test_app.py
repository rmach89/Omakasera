import time

import app
import core
import pygame
from conftest import put


def wait(a):
    for _ in range(400):
        if a.result:
            a.finish_job()
        if not a.busy:
            a.draw()
            return
        time.sleep(.02)
    raise AssertionError(a.busy)


def test_by_controller():
    put(core.ROMS / "psx/Q (Disc 1).chd"), put(core.ROMS / "psx/Q (Disc 2).chd")
    pygame.init()
    for size in ((640, 480), (1920, 1080)):
        a = app.App(pygame.display.set_mode(size))
        wait(a)
        assert a.cards()[0][2] == ("1 game to fix", True)
        a.act("ok"), a.draw(), a.act("ok"), wait(a)
        assert (core.ROMS / "psx/Q.m3u").exists() and a.toast == "1 game is ready"
        a.act("back"), a.act("right"), a.act("down"), a.act("ok"), a.draw()
        a.act("ok"), a.draw(), a.act("ok"), wait(a)
        assert not (core.ROMS / "psx/Q.m3u").exists()
        a.act("back"), a.act("back")
        assert not a.running
        for i in range(4):
            a.cards()[i][3](), a.draw()
            for _ in range(12):
                a.act("down"), a.act("ok"), a.draw(), a.act("back")
                wait(a)
                if not a.pages:
                    break
            a.pages.clear()


def test_offers_the_update_once(monkeypatch):
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    a.newer = "9.0.0"
    a.offer_update(), a.draw()
    assert [o[0] for o in a.dialog["options"]] == ["Update", "Later", "Skip this one"]
    ran = []
    monkeypatch.setattr(app.update, "install", lambda: ran.append(1))
    a.act("ok"), wait(a)
    assert ran and a.again and not a.running
