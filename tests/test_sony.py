"""PS3, PS4 and PS Vita updates. The PS3 part runs Batocera's own tool on a made-up package when BATOCERA_SOURCE has it."""
import hashlib
import os
import shutil
import struct
import subprocess
import threading
import zipfile
from pathlib import Path

import core
import pytest
import sony
import starters
from conftest import put, tree
from test_starters import make_sfo

GO = threading.Event()
REAL = Path(os.environ.get("BATOCERA_SOURCE", "/none")) / "package/batocera/core/batocera-desktopapps/toolbox"
R, U = core.ROMS, core.CONTENT


@pytest.fixture(autouse=True)
def machine(box, monkeypatch):
    GO.clear()
    monkeypatch.setattr(starters, "TOOLBOX", box / "toolbox")
    monkeypatch.setenv("OMK_TOOLBOX", str(box / "toolbox"))
    monkeypatch.setattr(sony, "BIN", box / "bin")
    es = box / "es/es_systems.cfg"
    es.write_text(es.read_text().replace("</systemList>", "<system><name>psvita</name><path>/userdata/roms/psvita</path><extension>.zip .psvita</extension></system></systemList>"))
    (R / "psvita").mkdir(parents=True)
    return box


def ps3_pkg(game, files, kind=4):
    """A package the way developers make them, which has no key in it."""
    head, names, body, table = 0x100, b"", b"", b""
    base = len(files) * 32
    for n in files:
        names += n.encode().ljust(-(-len(n) // 16) * 16, b"\0")
    at, where = base, base + len(names)
    for n, d in files.items():
        table += struct.pack(">IIQQII", at, len(n), where + len(body), len(d), 0x80000003, 0)
        body += d.ljust(-(-len(d) // 16) * 16, b"\0")
        at += -(-len(n) // 16) * 16
    data, qa = table + names + body, hashlib.sha1(b"x").digest()[:16]
    stream = b"".join(hashlib.sha1(qa[:8] * 2 + qa[8:] * 2 + bytes(24) + i.to_bytes(8, "big")).digest()[:16] for i in range(len(data) // 16))
    meta = struct.pack(">III", 2, 4, kind)
    out = b"\x7fPKG" + struct.pack(">HHIIIIQQQ", 0, 1, 0xC0, 1, len(meta), len(files), head + len(data), head, len(data)) + f"UP0001-{game}_00-BLOB000000000000".encode().ljust(48, b"\0")
    return (out + qa + bytes(16)).ljust(0xC0, b"\0") + meta.ljust(head - 0xC0, b"\0") + bytes(a ^ b for a, b in zip(data, stream))


def program(path, body):
    put(path, "#!/usr/bin/env python3\nimport sys, os, pathlib, zipfile\na = sys.argv\n" + body).chmod(0o755)


def states():
    return {(s["label"], s["kind"], s["version"]): s["state"] for s in sony.scan()}


def quiet(_):
    pass


def go():
    return sony.install(sony.scan(), quiet, GO)


def test_ps3_disc_game(machine):
    put(R / "ps3/Blob Racer.ps3/PS3_GAME/PARAM.SFO", make_sfo(TITLE_ID="BLUS30001"))
    file = put(U / "ps3-content/updates/UP0001-BLUS30001_00-X-A0102-V0100-PE.pkg", ps3_pkg("BLUS30001", {"PARAM.SFO": b"new"}))
    put(U / "ps3-content/dlc/other.pkg", ps3_pkg("BLES99999", {"a": b"b"})), put(U / "ps3-content/updates/whole.pkg", ps3_pkg("BLUS30001", {"a": b"b"}, 5)), put(U / "ps3-content/updates/part.pkg", b"xx")
    assert states() == {("Blob Racer", "update", "1.02"): "new", ("other", "dlc", ""): "bad", ("Blob Racer", "update", ""): "bad", ("part", "update", ""): "bad"}
    with pytest.raises(core.Problem, match="File, Install Packages"):
        go()                                                   # Batocera 42 and 43
    put(machine / "toolbox/ps3.toolbox")
    with pytest.raises(core.Problem, match="once first"):
        go()
    old = put(sony.HDD / "game/NPUB30000/USRDIR/EBOOT.BIN")
    put(sony.RPCS3 / "vfs.yml", "/dev_hdd0/: /var/run/overlays/x/dev_hdd0/\n/games/: y\n")
    program(machine / "bin/rpcs3", f"assert a[1:3] == ['--headless', '--installpkg']\np = pathlib.Path({str(sony.HDD)!r}) / 'game/BLUS30001'\np.mkdir(exist_ok=True)\n(p / 'PARAM.SFO').write_text('new')\n")
    assert go() == "1 installed" and states()[("Blob Racer", "update", "1.02")] == "in"
    assert (sony.RPCS3 / "vfs.yml").read_text() == f"/dev_hdd0/: {sony.HDD}/\n/games/: y\n"
    core.undo(core.history()[0]["file"])
    assert not (sony.HDD / "game/BLUS30001").exists() and old.exists() and file.exists()


def test_ps3_that_fails(machine):
    put(R / "ps3/Blob.ps3/PS3_GAME/PARAM.SFO", make_sfo(TITLE_ID="BLUS30001")), put(U / "ps3-content/updates/a.pkg", ps3_pkg("BLUS30001", {"a": b"b"}))
    put(sony.HDD / "game/OLD/x"), os.utime(sony.HDD / "game/OLD", (1, 1))
    program(machine / "bin/rpcs3", "")
    sony.time.sleep(2.1)
    with pytest.raises(core.Problem, match="RPCS3 couldn't"):
        go()
    assert not core.history() and list(states().values()) == ["new"]


@pytest.mark.skipif(not (REAL / "ps3.toolbox").exists() or not shutil.which("mksquashfs"), reason="needs Batocera 44's source and squashfs-tools")
def test_ps3_packed_game_with_batoceras_own_tool(machine, tmp_path):
    put(tmp_path / "g/dev_hdd0/game/NPUB30001/USRDIR/EBOOT.BIN", b"old"), put(tmp_path / "g/dev_hdd0/game/NPUB30001/USRDIR/keep", b"keep")
    packed = R / "ps3/Blob Puzzle (USA) [NPUB30001].squashfs"
    subprocess.run(["mksquashfs", tmp_path / "g", packed, "-quiet", "-no-progress"], check=True, stdout=subprocess.DEVNULL)
    put(machine / "toolbox/ps3.toolbox", (REAL / "ps3.toolbox").read_bytes())
    put(U / "ps3-content/updates/a.pkg", ps3_pkg("NPUB30001", {"USRDIR/EBOOT.BIN": b"newer" * 9000, "PARAM.SFO": b"1.01"}))
    assert go() == "1 installed" and [p.name for p in (R / "ps3").iterdir()] == [packed.name]
    subprocess.run(["unsquashfs", "-q", "-n", "-d", tmp_path / "out", packed], check=True, stdout=subprocess.DEVNULL)
    assert tree(tmp_path / "out/dev_hdd0/game/NPUB30001") == {"USRDIR/EBOOT.BIN": b"newer" * 9000, "USRDIR/keep": b"keep", "PARAM.SFO": b"1.01"}


FAKE4 = '''
import pathlib, types
class PkgReader:
    def __init__(self, path): self.path, (self.id, self.cat, self.ver, self.title) = path, pathlib.Path(path).read_text().split("|")
    files = [types.SimpleNamespace(path="eboot.bin", size=3), types.SimpleNamespace(path="a/b", size=3)]
    def info(self): return types.SimpleNamespace(title_id=self.id, category=self.cat, app_version=self.ver, title=self.title)
    def read_file(self, item): yield b"new"
    def __enter__(self): return self
    def __exit__(self, *_): pass
class PkgSource:
    def __init__(self, path, info): self.path, self.info = path, info
    role = property(lambda s: {"gp": "update", "ac": "dlc"}.get(s.info.category, "base"))
class Progress:
    def __init__(self, n): pass
    def advance(self, n): print("50%")
def format_version(v): return v.lstrip("0")
def process_group(title_id, sources, root, keep_sources=False, level=6, jobs=1):
    assert keep_sources
    pathlib.Path(root, "done").write_text(title_id + sources[0].role)
    return True
'''


def test_ps4(machine):
    put(R / "ps4/CUSA00001/eboot.bin", b"old"), put(R / "ps4/CUSA00001/sce_sys/param.sfo", make_sfo(TITLE_ID="CUSA00001", TITLE="Blob Folder")), put(R / "ps4/Blob Zar (USA) [v1.00] [CUSA00002].zar")
    put(U / "ps4-content/updates/a.pkg", "CUSA00001|gp|01.05|Blob"), put(U / "ps4-content/updates/b.pkg", "CUSA00002|gp|01.02|Blob"), put(U / "ps4-content/updates/c.pkg", "CUSA00002|gd|01.00|Blob")
    assert {s["why"] for s in sony.scan()} == {"Needs Batocera 44 or newer"}
    put(machine / "toolbox/ps4.toolbox", FAKE4)
    assert states() == {("Blob Folder", "update", "1.05"): "new", ("Blob Zar", "update", "1.02"): "new", ("Blob Zar", "update", "1.00"): "bad"}
    said = []
    assert sony.install(sony.scan(), said.append, GO) == "2 installed"
    assert "Installing... 50%" in said and (R / "ps4/done").read_text() == "CUSA00002update"
    assert tree(R / "ps4/CUSA00001-UPDATE") == {"eboot.bin": b"new", "a/b": b"new"} and (R / "ps4/CUSA00001/eboot.bin").read_bytes() == b"old"
    core.undo(core.history()[0]["file"])
    assert not (R / "ps4/CUSA00001-UPDATE").exists()


def dump(path, **about):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("x/sce_sys/param.sfo", make_sfo(**about)), z.writestr("x/eboot.bin", b"new")


def test_vita(machine):
    put(sony.VITA / "app/PCSE00001/eboot.bin"), put(sony.VITA / "app/PCSE00001/sce_sys/param.sfo", make_sfo(TITLE="Blob Pocket"))
    old = put(sony.VITA / "patch/PCSE00001/old", b"old")
    dump(U / "psvita-content/updates/u.zip", TITLE_ID="PCSE00001", CATEGORY="gp", APP_VER="01.03", TITLE="B")
    dump(U / "psvita-content/dlc/d.vpk", TITLE_ID="PCSE00001", CATEGORY="ac", APP_VER="01.00", TITLE="B", CONTENT_ID="UP0001-PCSE00001_00-LEVELPACK0000001")
    dump(U / "psvita-content/dlc/e.zip", TITLE_ID="PCSE00009", CATEGORY="ac", APP_VER="01.00", TITLE="Else")
    assert sorted(states().values()) == ["bad", "new", "new"]
    with pytest.raises(core.Problem, match="once first"):
        go()
    put(sony.VITA_CONF, "x: y\n")
    program(machine / "bin/vita3k/Vita3K", f"""import time
u = pathlib.Path({str(sony.VITA)!r})
p = u / ('patch/PCSE00001' if a[-1].endswith('u.zip') else 'addcont/PCSE00001/LEVELPACK0000001')
assert not p.exists()
p.mkdir(parents=True), (p / 'eboot.bin').write_text('new')
print('Blob [PCSE00001] installed successfully!', flush=True)
time.sleep(60)
""")
    began = sony.time.monotonic()
    assert go() == "2 installed" and sony.time.monotonic() - began < 20     # it doesn't wait for Vita3K's menu
    assert not old.exists() and (sony.VITA / "addcont/PCSE00001/LEVELPACK0000001/eboot.bin").exists()
    for h in core.history():
        core.undo(h["file"])
    assert old.read_bytes() == b"old" and not (sony.VITA / "addcont/PCSE00001/LEVELPACK0000001").exists()


def test_vita_games_get_their_file():
    put(sony.VITA / "app/PCSE00001/eboot.bin"), put(sony.VITA / "app/PCSE00001/sce_sys/param.sfo", make_sfo(TITLE="Blob: Pocket")), put(sony.VITA / "app/PCSE00002/eboot.bin")
    put(R / "psvita/Mine [PCSE00002].psvita")
    (one,) = [f for f in starters.scan() if f["system"] == "psvita"]
    starters.fix([one])
    assert (R / "psvita/Blob Pocket [PCSE00001].psvita").exists() and not [f for f in starters.scan() if f["system"] == "psvita"]


def test_the_screen(machine):
    import app
    import pygame
    from test_app import wait
    put(sony.VITA / "app/PCSE00001/eboot.bin"), dump(U / "psvita-content/updates/u.zip", TITLE_ID="PCSE00001", CATEGORY="gp", APP_VER="01.03", TITLE="B")
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    a.open_wiiu(), a.draw()
    assert a.pages[-1]["items"][0]["label"] == "Install 1 for PS Vita"
    a.act("ok"), a.draw(), a.act("ok"), wait(a)
    assert "once first" in a.dialog["text"]
