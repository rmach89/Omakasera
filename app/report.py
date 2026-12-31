# SPDX-License-Identifier: GPL-2.0-or-later
"""Send to the developer: collects the logs, hides private details and sends them to the relay, which makes a public
issue at github.com/rmach89/Omakasera/issues. The GitHub key is on the relay, never here. Works like the other apps'."""
import contextlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import core
import doctor
import pads
import update

RELAY = os.environ.get("OMK_RELAY", "https://ps5bato-log-relay.rmachnowski2000.workers.dev") + "/"
ISSUES = "github.com/rmach89/Omakasera/issues"
LOGS = core.USERDATA / "system/logs"
COPY = LOGS / "omakasera-report.txt"
PROBLEMS = (
    ("Disc games", "Several discs, an Xbox game, or a game that was shrunk"),
    ("PC games and ports", "A game isn't found, or doesn't start"),
    ("HD texture packs", "A pack isn't recognized, or doesn't show"),
    ("Updates and DLC", "Say which system and game"),
    ("Copying a cartridge", "Say which reader, and which game"),
    ("Copying a disc", "Say which drive, and which game"),
    ("A patch or a save", "It isn't recognized, or the game doesn't work"),
    ("GBA games in DS games", "The DS game doesn't see the cartridge"),
    ("A raphnet adapter", "A button is wrong, or it isn't seen"),
    ("A Steam Controller", "The 2015 or the 2026 one"),
    ("A Switch 2 GameCube controller", "It doesn't pair, or a button is wrong"),
    ("Undo", "Something didn't go back"),
    ("Something in this app", "The screens, updates or the text"),
    ("Something else", "Say what it is in the next step"),
)
MAX_DETAILS = 600


def title(name, worked=None):
    """The first line of a report. worked is None for a problem, or how a test went."""
    return name if worked is None else f"Test: {name} {'works' if worked else 'does not work right'}"


def ready():
    """Whether the relay takes this app's reports yet."""
    request = urllib.request.Request(RELAY + "omakasera/ready", headers={"User-Agent": "omakasera/" + update.version()})
    try:
        with urllib.request.urlopen(request, timeout=10) as reply:
            return json.load(reply).get("ready") is True
    except urllib.error.HTTPError:
        return False
    except (OSError, ValueError, AttributeError) as e:
        core.log(f"relay: {e!r}")
        raise core.Problem("The internet can't be reached, so nothing can be sent right now.") from None


def private_values():
    """Logins and names from batocera.conf that a log might repeat."""
    values = set()
    for key, value in core.conf_all().items():
        if re.search(r"(user|username|pass|password|token|secret|apikey|key|ssid|nickname|hostname|email)\d*$", key.strip(), re.I) \
                and len(value) >= 4 and value.lower() not in ("batocera", "auto", "true", "false"):
            values.add(value)
    return sorted(values, key=len, reverse=True)


def hide_private(text, values=()):
    for value in values:
        text = text.replace(value, "[hidden]")
    text = re.sub(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b", "[address]", text)
    text = re.sub(r"\b(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\b", "[address]", text)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", text)
    return re.sub(r"(?i)(\w*(?:token|password|passwd|secret|api_?key|username|nickname|ssid)\w*[\"']?\s*[=:]\s*)[^\s,}]+", r"\1[hidden]", text)


def computer():
    lines = [f"Omakasera {update.version()}"]
    with contextlib.suppress(OSError):
        lines[0] += " from " + (core.HERE / "installed-from").read_text().strip()
    with contextlib.suppress(OSError):
        lines.append("Batocera " + Path("/usr/share/batocera/batocera.version").read_text().strip()[:200])
    lines.append(f"{os.uname().machine}, Linux {os.uname().release}")
    with contextlib.suppress(OSError):
        cpu = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())
        lines += ["CPU " + cpu[1].strip()] if cpu else []
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        cards = subprocess.run(["lspci", "-mm"], capture_output=True, text=True, timeout=10, check=False).stdout
        lines += ["Graphics " + " ".join(re.findall(r'"([^"]*)"', c)[1:3]) for c in cards.splitlines() if re.search(r'"(VGA|3D|Display)', c)]
    return lines


def controllers():
    """What this app's controllers send: that's what a missing profile needs."""
    lines = ["", "Controllers"]
    for d in pads.plugged_in():
        if d["vendor"] in (pads.RAPHNET, pads.VALVE) or (d["vendor"], d["product"]) == (pads.NINTENDO, pads.GC2):
            hexes = lambda codes: " ".join(f"{c:x}" for c in sorted(codes))
            lines.append(f"  {d['name']} {pads.guid(d)}, buttons {hexes(k for k in d['keys'] if k >= 0x100)}, axes {hexes(d['axes'])}")
    with contextlib.suppress(OSError, core.Problem):
        lines += [f"  {i['label']}: {i['state']}, {i['why']}" for i in pads.scan()]
    return lines if len(lines) > 2 else []


def changes():
    return ["", "Latest changes"] + ["  " + h["title"] for h in core.history()[:12]] if core.history() else []


def collect():
    """{"system": text, "logs": [{"name", "text"}]} with private details blanked."""
    values, logs, last = private_values(), [], None
    with contextlib.suppress(OSError, core.Problem):
        last = doctor.last_start()                             # not Omakasera's own start, when it was opened from Ports
    for name in ("omakasera.log", "es_launch_stdout.log", "es_launch_stderr.log"):
        with contextlib.suppress(OSError):
            text = ((last["folder"] if last and name.startswith("es_") else LOGS) / name).read_text("utf-8", "replace").strip()
            if text:
                text = hide_private(text, values)
                logs.append({"name": name, "text": text if len(text) < 14000 else text[:5000].rsplit("\n", 1)[0] + "\n[lines left out]\n" + text[-9000:].split("\n", 1)[-1]})
    return {"system": hide_private("\n".join(computer() + controllers() + changes()), values)[:4000], "logs": logs}


def preview(problem, details, found):
    """Everything that will be public, as text."""
    parts = [problem, details or "(no details written)", "", "THIS COMPUTER", found["system"]]
    for log in found["logs"]:
        parts += ["", log["name"].upper(), log["text"]]
    return "\n".join(parts)


def send(problem, details, found):
    """Returns the issue's (number, address)."""
    what = hide_private(details, private_values())
    with contextlib.suppress(OSError):
        LOGS.mkdir(parents=True, exist_ok=True)
        COPY.write_text(preview(problem, what, found), encoding="utf-8")
    summary = problem + (": " + what if what else "")
    data = json.dumps({"summary": summary[:80], "what": f"{problem}\n{what}".strip(), **found}).encode()
    request = urllib.request.Request(RELAY, data=data, method="POST", headers={
        "Content-Type": "application/json", "X-Omakasera": "log-1", "User-Agent": "omakasera/" + update.version()})
    kept = " The report is saved as system/logs/omakasera-report.txt."
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            answer = json.load(reply)
        return int(answer["number"]), str(answer.get("url", ""))
    except urllib.error.HTTPError as e:
        message = None
        with contextlib.suppress(ValueError, OSError, AttributeError):
            message = json.load(e).get("error")
        core.log(f"report: {e.code} {message}")
        if e.code == 403:
            message = "Reports can't be received yet. Try again later."
        raise core.Problem((message or f"The report wasn't taken (error {e.code}).") + kept) from None
    except (OSError, ValueError, KeyError, TypeError) as e:
        core.log(f"report: {e!r}")
        raise core.Problem("The report couldn't be sent. Check that this computer is online." + kept) from None
