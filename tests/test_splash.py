"""The splash videos: names, the list and a download through the real relay, adding, taking out, and watching by controller."""
import hashlib
import json
import os
import struct
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import app
import core
import pygame
import pytest
import report
import splash
from conftest import put, tree
from test_app import wait

WORKER = os.environ.get("OMK_WORKER")
MOVIE = struct.pack(">I4s", 16, b"ftyp") + b"isomisom" + struct.pack(">I4sI4s4x8xII", 8 + 28, b"moov", 28, b"mvhd", 1000, 9300) + b"film" * 9
NAMES = ["BATOCERA ARCADE PUNK WARS  by Snakervill.mp4", "BAtocera VINTAGE 10 by Snakervill.mp4", "BAtocera VINTAGE 9 by Snakervill.mp4",
         "BATOCERA Panthère Noir #1 by Snakervill.mp4", "splash 30-31.mp4"]
say = lambda text: None


def sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


@pytest.fixture
def relay(monkeypatch):
    files = {n: MOVIE + n.encode() for n in NAMES}
    files["splash.mp4"] = files["splash 30-31.mp4"]
    seen = []

    class Relay(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(unquote(self.path))
            what = unquote(self.path).removeprefix("/omakasera/splash/")
            items = [{"path": n, "size": len(d), "sha": sha(d)} for n, d in files.items()] + [{"path": "../x.mp4", "size": 1, "sha": "0" * 40}]
            data = json.dumps({"items": items}).encode() if what == "list" else files.get(what.removeprefix("file/"))
            self.send_response(200 if data and self.headers["X-Omakasera"] == "artwork-1" else 404)
            self.end_headers()
            self.wfile.write(data or b"")

        def log_message(self, *_):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Relay)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(report, "RELAY", f"http://127.0.0.1:{server.server_port}/")
    yield files, seen
    server.shutdown()


def test_names():
    for name, want in {NAMES[0]: ("Arcade Punk Wars", "Snakervill"), "BAtocera VINTAGE 5 by Snakervillmp4.mp4": ("Vintage 5", "Snakervill"),
                       "BATOCERA Star Wars bySnakervill.mp4": ("Star Wars", "Snakervill"), "BATOCERA DBZ SHORT by Snakervill.mp4": ("DBZ Short", "Snakervill"),
                       "BATOCERA Old TV 80_S by Snakervill.mp4": ("Old TV 80s", "Snakervill"), "-batoldstyle.mp4": ("Batoldstyle", ""), "BATOCERA - Marvel 2.mp4": ("Marvel 2", ""),
                       "splash 30-31.mp4": ("Batocera 30-31's own", ""), "splash 5.1 and earlier.mp4": ("Batocera 5.1 and earlier", "")}.items():
        assert splash.title(name) == want


def test_list_add_and_undo(relay):
    files, seen = relay
    found = splash.offers()
    assert [splash.title(o["name"])[0] for o in found] == ["Arcade Punk Wars", "Batocera 30-31's own", "Panthère Noir #1", "Vintage 9", "Vintage 10"]
    before = tree(core.USERDATA)
    panther = found[2]
    path = splash.get(panther, say, threading.Event())
    assert splash.seconds(path) == 9 and not splash.scan()     # watched, and nothing is set yet
    splash.add(panther, say, threading.Event())
    assert sum("Panth" in s for s in seen) == 1                # not downloaded again
    mine, = splash.scan()
    assert mine["path"].read_bytes() == files[panther["name"]] and not mine["path"].is_symlink()
    assert splash.add(found[0], say, threading.Event()) == "Arcade Punk Wars is in. Batocera picks one of your 2 at random"
    core.undo(core.history()[0]["file"])
    splash.remove(mine)
    assert not splash.scan()
    core.undo(core.history()[0]["file"])
    assert splash.scan() == [mine]
    core.undo(core.history()[0]["file"])
    after = tree(core.USERDATA)
    assert {k: v for k, v in after.items() if "logs/" not in k} == {k: v for k, v in before.items() if "logs/" not in k}


