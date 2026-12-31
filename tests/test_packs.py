"""Packs from their maker's page. With OMK_REAL_PACK set, one real pack is downloaded and added."""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.error
import zipfile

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


# what each maker's newest version was called, and where in it the textures start, looked at in December 2026
REAL = {"BK Reloaded": ("bk-reloaded-v0.2.1-gliden64-png-hd.zip", "bk-reloaded-v0.2.1-gliden64-png-4k.zip"),
        "BT Reloaded": ("bt-reloaded-v0.1.1-gliden64-png-hd.zip", "bt-reloaded-v0.1.1-gliden64-hts-hd.7z"),
        "RE2 Reloaded": ("re2-reloaded-v2.0.0-png-hd.zip", "re2-reloaded-v2.0.0-png-4k.zip"),
        "Super Mario Sunshine UHD": ("GMS.7z", "GMS_update.7z"), "Kirby Air Ride UHD": ("GKY.7z", "x.7z"),
        "MKWii Reloaded": ("mkwii-reloaded-v0.2.0-dds.7z", "mkwii-reloaded-v0.2.0-png.zip"), "Contra 80s": ("Contra80s.zip", "Contra80s-Extras.zip"),
        "GoldenEye 007 HD": ("ge007-hd-v2025.12.30-gliden64-png-hd.zip", "ge007-hd-v2025.12.30-gliden64-hts-hd.7z"),
        "Bloody Roar 4 HD": ("Bloody.Roar.4.HD.DDS.BC3.Normal.rar", "Bloody.Roar.4.HD.DDS.BC3.Vivid.rar"),
        "InuYasha: Feudal Combat HD": ("InuYasha.Feudal.Combat.HD.DDS.BC3.Normal.rar", "InuYasha.Feudal.Combat.HD.PNG.Normal.rar"),
        "Galactic Wrestling HD": ("Galactic.Wrestling.Featuring.Ultimate.Muscle.HD.DDS.BC3.Normal.rar", "Galactic.Wrestling.Featuring.Ultimate.Muscle.PS2.Original.Dump.rar"),
        "Ben 10: Alien Force HD": ("Ben10-Alien-Force-PS2-HD-Textures-v0.3.zip", "Xbox-Buttons-v0.3.zip"),
        "Shinobi HD Texture Pack 1": ("Shinobi-HD-Texture-Pack-v2.zip", "Shinobi-Recomp.zip"),
        "Attack on Titan HD": ("The-Last-Wings-of-Mankind-HD-00040000000DF800.zip", "The-Last-Wings-of-Mankind-CHAIN-HD-0004000000134500.zip"),
        "Attack on Titan CHAIN HD": ("The-Last-Wings-of-Mankind-CHAIN-HD-0004000000134500.zip", "The-Last-Wings-of-Mankind-HD-00040000000DF800.zip"),
        "Attack on Titan 2 HD": ("Future-Coordinates-HD-00040000001AA200.zip", "The-Last-Wings-of-Mankind-HD-00040000000DF800.zip")}
