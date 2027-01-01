"""Hotkey + Start closes everything: Batocera's button files, and what the button does."""
import json
import os
import shlex
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import app
import closing
import core
import pygame
import pytest
from conftest import put, tree
from test_app import wait

P = core.ROMS / "ports"
PAIR = ["hotkey", "start"]


def keys(*actions, who="actions_player1"):
    return json.dumps({who: list(actions)})


def act(kind, target, trigger=PAIR):
    return {"trigger": trigger, "type": kind, "target": target}


@pytest.fixture(autouse=True)
def tools(box, monkeypatch):
    """Stand-ins for Batocera's tools. They write down how they were called."""
    for name, does in (("hotkeygen", 'echo "$@" >> "$0.log"'), ("batocera-es-swissknife", 'cat "$0.pid" 2>/dev/null || echo 0')):
        put(box / "bin" / name, f"#!/bin/bash\n{does}\n").chmod(0o755)
    monkeypatch.setenv("PATH", f"{box / 'bin'}:{os.environ['PATH']}")
    monkeypatch.setattr(closing, "THEIRS", box / "evmapy")
    put(core.VERSION, "44 2026/11/01\n")
    started = []
    yield started
    for p in started:
        p.kill()
        p.wait()


def game(box, started, child="sleep 100", args=(), env=None):
    """A launcher that waits for its game, like Batocera's."""
    script = put(box / "launch.py", "import subprocess, sys\nsubprocess.run(['bash', '-c', sys.argv[1]])\n")
    p = subprocess.Popen([sys.executable, str(script), child, *args], env=os.environ | (env or {}), start_new_session=True)
    started.append(p)
    put(box / "bin/batocera-es-swissknife.pid", f"{p.pid}\n1 2 3\n")
    for _ in range(100):
        if closing.family(p.pid):
            break
        time.sleep(.02)
    return p


def sent(box):
    log = box / "bin/hotkeygen.log"
    return log.read_text().split("\n")[:-1] if log.exists() else []


def age(seconds):
    state = json.loads(closing.STATE.read_text())
    closing.STATE.write_text(json.dumps(state | {"at": state["at"] - seconds}))


def gone(pid):
    return closing.stat(pid) is None


def test_fix_and_undo():
    put(P / "Lutris.sh"), put(P / "Lutris.sh.keys", keys(act("key", ["KEY_LEFTALT", "KEY_F4"]), act("key", "KEY_Q", "x")))
    put(P / "KDE.sh"), put(P / "KDE.sh.keys", keys(act("exec", "/x/exit.sh &", ["start", "hotkey"])))
    put(P / "Plain.sh"), put(P / "Plain.sh.keys", keys(act("key", "KEY_Q", "x")))
    put(P / "Bad.sh"), put(P / "Bad.sh.keys", "{oops")
    put(P / "Omakasera.sh"), put(P / "Omakasera.sh.keys", keys(act("exec", "pkill x")))
    put(P / "Left over.sh.keys", keys(act("exec", "pkill x")))
    put(closing.ANY.with_name("psx.keys"), keys(act("key", "KEY_ESC")))
    old = tree(core.USERDATA)
    found = closing.scan()
    assert {(f["name"], f["kind"]) for f in found} == {("Games and apps that hang", "net"), ("Lutris", "own"), ("KDE", "own"), ("Bad", "broken"), ("All of psx", "own")}
    assert next(f["line"] for f in found if f["name"] == "Lutris") == "Only presses Alt + F4, and that can fail"
    closing.fix(found)
    assert not closing.scan() and not (P / "Bad.sh.keys").exists()
    lutris = json.loads((P / "Lutris.sh.keys").read_text())["actions_player1"]
    assert lutris[1] == act("key", "KEY_Q", "x") and lutris[0]["trigger"] == PAIR and closing.before(lutris[0]) == ["key", ["KEY_LEFTALT", "KEY_F4"]]
    core.undo(core.history()[0]["file"])
    now = tree(core.USERDATA)
    now.pop("system/logs/omakasera.log", None), old.pop("system/logs/omakasera.log", None)
    assert now == old


def test_keeps_what_the_player_has_for_all_games():
    put(closing.ANY, keys(act("key", "KEY_Q", "x"), act("key", "KEY_ESC")))
    closing.fix(closing.scan())
    (x, mine) = json.loads(closing.ANY.read_text())["actions_player1"]
    assert x == act("key", "KEY_Q", "x") and closing.before(mine) == ["key", "KEY_ESC"] and not closing.scan()