def test_the_ones_you_have(relay, monkeypatch):
    """The first screen says it only lists yours. In the whole list, new ones come first, and yours have a tick under any name."""
    files, _ = relay
    put(splash.FOLDER / NAMES[0], "another cut of it")         # by its name
    put(splash.FOLDER / "splash.mp4", bytes(len(files["splash.mp4"])))      # the other name it has on GitHub, from before the file was packed anew
    put(splash.FOLDER / "my own.mp4", files[NAMES[1]])         # by what's in it
    put(splash.FOLDER / "else.mp4", bytes(len(files[NAMES[2]])))            # only as big
    read = []
    monkeypatch.setattr(splash, "checksum", lambda path, *a, real=splash.checksum: read.append(path.name) or real(path, *a))
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    a.open_splash()
    assert "only the 4 you have" in a.pages[-1]["items"][0]["line"] and len(a.pages[-1]["items"]) == 5
    a.act("ok"), wait(a)
    page = a.pages[-1]
    assert page["note"] == "5 to choose from. The 2 you don't have come first"
    assert [(i["label"], i["tick"]) for i in page["items"][1:]] == [("Panthère Noir #1", False), ("Vintage 9", False), ("Arcade Punk Wars", True), ("Batocera 30-31's own", True), ("Vintage 10", True)]
    assert page["items"][0]["label"] == "Download all 2 you don't have"
    page["items"][4]["act"]()
    assert [o[0] for o in a.dialog["options"]] == ["Watch", "Take it out", "Cancel"]       # not a second one
    assert set(read) <= {"my own.mp4", "else.mp4"}
    a.dialog = None
    for n in NAMES:
        put(splash.FOLDER / n, files[n])
    a.look_splash(), a.pages.pop(), a.open_videos(), wait(a)
    assert a.pages[-1]["note"] == "5 to choose from. You have them all"


def test_download_all(relay, monkeypatch):
    files, seen = relay
    monkeypatch.setattr(splash, "PAUSE", 0)
    monkeypatch.setattr(splash, "SPARE", 0)                    # the drive these tests run on may be nearly full
    put(splash.FOLDER / NAMES[0], files[NAMES[0]])
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a), a.open_splash(), a.act("ok"), wait(a)
    a.act("ok")
    assert "4 videos" in a.dialog["text"] and core.size_text(sum(len(files[n]) for n in NAMES[1:])) in a.dialog["text"]
    a.dialog, before, offers = None, tree(splash.FOLDER), splash.offers()
    new = [o for o in offers if not splash.here(o, splash.scan())]
    have = lambda: {v["name"] for v in splash.scan()}

    class Stop(threading.Event):                               # Back, while the third one comes in
        def is_set(self):
            return len([s for s in seen if "file/" in s]) > 2
    assert splash.add_all(new, say, Stop()) == (2, [], "Stopped.") and have() == {NAMES[0], new[0]["name"], new[1]["name"]}
    lost, real = [], splash.receive

    def shaky(offer, *args):
        lost.append(offer["name"])
        if len(lost) in (1, 2):
            raise core.Problem(splash.LOST)
        return real(offer, *args)
    monkeypatch.setattr(splash, "receive", shaky)
    files[new[3]["name"]] = bytes(len(files[new[3]["name"]]))                               # damaged on the way
    said = []
    assert splash.add_all(new, said.append, threading.Event()) == (1, [splash.title(new[3]["name"])[0]], None)
    assert lost == [new[2]["name"]] * 3 + [new[3]["name"]] and "Video 3 of 4... 100%" in said      # the ones that were in aren't fetched again
    assert len(core.history()) == 2
    core.undo(core.history()[0]["file"])
    assert have() == {NAMES[0], new[0]["name"], new[1]["name"]}
    lost.clear()
    monkeypatch.setattr(splash, "receive", lambda offer, *args: (_ for _ in ()).throw(core.Problem(splash.OFFLINE)))
    assert splash.add_all(new, say, threading.Event()) == (0, [], splash.OFFLINE) and len(core.history()) == 1

    def full(offer, *args):                                    # the drive is full while it's put in its place
        monkeypatch.setattr(splash.shutil, "move", lambda src, dst: (put(dst, "half"), (_ for _ in ()).throw(OSError(28, "No space left on device"))))
        return real(offer, *args)
    with monkeypatch.context() as m:
        m.setattr(splash, "receive", full)
        move = splash.shutil.move
        done, _, why = splash.add_all(new, say, threading.Event())
        assert done == 0 and "No space" in why and len(have()) == 3
        splash.shutil.move = move
    monkeypatch.setattr(splash, "SPARE", 1 << 60)
    with pytest.raises(core.Problem, match="is free"):
        splash.add_all(new, say, threading.Event())
    core.undo(core.history()[0]["file"])
    assert tree(splash.FOLDER) == before and not splash.PREVIEW.exists()


