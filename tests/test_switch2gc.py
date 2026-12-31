"""The Switch 2 GameCube controller, played by a stand-in that answers like the documented one. No real one was tried yet."""
import json
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import core
import pads
import pytest
import switch2gc
from conftest import put

MINE, THEIRS = bytes.fromhex("5f1185ebf148"), bytes.fromhex("8816c255e298")
UUIDS = {0x0A: switch2gc.INPUT, 0x14: switch2gc.COMMAND, 0x1A: switch2gc.ANSWER}


def packed(*n):
    return b"".join(bytes([a & 255, a >> 8 | (b & 15) << 4, b >> 4]) for a, b in zip(n[::2], n[1::2]))


def report(buttons=0, left=(2000, 2100), right=(2048, 2048), lt=30, rt=30):
    data = bytearray(63)
    data[4:8], data[10:13], data[13:16], data[0x3C], data[0x3D] = struct.pack("<I", buttons), packed(*left), packed(*right), lt, rt
    return bytes(data)


class Fake(threading.Thread):
    """The controller's end of the connection."""
    def __init__(self, sock, product=0x2073, moved=0, own=False):
        super().__init__(daemon=True)
        self.sock, self.moved, self.heard, self.on = sock, moved, [], set()
        self.flash = {0x13000: bytes(18) + struct.pack("<HH", 0x57E, product) + bytes(42), 0x130A8: packed(2000, 2100, 1000, 1000, 1000, 1000),
                      0x130E8: b"\xff" * 9, 0x13140: b"\x20\x24", 0x1FC040: b"\xb2\xa1" + packed(1900, 2100, 500, 500, 500, 500) if own else b"\xff" * 11,
                      0x1FC060: b"\xff" * 11, 0x1FC080: b"\xff" * 11}

    def run(self):
        while data := self.sock.recv(1024):
            self.answer(data)

    def answer(self, d):
        op = d[0]
        if op == 0x02:
            self.sock.send(struct.pack("<BH", 3, 512))
        elif op == 0x04:
            start = struct.unpack_from("<H", d, 1)[0]
            long = [h + self.moved for h in UUIDS if h + self.moved >= start]
            short = [h + self.moved + 1 for h in (0x0A, 0x1A) if h + self.moved + 1 >= start]
            first = min(long + short, default=None)
            if first is None:
                self.sock.send(struct.pack("<BBHB", 1, 4, start, 0x0A))
            elif first in long:
                self.sock.send(b"\5\2" + struct.pack("<H", first) + bytes.fromhex(UUIDS[first - self.moved])[::-1])
            else:
                self.sock.send(b"\5\1" + struct.pack("<HH", first, 0x2902))
        elif op == 0x12:
            assert d[3:] == b"\1\0"
            self.on.add(struct.unpack_from("<H", d, 1)[0] - self.moved)
            self.sock.send(b"\x13")
        elif op == 0x52:
            assert struct.unpack_from("<H", d, 1)[0] == 0x14 + self.moved and 0x1B in self.on
            number, sub, body = d[3], d[6], d[11:]
            assert d[4:6] == b"\x91\1" and d[8] == len(body)
            self.heard.append((number, sub, body))
            out = bytes(4)
            if (number, sub) == (2, 4):
                size, at = body[0], struct.unpack_from("<I", body, 4)[0]
                out = bytes([size, 0, 0, 0]) + body[4:8] + self.flash[at][:size]
            self.press(report(0xFFFF))                         # a button report in between must not confuse it
            self.sock.send(struct.pack("<BH", 0x1B, 0x1A + self.moved) + bytes([number, 1, 1, sub, 0x10, 0x78, 0, 0]) + out)

    def press(self, data):
        self.sock.send(struct.pack("<BH", 0x1B, 0x0A + self.moved) + data)


def pair_of(**more):
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    fake = Fake(theirs, **more)
    fake.start()
    return switch2gc.Controller(ours), fake


