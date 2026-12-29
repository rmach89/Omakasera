import os

import core
import discs
import pytest
from conftest import put, tree

PSX = core.ROMS / "psx"


def one():
    found = discs.scan()
    assert len(found) == 1, found
    return found[0]


@pytest.mark.parametrize("name,n", [("Quest (USA) (Disc 2)", 2), ("Quest CD3", 3), ("Quest - Disk B", 2), ("Quest (Disc 1 of 2)", 1), ("Quest_disc_4", 4)])
def test_numbers(name, n):
    assert discs.disc_number(name)[2] == n


@pytest.mark.parametrize("name", ["Disco Elysium", "Discworld", "CDX", "Disc 1", "Accd 2x", "Quest 2 (USA)"])
def test_not_discs(name):
    assert discs.disc_number(name) is None


def test_fix_and_undo():
    for n in (2, 1, 3):
        put(PSX / f"Quest (USA) (Disc {n}).chd")
    put(PSX / "Other (USA).chd")
    put(core.SAVES / "psx/Quest (USA) (Disc 1).srm", b"old")
    new = put(core.SAVES / "psx/Quest (USA) (Disc 2).srm", b"new")
    os.utime(new, (2e9, 2e9))
    put(core.SAVES / "psx/Quest (USA) (Disc 1).state1", b"state")
    before = tree(core.USERDATA)
    f = one()
    assert f["on"] and f["name"] == "Quest (USA)"
    discs.fix([f])
    assert (PSX / "Quest (USA).m3u").read_bytes() == b"".join(b"Quest (USA) (Disc %d).chd\n" % n for n in (1, 2, 3))
    assert (core.SAVES / "psx/Quest (USA).srm").read_bytes() == b"new"          # the disc played last
    assert not (core.SAVES / "psx/Quest (USA).state1").exists()
    assert core.conf_all()['psx["Quest (USA).m3u"].core'] == "duckstation"
    assert discs.scan() == []
    core.undo(core.history()[0]["file"])
    after = tree(core.USERDATA)
    after.pop("system/logs/omakasera.log", None)
    assert after == before


def test_used_save_survives_undo():
    put(PSX / "Q (Disc 1).chd"), put(PSX / "Q (Disc 2).chd"), put(core.SAVES / "psx/Q (Disc 1).srm", b"abc")
    discs.fix([one()])
    (core.SAVES / "psx/Q.srm").write_bytes(b"played")
    left = core.undo(core.history()[0]["file"])
    assert left and (core.SAVES / "psx/Q.srm").read_bytes() == b"played"


def test_discs_in_their_own_folders():
    for n in (1, 2):
        put(PSX / f"Q (Disc {n})/Q (Disc {n}).cue"), put(PSX / f"Q (Disc {n})/Q (Disc {n}).bin")
    discs.fix([one()])
    assert (PSX / "Q.m3u").read_text() == "Q (Disc 1)/Q (Disc 1).cue\nQ (Disc 2)/Q (Disc 2).cue\n"


def test_missing_and_different():
    put(PSX / "A (Disc 1).chd"), put(PSX / "A (Disc 3).chd")
    f = one()
    assert not f["on"] and "Disc 2 is missing" in f["why"]
    put(PSX / "A (Disc 2).chd")
    assert one()["on"]
    for p in PSX.glob("*"):
        p.unlink()
    put(PSX / "B (Disc 1) (Leon).chd"), put(PSX / "B (Disc 2) (Claire).chd")
    f = one()
    assert not f["on"] and f["name"] == "B"


def test_two_versions_and_two_formats():
    for region in ("USA", "Japan"):
        for n in (1, 2):
            put(PSX / f"Q ({region}) (Disc {n}).chd")
    put(PSX / "Q (USA) (Disc 1).cue")
    found = discs.scan()
    assert sorted(f["name"] for f in found) == ["Q (Japan)", "Q (USA)"]
    assert all(d.endswith(".chd") for f in found for d in f["discs"])


def test_repairs():
    put(PSX / "Q (Disc 1).chd"), put(PSX / "Q (Disc 2).chd")
    put(PSX / "Q.m3u", b"\xef\xbb\xbfq (disc 1).CHD\r\n.\\Q (Disc 2).chd\r\n")
    f = one()
    assert f["kind"] == "repair" and f["on"]
    discs.fix([f])
    assert (PSX / "Q.m3u").read_bytes() == b"Q (Disc 1).chd\nQ (Disc 2).chd\n" and discs.scan() == []
    core.undo(core.history()[0]["file"])
    assert (PSX / "Q.m3u").read_bytes().startswith(b"\xef\xbb\xbf")
    put(PSX / "Q.m3u", "Q1.cue\nQ2.cue\n")
    assert one()["why"].startswith("Its playlist points")
    put(PSX / "Lost.m3u", "gone.cue\n")
    assert [f for f in discs.scan() if f.get("stuck")][0]["name"] == "Lost"


def test_ps2_left_alone():
    put(core.ROMS / "ps2/Q (Disc 1).iso"), put(core.ROMS / "ps2/Q (Disc 2).iso")
    for n, name in ((1, "Evolution"), (2, "Revolution")):      # links, with a name of their own for each disc
        (core.ROMS / f"ps2/Core - Nexus (Disc {n}) ({name}).iso").symlink_to(put(core.USERDATA / f"elsewhere/{n}.iso"))
    assert discs.scan() == []
    assert [(f["name"], len(f["discs"])) for f in discs.apart()] == [("Core - Nexus", 2), ("Q", 2)]


def test_ps2_is_explained():
    import app
    import pygame
    from test_app import wait
    put(core.ROMS / "ps2/Q (Disc 1).iso"), put(core.ROMS / "ps2/Q (Disc 2).iso")
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    assert a.cards()[0][3] == ("ALL GOOD", False)
    a.open_discs()
    assert [i["label"] for i in a.pages[-1]["items"]] == ["Q"]
    a.act("ok"), a.draw()
    assert "Change Disc" in a.dialog["text"]


def test_menu_entry_keeps_art():
    put(PSX / "Q (Disc 1).chd"), put(PSX / "Q (Disc 2).chd")
    put(PSX / "gamelist.xml", '<gameList><game id="5"><path>./Q (Disc 1).chd</path><name>Quest (Disc 1)</name><image>./images/q.png</image><playcount>7</playcount></game></gameList>')
    g = discs.gamelist_entry(one())
    assert (g.findtext("path"), g.findtext("name"), g.findtext("image"), g.findtext("playcount")) == ("./Q.m3u", "Q", "./images/q.png", "7")


def test_failure_puts_everything_back(monkeypatch):
    for g in "QR":
        put(PSX / f"{g} (Disc 1).chd"), put(PSX / f"{g} (Disc 2).chd")
    before, real = set(tree(PSX)), core.write_atomic
    monkeypatch.setattr(core, "write_atomic", lambda p, d: (_ for _ in ()).throw(OSError(28, "full")) if str(p).endswith("R.m3u") else real(p, d))
    with pytest.raises(OSError):
        discs.fix(discs.scan())
    assert set(tree(PSX)) == before and core.history() == []