def test_bad_downloads(relay):
    files, _ = relay
    offer = splash.offers()[0]
    files[offer["name"]] = files[offer["name"]][:-1] + b"?"
    with pytest.raises(core.Problem, match="damaged"):
        splash.add(offer, say, threading.Event())
    stop = threading.Event()
    stop.set()
    with pytest.raises(core.Problem, match="Stopped"):
        splash.add(offer, say, stop)
    del files[offer["name"]]
    with pytest.raises(core.Problem, match="there any more"):
        splash.add(offer, say, threading.Event())
    assert not splash.scan() and not core.history()


def test_what_batocera_would_not_play(monkeypatch, tmp_path):
    monkeypatch.setattr(splash, "BOOT", put(tmp_path / "boot.conf", "#splash.screen.enabled=1\n"))
    assert "off" in splash.trouble()
    put(tmp_path / "boot.conf", "splash.screen.enabled=1\n")
    assert splash.trouble() is None
    monkeypatch.setattr(splash, "SCRIPT", put(tmp_path / "S28splash", 'FM_IMAGE=".*png"'))
    assert not splash.available()
    (tmp_path / "there").mkdir()
    splash.FOLDER.symlink_to(tmp_path / "there")
    assert "link" in splash.trouble()


def test_an_old_relay(monkeypatch):
    """One that doesn't have the videos yet answers with a line of text."""
    import io
    monkeypatch.setattr(splash, "ask", lambda what: io.BytesIO(b"PS5 on Batocera log relay."))
    with pytest.raises(core.Problem, match="reached"):
        splash.offers()


