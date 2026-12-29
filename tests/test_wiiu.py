import struct
import xml.dom.minidom as minidom

import core
import wiiu
from conftest import put, tree


def title(folder, number, name="Splat", version=1):
    for sub in ("code/app.rpx", "content/data.bin"):
        put(folder / sub)
    put(folder / "meta/meta.xml", f'<?xml version="1.0"?><menu><title_id type="hexBinary">{number}</title_id><title_version>{version}</title_version><longname_en>{name}\nDeluxe</longname_en></menu>')
    return folder


def test_move_link_undo():
    title(wiiu.GAMES / "Splat", "0005000010176900")
    title(wiiu.GAMES / "Splat (Update)", "0005000E10176900", version=272)
    title(wiiu.CONTENT / "updates/dlc thing", "0005000C10176900")
    put(wiiu.CACHE, b"<cache/>")
    before = tree(core.ROMS) | tree(wiiu.CONTENT)
    w = wiiu.scan()
    assert len(w["move"]) == 2 and not w["ready"] and not w["linked"]
    wiiu.fix(w)
    assert (wiiu.CONTENT / "updates/Splat Deluxe [0005000E10176900] [v272]/meta/meta.xml").exists()
    assert (wiiu.CONTENT / "dlc/Splat Deluxe [0005000C10176900] [v1]").is_dir() and (wiiu.GAMES / "Splat/code").is_dir()
    assert wiiu.linked() and not wiiu.CACHE.exists()
    w = wiiu.scan()
    assert not w["move"] and len(w["ready"]) == 2 and w["linked"]
    core.undo(core.history()[0]["file"])
    assert tree(core.ROMS) | tree(wiiu.CONTENT) == before and not wiiu.linked()


def test_encrypted_and_older():
    tmd = lambda version: bytes(0x18C) + struct.pack(">Q", 0x0005000E10101E00) + bytes(0x48) + struct.pack(">H", version)
    put(wiiu.CONTENT / "updates/a/title.tmd", tmd(16)), put(wiiu.CONTENT / "updates/b/title.tmd", tmd(32))
    ready = {t["version"]: t["older"] for t in wiiu.scan()["ready"]}
    assert ready == {"16": True, "32": False}


def batocera_start():
    """What Batocera 44's cemu.py does to GamePaths at every start, with its own functions."""
    def set_value(config, section, name, value):
        found = section.getElementsByTagName(name)
        if len(found) == 0:
            element = config.createElement(name)
            section.appendChild(element)
        else:
            element = found[0]
        if element.hasChildNodes():
            element.firstChild.data = value
        else:
            element.appendChild(config.createTextNode(value))

    def root(config, name):
        found = config.getElementsByTagName(name)
        if len(found) == 0:
            section = config.createElement(name)
            config.appendChild(section)
            return section
        return found[0]

    config = minidom.parse(str(wiiu.SETTINGS))
    set_value(config, root(config, "content"), "GamePaths", "")
    set_value(config, root(config, "GamePaths"), "Entry", "/userdata/roms/wiiu")
    wiiu.SETTINGS.write_text("\n".join(s for s in config.toprettyxml().splitlines() if s.strip()))


def test_batocera_keeps_our_folder():
    put(wiiu.SETTINGS, "<content><mlc_path>/userdata/saves/wiiu</mlc_path><GamePaths><Entry>/userdata/roms/wiiu</Entry></GamePaths></content>")
    wiiu.link()
    for _ in range(3):
        batocera_start()
        assert [wiiu._text(e) for e in wiiu._paths(minidom.parse(str(wiiu.SETTINGS)))] == ["/userdata/roms/wiiu", str(wiiu.CONTENT)]
    assert wiiu.linked()


def test_first_use_without_settings():
    wiiu.link()
    batocera_start()
    assert wiiu.linked()
