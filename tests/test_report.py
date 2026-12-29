import json
import os
import subprocess

import core
import discs
import pytest
import report
from conftest import put

WORKER = os.environ.get("OMK_WORKER")
HARNESS = '''import {createServer} from "http"; import {pathToFileURL} from "url"; import {copyFileSync,appendFileSync} from "fs";
copyFileSync(process.argv[2],process.argv[3]+"/w.mjs"); const kv=new Map();
globalThis.fetch=async(u,o)=>{appendFileSync(process.argv[3]+"/sent",JSON.stringify({u,b:JSON.parse(o.body)})+"\\n"); return new Response(JSON.stringify({number:7,html_url:"https://github.com/x/issues/7"}),{status:201})};
const w=(await import(pathToFileURL(process.argv[3]+"/w.mjs"))).default; const env={GITHUB_TOKEN:"tok",REPOSITORY:"rmach89/ps5bato",LIMITS:{get:async k=>kv.get(k),put:async(k,v)=>kv.set(k,v)}};
const s=createServer(async(q,r)=>{let b=[];for await(const c of q)b.push(c); const a=await w.fetch(new Request("http://x"+q.url,{method:q.method,headers:q.headers,body:q.method=="POST"?Buffer.concat(b):undefined}),env,{waitUntil(){}}); r.writeHead(a.status); r.end(await a.text())}); s.listen(0,"127.0.0.1",()=>console.log(s.address().port));'''


def fill():
    put(core.ROMS / "psx/Q (Disc 1).chd"), put(core.ROMS / "psx/Q (Disc 2).chd")
    discs.fix(discs.scan())
    with core.CONF.open("a") as f:
        f.write("global.retroachievements.username=RickRetro\nglobal.retroachievements.password=pa55word\nwifi.ssid=HomeNet99\n")
    put(report.LOGS / "es_launch_stdout.log", "RickRetro pa55word 192.168.1.20 127.0.0.1 a@b.com aa:bb:cc:dd:ee:ff on HomeNet99\n" + "z\n" * 20000)


def test_nothing_private_goes_out():
    fill()
    found = report.collect()
    text = report.preview("P", "", found)
    for bad in ("RickRetro", "pa55word", "192.168", "a@b.com", "aa:bb", "HomeNet99"):
        assert bad not in text
    assert "127.0.0.1" in text and "Multi-disc: Q" in text and "[lines left out]" in text and "Omakasera" in found["system"]


def test_offline_keeps_a_copy(monkeypatch):
    monkeypatch.setattr(report, "RELAY", "http://127.0.0.1:9/")
    with pytest.raises(core.Problem, match="online"):
        report.send("P", "words", report.collect())
    assert "words" in report.COPY.read_text()
    with pytest.raises(core.Problem, match="internet"):
        report.ready()


@pytest.mark.skipif(not WORKER, reason="set OMK_WORKER to the relay's worker.js")
def test_becomes_an_issue(monkeypatch, tmp_path):
    fill()
    (tmp_path / "h.mjs").write_text(HARNESS)
    p = subprocess.Popen(["node", tmp_path / "h.mjs", WORKER, tmp_path], stdout=subprocess.PIPE, text=True)
    try:
        monkeypatch.setattr(report, "RELAY", f"http://127.0.0.1:{p.stdout.readline().strip()}/")
        assert report.ready()
        found = report.collect()
        assert report.send("A raphnet adapter", "C-up by RickRetro", found) == (7, "https://github.com/x/issues/7")
        sent = json.loads((tmp_path / "sent").read_text().splitlines()[0])
        assert sent["u"] == "https://api.github.com/repos/rmach89/Omakasera/issues" and sent["b"]["title"].startswith("[Log] A raphnet adapter: C-up")
        assert "RickRetro" not in sent["b"]["body"] and "Sent from Omakasera" in sent["b"]["body"]
        for _ in range(4):
            report.send("x", "", found)
        with pytest.raises(core.Problem, match="5 logs a day"):
            report.send("x", "", found)
    finally:
        p.kill()