@pytest.fixture
def evdev(monkeypatch):
    made = []

    class UInput:
        def __init__(self, events, **ids):
            self.events, self.ids, self.now, self.open = events, ids, {}, True
            made.append(self)

        def write(self, kind, code, value):
            self.now[kind, code] = value

        def syn(self):
            pass

        def close(self):
            self.open = False
    fake = type(sys)("evdev")
    fake.UInput, fake.AbsInfo = UInput, lambda *a: a
    monkeypatch.setitem(sys.modules, "evdev", fake)
    return made


@pytest.fixture
def quiet(box, monkeypatch):
    """No service, no running games, an empty list of devices."""
    calls = []
    monkeypatch.setattr(pads, "service", calls.append)
    monkeypatch.setattr(pads, "DEVICES", put(box / "inputs", ""))
    monkeypatch.setattr(pads, "USB", box / "usb")
    monkeypatch.setenv("OMK_MODULES", str(box / "modules"))
    put(pads.THEIRS, "<inputList/>")
    return calls


def test_what_it_calls_out():
    """The examples are from ndeadly's research, with the GameCube controller's number."""
    base = "02 01 06 1b ff 53 05 01 00 03 7e 05 73 20 00 01 00"
    pairing, calling = (bytes.fromhex(base + a + "0f 00 00 00 00 00 00 00") for a in ("00" * 6, MINE.hex()))
    assert switch2gc.advert(pairing) == (0x57E, 0x2073, bytes(6)) and switch2gc.advert(calling) == (0x57E, 0x2073, MINE)
    assert switch2gc.advert(b"\x02\x01\x06") is None and switch2gc.advert(b"\x05\xff\x53\x05") is None and switch2gc.advert(b"") is None


@pytest.mark.parametrize("moved", [0, 8])
def test_start_and_pair(moved):
    c, fake = pair_of(moved=moved)
    c.start()
    c.belong_to(MINE)
    assert c.where[switch2gc.INPUT] == (0x0A + moved, 0x0B + moved) and c.rest == (0x20, 0x24)
    assert c.sticks == [((2000, 1000, 1000), (2100, 1000, 1000)), None]
    bond = [h for h in fake.heard if h[0] == 0x15]
    assert [h[1] for h in bond] == [1, 4, 2, 3] and bond[0][2] == b"\0\2" + MINE * 2 and len(bond[1][2]) == len(bond[2][2]) == 17
    c.close()


def test_own_measurements_and_the_wrong_controller():
    c, _ = pair_of(own=True)
    c.start()
    assert c.sticks[0] == ((1900, 500, 500), (2100, 500, 500))
    c.close()
    c, _ = pair_of(product=0x2069)
    with pytest.raises(switch2gc.Problem, match="another"):
        c.start()
    c.close()


def test_buttons_sticks_and_triggers():
    """Each button's bit, as in the research and hid-nintendo.c."""
    for bit, code in ((3, 0x130), (2, 0x131), (1, 0x133), (0, 0x134), (6, 0x139), (7, 0x137), (22, 0x138), (23, 0x136), (9, 0x13B), (12, 0x13C), (14, 0x132)):
        assert [k for k, v in switch2gc.read(report(1 << bit))[0].items() if v] == [code]
    for bit, want in ((16, (0, 1)), (17, (0, -1)), (18, (1, 0)), (19, (-1, 0))):
        axes = switch2gc.read(report(1 << bit))[1]
        assert (axes[0x10], axes[0x11]) == want
    m = ((2000, 1000, 1000), (2100, 1000, 1000))
    axes = switch2gc.read(report(left=(3000, 3100), right=(0, 0)), (m, None))[1]
    assert (axes[0], axes[1], axes[3], axes[4]) == (32767, -32767, -32768, 32767)     # up is negative
    axes = switch2gc.read(report(), (m, None))[1]
    assert not any(axes.values())
    pulls = [switch2gc.read(report(lt=n))[1][2] for n in range(30, 256)]
    assert pulls == sorted(pulls) and pulls[0] == pulls[20] == 0 and pulls[-1] == 4095 and 1000 < pulls[90] < 3000
    assert switch2gc.read(report(1 << 22, lt=180))[1][2] == 4095
    assert switch2gc.read(b"\0" * 20) is None


