"""Made-up saves in the places Batocera's emulators keep them, copied from one emulator's to another's."""
import json
import os
import struct

import core
import gameid
import moves
import pytest
import saves
from conftest import put, tree
from test_links import link, other, two  # noqa: F401

S, R = core.SAVES, core.ROMS


def card(*names, fill=b"\1"):
    """A PS1 memory card with a save by each of these names."""
    top = b"MC".ljust(128, b"\0") + b"".join(struct.pack("<IIH", 0x51, 8192, 0xFFFF) + n.encode().ljust(118, b"\0") for n in names)
    return top.ljust(8192, b"\0") + fill * (15 * 8192)


def old(path, when=1_700_000_000):
    os.utime(path, (when, when))
    return path


def use_emulator(system, emulator, core_name):
    core.conf_edit({f"{system}.emulator": emulator, f"{system}.core": core_name})


def only():
    found = moves.scan()
    assert len(found) == 1, found
    return found[0]


@pytest.fixture
def quest(monkeypatch):
    monkeypatch.setattr(gameid, "playstation2", lambda path: "SLUS-00001")
    return put(R / "psx/Quest (USA).chd")


def test_ps1_from_duckstation_and_back(quest):
    duck, ours = put(S / "duckstation/memcards/Quest_1.mcd", card("BASLUS-00001Q")), S / "psx/Quest (USA).srm"
    put(S / "duckstation/memcards/Other_1.mcd", card("BASLUS-00009X"))
    one = only()
    assert one["state"] == "new" and one["from"].name == "DuckStation" and moves.targets(one) == [ours]
    moves.use(one)
    assert ours.read_bytes() == duck.read_bytes() and moves.scan() == []
    core.undo(core.history()[0]["file"])
    assert not ours.exists() and only()["state"] == "new"     # undone, so it's asked again
    # the other way: a card has to be there, because DuckStation picks its name
    use_emulator("psx", "duckstation", "duckstation")
    duck.unlink(), put(ours, card("BASLUS-00001Q", fill=b"\2"))
    assert only()["state"] == "first"
    put(duck, card("BASLUS-00001Q"))
    old(ours)
    assert only()["state"] == "older"
    moves.use(only())
    assert duck.read_bytes() == ours.read_bytes()


def test_a_card_with_other_games_is_left_alone(quest):
    use_emulator("psx", "duckstation", "duckstation")
    put(core.CONFIGS / "duckstation/settings.ini", "[MemoryCards]\nCard1Type = Shared\n")
    put(S / "psx/Quest (USA).srm", card("BASLUS-00001Q"))
    shared = put(S / "duckstation/memcards/shared_card_1.mcd", card("BASLUS-00001Q", "BASLUS-00009X", fill=b"\3"))
    assert moves.scan() == []
    shared.unlink()
    assert moves.targets(only()) == [shared]


def test_nothing_newer_is_replaced_silently(quest):
    old(put(S / "duckstation/memcards/Quest_1.mcd", card("BASLUS-00001Q")))
    ours = put(S / "psx/Quest (USA).srm", card("BASLUS-00001Q", fill=b"\7"))
    one = only()
    assert one["state"] == "older"
    moves.keep(one)
    assert moves.scan() == [] and ours.read_bytes()[-1] == 7
    put(S / "duckstation/memcards/Quest_1.mcd", card("BASLUS-00001Q", fill=b"\x08"))
    assert only()["state"] in ("new", "older")                 # played there again, so it's asked again


def test_undo_keeps_what_was_played_since(quest):
    old(put(S / "duckstation/memcards/Quest_1.mcd", card("BASLUS-00001Q")))
    ours = put(S / "psx/Quest (USA).srm", card("BASLUS-00001Q", fill=b"\7"))
    moves.use(only())
    ours.write_bytes(card("BASLUS-00001Q", fill=b"\x09"))      # the same size, as saves always are
    left = core.undo(core.history()[0]["file"])
    assert ours.read_bytes()[-1] == 9 and len(left) == 2


def test_undo_of_a_save_brought_in_keeps_progress():
    put(R / "snes/Hop.sfc"), old(put(saves.DROP / "Hop.srm", b"\1" * 8192))
    core.conf_edit({"snes.emulator": "libretro"})
    one = saves.scan()[0]
    saves.bring(one, *one["game"])
    (S / "snes/Hop.srm").write_bytes(b"\2" * 8192)
    core.undo(core.history()[0]["file"])
    assert (S / "snes/Hop.srm").read_bytes() == b"\2" * 8192


