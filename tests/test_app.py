import os
import subprocess
import sys
import time
from pathlib import Path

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


def test_opens_without_what_batocera_leaves_out():
    """Batocera 41's Python has no lzma, nor do newer ones that don't run on a PC. None has the others."""
    parts = sorted(p.stem for p in Path(app.__file__).parent.glob("*.py"))
    lacks = ["lzma", "bz2", "curses", "sqlite3", "tkinter", "_codecs_jp", "compression.zstd"]
    run = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(Path(app.__file__).parent)!r}); sys.modules.update(dict.fromkeys({lacks})); import {', '.join(parts)}"],
                         capture_output=True, text=True, timeout=60)
    assert not run.returncode, run.stderr


def test_by_controller():
    put(core.ROMS / "psx/Q (Disc 1).chd"), put(core.ROMS / "psx/Q (Disc 2).chd")
    pygame.init()
    for size in ((640, 480), (1920, 1080)):
        a = app.App(pygame.display.set_mode(size))
        wait(a)
        assert a.cards()[0][3] == ("1 TO FIX", True)
        a.act("ok"), a.draw(), a.act("ok"), wait(a)
        assert (core.ROMS / "psx/Q.m3u").exists() and a.toast == "1 game is ready"
        a.act("back"), [a.act("down") for _ in range(8)], a.act("ok"), a.draw()
        a.act("ok"), a.draw(), a.act("ok"), wait(a)
        assert not (core.ROMS / "psx/Q.m3u").exists()
        a.act("back"), a.act("back")
        assert not a.running
        for i in range(6):
            a.cards()[i][4](), a.draw()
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


def test_a_save_in_another_emulator(monkeypatch):
    core.conf_edit({"n64.emulator": "libretro", "n64.core": "mupen64plus-next"})
    put(core.ROMS / "n64/Kart.z64"), put(core.SAVES / "n64/Kart.z64.eep", b"\5" * 2048)
    pygame.init()
    for size in ((640, 480), (1920, 1080)):
        a = app.App(pygame.display.set_mode(size))
        wait(a)
        a.open_hacks(), a.draw()
        assert a.pages[-1]["items"][0]["label"] == "Saves in another emulator"
        a.act("ok"), a.draw()
        a.act("ok"), a.draw()
        assert "A copy would go to saves/n64/Kart.srm." in a.dialog["text"] and [o[0] for o in a.dialog["options"]] == ["Copy it", "Not this one", "Cancel"]
        if shots := os.environ.get("OMK_SHOTS"):
            pygame.image.save(a.screen, f"{shots}/ask-{size[0]}.png")
            a.act("back"), a.draw(), pygame.image.save(a.screen, f"{shots}/list-{size[0]}.png"), a.act("ok")
    a.act("ok"), wait(a)
    assert (core.SAVES / "n64/Kart.srm").stat().st_size == 296960 and not a.moves


def test_version_on_the_home_screen(monkeypatch):
    """At the bottom right, clear of QUIT and MOVE, and only on the home screen."""
    pygame.init()
    for size in ((640, 480), (1280, 720), (1920, 1080)):
        a = app.App(pygame.display.set_mode(size))
        wait(a)
        seen, text = [], a.text
        monkeypatch.setattr(a, "text", lambda t, x, y, size=16, *r, **k: (seen.append((t, x, size)), text(t, x, y, size, *r, **k)))
        a.draw()
        for tick in range(4):                                  # nothing asks for Start, which does nothing
            monkeypatch.setattr(a, "moving", lambda tick=tick: tick * .7)
            a.draw()
        assert not any("START" in s[0] for s in seen) and any(s[0] == "SELECT" for s in seen)
        shown, x, px = next(s for s in seen if s[0].startswith("v"))
        assert shown == f"v{(core.HERE / 'version.txt').read_text().strip()}"
        move = next(s for s in seen if s[0] == "MOVE")
        quit_ends = next(s[1] + a.width("Esc", 11) for s in seen if s[0] == "Esc")
        assert quit_ends + 10 < x - a.width("v99.99.99", px, "pixel") and x + 10 < move[1] - a.width("MOVE", move[2], "pixel")
        if shots := os.environ.get("OMK_SHOTS"):
            a.home = 8
            a.draw(), pygame.image.save(a.screen, f"{shots}/home-{size[0]}.png")
        seen.clear(), a.open_help(), a.draw()
        assert not any(s[0] == shown for s in seen)