def test_odd_files_dont_stop_the_app():
    for i, text in enumerate(('{"actions_player1": [1, {"trigger": 3}, {"trigger": [1, null]}]}', '{"actions_player1": {}, "x": null}', keys(act("key", [5])), keys(act("exec", None)), b"\xff\xfe", "")):
        put(P / f"{i}.sh"), put(P / f"{i}.sh.keys", text)
    closing.fix(closing.scan())
    assert not closing.scan()


def test_a_damaged_file_for_all_games():
    put(closing.ANY, "[]")
    closing.fix(closing.scan())
    assert not closing.scan() and len(list(closing.closers(closing.read(closing.ANY)))) == 1


def test_batocera_41_adds_its_own():
    """It does what every file says, so files with a button of their own can stay."""
    put(core.VERSION, "41\n"), put(P / "Lutris.sh"), put(P / "Lutris.sh.keys", keys(act("key", "KEY_ESC")))
    assert [f["kind"] for f in closing.scan()] == ["net"]


def test_not_without_batoceras_tools(monkeypatch):
    monkeypatch.setenv("PATH", "/nowhere")
    assert closing.scan() == []


def test_uninstalling_puts_every_button_back():
    put(P / "A.sh"), put(P / "A.sh.keys", keys(act("exec", ["a", "b"]))), put(P / "B.sh"), put(P / "B.sh.keys", keys(act("key", "KEY_Q", "x")))
    untouched = (P / "B.sh.keys").read_bytes()
    closing.fix(closing.scan())
    subprocess.run([sys.executable, closing.__file__, "off"], check=True)
    assert json.loads((P / "A.sh.keys").read_text()) == json.loads(keys(act("exec", ["a", "b"]))) and not closing.ANY.exists() and (P / "B.sh.keys").read_bytes() == untouched
    script = (Path(core.__file__).parents[1] / "install.sh").read_text()
    assert script.index('closing.py" off') < script.index('rm -rf "$f"')


def test_the_command_hides_what_it_runs():
    """"pkill -f steam" finds every program with steam in its command, which would be this one too."""
    line = closing.command(["exec", "pkill -f steam"])
    assert "steam" not in line and line.endswith(" &") and closing.before({"target": line}) == ["exec", "pkill -f steam"]


def test_batoceras_own_way_when_the_app_is_gone(box):
    line = closing.command().replace("closing.py", "gone.py")
    subprocess.run(line + " wait", shell=True, stderr=subprocess.DEVNULL)
    assert sent(box) == ["--send exit"]


def test_first_press_then_second(box, tools):
    """Through the line that Batocera's button program runs, with a game that doesn't listen."""
    p = game(box, tools, "trap '' TERM; while :; do sleep .1; done")
    child = next(iter(closing.family(p.pid)))
    closing.pressed()
    assert sent(box) == ["--send exit"] and not gone(child)
    closing.pressed()                                          # a button that bounces
    assert sent(box) == ["--send exit"] and not gone(child)
    age(3)
    began = time.time()
    closing.GENTLE, kept = 1, closing.GENTLE
    try:
        closing.pressed()
    finally:
        closing.GENTLE = kept
    assert gone(child) and time.time() - began < 5
    assert p.wait(5) == 0                                      # the launcher ended by itself, so it put the screen back


def test_second_press_lets_it_save(box, tools):
    p = game(box, tools, f"trap 'echo saved > {box}/save; exit' TERM; while :; do sleep .1; done")
    closing.pressed(), age(3), closing.pressed()
    assert p.wait(5) == 0 and (box / "save").read_text() == "saved\n"


def test_a_late_press_is_a_first_one(box, tools):
    p = game(box, tools)
    closing.pressed(), age(100), closing.pressed()
    assert p.poll() is None and len(sent(box)) == 2


def test_another_game_starts_over(box, tools):
    game(box, tools)
    closing.pressed(), age(3)
    p = game(box, tools)
    closing.pressed()
    assert p.poll() is None and len(sent(box)) == 2


def test_windows_programs_leave_the_family(box, tools):
    env = {"WINEPREFIX": str(box / "bottle")}
    apart = subprocess.Popen(["sleep", "100"], env=os.environ | env, start_new_session=True)
    other = subprocess.Popen(["sleep", "100"], env=os.environ | {"WINEPREFIX": "/other"}, start_new_session=True)
    tools += [apart, other]
    p = game(box, tools, env=env)
    closing.force((p.pid, closing.stat(p.pid)[1]))
    assert apart.wait(5) == -signal.SIGTERM and other.poll() is None


def test_first_press_does_what_the_file_did(box, tools):
    game(box, tools)
    closing.pressed(["exec", f"echo one > {shlex.quote(str(box / 'ran'))}"])
    assert (box / "ran").read_text() == "one\n" and not sent(box)


