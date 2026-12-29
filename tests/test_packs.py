"""Packs from their maker's page. With OMK_REAL_PACK set, one real pack is downloaded and added."""
import hashlib
import io
import json
import os
import threading
import urllib.error

import core
import packs
import pytest
import textures
from conftest import put, tree
from test_textures import make_zip, n64_rom

GO = threading.Event()
PAGE = "https://github.com/GhostlyDark/SM64-Reloaded/releases/download/v9/"


class Reply(io.BytesIO):
    status = 200


@pytest.fixture(autouse=True)
def plumber(tmp_path, monkeypatch):
    GO.clear()
    textures.LIBRARY.clear()
    put(core.ROMS / "n64/Mario (USA).z64", n64_rom("SUPER MARIO 64")), put(core.ROMS / "n64/Other.z64", n64_rom("OTHER"))
    make_zip(tmp_path / "p.zip", ["SUPER MARIO 64/a/SUPER MARIO 64#0A1B2C3D#0#2_all.png", "SUPER MARIO 64/b/SUPER MARIO 64#0A1B2C3E#0#2_all.png", "convert.sh", "LICENSES.txt"])
    monkeypatch.setattr(GO, "wait", lambda _: False)
    return (tmp_path / "p.zip").read_bytes()


def web(monkeypatch, files, digest=True, broken=()):
    """The maker's page with these files. At the places in broken, the connection is lost once."""
    broken, asked = list(broken), []
    release = {"tag_name": "v9", "assets": [{"name": n, "browser_download_url": PAGE + n, "size": len(d), "digest": f"sha256:{hashlib.sha256(d).hexdigest()}" if digest else None}
                                            for n, d in files.items()]}

    def ask(address, start=0):
        asked.append((address.rsplit("/", 1)[-1], start))
        if address.startswith(packs.API):
            return Reply(json.dumps(release).encode())
        data = files[address.removeprefix(PAGE)]
        reply = Reply(data[start:broken.pop(0) if broken else None])
        reply.status = 206 if start else 200
        return reply
    monkeypatch.setattr(packs, "ask", ask)
    return asked


def get():
    (o,) = packs.offers()
    return packs.bring(o, packs.newest(o), lambda _: None, GO)


def test_only_games_that_are_here(plumber, monkeypatch):
    (o,) = packs.offers()
    assert (o["pack"], o["game"], o["have"]) == ("SM64 Reloaded", "Mario", False)
    data = {f"sm64-v9-{x}": b"no" for x in ("gliden64-hts-hd.7z", "gliden64-png-4k.zip", "dolphin-png-hd.zip")} | {"sm64-v9-gliden64-png-hd.zip": plumber}
    web(monkeypatch, data)
    before = tree(core.USERDATA / "updates_dlc")
    assert "in and on" in get()
    assert set(tree(textures.emulator_folder("n64"))) == {"SUPER MARIO 64/a/SUPER MARIO 64#0A1B2C3D#0#2_all.png", "SUPER MARIO 64/b/SUPER MARIO 64#0A1B2C3E#0#2_all.png"}
    assert tree(core.USERDATA / "updates_dlc") == before and textures.remembered() == {}      # the zip isn't kept
    assert packs.offers()[0]["have"]
    core.undo(core.history()[0]["file"])
    assert not packs.offers()[0]["have"]


def test_in_parts_and_over_a_bad_line(plumber, monkeypatch):
    cut = len(plumber) // 2
    asked = web(monkeypatch, {"x-gliden64-png-hd.zip.002": plumber[cut:], "x-gliden64-png-hd.zip.001": plumber[:cut]}, digest=False, broken=(40, 70))
    get()
    assert asked[1:] == [("x-gliden64-png-hd.zip.001", 0), ("x-gliden64-png-hd.zip.001", 40), ("x-gliden64-png-hd.zip.001", 70), ("x-gliden64-png-hd.zip.002", 0)]
    assert packs.offers()[0]["have"]


def nothing_changed():
    assert not core.history() and not list(core.content_folder("n64", "textures").iterdir()) and not packs.offers()[0]["have"]


def test_what_goes_wrong(plumber, monkeypatch):
    (o,) = packs.offers()
    web(monkeypatch, {"x-gliden64-png-hd.zip": plumber})
    found = packs.newest(o)
    with pytest.raises(core.Problem, match="damaged"):
        packs.bring(o, found | {"parts": [(*found["parts"][0][:2], "0" * 64)]}, lambda _: None, GO)
    GO.set()
    with pytest.raises(core.Problem, match="Stopped"):
        packs.bring(o, found, lambda _: None, GO)
    GO.clear()
    monkeypatch.setattr(packs.shutil, "disk_usage", lambda _: type("D", (), {"free": 1000}))
    with pytest.raises(core.Problem, match="enough room"):
        packs.bring(o, found, lambda _: None, GO)
    for files, words in (({"x-gliden64-hts-hd.7z": b"x"}, "no file that Batocera"), ({"x-gliden64-png-hd.zip.002": b"x"}, "no file that Batocera")):
        web(monkeypatch, files)
        with pytest.raises(core.Problem, match=words):
            packs.newest(o)
    for error, words in ((urllib.error.HTTPError("", 403, "", {}, None), "an hour"), (urllib.error.HTTPError("", 404, "", {}, None), "isn't there"), (OSError(), "online")):
        def ask(*_, error=error):
            raise error
        monkeypatch.setattr(packs, "ask", ask)
        with pytest.raises(core.Problem, match=words):
            packs.newest(o)
    monkeypatch.undo()
    nothing_changed()


def test_a_page_that_points_elsewhere(plumber, monkeypatch):
    web(monkeypatch, {"x-gliden64-png-hd.zip": plumber})
    monkeypatch.setattr(packs, "SITE", "https://example.com/")
    with pytest.raises(core.Problem, match="no file"):
        packs.newest(packs.offers()[0])


def test_from_the_couch(plumber, monkeypatch):
    import app
    import pygame
    from test_app import wait
    web(monkeypatch, {"x-gliden64-png-hd.zip": plumber})
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    a.open_textures()
    a.pages[-1]["sel"] = next(i for i, x in enumerate(a.pages[-1]["items"]) if "internet" in x["label"])
    a.act("ok"), wait(a), a.act("ok"), wait(a)
    assert "made by GhostlyDark" in a.dialog["text"]
    a.act("ok"), wait(a)
    assert "in and on" in a.toast and a.pages[-1]["title"] == "HD texture packs" and a.have


@pytest.mark.skipif("OMK_REAL_PACK" not in os.environ, reason="downloads 226 MB")
def test_a_real_pack(monkeypatch):
    put(core.ROMS / "n64/Smash.z64", n64_rom("SMASH BROTHERS"))
    o = next(x for x in packs.offers() if x["pack"] == "SSB Reloaded")
    found = {"version": "v2.0.1", "size": 226173280, "parts": [("https://github.com/GhostlyDark/SSB-Reloaded/releases/download/v2.0.1/ssb-reloaded-v2.0.1-gliden64-png.zip", 226173280,
                                                                "3e33528a5b9bbca5373ced10dffe7db84c13c9394d62c30088c01add45c509d5")]}
    said = []
    assert "in and on" in packs.bring(o, found, said.append, GO)
    assert "Downloading... 100%" in said and len(tree(textures.emulator_folder("n64"))) > 4700