def test_n64_both_ways():
    put(R / "n64/Kart (USA).z64")
    eep, ours = put(S / "n64/Kart (USA).z64.eep", b"\5" * 0x800), S / "n64/Kart (USA).srm"
    pak = put(S / "n64/Kart (USA).z64.mpk", b"\6" * 0x20000)
    use_emulator("n64", "libretro", "mupen64plus-next")
    moves.use(only())
    data = ours.read_bytes()
    assert len(data) == 296960 and data[:0x800] == eep.read_bytes() and not data[0x20800:].strip(b"\xff")
    for n in range(4):                                         # four formatted, empty paks: the checksums games look at
        p = data[0x800 + n * 0x8000:][:0x8000]
        words = struct.unpack(">16H", p[32:64])
        assert words[14] == sum(words[:14]) & 0xFFFF and words[15] == (0xFFF2 - words[14]) & 0xFFFF and p[32:64] == p[96:128] == p[128:160] == p[192:224]
        assert p[256:512] == p[512:768] and p[257] == sum(p[266:512]) & 0xFF and not any(p[768:])
    # back, after playing on: SRAM too, and the paks aren't touched on either side
    ours.write_bytes(b"\7" * 0x800 + b"\x08" * 0x20000 + b"\x09" * 0x8000 + b"\xff" * 0x20000)
    use_emulator("n64", "mupen64plus", "gliden64")
    moves.use(only())
    assert eep.read_bytes() == b"\7" * 0x800 and (S / "n64/Kart (USA).z64.sra").read_bytes() == b"\x09" * 0x8000 and not (S / "n64/Kart (USA).z64.fla").exists()
    assert pak.read_bytes() == b"\6" * 0x20000
    eep.write_bytes(b"\x0a" * 0x800)
    use_emulator("n64", "libretro", "mupen64plus-next")
    moves.use(only())
    assert ours.read_bytes()[0x800:0x20800] == b"\x08" * 0x20000


def test_ds():
    put(R / "nds/Dogs.nds"), put(S / "nds/Dogs.dsv", saves.dress(S / "Dogs.dsv", b"\4" * 8192))
    moves.use(only())                                          # to melonDS, the usual one
    assert (S / "nds/Dogs.sav").read_bytes() == b"\4" * 8192
    (S / "nds/Dogs.sav").write_bytes(b"\5" * 65536)
    use_emulator("nds", "libretro", "desmume")
    moves.use(only())
    data = (S / "nds/Dogs.dsv").read_bytes()
    assert data[:65536] == b"\5" * 65536 and data[65536:].startswith(saves.DESMUME) and data.endswith(b"|-DESMUME SAVE-|")
    assert struct.unpack("<6I", data[-40:-16]) == (65536, 65536, 3, 2, 65536, 0)


def test_ds_saves_brought_in_go_where_the_core_looks():
    game = R / "nds/Dogs.nds"
    for emulator, name, ending in (("libretro", "desmume", ".dsv"), ("libretro", "melondsds", ".srm"), ("libretro", "melonds", ".sav"), ("melonds", "melonds", ".sav")):
        use_emulator("nds", emulator, name)
        assert saves.place("nds", game).suffix == ending
    use_emulator("nds", "drastic", "drastic")
    assert saves.place("nds", game) is None


def disc(path, code):
    return put(path, code + bytes(0x100))


def test_gamecube_and_wii():
    disc(R / "gamecube/Melee.iso", b"GALE01"), disc(R / "wii/Sports.iso", b"RSPE01")
    gci = put(S / "gamecube/User/GC/USA/Card A/01-GALE-Melee.gci", b"GALE01" + bytes(58))
    put(S / "gamecube/User/GC/USA/Card A/01-GZLE-Z.gci", b"GZLE01" + bytes(58))
    put(S / "wii/User/Wii/title/00010000/52535045/data/sub/save.dat", b"w")
    use_emulator("gamecube", "dolphin", "dolphin"), use_emulator("wii", "dolphin", "dolphin")
    found = {o["system"]: o for o in moves.scan()}
    for one in found.values():
        moves.use(one)
    alone = tree(S / "dolphin-emu")
    assert alone == {"GC/USA/Card A/01-GALE-Melee.gci": gci.read_bytes(), "Wii/title/00010000/52535045/data/sub/save.dat": b"w"} and moves.scan() == []
    put(core.CONFIGS / "dolphin-emu/Dolphin.ini", "[Core]\nSlotA = 1\n"), gci.write_bytes(b"GALE01" + b"\1" * 58)
    assert moves.scan() == []                                  # one big card instead of files


def test_scummvm_from_before_42():
    put(S / "scummvm/saves/monkey.s01", b"a"), put(S / "scummvm/saves/monkey.s02", b"b"), put(S / "scummvm/monkey.s01", b"a")
    moves.use(only())
    assert (S / "scummvm/monkey.s02").read_bytes() == b"b" and moves.scan() == [] and (S / "scummvm/saves/monkey.s02").exists()


def test_nothing_to_do_says_nothing(quest):
    put(R / "n64/Kart.z64"), put(R / "nds/Dogs.nds")
    put(S / "psx/Quest (USA).srm", card()), put(S / "nds/Dogs.srm", b"\xff" * 8192), put(S / "n64/Kart.srm", bytes(296960)), put(S / "n64/Kart.state1", b"s")
    assert moves.scan() == []


@two
def test_linked_saves_stay_links(quest, other):  # noqa: F811
    old(put(S / "duckstation/memcards/Quest_1.mcd", card("BASLUS-00001Q")))
    real = put(other / "Quest.srm", card("BASLUS-00001Q", fill=b"\7"))
    ours = link(S / "psx/Quest (USA).srm", real)
    moves.use(only())
    assert ours.is_symlink() and real.read_bytes() == card("BASLUS-00001Q")
    assert core.undo(core.history()[0]["file"]) == [] and ours.is_symlink() and real.read_bytes()[-1] == 7


def test_not_while_a_game_runs(quest, monkeypatch):
    put(S / "duckstation/memcards/Quest_1.mcd", card("BASLUS-00001Q"))
    one, before = only(), tree(S)
    monkeypatch.setattr(core, "menu_read", lambda *a, **k: (200, b"{}"))
    with pytest.raises(core.Problem):
        moves.use(one)
    assert tree(S) == before and not json.loads(moves.SEEN.read_text() if moves.SEEN.exists() else "{}")