def test_play(evdev):
    c, fake = pair_of()
    c.start()
    go = [True]
    t = threading.Thread(target=lambda: c.play(lambda: go[0]))
    t.start()
    for _ in range(100):
        fake.press(report(8, left=(3000, 2100)))
        if evdev and evdev[0].now.get((1, 0x130)):
            break
        time.sleep(.02)
    (pad,) = evdev
    assert pad.now[1, 0x130] == 1 and pad.now[3, 0] == 32767 and pad.now[1, 0x131] == 0
    assert {k for k in pad.events[1]} == switch2gc.WHO["keys"] and {a[0] for a in pad.events[3]} == switch2gc.WHO["axes"]
    assert (pad.ids["name"], pad.ids["bustype"], pad.ids["product"]) == ("Nintendo GameCube Controller", 5, 0x2073)
    go[0] = False
    t.join(5)
    assert not t.is_alive()
    c.close()
    assert not pad.open


def test_gives_up_when_it_hangs_up_or_nobody_plays(evdev, monkeypatch):
    c, fake = pair_of()
    c.start()
    monkeypatch.setattr(switch2gc, "IDLE", .2)
    assert c.play(lambda: True) is True
    fake.sock.shutdown(socket.SHUT_RDWR)
    monkeypatch.setattr(switch2gc, "IDLE", 60)
    with pytest.raises(OSError):
        c.play(lambda: True)
    c.close()


def test_profile_suits_dolphin():
    """Batocera gives "a" to GameCube's A, "b" to B, "x" to X, "y" to Y, "pagedown" to Z, "l2" and "r2" to L and R."""
    p = {i[0]: i for i in pads.profile(switch2gc.WHO)}
    codes = {n: p[n][4] for n in ("a", "b", "x", "y", "pagedown", "start", "hotkey", "select")}
    held = {n: [k for k, v in switch2gc.read(report(1 << bit))[0].items() if v][0] for n, bit in
            (("a", 3), ("b", 2), ("x", 1), ("y", 0), ("pagedown", 7), ("start", 9), ("hotkey", 12), ("select", 14))}
    assert codes == held
    assert p["up"][1:4] == ("hat", 0, 1) and p["left"][1:4] == ("hat", 0, 8)
    assert [p[n][2] for n in ("joystick1left", "joystick1up", "l2", "joystick2left", "joystick2up", "r2")] == [0, 1, 2, 3, 4, 5]
    buttons = pads.order(switch2gc.WHO)[0]
    assert [p[n][2] for n in ("a", "b", "select", "x", "y")] == [0, 1, 2, 3, 4] and buttons[-1] == 0xA7
    assert pads.guid(switch2gc.WHO) == "050000007e0500007320000001000000"


def test_pairing_sets_it_up_and_undo_takes_it_back(quiet, monkeypatch):
    monkeypatch.setattr(switch2gc, "pair", lambda say, stop: ("98:E2:55:C2:16:88", 1))
    pads.pair_switch2(None, None)
    assert quiet == ["start"] and switch2gc.saved() == [(THEIRS, 1)]
    assert pads.entry_for(pads.read_list(pads.MINE), switch2gc.WHO).get("by") == core.SLUG
    (p,) = pads.scan()
    assert (p["state"], p["family"]) == ("asleep", "Switch 2")
    pads.pair_switch2(None, None)
    assert len(json.loads(pads.SWITCH2.read_text())) == 1
    for change in core.history():
        core.undo(change["file"])
    assert not pads.SWITCH2.exists() and pads.scan() == [] and pads.entry_for(pads.read_list(pads.MINE), switch2gc.WHO) is None


