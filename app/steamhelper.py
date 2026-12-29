#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Makes the 2026 Steam Controller a normal gamepad on Batocera 42 and 43, whose Linux has no driver for it yet.

It reads the controller itself and passes it on as a virtual gamepad with the same name, ID and buttons as Linux 7.3's own
driver, so a profile made with it stays right after moving to Batocera 44. What the controller sends was learned from that
driver (hid-steam.c, GPL-2.0-or-later) and from SDL's (zlib license). It stops by itself where Linux has the driver.
"""
import contextlib
import fcntl
import os
import select
import struct
import sys
import time
from pathlib import Path

import core
import pads

RAW = Path(os.environ.get("OMK_HIDRAW", "/sys/class/hidraw"))
DEV = Path(os.environ.get("OMK_DEV", "/dev"))
INPUT, INPUT2, WIRELESS = 0x42, 0x45, 0x79                     # the reports it sends
GONE, HERE_NOW = 1, 2
# off: acting as a mouse and keyboard (setting 9), and checking whether Steam runs (71)
QUIET = bytes([1, 0x87, 6, 9, 0, 0, 71, 0, 0]).ljust(64, b"\0")
SET_FEATURE = 0xC0404806                                       # HIDIOCSFEATURE(64)
BUTTONS = ((0x130, 2, 0), (0x131, 2, 1), (0x133, 2, 2), (0x134, 2, 3), (0x126, 2, 4), (0x13E, 2, 5), (0x13B, 2, 6), (0x225, 2, 7),
           (0x227, 3, 0), (0x137, 3, 1), (0x221, 3, 2), (0x223, 3, 3), (0x222, 3, 4), (0x220, 3, 5), (0x13A, 3, 6), (0x13D, 3, 7),
           (0x13C, 4, 0), (0x224, 4, 1), (0x226, 4, 2), (0x136, 4, 3), (0x122, 4, 6), (0x139, 4, 7), (0x121, 5, 2), (0x138, 5, 3))
AXES = ((pads.X, 1, 10), (pads.Y, -1, 12), (pads.RX, 1, 14), (pads.RY, -1, 16), (pads.Z, 1, 6), (pads.RZ, 1, 8))


def read(data):
    """({button: down}, {axis: value}) from one report, or None when it's about something else."""
    if len(data) < 18 or data[0] not in (INPUT, INPUT2):
        return None
    sticks = {code: max(-32767, min(32767, sign * struct.unpack_from("<h", data, at)[0])) for code, sign, at in AXES}
    return {code: data[byte] >> bit & 1 for code, byte, bit in BUTTONS}, sticks


def find():
    """{/dev/hidrawN: (bus, product, version)} of the parts of a controller, or its puck, that send what's above."""
    found = {}
    for node in sorted(RAW.glob("hidraw*")) if RAW.is_dir() else ():
        with contextlib.suppress(OSError, ValueError, StopIteration):
            ids = next(x for x in (node / "device/uevent").read_text().splitlines() if x.startswith("HID_ID="))
            bus, vendor, product = (int(x, 16) for x in ids[7:].split(":"))
            describe = (node / "device/report_descriptor").read_bytes()
            if vendor == pads.VALVE and product in pads.STEAM_NEW and (b"\x85\x42" in describe or b"\x85\x45" in describe):
                version = 1
                for up in (node / "device").resolve().parents:
                    if (up / "bcdDevice").exists():
                        version = int((up / "bcdDevice").read_text(), 16)
                        break
                found[str(DEV / node.name)] = (bus, product, version)
    return found


class Controller:
    def __init__(self, path, ids):
        self.path, self.ids, self.pad, self.last, self.quiet = path, ids, None, {}, 0
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)

    def keep_quiet(self):
        """Again every few seconds: it goes back to being a mouse when nobody asks."""
        if time.monotonic() >= self.quiet:
            self.quiet = time.monotonic() + 3
            with contextlib.suppress(OSError):                 # an empty place on the puck
                fcntl.ioctl(self.fd, SET_FEATURE, bytearray(QUIET))

    def wake(self):
        from evdev import AbsInfo, UInput
        bus, product, version = self.ids
        stick, trigger = AbsInfo(0, -32767, 32767, 0, 0, 0), AbsInfo(0, 0, 32767, 0, 0, 0)
        self.pad = UInput({1: [b[0] for b in BUTTONS], 3: [(a[0], trigger if a[0] in (pads.Z, pads.RZ) else stick) for a in AXES]},
                          name=("Wireless " if product in (0x1304, 0x1305) else "") + "Steam Controller",
                          vendor=pads.VALVE, product=product, version=version, bustype=bus)
        self.last = {}
        core.log(f"steam helper: {self.path} is a gamepad now")

    def sleep(self):
        if self.pad:
            self.pad.close()
            self.pad = None

    def handle(self, data):
        if data[0] == WIRELESS and len(data) > 1:
            if data[1] == GONE:
                self.sleep()
            return
        got = read(data)
        if not got:
            return
        if not self.pad:
            self.wake()
        changed = False
        for kind, values in ((1, got[0]), (3, got[1])):
            for code, value in values.items():
                if self.last.get((kind, code)) != value:
                    self.last[kind, code] = value
                    self.pad.write(kind, code, value)
                    changed = True
        if changed:
            self.pad.syn()

    def close(self):
        self.sleep()
        os.close(self.fd)


def steam_running():
    """Steam talks to the controller itself."""
    for comm in Path("/proc").glob("[0-9]*/comm"):
        with contextlib.suppress(OSError):
            if comm.read_text().strip() == "steam":
                return True
    return False


def main():
    open_ones, look = {}, 0
    while pads.HELPER.exists():
        if time.monotonic() >= look:
            look = time.monotonic() + 3
            there = {} if steam_running() else find()
            for path in [p for p in open_ones if p not in there]:
                open_ones.pop(path).close()
            for path, ids in there.items():
                if path not in open_ones:
                    with contextlib.suppress(OSError):
                        open_ones[path] = Controller(path, ids)
        for c in open_ones.values():
            c.keep_quiet()
        ready, _, _ = select.select([c.fd for c in open_ones.values()], [], [], 1)
        for path, c in list(open_ones.items()):
            if c.fd in ready:
                try:
                    while data := os.read(c.fd, 256):
                        c.handle(data)
                except BlockingIOError:
                    pass
                except OSError:                                # unplugged
                    open_ones.pop(path).close()
    for c in open_ones.values():
        c.close()


if __name__ == "__main__":
    if not pads.driver_for(0x1302):
        try:
            main()
        except Exception as error:
            core.log(f"steam helper: {error!r}")
            sys.exit(1)
