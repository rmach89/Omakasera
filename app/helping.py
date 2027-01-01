# SPDX-License-Identifier: GPL-2.0-or-later
"""The Help page: (what to do, a line about it, the steps). A last step that starts with "Tip:" gets no number."""

import sony
import splash
import threeds
import winparts

TOPICS = (
    ("Make several discs one game", "Disc games", (
        "Copy all of a game's discs into its system's folder, with names that end in (Disc 1), (Disc 2) and so on.",
        "Choose Disc games. What needs fixing has a tick.",
        "Choose Fix. Each set becomes one game in your list.",
        "Tip: save states stay with the old entries, because they belong to one disc.")),
    ("Make arcade games start", "The right version, missing files and discs", (
        "Copy the games to roms/mame, roms/fbneo or roms/neogeo, as .zip. Don't unpack or rename them.",
        "Under Help, choose Check my arcade games.",
        "Choose Fix for the ones that only need another emulator, folder or name.",
        "For the others it says which file is missing, or which version the game must be made for.",
        "Tip: a game's .chd goes in a folder with the game's name, next to its .zip.")),
    ("Make an Xbox game start", "Original Xbox, from a full disc copy or loose files", (
        "Copy the .iso, or the folder with default.xbe in it, to roms/xbox.",
        "Choose Disc games, then the game.",
        "Keep or delete the original. The new file gets the same name.",
        "Tip: xemu also needs mcpx_1.0.bin and Complex_4627.bin in the bios folder.")),
    ("Save drive space", "Smaller disc games", (
        "Choose Disc games, then Save drive space.",
        "Take the tick off games you'd like to leave alone, then choose Shrink.",
        "Tip: they become .chd files, which hold exactly the same. It only lists games whose emulator can open those.")),
    SWAP := ("How to swap discs", "When a game asks for the next one", (
        "Most systems: press Hotkey + D-pad up or down to pick the disc.",
        "Or press Hotkey + the bottom button, and open Disc Control in the menu.",
        "PS2: press Hotkey + the bottom button, choose Change Disc, and pick the file. PCSX2 can't use playlists, so its discs stay apart in your list.",
        "Tip: the hotkey is Select by default on most controllers.")),
    ("Get a PC game or port to show up", "DOS, Windows, ScummVM, Quake and more", (
        "Copy the game's whole folder into its system's folder in roms. DOS games go in roms/dos, for example.",
        "Choose PC games & ports. What it recognizes has a tick.",
        "If a game has an empty box, choose it and pick the program that starts it.",
        "Choose Set up. Omakasera makes the launch file, and fixes folder names and uppercase files.",
        "Tip: you need your own copy of the game. Batocera's notes suggest the GOG or Steam version for most of them.")),
    ("Help a Windows game along", "Missing parts and safe saves", (
        "Start the game once, so Batocera makes its Windows. It doesn't matter if the game stops.",
        "Choose PC games & ports, then Windows games: parts and saves, then the game.",
        "The parts it uses are on top. If it doesn't start, add them one at a time and try again.",
        "Choose the folder with its saves, and they're kept in saves/windows from the next start.",
        "Tip: parts are downloaded, so this needs the internet.")),
    ("Turn PS3 or PS4 packages into games", "Batocera 44 and newer", (
        "Copy the .pkg files into roms/ps3 or roms/ps4. For PS3, put their .rap files next to them.",
        "Choose PC games & ports, then the packages at the end of the list.",
        "Keep the packages, or have them deleted when it's done.",
        "Tip: it's the tool from the right-click menu in Batocera's file manager. Omakasera only runs it for you.")),
    ("Add an HD texture pack", "N64, NES, PlayStation, GameCube, Wii, PSP, 3DS", (
        "For some N64 games, choose HD texture packs, then Get packs from the internet. It does the rest.",
        "For others, download a pack that's made for your game.",
        "Copy it, still zipped, to updates_dlc/ps2-content/textures on the network share. Every system has its own folder.",
        "Choose HD texture packs, then the pack, then Add it.",
        "Tip: PS1 packs need DuckStation, and only its vram-write kind works. N64 packs must be .png or .htc, not .hts.")),
    ("Add a Wii U update or DLC", "No installing", (
        "Copy its folder, the one with code, content and meta in it, to updates_dlc/wiiu-content/updates or dlc.",
        "Choose Updates & DLC once, so Cemu notices it.",
        "Start the game as usual.")),
    ("Install a PS3, PS4, Vita or PSP update", "And DLC", (
        "Copy the file to updates_dlc, in ps3-content, ps4-content, psvita-content or psp-content, then updates or dlc.",
        "Choose Updates & DLC, then Install.",
        "PS3 DLC with a licence: put its .rap or .edat file next to it.",
        "Tip: PS3 and PS4 need Batocera 44 or newer. On older ones, use File, Install Packages in rpcs3-config.")),
    ("Install a 3DS update or DLC", "In Azahar", (
        "Copy the .cia file to updates_dlc/3ds-content/updates or dlc.",
        "Choose Updates & DLC, then Install.",
        "Start the game as usual. The .cia file can be deleted now.",
        "Tip: the file has to be decrypted. Azahar refuses encrypted ones.")),
    ("Bring Pokemon from GBA to DS", "And other GBA and DS pairs", (
        "Save in the GBA game first, inside the game. Pal Park needs the DS game to be far enough along.",
        "Choose GBA games in DS games, then your DS game, then the GBA game.",
        "Start the DS game from the menu as usual. For Pokemon, choose the migrate line in its own menu.",
        "To use another GBA game, change the cartridge here first.",
        "Tip: melonDS needs bios7.bin, bios9.bin and firmware.bin in the bios folder. Your GBA save is only read.")),
    ("Choose Batocera's start video", "Splash videos", (
        "Choose Splash videos, then the first line, which lists all there are.",
        "Choose one, then Watch. Either button closes it.",
        "Choose Use it. It plays the next time Batocera starts.",
        "With several in, Batocera picks one at random. To take one out, choose it in Splash videos. Download all is at the top of the list.",
        "Tip: Batocera's menu waits for the video to end, 90 seconds at most.")),
    ("Copy your own cartridges", "OSCR, Joey Jr, Retrode2, GBxCart RW", (
        "Put the cartridge in and plug the reader in. For an OSCR, read the cartridge first, then plug in its SD card.",
        "Choose Your own games, then the reader. If it isn't there, choose Look again.",
        "Choose the game, then Copy it. Its save comes along when Omakasera knows that kind.",
        "Unplug a Joey Jr or Retrode2 before you change the cartridge.",
        "Tip: most problems are dirty contacts. Clean them with a cotton swab and a little alcohol.")),
    ("Copy your own discs", "With a CD or DVD drive", (
        "Put the disc in, and wait until the drive is quiet.",
        "Choose Your own games, then Copy a disc.",
        "Check the system and the name, then choose Copy it.",
        "For more discs of one game, end the names with disc 1 and disc 2, then choose Disc games.",
        "Tip: Dreamcast, GameCube, Wii, Xbox and PS3 discs don't work. A PC drive can't read them, or they're encrypted.")),
    ("Play a disc without copying it", "PS1 and PS2", (
        "Choose Your own games, and put a tick at Play PS1 discs from the drive, or PS2.",
        "Put the disc in the drive.",
        "Choose Play current disc in your PS1 or PS2 games.",
        "Tip: leave the disc in while you play. Copying it loads faster, and gives it artwork and its own place in the list.")),
    ("Play a fan translation or ROM hack", "From a patch file", (
        "Copy the patch, still zipped, to updates_dlc/patches on the network share.",
        "Choose Your own games, then the patch, then the game it's for.",
        "Choose Make it. The patched game appears in your list as a game of its own.",
        "Tip: the patch's page says which version of the game it needs. Your own game is never changed.")),
    ("Use a save from another device", "GB, GBA, NES, SNES, DS and PS1", (
        "Copy the .sav or .srm file to updates_dlc/saves on the network share.",
        "Choose Your own games, then the save.",
        "Check the game, then choose Use it.",
        "Tip: save states don't work in another emulator. Save inside the game first.")),
    ("Set up an old controller", "On a raphnet adapter", (
        "Plug the adapter in, with the controller in it.",
        "Choose Controllers, then the adapter.",
        "Answer what it asks, then unplug the adapter and plug it back in.",
        "Tip: a pad with no Select button needs another button as its hotkey, or you can't close a game with it.")),
    ("Use a Steam Controller", "The 2015 and the 2026 one", (
        "Plug in the cable, its receiver or its puck, and press the Steam button.",
        "Choose Controllers, then the Steam Controller.",
        "Unplug it and plug it back in when the app says so.",
        "Tip: the 2026 one works best on Batocera 44 or newer. On older ones the app offers a helper.")),
    ("Use a Switch 2 GameCube controller", "Wireless, experimental", (
        "Choose Controllers, then Pair a Switch 2 GameCube controller, then Pair.",
        "Hold its small Sync button until the lights move.",
        "When it's paired, press a button on it and wait a few seconds.",
        "It disconnects after 15 minutes without a touch. Press a button to connect it again.",
        "Tip: don't pair it in Batocera's own Bluetooth menu, that can't work. Undo turns the helper off.")),
    ("Close a game that hangs", "Hotkey + Start", (
        "Choose Hotkey + Start on the home screen, then Make everything close. When it isn't there, that's done already.",
        "In a game or app, press Hotkey + Start as usual.",
        "If it's still there after 3 seconds, press it again. It gets 10 seconds to save and stop, and then it's made to.",
        "Tip: a controller without a hotkey can't do this. Set one in Batocera's main menu, under Controller Settings.")),
    ("Put something back", "Undo", (
        "Choose Undo. The newest change is on top.",
        "Choose it, then Undo.",
        "Tip: they go back one at a time, newest first.")),
)


def topics():
    """Only what can be done on this Batocera."""
    off = set()
    if not sony.has_ps4():
        off.add("Turn PS3 or PS4 packages into games")
    if not threeds.available():
        off.add("Install a 3DS update or DLC")
    if not splash.available():
        off.add("Choose Batocera's start video")
    for name, line, steps in TOPICS:
        if name == "Help a Windows game along" and not winparts.can_keep():
            line, steps = "Missing parts", tuple(s.replace("parts and saves", "parts") for s in steps if "its saves" not in s)
        if name not in off:
            yield name, line, steps