def test_failed_pairing_changes_nothing(quiet, monkeypatch):
    monkeypatch.setattr(switch2gc, "pair", lambda say, stop: (_ for _ in ()).throw(switch2gc.Problem("no")))
    with pytest.raises(core.Problem):
        pads.pair_switch2(None, None)
    assert quiet == core.history() == [] and not pads.SWITCH2.exists()


def test_connected_one_is_listed(quiet, box):
    from test_pads import device
    put(box / "inputs", device("Nintendo GameCube Controller", 0x57E, 0x2073, 1, switch2gc.WHO["keys"], switch2gc.WHO["axes"], bus=5)
        + "\n" + device("Nintendo Switch Pro Controller", 0x57E, 0x2009, 1, range(0x130, 0x13F), range(6), bus=5))
    (p,) = pads.scan()
    assert (p["state"], p["label"]) == ("new", pads.GC2_NAME)
    pads.set_up(p)
    assert pads.scan()[0]["state"] == "ours" and quiet == ["start"]


def test_steps_aside_for_a_driver(box, monkeypatch):
    monkeypatch.setenv("OMK_MODULES", str(box / "modules"))
    monkeypatch.setattr(switch2gc, "adapter", lambda: (0, MINE))
    put(box / "modules/modules.alias", "alias hid:b0003g*v0000057Ep00002073 hid_nintendo\n")    # Linux 7.4: only the cable
    assert pads.can_pair()
    put(box / "modules/modules.alias", "alias hid:b0005g*v0000057Ep00002073 hid_nintendo\n")
    assert not pads.can_pair()


def test_managing_bluetooth(monkeypatch):
    """Linux's side of the management socket, as in its mgmt-api.txt."""
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)

    def linux():
        done = lambda what, index, data, status=0: theirs.send(struct.pack("<HHHHB", 1, index, len(data) + 3, what, status) + data)
        while data := theirs.recv(100):
            what, index, _ = struct.unpack_from("<HHH", data)
            theirs.send(struct.pack("<HHHB", 6, 0, 1, 0))                    # something else that happened
            if what == 3:
                done(what, index, struct.pack("<HHH", 2, 0, 1))
            elif what == 4:
                done(what, index, (THEIRS if index else MINE) + bytes(7) + struct.pack("<I", 0x201) + bytes(100))
            elif what == 0x23:
                done(what, index, b"\6")
                eir = bytes.fromhex("1bff530501000 37e0573200001 00000000000000 0f00000000000000".replace(" ", ""))
                theirs.send(struct.pack("<HHH", 0x12, index, 14 + len(eir)) + THEIRS + b"\1\xc0" + bytes(4) + struct.pack("<H", len(eir)) + eir)
            else:
                done(what, index, b"\6")
    threading.Thread(target=linux, daemon=True).start()
    monkeypatch.setattr(switch2gc, "hci_socket", lambda *_: ours)
    core.CONF.write_text("bluetooth.adapter=98:e2:55:c2:16:88\n")
    with switch2gc.Radio() as radio:
        assert radio.adapters() == [(1, THEIRS), (0, MINE)]
        assert switch2gc.look(radio, 0, 5, threading.Event()) == (THEIRS, 1)


def test_no_bluetooth_is_fine(monkeypatch):
    monkeypatch.setattr(switch2gc, "hci_socket", lambda *_: (_ for _ in ()).throw(OSError(97, "no Bluetooth")))
    assert switch2gc.adapter() is None
    with pytest.raises(switch2gc.Problem, match="didn't answer"):
        switch2gc.pair(lambda text: None, threading.Event())


def test_service_runs_both_helpers():
    text = (Path(pads.__file__).parent / "service.sh").read_text()
    assert "system/configs/switch2-gamecube/omakasera.json switch2gc.py omakasera " in text and 'start_helper steam "$APP/steam-helper" steamhelper.py' in text


