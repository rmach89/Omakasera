# SPDX-License-Identifier: GPL-2.0-or-later
"""The Help page: (what to do, a line about it, the steps). A last step that starts with "Tip:" gets no number."""

TOPICS = (
    ("Make several discs one game", "Multi-disc games", (
        "Copy all of a game's discs into its system's folder, with names that end in (Disc 1), (Disc 2) and so on.",
        "Choose Multi-disc games. What needs fixing has a tick.",
        "Choose Fix. Each set becomes one game in your list.",
        "Tip: save states stay with the old entries, because they belong to one disc.")),
    ("Switch discs while you play", "When the game asks for the next one", (
        "Press Hotkey + D-pad up or down to pick a disc in most emulators.",
        "Or press Hotkey + the bottom button, and open Disc Control in the menu.",
        "Tip: the hotkey is Select on most controllers.")),
    ("Add an HD texture pack", "PS2, GameCube and Wii", (
        "Download a pack that's made for your game.",
        "Copy it, still zipped, to updates_dlc/ps2-content/textures on the network share. GameCube and Wii have their own folder.",
        "Choose HD texture packs, then the pack, then Add it.",
        "Tip: packs need the standalone PCSX2 or Dolphin, not a libretro one.")),
    ("Add a Wii U update or DLC", "No installing", (
        "Copy its folder, the one with code, content and meta in it, to updates_dlc/wiiu-content/updates or dlc.",
        "Choose Wii U updates & DLC once, so Cemu notices it.",
        "Start the game as usual.")),
    ("Set up an old controller", "On a raphnet adapter", (
        "Plug the adapter in, with the controller in it.",
        "Choose Controllers, then the adapter.",
        "Answer what it asks, then unplug the adapter and plug it back in.",
        "Tip: a pad with no Select button needs another button as its hotkey, or you can't close a game with it.")),
    ("Use a Steam Controller", "The 2015 and the 2026 one", (
        "Plug in the cable, its receiver or its puck, and press the Steam button.",
        "Choose Controllers, then the Steam Controller.",
        "Unplug it and plug it back in when the app says so.",
        "Tip: the 2026 one works best on Batocera 44 or newer. On 42 and 43 the app offers a helper.")),
    ("Put something back", "Undo", (
        "Choose Undo. The newest change is on top.",
        "Choose it, then Undo.",
        "Tip: they go back one at a time, newest first.")),
)
