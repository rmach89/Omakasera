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
    with pytest.raises(core.Problem, match="reached"):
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
    mpv = put(tmp_path / "mpv", f"""#!/bin/sh
for f; do case "$f" in
    --no-config|--msg-level=*|--fullscreen|--ontop|--hwdec=*|--input-conf=*|/*) ;;
    *) echo "Error parsing commandline option $f: option not found"; exit 1 ;;    # as Batocera's mpv does, which has no Lua
esac; done
trap 'kill $!; exit 4' TERM
echo "$f" >> {tmp_path}/played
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
        assert a.pages[-1]["title"] == "Get a splash video"
        if shots:
            pygame.image.save(a.screen, f"{shots}/videos-{size[0]}.png")
        a.act("ok"), a.draw()
        assert [o[0] for o in a.dialog["options"]] == ["Watch", "Use it", "Cancel"]
        a.act("ok"), wait(a)
        assert a.player
        for _ in range(100):
            if (tmp_path / "played").exists():
                break
            pygame.time.wait(20)
        a.act("down"), a.watched()
        assert a.player                                        # only the two buttons close it
        a.act("back"), a.player[0].wait(), a.watched(), a.draw()
        assert not a.player and "9 seconds" in a.dialog["text"] and a.dialog["options"][0][0] == "Use it"
        if shots:
            pygame.image.save(a.screen, f"{shots}/ask-{size[0]}.png")
        if size[0] == 640:
            a.act("back")
    a.act("ok"), wait(a)
    assert [v["name"] for v in splash.scan()] == [NAMES[0]] and a.pages[-1]["items"][0]["tick"] and "plays when" in a.toast
    a.act("back"), a.draw()
    a.act("down"), a.act("ok"), a.act("right"), a.act("ok"), wait(a)
    assert not splash.scan() and a.cards()[7][3][0] == "PICK ONE"
    a.watch("--no-osc", lambda: None), a.player[0].wait(), a.watched()
    assert "closed with an error" in a.dialog["text"] and "--no-osc: option not found" in core.LOG.read_text()


def test_failures_are_told(relay, monkeypatch):
    """A download that fails or is stopped says so, for Watch and Use it, and so does a video that can't be taken out."""
    files, _ = relay
    monkeypatch.setattr(splash, "play", lambda path: pytest.fail("played nothing"))
    pygame.init()
    a = app.App(pygame.display.set_mode((640, 480)))
    wait(a)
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