# the same for GameBanana, with another file from the page where there is one
BANANA = {"Lylat Reloaded": ("lylat_reloaded_2019_legacy_and_lang.rar", ""), "Shadow the Hedgehog HD": ("shadow_the_hedgehog_hd.zip", ""),
          "Sonic Heroes AI HD": ("sonic_heroes_ai_hd_textures_dds_.7z", ""), "Super Paper Mario HD": ("r8pp01_razius_ai_7c008.rar", "r8pp01_ai_10e9b.rar"),
          "Sonic Unleashed HD Overhaul": ("hd_overhaul_9240f.7z", ""), "Faithful UHD Fortune Street": ("faithful_uhd_fortune_street_v3.zip", ""),
          "Haunting Ground HD Remaster": ("slus-21075.7z", ""),
          "Creature from the Krusty Krab HD": ("spongebob_-_creature_from_the_krusty_krab_hd_texture_pack_v10_.zip", "installation-settings_readme.zip"),
          "GTA Vice City Stories HD": ("slus-21590.zip", ""), "Persona 2: Innocent Sin HD UI": ("ulus10584.zip", ""),
          "Persona 2: Eternal Punishment HD": ("uljm06081_eb645.rar", "red_eyed_shadows.rar"),
          "Ben 10: Cosmic Destruction HD": ("ben_10_ultimate_alien_cosmic_destruction_hd_textures_v10.zip", ""),
          "SmackDown! vs. Raw 2006 HD": ("wwe_smackdown_vs_raw_2006.zip", "hotfix_v11_4801e.zip"),
          "ACNL 4K TrueShade": ("acnl_4k_texture_pack_201_trueshade_by_thisstombi.zip", ""), "Kirby Triple Deluxe in HD": ("kirby_td_in_hd_87d2a.zip", ""),
          "Paper Jam 4x": ("0004000000132700.7z", ""), "PLvPW HD, menus only": ("plvpw_hd_texture_pack_ui_only.zip", ""),
          "Shin Megami Tensei IV HD": ("smt_iv_hd_12.zip", "playstation_buttons_normal_d3260.zip"),
          "Radiant Historia HD": ("radiant_historia_hd_texture_pack_v10.rar", ""), "Etrian Odyssey Nexus HD Portraits": ("hd_portaitsver3.7z", "hd_texts.7z"),
          "Sonic Generations HD": ("sonic_generations_hd_textures.zip", ""), "Yo-kai Watch 2 Upscaled HD": ("psychicspecters_1b6a7.7z", ""),
          "5X Redrawn UI": ("pokemon_xy_5x_gui_v25.zip", ""), "Dragon Quest VIII HD, menus only": ("dq8-4xhd_ui-only_110.zip", "dq8-4xhd_patch_110.zip"),
          "SoniPro HD": ("sonipro.zip", "")}


def test_the_right_file_of_each_maker(monkeypatch):
    made = {m[0]: m for m in packs.MADE}
    assert set(BANANA) == {m[0] for m in packs.MADE if isinstance(m[4], int)}
    assert set(REAL) | set(BANANA) | {"SM64 Reloaded", "OoT Reloaded", "MM Reloaded", "MK64 Reloaded", "SSB Reloaded"} == set(made)
    for pack, (right, wrong) in REAL.items():
        page, files = made[pack][4:]
        monkeypatch.setattr(packs, "ask", lambda address, start=0, page=page: Reply(json.dumps({"tag_name": "v1", "assets": [
            {"name": n, "browser_download_url": f"https://github.com/{page}/releases/download/v1/{n}", "size": 5} for n in (right, wrong)]}).encode()))
        found = packs.newest({"pack": pack, "page": page, "files": files})
        assert [p[0].rsplit("/", 1)[-1] for p in found["parts"]] == [right]
        assert not re.search(files + "$", wrong)


def banana(monkeypatch, listed):
    """A page on GameBanana with these files: [(name, when, contents, where it says the download is)]"""
    data = {f"https://gamebanana.com/dl/{i}": d for i, (_, _, d, _) in enumerate(listed)}
    page = {"_aFiles": [{"_idRow": i, "_sFile": n, "_tsDateAdded": when, "_nFilesize": len(d), "_sMd5Checksum": hashlib.md5(d, usedforsecurity=False).hexdigest(),
                         "_sDownloadUrl": at or f"https://gamebanana.com/dl/{i}"} for i, (n, when, d, at) in enumerate(listed)]}
    monkeypatch.setattr(packs, "ask", lambda address, start=0: Reply(data[address][start:] if address in data else json.dumps(page).encode()))


def test_the_right_file_on_gamebanana(monkeypatch):
    """The newest one that fits, though add-ons may be newer still."""
    made = {m[0]: m for m in packs.MADE}
    for pack, (right, wrong) in BANANA.items():
        name, ending = right.rsplit(".", 1)
        banana(monkeypatch, [(right, 1700000000, b"new", ""), (f"{name}_0a1b2.{ending}", 1600000000, b"old", ""), (wrong or "readme.txt", 1800000000, b"other", "")])
        found = packs.newest({"pack": pack, "page": made[pack][4], "files": made[pack][5]})
        assert found == {"version": "2023-11-14", "size": 3, "ending": f".{ending}", "parts": [("https://gamebanana.com/dl/0", 3, hashlib.md5(b"new").hexdigest())]}