def test_by_controller(relay, monkeypatch, tmp_path):
    files, _ = relay
    mpv = put(tmp_path / "mpv", f"""#!/bin/sh
for f; do case "$f" in
    --no-config|--msg-level=*|--fullscreen|--ontop|--hwdec=*|--input-conf=*|/*) ;;
    --cache=*|--audio-fallback-to-null=*|--input-default-bindings=*|fd://*) ;;
    *) echo "Error parsing commandline option $f: option not found"; exit 1 ;;    # as Batocera's mpv does, which has no Lua
esac; done
trap 'kill $!; exit 4' TERM
echo "$f" >> {tmp_path}/played
case $f in fd://*) cat /dev/fd/"${{f#fd://}}" > {tmp_path}/came-in ;; esac
sleep 30 &
wait
""")
    mpv.chmod(0o755)
    monkeypatch.setenv("OMK_MPV", str(mpv))
    shots = os.environ.get("OMK_SHOTS")
    pygame.init()
    for size in ((640, 480), (1920, 1080)):
        a = app.App(pygame.display.set_mode(size))
        wait(a)
        a.home = 7
        a.draw()
        if shots:
            pygame.image.save(a.screen, f"{shots}/home-{size[0]}.png")
        a.act("ok"), a.act("ok"), wait(a)
        assert a.pages[-1]["title"] == "Get a splash video" and a.pages[-1]["items"][0]["label"] == "Download all 5"
        a.act("down")
        if shots:
            pygame.image.save(a.screen, f"{shots}/videos-{size[0]}.png")
        a.act("ok"), a.draw()
        assert [o[0] for o in a.dialog["options"]] == ["Watch", "Use it", "Cancel"]
        a.act("ok"), wait(a)
        assert a.player
        for _ in range(100):
            if a.player[0].path and (tmp_path / "came-in").exists() and (tmp_path / "came-in").stat().st_size == len(files[NAMES[0]]):
                break
            pygame.time.wait(20)
        a.act("down"), a.watched()
        assert a.player                                        # only the two buttons close it
        a.act("back"), a.player[0].player.wait(), a.watched(), a.draw()
        assert (tmp_path / "came-in").read_bytes() == files[NAMES[0]]
        assert not a.player and "9 seconds" in a.dialog["text"] and a.dialog["options"][0][0] == "Use it"
        if shots:
            pygame.image.save(a.screen, f"{shots}/ask-{size[0]}.png")
        if size[0] == 640:
            a.act("back")
    a.act("ok"), wait(a)
    assert [v["name"] for v in splash.scan()] == [NAMES[0]] and a.pages[-1]["items"][1]["tick"] and "plays when" in a.toast
    a.act("back"), a.draw()
    a.act("down"), a.act("ok"), a.act("right"), a.act("ok"), wait(a)
    assert not splash.scan() and a.cards()[7][3][0] == "PICK ONE"
    a.watch("--no-osc", lambda: None), a.player[0].player.wait(), a.watched()
    assert "closed with an error" in a.dialog["text"] and "--no-osc: option not found" in core.LOG.read_text()


def boxes(*kinds):
    return b"".join(struct.pack(">I4s", 8 + 40_000, k) + bytes(40_000) for k in kinds)


def test_which_can_play_right_away():
    assert splash.starts_right_away(boxes(b"ftyp", b"moov", b"mdat")) and splash.starts_right_away(boxes(b"ftyp", b"free", b"mdat", b"moov")) is False
    assert splash.starts_right_away(boxes(b"ftyp", b"moov")[:40_000]) is None and splash.starts_right_away(b"") is None
    assert splash.starts_right_away(struct.pack(">I4sQ", 1, b"wide", 16) + boxes(b"moov")) and splash.starts_right_away(bytes(99)) is False


class Slow:
    """A connection that gives one piece at a time, when it's told to."""

    def __init__(self, data, lost=False):
        self.pieces, self.go, self.lost = [data[i:i + 30_000] for i in range(0, len(data), 30_000)], threading.Semaphore(0), lost

    def read1(self, _):
        self.go.acquire()
        if not self.pieces and self.lost:
            raise ConnectionResetError("gone")
        return self.pieces.pop(0) if self.pieces else b""

    __enter__ = lambda self: self
    __exit__ = lambda self, *_: None


@pytest.fixture
def player(monkeypatch, tmp_path):
    mpv = put(tmp_path / "mpv", f"#!/bin/sh\nfor f; do :; done\ncase $f in fd://*) cat /dev/fd/${{f#fd://}} > {tmp_path}/came-in ;; *) cat \"$f\" > {tmp_path}/came-in ;; esac\n")
    mpv.chmod(0o755)
    monkeypatch.setenv("OMK_MPV", str(mpv))
    return tmp_path / "came-in"


def soon(what):
    for _ in range(200):
        if what():
            return True
        pygame.time.wait(10)
    return False


