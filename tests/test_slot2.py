import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import core
import slot2
import threeds
from conftest import put, tree

DS, GBA = slot2.DS / "Pocket Monster - Pokemon Platinum (USA).nds", slot2.GBA / "Pokemon - Emerald Version (USA, Europe).gba"
SAVE = core.SAVES / "gba" / f"{GBA.stem}.srm"


def fake(name, text):
    path = put(slot2.BIN.with_name(name), "#!/bin/bash\n" + text)
    path.chmod(0o755)
    return path


def ready():
    # writes down what it was given, and a change in the cartridge's save when asked to
    fake("melonDS", 'printf "%s\\n" "$@" > "$OMK_RUN.args"\n[ -n "$CHANGE" ] && printf changed | dd of="$CHANGE" conv=notrunc 2>/dev/null\nexit 0\n')
    put(DS), put(GBA, b"rom"), put(slot2.GBA / "Advance Wars.gba"), put(SAVE, b"\1" * 131072 + b"clock data 16byt")


def play(change=""):
    slot2.start(str(DS), "melonds")
    subprocess.run([slot2.BIN, "-f", DS], env=os.environ | {"CHANGE": change}, check=True)
    args = Path(os.environ["OMK_RUN"] + ".args").read_text().splitlines()
    slot2.stop()
    return args


def test_a_cartridge_goes_in_and_out():
    ready()
    put(core.SAVES / "nds" / f"{DS.stem}.srm", b"\2" * 8192 + b"|<--Snip above here to create a raw sav by excluding this DeSmuME savedata footer:" + bytes(40))
    before, real = tree(core.USERDATA), slot2.BIN.read_bytes()
    (g,) = slot2.scan()
    assert [p for p, _ in g["good"]] == [GBA] and not g["gba"]
    slot2.link(DS, GBA)
    assert slot2.HOOK.resolve().name == "hook.sh" and os.access(slot2.HOOK, os.X_OK)
    assert core.conf_all()[f'nds["{DS.name}"].emulator'] == "melonds"
    assert (core.SAVES / "nds" / f"{DS.stem}.sav").read_bytes() == b"\2" * 8192
    args = play()
    assert args[:2] == ["-f", str(DS)] and args[2].endswith(f"{GBA.stem} (slot 2).gba")
    assert slot2.BIN.read_bytes() == real and not slot2.REAL.exists() and SAVE.read_bytes()[:3] == b"\1\1\1"
    assert not [p for p in (core.SAVES / "nds").iterdir() if "slot 2" in p.name]
    core.undo(core.history()[0]["file"])
    after = tree(core.USERDATA)
    after.pop("system/logs/omakasera.log"), after.pop("system/add-ons/omakasera/slot2.json")
    assert after == before and not slot2.links()


def test_a_changed_save_goes_back_and_the_old_one_is_kept():
    ready()
    slot2.link(DS, GBA)
    play(str(core.SAVES / "nds" / f"{GBA.stem} (slot 2).sav"))
    assert SAVE.read_bytes() == b"changed" + b"\1" * 131065 + b"clock data 16byt"
    (kept,) = slot2.KEEP.iterdir()
    assert kept.read_bytes()[:7] == b"\1" * 7


def test_other_games_and_accidents():
    ready()
    slot2.link(DS, GBA)
    slot2.start(str(DS), "libretro")
    assert not slot2.REAL.exists()                             # another emulator, nothing to do
    slot2.start(str(DS.with_name("x.nds")), "melonds")
    assert not slot2.REAL.exists()
    slot2.start(str(DS), "melonds")                            # and then the power goes out: /tmp and /usr are new after a boot
    shutil.rmtree(slot2.RUN)
    slot2.REAL.replace(slot2.BIN)
    assert len(play()) == 3
    GBA.unlink()
    assert len(play()) == 2                                    # the GBA game is gone: the DS game still starts
    slot2.link(DS, None)
    assert not slot2.HOOK.exists() and not slot2.links()


def test_zip_and_quotes():
    ready()
    odd = slot2.GBA / "Mike's $HOME `x`.zip"
    with zipfile.ZipFile(odd, "w") as z:
        z.writestr("inside.gba", "rom!")
    slot2.link(DS, odd)
    slot2.start(str(DS), "melonds")
    assert (slot2.RUN / "Mike's $HOME `x` (slot 2).gba").read_bytes() == b"rom!"
    slot2.stop()
    assert play()[2].endswith("Mike's $HOME `x` (slot 2).gba")


# ---------------------------------------------------------------- 3DS
def tmd(number, version):
    return (0x10004).to_bytes(4, "big") + bytes(0x140 - 4 + 0x4C) + number.to_bytes(8, "big") + bytes(0x9C - 0x54) + version.to_bytes(2, "big") + bytes(0x400)


def cia(path, number, version):
    head = (0x2020).to_bytes(4, "little") + bytes(4) + (0xA00).to_bytes(4, "little") + (0x350).to_bytes(4, "little")
    return put(path, head.ljust(0x2040, b"\0") + bytes(0xA00) + bytes(0x380) + tmd(number, version))


AZAHAR = '''[ "$1" = -i ] || exit 9
case "$2" in *locked*) echo "Failed to install CIA: CIA is encrypted."; exit 7 ;; esac
D="$XDG_DATA_HOME/azahar-emu/sdmc/Nintendo 3DS/%s/%s/title/%s/content"; mkdir -p "$D"; tail -c +$((0x2040 + 0xA00 + 0x380 + 1)) "$2" > "$D/00000000.tmd"
echo Installed CIA successfully.
'''


def test_3ds_updates():
    number = 0x0004000E00112233
    fake("azahar", AZAHAR % ("0" * 32, "0" * 32, "0004000e/00112233"))
    cia(threeds.CONTENT / "updates/Island update.cia", number, 1040), put(threeds.CONTENT / "dlc/broken.cia", b"nothing")
    put(core.ROMS / "3ds/Island (USA).3ds", bytes(0x100) + b"NCSD" + bytes(4) + (0x0004000000112233).to_bytes(8, "little") + bytes(32))
    before = tree(core.USERDATA)
    found = {i["label"]: i["state"] for i in threeds.scan()}
    assert found == {"Island": "new", "broken": "bad"}
    assert threeds.install(threeds.scan()) == "1 installed" and threeds.installed(number) == 1040
    assert {i["label"]: i["state"] for i in threeds.scan()}["Island"] == "in"
    cia(threeds.CONTENT / "updates/newer.cia", number, 2064)
    assert threeds.install(threeds.scan()) == "1 installed" and threeds.installed(number) == 2064
    assert sorted(i["state"] for i in threeds.scan()) == ["bad", "in", "older"]
    core.undo(core.history()[0]["file"])
    assert threeds.installed(number) == 1040                   # the older update is back
    cia(threeds.CONTENT / "updates/newer.cia", number, 2064).rename(threeds.CONTENT / "updates/locked.cia")
    try:
        threeds.install(threeds.scan())
        raise AssertionError
    except core.Problem as e:
        assert "encrypted" in str(e) and threeds.installed(number) == 1040
    core.undo(core.history()[0]["file"])
    (threeds.CONTENT / "updates/locked.cia").unlink()
    after = tree(core.USERDATA)
    after.pop("system/logs/omakasera.log")
    assert after == before