def test_a_pack_from_gamebanana(tmp_path, monkeypatch):
    """For either region the maker names, and into the folder of the one that's here, whatever the maker's own is called."""
    textures.LIBRARY["3ds"] = [{"id": "0004000000055E00", "name": "Y", "path": str(core.ROMS / "3ds/Y.3ds")}]
    data = make_zip(tmp_path / "x.zip", ["read me.txt", "5X HUD/bag/tex1_128x32_547699D44D2C2410_13_mip0.png", "5X HUD/map/tex1_256x256_24FD4EDB55375DB2_13_mip0.png"]).read_bytes()
    banana(monkeypatch, [("pokemon_xy_5x_gui_v25.zip", 5, data, "")])
    o = one("5X Redrawn UI")
    assert (o["id"], o["have"], packs.link(o["page"])) == ("0004000000055E00", False, "https://gamebanana.com/mods/578206")
    found = packs.newest(o)
    with pytest.raises(core.Problem, match="damaged"):
        packs.bring(o, found | {"parts": [(*found["parts"][0][:2], "0" * 32)]}, lambda _: None, GO)
    assert not one("5X Redrawn UI")["have"]
    assert "in and on" in packs.bring(o, found, lambda _: None, GO)
    assert set(tree(textures.emulator_folder("3ds"))) == {f"0004000000055E00/{f}" for f in ("bag/tex1_128x32_547699D44D2C2410_13_mip0.png", "map/tex1_256x256_24FD4EDB55375DB2_13_mip0.png")}
    textures.LIBRARY["3ds"].append({"id": "0004000000055D00", "name": "X", "path": str(core.ROMS / "3ds/X.3ds")})
    assert {o["id"]: o["have"] for o in packs.offers() if o["pack"] == "5X Redrawn UI"} == {"0004000000055D00": False, "0004000000055E00": True}


def test_gamebanana_goes_wrong(monkeypatch):
    o = {"pack": "SoniPro HD", "page": 712346, "files": r"^sonipro\w*\.zip"}
    for listed in ([("else.zip", 1, b"x", "")], [("sonipro.zip", 1, b"x", "https://example.com/dl/1")], []):
        banana(monkeypatch, listed)
        with pytest.raises(core.Problem, match="no file.*gamebanana.com/mods/712346"):
            packs.newest(o)

    def ask(*_):
        raise urllib.error.HTTPError("", 429, "", {}, None)
    monkeypatch.setattr(packs, "ask", ask)
    with pytest.raises(core.Problem, match="GameBanana doesn't answer.*an hour"):
        packs.newest(o)


def pack_file(tmp_path, name, files):
    """An archive like the maker's: a .7z when that's what they use."""
    if name.endswith(".zip"):
        return make_zip(tmp_path / name, files).read_bytes()
    for f in files:
        put(tmp_path / "src" / f, f)
    subprocess.run([shutil.which("7z"), "a", str(tmp_path / name), "."], cwd=tmp_path / "src", check=True, capture_output=True)
    return (tmp_path / name).read_bytes()


def disc(name, system, code):
    put(core.ROMS / system / name, code.encode() + bytes(200))


def one(pack):
    return next(o for o in packs.offers() if o["pack"] == pack)


def bring(monkeypatch, pack, name, data):
    monkeypatch.setattr(packs, "ask", lambda address, start=0: Reply(data[start:]))
    return packs.bring(one(pack), {"version": "v1", "size": len(data), "ending": name[name.rindex("."):], "parts": [(f"https://github.com/x/{name}", len(data), None)]}, lambda _: None, GO)


@pytest.mark.skipif(not shutil.which("7z"), reason="needs 7z")
def test_gamecube_and_wii_packs(tmp_path, monkeypatch):
    """The makers' own folders, which Dolphin wouldn't all find: GMS/Textures/GMS, and one named after nothing."""
    disc("Sunshine (Europe).iso", "gamecube", "GMSP01"), disc("Kart (USA).iso", "wii", "RMCE01")
    sun = pack_file(tmp_path / "a", "GMS.7z", ["GMS/logo.png", "GMS/Textures/GMS/sky/tex1_64x64_3f21b963cd4409bf_5.dds", "GMS/Textures/GMS/sea/tex1_8x8_ab4bb41c505855fa_14.dds"])
    kart = pack_file(tmp_path / "b", "mkwii-reloaded-v0.2.0-dds.7z", ["readme.txt", "MKWii Reloaded (DDS)/UI/tex1_64x64_3e48656ad157b887_14.dds", "MKWii Reloaded (DDS)/Tracks/tex1_8x8_091c5cc0d7f61573_14.dds"])
    assert "in and on" in bring(monkeypatch, "Super Mario Sunshine UHD", "GMS.7z", sun)
    assert "in and on" in bring(monkeypatch, "MKWii Reloaded", "mkwii-reloaded-v0.2.0-dds.7z", kart)
    assert set(tree(textures.emulator_folder("gamecube"))) == {"GMS/sky/tex1_64x64_3f21b963cd4409bf_5.dds", "GMS/sea/tex1_8x8_ab4bb41c505855fa_14.dds",
                                                              "RMC/UI/tex1_64x64_3e48656ad157b887_14.dds", "RMC/Tracks/tex1_8x8_091c5cc0d7f61573_14.dds"}
    assert one("Super Mario Sunshine UHD")["have"] and one("MKWii Reloaded")["have"]
    assert "gamecube.hires_textures=1" in core.CONF.read_text() and "wii.hires_textures=1" in core.CONF.read_text()
    assert not list(core.content_folder("gamecube", "textures").iterdir())