# ---------------------------------------------------------------- beside another app with the same helper
@pytest.fixture(autouse=True)
def locks(box, monkeypatch):
    for name in ("IN_USE", "PAIRING"):
        monkeypatch.setattr(switch2gc, name, str(box / name))


def until(what):
    for _ in range(300):
        if what():
            return
        time.sleep(.02)
    raise AssertionError("it took too long")


def test_one_helper_at_a_time(box, monkeypatch):
    """The second waits, takes over when the first is turned off, and lets go while an app is pairing."""
    monkeypatch.setattr(switch2gc, "STANDBY", .1)
    running = []

    def serve(going):
        me = threading.current_thread().name
        running.append(me)
        assert len(running) == 1
        while going():
            time.sleep(.01)
        running.remove(me)
    monkeypatch.setattr(switch2gc, "serve", serve)
    helpers = {}
    for app in ("omakasera", "other"):
        put(switch2gc.paired(app), json.dumps([{"address": "98:E2:55:C2:16:88", "kind": 1}]))
        helpers[app] = threading.Thread(target=switch2gc.main, args=(app,), name=app, daemon=True)
        helpers[app].start()
        until(lambda: running == ["omakasera"])
    with switch2gc.held(switch2gc.PAIRING, 1) as ours, switch2gc.held(switch2gc.IN_USE, 5) as free:
        assert ours and free and running == []
        with switch2gc.held(switch2gc.PAIRING) as second:
            assert not second
    until(lambda: running)
    first = running[0]
    switch2gc.paired(first).unlink()
    helpers[first].join(5)
    (left,) = {"omakasera", "other"} - {first}
    until(lambda: running == [left])
    switch2gc.paired(left).unlink()
    helpers[left].join(5)
    assert running == [] and not any(h.is_alive() for h in helpers.values())


def test_pairing_waits_its_turn(monkeypatch):
    monkeypatch.setattr(switch2gc, "YIELD", .2)
    with switch2gc.held(switch2gc.IN_USE), pytest.raises(switch2gc.Problem, match="doesn't let go"):
        switch2gc.pair(None, threading.Event())
    with switch2gc.held(switch2gc.PAIRING), pytest.raises(switch2gc.Problem, match="Finish that first"):
        switch2gc.pair(None, threading.Event())


def test_undo_leaves_the_other_apps_controller(quiet, monkeypatch):
    monkeypatch.setattr(switch2gc, "pair", lambda say, stop: ("98:E2:55:C2:16:88", 1))
    pads.pair_switch2(None, None)
    theirs = put(switch2gc.paired("other"), '[{"address": "5F:11:85:EB:F1:48", "kind": 1}]')
    put(switch2gc.paired("damaged"), "{")
    assert switch2gc.saved() == [(THEIRS, 1), (bytes.fromhex("48f1eb85115f"), 1)]
    for change in core.history():
        core.undo(change["file"])
    assert not pads.SWITCH2.exists() and theirs.exists() and switch2gc.saved() == [(bytes.fromhex("48f1eb85115f"), 1)]
    assert pads.entry_for(pads.read_list(pads.MINE), switch2gc.WHO) is not None and pads.scan()[0]["state"] == "asleep"


def test_uninstalling_leaves_the_other_apps_list():
    text = (Path(pads.__file__).parents[1] / "install.sh").read_text()
    assert 'rm -f "$SYSTEM/configs/switch2-gamecube/omakasera.json"' in text and 'rmdir "$SYSTEM/configs/switch2-gamecube"' in text


def test_the_file_works_without_omakasera(box):
    """Another app copies just this file."""
    alone = put(box / "alone/switch2gc.py", Path(switch2gc.__file__).read_bytes())
    done = subprocess.run([sys.executable, "-I", str(alone), "other", str(box / "log")], capture_output=True, text=True, timeout=20)
    assert (done.returncode, done.stderr) == (0, "")