def test_first_press_does_what_the_system_has(box, tools, monkeypatch):
    """Ours comes before the files that come with a system, so it looks there itself."""
    did = []
    monkeypatch.setattr(closing, "press", did.append)
    put(box / "evmapy/powermac.keys", keys(act("key", ["KEY_LEFTALT", "KEY_Q"])))
    game(box, tools, args=("-system", "powermac", "-emulator", "basilisk"))
    closing.pressed()
    assert did == [["KEY_LEFTALT", "KEY_Q"]] and not sent(box)


def test_batocera_41_does_the_first_press_itself(box, tools):
    put(core.VERSION, "41\n")
    p = game(box, tools)
    closing.pressed()
    assert not sent(box) and p.poll() is None
    age(3), closing.pressed()
    assert p.wait(5) == 0


@pytest.mark.parametrize("other,emulator,does", ((None, "sh", ["--send exit"]), ("KEY_F4", "sh", []), (None, "libretro", [])))
def test_batocera_41_ports_without_a_button_file(box, tools, monkeypatch, other, emulator, does):
    """Nothing there closes them. With a button file, or in RetroArch, the first press works already, and a second key could reach the menu."""
    put(core.VERSION, "41\n")
    monkeypatch.setattr(closing, "MAPS", box / "maps")
    extra = [act("key", [other], ["start", "hotkey"])] if other else []
    put(box / "maps/event5.json", json.dumps({"actions": [act("exec", closing.command()), act("key", "KEY_Q", "x"), *extra]}))
    game(box, tools, args=("-system", "ports", "-emulator", emulator))
    closing.pressed()
    assert sent(box) == does


def test_leaves_fixes_on_batocera_41_alone():
    """Like a script that closes Windows games that hang after 10 seconds. There, it goes on working next to ours."""
    put(core.VERSION, "41\n")
    file = put(closing.ANY.with_name("windows.keys"), keys(act("exec", "setsid /userdata/system/close-stuck-game.sh >/dev/null 2>&1 &")))
    old = file.read_bytes()
    closing.fix(closing.scan())
    assert file.read_bytes() == old and not closing.scan()


def test_another_script_closes_the_same_game(box, tools):
    """On Batocera 41, one that waits 10 seconds can come in between. Whoever is first, it ends well, and a game started after it is left alone."""
    put(core.VERSION, "41\n")
    p = game(box, tools, "trap '' TERM; while :; do sleep .1; done", env={"WINEPREFIX": str(box / "bottle")})
    top, children = (p.pid, closing.stat(p.pid)[1]), list(closing.family(p.pid))
    timer = subprocess.Popen(["bash", "-c", f"sleep 1; kill -9 {' '.join(map(str, children))}"])
    began = time.time()
    closing.force(top)
    assert p.wait(5) == 0 and timer.wait(5) in (0, 1) and time.time() - began < 5
    after = game(box, tools, env={"WINEPREFIX": str(box / "bottle")})
    closing.force(top)
    assert after.poll() is None


def test_the_players_own_hotkeys(box, tools, monkeypatch):
    did = []
    monkeypatch.setattr(closing, "press", did.append)
    put(core.CONFIGS / "hotkeys.keys", keys(act("key", ["KEY_F12"])))
    game(box, tools, args=("-system", "ports", "-emulator", "sh"))
    closing.pressed()
    assert did == [["KEY_F12"]]


def test_no_game_found_still_closes(box):
    closing.pressed()
    assert sent(box) == ["--send exit"]


def test_on_screen():
    put(P / "Lutris.sh"), put(P / "Lutris.sh.keys", keys(act("key", ["KEY_LEFTALT", "KEY_F4"])))
    pygame.init()
    for size in ((640, 480), (1920, 1080)):
        a = app.App(pygame.display.set_mode(size))
        wait(a)
        names = [c[1] for c in a.cards()]
        a.home = names.index("Hotkey + Start")
        assert a.cards()[a.home][3] == ("2 TO FIX", True)
        shots = os.environ.get("OMK_SHOTS")
        snap = lambda n: (a.draw(), shots and pygame.image.save(a.screen, f"{shots}/{n}-{size[0]}.png"))
        snap("home"), a.act("ok"), snap("list"), a.act("ok"), snap("ask"), a.act("ok"), wait(a), snap("done")
        assert not a.hangs and a.pages[-1]["items"][0]["label"] == "Hotkey + Start closes everything"
        assert "Hotkey + Start" not in [c[1] for c in a.cards()]
        core.undo(core.history()[0]["file"])