def test_extras_next_to_the_pack_stay_out(tmp_path, monkeypatch):
    """Shadow the Hedgehog comes with other colors in a second folder, for the same textures."""
    disc("Shadow (USA).iso", "gamecube", "GUPE8P")
    name = "tex1_64x64_3f21b963cd4409bf_5.dds"
    data = make_zip(tmp_path / "x.zip", [f"GUP/Shadow/{name}", "GUP/HUD/tex1_8x8_ab4bb41c505855fa_14.dds", f"Optional Shadow Colors/Red/{name}"]).read_bytes()
    assert "in and on" in bring(monkeypatch, "Shadow the Hedgehog HD", "shadow_the_hedgehog_hd.zip", data)
    assert set(tree(textures.emulator_folder("gamecube"))) == {f"GUP/Shadow/{name}", "GUP/HUD/tex1_8x8_ab4bb41c505855fa_14.dds"}


def test_a_disc_that_already_has_a_pack():
    """Dolphin only looks at the folder with the whole ID when there is one, so the new pack has to go there."""
    disc("Sunshine (USA).iso", "gamecube", "GMSE01")
    assert (one("Super Mario Sunshine UHD")["id"], one("Super Mario Sunshine UHD")["have"]) == ("GMS", False)
    put(textures.emulator_folder("gamecube") / "GMSE01/tex1_8x8_0123456789abcdef_14.dds")
    assert (one("Super Mario Sunshine UHD")["id"], one("Super Mario Sunshine UHD")["have"]) == ("GMSE01", True)


def test_a_nes_pack_goes_by_the_rom_itself(tmp_path, monkeypatch):
    rom = b"NES\x1a" + bytes(12) + b"run and gun" * 99
    what = hashlib.sha1(rom).hexdigest()
    monkeypatch.setattr(packs, "MADE", tuple((*m[:3], what, *m[4:]) if m[0] == "Contra 80s" else m for m in packs.MADE))
    put(core.ROMS / "nes/Contra (Japan).nes", b"NES\x1a" + bytes(99))
    assert not [o for o in packs.offers() if o["system"] == "nes"]
    put(core.ROMS / "nes/Soldiers.nes", rom)
    textures.LIBRARY.clear()
    archive = tmp_path / "Contra80s.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for n, text in (("readme.txt", "hi"), ("screenshots/a.png", "x"), ("Contra (U) [!]/hires.txt", f"<ver>106\n<supportedRom>{what.upper()}\n"), ("Contra (U) [!]/a.png", "x")):
            z.writestr("Contra80s-v1/" + n, text)
    assert "in and on" in bring(monkeypatch, "Contra 80s", "Contra80s.zip", archive.read_bytes())
    assert set(tree(textures.emulator_folder("nes"))) == {"Soldiers/hires.txt", "Soldiers/a.png"}
    assert 'nes["Soldiers.nes"].core=mesen' in core.CONF.read_text() and one("Contra 80s")["have"]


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
    found = {"version": "v2.0.1", "size": 226173280, "ending": ".zip",
             "parts": [("https://github.com/GhostlyDark/SSB-Reloaded/releases/download/v2.0.1/ssb-reloaded-v2.0.1-gliden64-png.zip", 226173280,
                                                                "3e33528a5b9bbca5373ced10dffe7db84c13c9394d62c30088c01add45c509d5")]}
    said = []
    assert "in and on" in packs.bring(o, found, said.append, GO)
    assert "Downloading... 100%" in said and len(tree(textures.emulator_folder("n64"))) > 4700