def test_plays_while_it_comes_in(monkeypatch, player):
    data = boxes(b"ftyp", b"moov", b"mdat")
    offer, slow = {"name": "a.mp4", "size": len(data), "sha": sha(data)}, Slow(data)
    monkeypatch.setattr(splash, "ask", lambda what: slow)
    slow.go.release(2)
    showing = splash.show(offer, say, threading.Event())       # back after the first pieces, with the rest still to come
    assert slow.pieces and not showing.path and soon(lambda: player.exists() and player.stat().st_size == 60_000)
    slow.go.release(99)
    assert showing.player.wait(5) == 0 and soon(lambda: showing.path) and player.read_bytes() == data
    assert showing.path.stat().st_mode & 0o777 == 0o666 & ~os.umask(os.umask(0o22))    # like any other file, also once it's in
    assert splash.get(offer, say, threading.Event()) == showing.path and not showing.trouble    # Use it has it already


def test_one_with_its_index_at_the_end_comes_in_first(monkeypatch, player):
    data = boxes(b"ftyp", b"mdat", b"moov")
    offer, slow, told = {"name": "a.mp4", "size": len(data), "sha": sha(data)}, Slow(data), []
    monkeypatch.setattr(splash, "ask", lambda what: slow)
    slow.go.release(99)
    showing = splash.show(offer, told.append, threading.Event())
    assert not slow.pieces and "100%" in told[-1] and showing.player.wait(5) == 0 and player.read_bytes() == data


def test_lost_or_closed_while_it_plays(monkeypatch, player):
    data = boxes(b"ftyp", b"moov", b"mdat")
    offer, slow = {"name": "a.mp4", "size": len(data), "sha": sha(data)}, Slow(data[:70_000], lost=True)
    monkeypatch.setattr(splash, "ask", lambda what: slow)
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    slow.go.release(99)
    a.pick_video(offer, "A"), a.act("ok"), wait(a)
    assert soon(lambda: a.watched() or not a.player)
    assert "connection was lost" in a.dialog["text"] and not (splash.PREVIEW / "a.mp4").exists()
    slow = Slow(data)
    slow.go.release(2)
    a.pick_video(offer, "A"), a.act("ok"), wait(a)
    a.act("back")                                              # closed halfway: no error, no length, and the rest isn't fetched
    slow.go.release(1)
    assert soon(lambda: a.watched() or not a.player)
    assert "Stopped" not in core.LOG.read_text()
    assert a.dialog["title"] == "Use A?" and "seconds long" not in a.dialog["text"]
    pygame.time.wait(50)
    assert len(slow.pieces) >= 1 and not (splash.PREVIEW / "a.mp4").exists()


def test_an_end_that_comes_too_early(monkeypatch, tmp_path):
    """mpv stops by itself: fine after the whole film, but not before. With a key it's never a failure, and never in the log."""
    mpv = put(tmp_path / "mpv", "#!/bin/sh\nexit $(cat " + str(tmp_path / "code") + ")\n")
    mpv.chmod(0o755)
    monkeypatch.setenv("OMK_MPV", str(mpv))
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    film, asked = put(tmp_path / "f.mp4", MOVIE), []           # 9 seconds
    for code, ago, whole, want in ((0, 0, True, "early"), (0, 9, True, None), (0, 60, False, "early"), (splash.CLOSED, 0, True, None), (splash.CLOSED, 0, False, None), (2, 9, True, "error")):
        put(tmp_path / "code", str(code)), asked.clear(), core.LOG.unlink(missing_ok=True)
        a.dialog = None
        a.watch(film, lambda: asked.append(1))
        showing = a.player[0]
        showing.began -= ago
        showing.path = film if whole else None
        assert soon(lambda: a.watched() or not a.player)
        assert bool(asked) == (want is None) and (want is None or want in a.dialog["title"] + a.dialog["text"]), (code, ago, whole)
        assert core.LOG.exists() == (want is not None)
    assert b"ESC quit 10" in (core.DATA / "mpv-keys.conf").read_bytes()


def test_failures_are_told(relay, monkeypatch):
    """A download that fails or is stopped says so, for Watch and Use it, and so does a video that can't be taken out."""
    files, _ = relay
    monkeypatch.setattr(splash, "play", lambda path=None: pytest.fail("played nothing"))
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
    files[NAMES[0]] = boxes(b"ftyp", b"mdat", b"moov")         # one that has to come in before it's shown
    offer = splash.offers()[0]
    good = files[offer["name"]]
    for button in (0, 1):
        files[offer["name"]] = good[:-1] + b"?"
        a.pick_video(offer, "Arcade Punk Wars")
        a.dialog["sel"] = button
        a.act("ok"), wait(a)
        assert a.dialog["title"] == "That didn't work" and "damaged" in a.dialog["text"] and not a.player
        files[offer["name"]] = good
        a.pick_video(offer, "Arcade Punk Wars")
        a.dialog["sel"] = button
        with monkeypatch.context() as m:
            m.setattr(a.stop, "clear", a.stop.set)             # Back, before the first piece arrived
            a.act("ok"), wait(a)
        assert a.dialog["title"] == "Stopped" and a.dialog["text"] == "Nothing was changed." and not a.player and not splash.scan()
    splash.add(offer, say, threading.Event())
    a.look_splash()
    a.pick_mine({**a.splash[0], "path": splash.FOLDER / "gone.mp4"}, "Gone")
    a.dialog["sel"] = 1
    a.act("ok"), wait(a)
    assert a.dialog["title"] == "That didn't work" and len(splash.scan()) == 1


HARNESS = '''import {createServer} from "http"; import {pathToFileURL} from "url"; import {copyFileSync} from "fs";
copyFileSync(process.argv[2],process.argv[3]+"/w.mjs"); const kept=new Map(), movie=Buffer.from(process.argv[4],"base64");
globalThis.caches={default:{match:async k=>kept.get(k)?.clone(),put:async(k,v)=>{if(k.includes("/file/"))throw new Error("cached a video"); kept.set(k,v)}}};
globalThis.fetch=async(u,o)=>{ if(o.headers.Authorization!=="Bearer tok")return new Response("",{status:401}); const at="https://api.github.com/repos/rmach89/batosplash/";
 if(u===at+"git/trees/main?recursive=1")return Response.json({sha:"t",tree:[{type:"blob",path:process.argv[5],size:movie.length,sha:process.argv[6]},{type:"blob",path:"README.md",size:1,sha:"x"}]});
 return u===at+"contents/"+encodeURIComponent(process.argv[5])?new Response(movie):new Response("",{status:404})};
const w=(await import(pathToFileURL(process.argv[3]+"/w.mjs"))).default;
const s=createServer(async(q,r)=>{const a=await w.fetch(new Request("http://x"+q.url,{headers:q.headers}),{GITHUB_TOKEN:"tok"},{waitUntil(p){p.catch(e=>{console.error(e);process.exit(1)})}}); r.writeHead(a.status); r.end(Buffer.from(await a.arrayBuffer()))}); s.listen(0,"127.0.0.1",()=>console.log(s.address().port));'''


@pytest.mark.skipif(not WORKER, reason="set OMK_WORKER to the relay's worker.js")
def test_through_the_real_relay(monkeypatch, tmp_path):
    import base64
    put(tmp_path / "h.mjs", HARNESS)
    p = subprocess.Popen(["node", tmp_path / "h.mjs", WORKER, tmp_path, base64.b64encode(MOVIE).decode(), NAMES[3], sha(MOVIE)], stdout=subprocess.PIPE, text=True)
    try:
        monkeypatch.setattr(report, "RELAY", f"http://127.0.0.1:{p.stdout.readline().strip()}/")
        for _ in range(2):                                     # asked GitHub, then from the cache
            offer, = splash.offers()
        assert offer == {"name": NAMES[3], "size": len(MOVIE), "sha": sha(MOVIE)}
        assert splash.get(offer, say, threading.Event()).read_bytes() == MOVIE
        with pytest.raises(OSError, match="404"):
            splash.ask("file/README.md")
        with pytest.raises(OSError, match="404"):
            splash.ask("file/..%2Fx.mp4")
    finally:
        p.kill()
