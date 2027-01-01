<p align="center"><img src="images/icon.png" width="260" alt="Omakasera"></p>

# Omakasera

**Leave the hard parts of Batocera to it.** *Omakase* (お任せ) is Japanese for "I'll leave it to you".

Some things in Batocera take a wiki page, a text editor and a lot of renaming. Omakasera does them from the couch with a controller, shows you what it's about to do, and can undo it.

**In short:** copy your own cartridges and discs into the right `roms` folder, fix multi-disc games, find out why arcade games don't start, make original Xbox games start, shrink disc games, add HD texture packs, updates and DLC, play PS1 and PS2 discs from the drive, set up PC games and ports, play fan translations, bring saves over, set up original controllers and Nintendo's wireless GameCube one for the Switch 2, and pick the video Batocera starts with.

![The home screen](images/home.png)

> **New, and mostly not confirmed on real machines yet.** It passes its automatic tests. On a real PC with Batocera 44 it installs and opens every section, and the arcade checker was right about all 6 games that were started to check it, out of 4,700 it looked at. The fixes themselves, readers, drives and controllers still need trying. Back up anything you can't lose, and please say how it went, also when it worked: in the app, open **Help**, then **Send to the developer**. No GitHub account needed.

> **We don't support piracy.** Copying cartridges and discs is only for backing up games you physically own. Omakasera has no games, BIOS files or keys, doesn't download any, and doesn't decrypt discs. Please don't ask for them here, and don't share your copies.

## Install

On your Batocera machine, over SSH or in a terminal:

```
curl -L https://github.com/rmach89/Omakasera/raw/refs/heads/main/install.sh | bash
```

Then open **Omakasera** in **Ports**, or press **F1** and look under **Applications**. The bottom button chooses and the right one goes back, like in Batocera's menu, also when you switched them there. Hotkey + Start closes it.

**Updates:** the version you have is at the bottom right of the home screen. When it opens, it checks for a newer version and offers **Update**, **Later** or **Skip this one**. Running the install line again updates it too. A copy installed by BUA or SBUA doesn't ask; their Updater does that.

### Which Batocera

**Batocera 41 and newer.** 38 to 40 should work too, but nobody has tried them. The app looks which version it's on, and leaves out what can't work there.

| Batocera | Works? | What's different |
|---|---|---|
| 44 and newer | Yes | Nothing |
| 42, 43 | Yes | [PS3 and PS4 updates and DLC](#updates-and-dlc) need 44 |
| 41 | Yes | See below |
| 38 to 40 | Not tried | The same as 41. They have no PS4 emulator, and on 38 the arcade check has no list for MAME 2003-Plus |
| 37 and older | No | They lack Batocera's services, which Omakasera needs. The installer says so |

On Batocera 41 and older:

- 3DS games run in Citra, not Azahar. 3DS texture packs go to Citra, but there are no 3DS updates and DLC.
- Windows games can get missing parts, but their saves can't be kept apart.
- `.rar` files and `.7z` files with a password can't be opened.

Only 41 and 44 were tried on real PCs, and only with versions before 2.14.0. What fits the app to older Batocera versions, the new installer and Hotkey + Start are untried on any. The rest comes from Batocera's source, where a weekly check looks for changes in new versions.

## What it does

### Multi-disc games

| The usual way | With Omakasera |
|---|---|
| Write a `.m3u` text file for every game, with the right line endings, or every disc shows up as its own game | Press **Fix** |

PlayStation, Saturn, Mega CD, Dreamcast, PC-FX, GameCube and other systems whose emulators can swap discs. Your disc files aren't changed. The save you played last, the game's settings and its artwork come along to the new entry. It also repairs playlists with wrong line endings or names, and tells you when a disc is missing. PS2 is left out because PCSX2 can't open playlists.

**Swapping discs while you play** (also in the app, under **Disc games**, **How to swap discs**):

- Most systems: Hotkey + D-pad up or down. Or Hotkey + the bottom button, then **Disc Control**.
- PS2: Hotkey + the bottom button, then **Change Disc**, and pick the file.
- The hotkey is Select by default on most controllers.

Save **states** stay with the old entries, because they belong to one disc.

![Multi-disc games](images/discs.png)

### Arcade games that don't start

| The usual way | With Omakasera |
|---|---|
| Find out which version of MAME or FinalBurn Neo you have, compare your files with its list on a PC, look up parent games and BIOS files, and put discs in folders with exact names | **Help**, then **Check my arcade games** |

It compares every `.zip` and `.7z` in `mame`, `fbneo` and `neogeo` with what the emulators on your machine ask for. The lists come with Batocera, so nothing is downloaded.

- **It can fix** games that fit another emulator you have, games in the wrong one of those folders, renamed games, and discs (`.chd`) in the wrong place. Games on another drive stay on it: Omakasera shows you which folder it will make there and link into `roms`, then does it. When it can't, it asks first and says how much room they take on the other drive. Undo puts each one back.
- **It tells you** which `.zip` is missing, such as a parent game or `neogeo.zip`, or that a game was made for another version, and which files differ.
- It also says when the emulator itself lists a game as not working yet.

Naomi, Atomiswave, Model 2 and Model 3 games aren't checked this way.

### Original Xbox games that don't start

xemu wants an Xbox disc in its own format. A full disc copy isn't one, and neither is a folder with `default.xbe` in it. The usual way is `extract-xiso` in a terminal. With Omakasera, choose **Disc games**, then the game. The new `.iso` has the same name, and is usually smaller than a full copy. You choose whether to keep the original for Undo or delete it. xemu also needs `mcpx_1.0.bin` and `Complex_4627.bin` in the `bios` folder.

### Save drive space

**Disc games**, then **Save drive space**, turns `.cue`, `.gdi` and `.iso` games into `.chd` files, which play the same and take less room. It uses the `chdman` that comes with Batocera.

- PS1, PS2, PSP, Saturn, Mega CD, PC Engine CD, PC-FX, Neo Geo CD, 3DO, Dreamcast, Amiga CD32 and CDTV, CD-i and FM Towns.
- It only lists games whose emulator, as you have it set, can open `.chd`.
- Every new file is taken apart again and compared with the original, byte for byte. Only then the original is deleted. Undo can't bring that back.
- Playlists, artwork, saves and settings keep working. PS1 games with a `.sbi` file are left alone, and so are GameCube and Wii games, which use another format.

### HD texture packs

| The usual way | With Omakasera |
|---|---|
| Find your game's ID, make a folder with that name in the emulator's own settings, unpack the pack just right, find the option that turns it on | Copy the zip over and press **Add it** |

Copy packs you downloaded, still zipped, to the matching folder on the network share:

```
updates_dlc/<system>-content/textures
```

`<system>` is `n64`, `nes`, `psx`, `ps2`, `psp`, `3ds`, `gamecube` or `wii`. Omakasera reads which game a pack is for, puts it where the emulator looks and switches it on. Zipped packs stay in `updates_dlc`, and unpacked folders are moved to the emulator, or linked when they're on another drive. You can turn a pack off to compare, or delete it.

| System | Kinds of pack | Emulator |
|---|---|---|
| N64 | `.png` folders and `.htc` files, not `.hts` | GLideN64, set for that game. Same saves |
| NES | HD packs with a `hires.txt` | Mesen, set for that game. Same saves |
| PS1 | Only `vram-write` textures | DuckStation, which you choose yourself. It has its own memory cards |
| PSP | Packs with a `textures.ini` | PPSSPP |
| 3DS | Packs in the game's title ID, or you pick the game | Azahar |
| PS2, GameCube, Wii | PCSX2 and Dolphin packs | PCSX2, Dolphin |

#### Get packs from the internet

For some games, Omakasera can fetch a pack for you: choose **HD texture packs**, then **Get packs from the internet**. It lists only packs for games you have, says who made it and how big it is, and downloads after you say yes.

| Pack | Made by | System | Game | Maker's terms |
|---|---|---|---|---|
| [SM64 Reloaded](https://github.com/GhostlyDark/SM64-Reloaded) | GhostlyDark | N64 | Super Mario 64 | None stated |
| [OoT Reloaded](https://github.com/GhostlyDark/OoT-Reloaded) | GhostlyDark | N64 | Zelda: Ocarina of Time | None stated |
| [MM Reloaded](https://github.com/GhostlyDark/MM-Reloaded) | GhostlyDark | N64 | Zelda: Majora's Mask | None stated |
| [MK64 Reloaded](https://github.com/GhostlyDark/MK64-Reloaded) | GhostlyDark | N64 | Mario Kart 64 | None stated |
| [SSB Reloaded](https://github.com/GhostlyDark/SSB-Reloaded) | GhostlyDark | N64 | Super Smash Bros. | None stated |
| [BK Reloaded](https://github.com/GhostlyDark/BK-Reloaded) | GhostlyDark | N64 | Banjo-Kazooie, menus and text only for now | None stated |
| [BT Reloaded](https://github.com/GhostlyDark/BT-Reloaded) | GhostlyDark | N64 | Banjo-Tooie, menus and text only for now | None stated |
| [RE2 Reloaded](https://github.com/GhostlyDark/RE2-Reloaded) | GhostlyDark | N64 | Resident Evil 2 | None stated |
| [Super Mario Sunshine UHD](https://github.com/qashto/Super_Mario_Sunshine_UHD_Texture_Pack) | qashto and razius | GameCube | Super Mario Sunshine | None stated |
| [Kirby Air Ride UHD](https://github.com/qashto/Kirby_Air_Ride_UHD_Texture_Pack) | qashto | GameCube | Kirby Air Ride, mostly City Trial | None stated |
| [MKWii Reloaded](https://github.com/GhostlyDark/MKWii-Reloaded) | GhostlyDark | Wii | Mario Kart Wii | None stated |
| [Contra 80s](https://github.com/TasticHacks/Contra80s) | Tastic | NES | Contra (USA). New art after 80s films, not a sharper original | None stated |
| [GoldenEye 007 HD](https://github.com/GhostlyDark/GoldenEye-007-HD) | intermissionfb, on GhostlyDark's page | N64 | GoldenEye 007 | None stated |
| [Lylat Reloaded](https://gamebanana.com/mods/9614) | MaddiAddi and team | N64 | Star Fox 64. New art in its own style | CC BY-NC-ND 4.0 |
| [Shadow the Hedgehog HD](https://gamebanana.com/mods/166202) | CYB3RTR0N | GameCube | Shadow the Hedgehog | CC BY-NC-ND 4.0 |
| [Sonic Heroes AI HD](https://gamebanana.com/mods/615525) | ChaotixSoda | GameCube | Sonic Heroes | CC BY-NC-ND 4.0 |
| [Super Paper Mario HD](https://gamebanana.com/mods/538043) | Sup3rBosseur | Wii | Super Paper Mario (Europe) | CC BY-NC-ND 4.0 |
| [Sonic Unleashed HD Overhaul](https://gamebanana.com/mods/361737) | GabiShy | Wii | Sonic Unleashed (USA), not finished yet | CC BY-NC-ND 4.0 |
| [Faithful UHD Fortune Street](https://gamebanana.com/mods/691121) | ItsPancho8 | Wii | Fortune Street | CC BY-NC-ND 4.0 |
| [Bloody Roar 4 HD](https://github.com/MESKH4H4/Bloody-Roar-4) | MESKH4H4 | PS2 | Bloody Roar 4 (USA) | None stated |
| [InuYasha: Feudal Combat HD](https://github.com/MESKH4H4/InuYasha-Feudal-Combat) | MESKH4H4 | PS2 | InuYasha: Feudal Combat (USA) | None stated |
| [Galactic Wrestling HD](https://github.com/MESKH4H4/Galactic-Wrestling-Featuring-Ultimate-Muscle) | MESKH4H4 | PS2 | Galactic Wrestling (USA) | None stated |
| [Ben 10: Alien Force HD](https://github.com/Atreus171/Ben10-Alien-Force-PS2-HD-Textures) | Atreus171 | PS2 | Ben 10: Alien Force (USA), menus and the first 3 levels for now | Non-commercial |
| [Shinobi HD Texture Pack 1](https://github.com/TheRealAfsan/Shinobi-PS2-HD-Texture-Pack-1) | TheRealAfsan | PS2 | Shinobi (USA), a small part of it for now | AGPL-3.0 |
| [Haunting Ground HD Remaster](https://gamebanana.com/mods/707252) | Soul Tear | PS2 | Haunting Ground (USA), 114 textures for now | Personal use, no re-uploading |
| [Creature from the Krusty Krab HD](https://gamebanana.com/mods/404286) | Peso-Imogen | PS2 | SpongeBob: Creature from the Krusty Krab (USA) | CC BY-NC-ND 4.0 |
| [GTA Vice City Stories HD](https://gamebanana.com/mods/599727) | Kayako | PS2 | GTA: Vice City Stories (USA), the city only | CC BY-NC-ND 4.0 |
| [Persona 2: Innocent Sin HD UI](https://gamebanana.com/mods/308752) | Karasu, ryuubu and others | PSP | Persona 2: Innocent Sin (USA), menus and portraits | CC BY-NC-ND 4.0 |
| [Persona 2: Eternal Punishment HD](https://gamebanana.com/mods/355619) | Rarno | PSP | Persona 2: Eternal Punishment (Japan), menus and portraits | CC BY-NC-ND 4.0 |
| [Ben 10: Cosmic Destruction HD](https://gamebanana.com/mods/734443) | SHANTHU2007K | PSP | Ben 10 Ultimate Alien: Cosmic Destruction (Europe) | Free, no selling, no re-uploading |
| [SmackDown! vs. Raw 2006 HD](https://gamebanana.com/mods/739002) | SHANTHU2007K | PSP | WWE SmackDown! vs. Raw 2006 (USA) | Free, no selling, no re-uploading |
| [ACNL 4K TrueShade](https://gamebanana.com/mods/494239) | ThisStombi | 3DS | Animal Crossing: New Leaf (USA, Europe) | CC BY-ND 4.0 |
| [Kirby Triple Deluxe in HD](https://gamebanana.com/mods/626409) | ShadowThenHedHog | 3DS | Kirby: Triple Deluxe | CC BY-NC-ND 4.0 |
| [Paper Jam 4x](https://gamebanana.com/mods/679668) | zillaHD | 3DS | Mario & Luigi: Paper Jam | CC BY-NC-ND 4.0 |
| [PLvPW HD](https://gamebanana.com/mods/601858) | Eldritchdraaks | 3DS | Professor Layton vs. Phoenix Wright, menus only | CC BY-NC-ND 4.0 |
| [Shin Megami Tensei IV HD](https://gamebanana.com/mods/651730) | AspenVesper | 3DS | Shin Megami Tensei IV | CC BY-NC-ND 4.0 |
| [Radiant Historia HD](https://gamebanana.com/mods/373806) | Serbagz | 3DS | Radiant Historia: Perfect Chronology (USA) | CC BY-NC-ND 4.0 |
| [Etrian Odyssey Nexus HD Portraits](https://gamebanana.com/mods/40630) | rikimtasu | 3DS | Etrian Odyssey Nexus (USA, Europe), characters only | None stated |
| [Sonic Generations HD](https://gamebanana.com/mods/619599) | pancharubin | 3DS | Sonic Generations | CC BY-NC-ND 4.0 |
| [Yo-kai Watch 2 Upscaled HD](https://gamebanana.com/mods/420384) | UH06 | 3DS | Yo-kai Watch 2: Psychic Specters | CC BY-NC-ND 4.0 |
| [5X Redrawn UI](https://gamebanana.com/mods/578206) | blivveries | 3DS | Pokémon X and Y, menus only | CC BY-NC-ND 4.0 |
| [Dragon Quest VIII HD](https://gamebanana.com/mods/489556) | Magic Banana | 3DS | Dragon Quest VIII (USA, Europe), menus only | CC BY-NC-ND 4.0 |
| [SoniPro HD](https://gamebanana.com/mods/712346) | CyberTokyo | 3DS | SoniPro (Japan), first version | CC BY-NC-ND 4.0 |
| [Attack on Titan HD](https://github.com/YanSGod/AoT-3DS-HD-Textures) | YanSGod | 3DS | Attack on Titan: The Last Wings of Mankind (Japan) | None stated |
| [Attack on Titan CHAIN HD](https://github.com/YanSGod/AoT-3DS-HD-Textures) | YanSGod | 3DS | Attack on Titan: The Last Wings of Mankind CHAIN (Japan) | None stated |
| [Attack on Titan 2 HD](https://github.com/YanSGod/AoT-3DS-HD-Textures) | YanSGod | 3DS | Attack on Titan 2: Future Coordinates (Japan) | None stated |

- **None of these packs are ours, and we don't host any.** They come straight from the maker's own page, in the newest version there. All credit goes to them and the people they thank on their pages. Their terms are for you too: don't pass the packs on, and never sell them.
- Made one of these and don't want it listed? [Open an issue](https://github.com/rmach89/Omakasera/issues) and it comes out.
- A pack for another region of the same game may not fit, so the table says which one it was made for, when the maker does.
- They're 30 MB to 3.5 GB to download, and up to 3.5 GB on the drive. While it works, a pack needs several times its download in free space. The biggest want about 8 GB of memory, and the first start with a pack can take minutes.

Batocera 42 and 43 have an option for N64 packs that never reaches GLideN64. Omakasera sets it there as well.

![Texture packs](images/textures.png)

### Updates and DLC

| | The usual way | With Omakasera |
|---|---|---|
| **Wii U** | Open Cemu's own window and install each one by finding its `meta.xml` | Copy the folders over once |
| **3DS** | Open Azahar from the F1 menu and install each `.cia` with a mouse | Copy the files over, press **Install** |

```
updates_dlc/wiiu-content/updates     updates_dlc/3ds-content/updates
updates_dlc/wiiu-content/dlc         updates_dlc/3ds-content/dlc
```

It's the same layout the [Switch add-on](https://github.com/rmach89/switch_bua) uses. Cemu uses Wii U ones right where they are, so nothing takes up space twice. Ones that are sitting among your games are moved here for you.

3DS ones are put in by Azahar's own installer, which keeps its copy in `saves/3ds`. The `.cia` files stay in `updates_dlc` until you delete them, which is fine once they're installed. They have to be decrypted.

![Updates and DLC](images/wiiu.png)

**PS3, PS4, PS Vita and PSP**

| System | What to copy | What puts it in |
|---|---|---|
| PS3 | `.pkg`, with its `.rap` or `.edat` next to it when it has one | RPCS3 itself. For a downloaded game in one `.squashfs`, Batocera's own package tool |
| PS4 | `.pkg` | Batocera's own package tool. An update for a game in a folder goes next to it, and DLC to `roms/ps4/DLC` |
| PS Vita | `.zip` or `.vpk` | Vita3K itself |
| PSP | The folder named after the game's ID, like `ULUS10000`, or a zip of it | Omakasera copies it to `saves/psp/PSP/GAME` |

- Put them in `ps3-content`, `ps4-content`, `psvita-content` or `psp-content`, in `updates` or `dlc`, then press **Install**. It shows which game each one is for, and leaves out what isn't for a game you have.
- **PS3 and PS4 need Batocera 44 or newer.** On older ones, RPCS3 only installs in its own window: press F1, open rpcs3-config, then **File**, **Install Packages**.
- An update can become part of a PS3 or PS4 game's own file. Undo can't take that out, so keep the update and your original.
- Vita games installed in Vita3K need a `.psvita` file to show up in the list. **PC games & ports** makes it.
- Xbox 360 and Switch have managers of their own.

**PS3 and PS Vita firmware.** You supply Sony's files (`PS3UPDAT.PUP`, and `PSVUPDAT.PUP` and `PSP2UPDAT.PUP`), in the `bios` folder or with the updates. It finds them, whatever their name, and has the emulator install them. On Batocera 42 and 43, the PS3 one is put in place, and installed when you start a PS3 game. Batocera 44 can also download it by itself.

The PS3 part was tested with Batocera's own tool and a made-up package, the rest with stand-ins. Nobody has tried it with real updates yet.

### GBA games in DS games

The first Nintendo DS had a second slot for GBA games, and some DS games use it: Pokémon Diamond, Pearl, Platinum, HeartGold and SoulSilver bring Pokémon over from your GBA games, and Mega Man ZX or Advance Wars: Dual Strike have extras. melonDS can do this, but Batocera gives no way to put the GBA game in.

Choose the DS game, then the GBA game. After that, start the DS game from the menu as usual.

![GBA games in DS games](images/slot2.png)

- melonDS needs `bios7.bin`, `bios9.bin` and `firmware.bin` from your own DS in the `bios` folder.
- The DS game is set to melonDS, and its normal save comes along. Save states don't.
- Your GBA save is only read. Pokémon you bring over also stay in the GBA game.
- Both games usually have to be from the same region.

Tested with the real melonDS 1.1, the version in Batocera 43 and 44, and a small test program that reads the cartridge and its save. Nobody has tried it with a commercial game yet.

### Your own cartridges and discs

**Only for backups of games you physically own.**

| | The usual way | With Omakasera |
|---|---|---|
| **Cartridges** | Read them on a PC, sort the files, rename them, copy them over, find where the save goes | Plug the reader in, press **Copy it** |
| **Discs** | Find a dumping program and its settings for your drive, convert, rename, copy | Put the disc in, press **Copy it** |

![Your own games](images/hacks.png)

Each game goes to its own system's folder: a PS1 disc to `roms/psx`, a Game Boy cartridge to `roms/gb`, and so on. Saves go to Batocera's `/userdata/saves`. Everything for this comes with Omakasera, so it works offline.

**Cartridge readers**

| Reader | What it needs |
|---|---|
| OSCR (Open Source Cartridge Reader) | Its SD card. Read the cartridges on the OSCR first; Omakasera sorts them for more than 25 systems, also all at once |
| Joey Jr, Retrode2 | Only plugging in |
| GBxCart RW | Only plugging in. [FlashGBX](https://github.com/Lesserkuma/FlashGBX) by Lesserkuma reads it, and comes with Omakasera |

- Cartridges are only read, never written to.
- Saves come along for GB, GBC, GBA, NES and SNES. If you already have a save for the game, yours stays unless you choose the cartridge's.
- For GB, GBC, GBA and most SNES games it checks the game's own checksum, so you know when the contacts need cleaning.

**Discs, with a CD or DVD drive**

- PS1, PS2, Saturn, Mega CD, PC Engine CD, Neo Geo CD, 3DO, PC-FX, CD-i, Amiga CD32 and CDTV, FM Towns. It recognizes most of them by itself.
- CDs are read by [redumper](https://github.com/superg/redumper) by superg, which comes with Omakasera. That needs a 64-bit PC or ARM board, and 3 GB of free space while it works. CDs become one `.chd` file, and PS2 DVDs an `.iso`.
- European PS1 games with LibCrypt get the `.sbi` file their emulator needs, read from your disc. The drive has to be able to read subchannels.
- Nothing is decrypted. Dreamcast, GameCube, Wii, Wii U, Xbox and PS3 discs are turned down: they're encrypted, or a PC drive can't read them.
- Any ordinary drive will do, and Omakasera never changes a drive's firmware. Some drives can't read CDs this way. redumper has a [list of good ones](https://github.com/superg/redumper#drive-support).

Tested with made-up cartridges and discs, and with the real redumper, chdman and FlashGBX programs. Nobody has tried it with a real reader or drive yet, so a report from the app (under **Help**) helps, also when it works.

### Play a PS1 or PS2 disc without copying it

Put a tick at **Play PS1 discs from the drive** or **Play PS2 discs from the drive**, under **Your own games**. A game called **Play current disc** then appears in your PS1 or PS2 list. It plays whatever disc is in the drive, and nothing is copied.

- PS1 discs run in DuckStation and PS2 discs in PCSX2, with their usual saves and the same BIOS files as your other games.
- RetroAchievements need nothing extra: Batocera passes your login to DuckStation and PCSX2. That goes for discs you copied as well. Not tested with a real account yet.
- PS2 needs a 64-bit PC. Batocera's older DuckStation, on machines without OpenGL ES 3, can't use a drive, so the tick isn't there.
- With no disc, or the wrong kind, it goes back to the menu and says so.
- While such a game runs, a small helper stands in for the emulator to give it the drive. It's gone when the game ends.

Tested with stand-ins for the emulators, and by reading their source. Nobody has tried it with a real drive yet.

### Hacks, translations and saves

| | The usual way | With Omakasera |
|---|---|---|
| **Fan translations and ROM hacks** | Find a patching tool for a PC, work out which version of the game it needs, patch, copy back | Copy the patch over, choose the game, press **Make it** |
| **Saves from another device** | Rename each one just right, and find the folder and ending the emulator wants | Copy them over, press **Use it** |

```
updates_dlc/patches
updates_dlc/saves
```

- **Patches:** `.ips`, `.ebp`, `.bps`, `.ups`, `.xdelta` and `.ppf`, also zipped. The patched game is a new one next to yours, which isn't changed. For `.bps` and `.ups`, the right cartridge game is found by itself.
- PS1 and other CD games can be `.chd` or `.cue`. For PS2, PSP, GameCube and Wii, the game has to be an `.iso`.
- `updates_dlc/saves` is only where you drop saves off. The app puts them in Batocera's own `/userdata/saves`, in the right system's folder and with the name the emulator expects.
- **Saves:** `.sav` and `.srm` for GB, GBC, GBA, NES, SNES and DS, and PS1 memory cards. A save that's already there is put aside, and Undo brings it back. Save states don't work in another emulator.

### Saves in another emulator

You changed a game's emulator and your progress is gone? It's still where the old one kept it. **Your own games** then shows **Saves in another emulator**, with the games that have a save where the emulator they start in now doesn't look.

| System | Between |
|---|---|
| PS1 | RetroArch and DuckStation |
| N64 | RetroArch and Mupen64Plus. Controller Pak saves aren't copied, TPak2Game is for those |
| DS | melonDS, melonDS DS and DeSmuME |
| GameCube, Wii | Dolphin and RetroArch's Dolphin |
| ScummVM | The folder from before Batocera 42 and the one it uses now |

- You see both saves with their dates, and where the copy goes. You choose, also when only one is newer.
- It copies. The save it came from stays, the one it replaces is put aside, and Undo brings that back. If you've played on since, Undo leaves your progress alone.
- For DuckStation, save once in the game there first, so that it makes a memory card for it. A card that other games are on too is never replaced.
- Save states stay behind: they only work in the emulator that made them.

Tested on a real Batocera with made-up saves, and by reading the emulators' source. No real emulator has loaded a copied save there yet.

### The same game twice

| The usual way | With Omakasera |
|---|---|
| Open the options of every extra copy, one at a time, and turn on **Hidden** | **Your own games**, then **The same game twice**, then **Hide** |

For when you have the USA and the Japan version of a game, or an older and a newer one. One stays in your list. It's only there when you have such games.

- **Nothing is deleted, moved or renamed.** It's Batocera's own hidden mark. Undo takes it away again, and **Show hidden files** in Batocera's menu shows them for a while.
- It keeps the country that goes with Batocera's language, and of that one the newest version. You can choose USA, Europe or Japan first, or pick another version for a game.
- Favorites are never hidden, and the version you played stays. So does every disc of the version it keeps.
- Hacks, translations, betas and other special versions count as games of their own. When it can't tell which is better, both stay.
- No tick means it isn't sure: a name without a country, another folder, another title in another country, or more than one that you played.
- It goes by the file names, such as `Game (USA).sfc`. Arcade games are left out. Batocera 45 can group those itself.

Tested with made-up games, and with the real game menu of Batocera 42 and 44 on a PC. Nobody has tried it on a real Batocera with a real collection yet.

### Why won't this game start?

Under **Help**. It checks one game for missing or damaged files, unfinished copies, disc tracks with the wrong name, file types Batocera doesn't take, an emulator that's gone, a full drive, and missing BIOS files. Arcade and laserdisc games are compared with what their emulator needs.

- **The last game you started** is offered first, and it says when that one crashed, or what Batocera gave as the reason it didn't start.
- **BIOS files:** it asks Batocera's own checker, and only shows what the emulator this game starts in uses. DuckStation, PCSX2 and xemu don't start at all without theirs, so it says that plainly. Is the right file there under another name? Then it can add a copy with the name the emulator wants. It never comes with BIOS files or downloads them.

To know how the last game went when you open Omakasera from Ports, it keeps a copy of that game's log. **Send to the developer** uses the same one.

On a real PC with Batocera 44 it gave the right answer for an arcade game that doesn't start and for a game that was made to crash, and no false alarm for one that was closed normally. Emulators outside RetroArch, a controller, and adding a copy of a BIOS file have only passed automatic tests.

The list shows the files Batocera accepts for each system, and discs, ROMs and archives of another kind, so you can find out why those don't show up.

### PC games and ports

| The usual way | With Omakasera |
|---|---|
| Look up each system's rules, make a blank or one-line launch file, rename folders, turn uppercase files into lowercase, move files | Copy the game's folder into its system's folder in `roms`, press Set up |

![PC games and ports](images/ports.png)

It recognizes games that were copied in but can't be started yet:

- **DOS and Windows** folders. When a folder has several programs, you pick the one that starts the game, with the likeliest on top.
- **ScummVM**: it asks ScummVM itself which game it is.
- **Shooters**: Quake 1, 2 and 3 with their mission packs, Doom 3, Half-Life and its expansions, Medal of Honor, Enemy Territory, Dark Forces, Jedi Knight, Blake Stone, Rise of the Triad, and Build engine games such as Duke Nukem 3D, Blood and Shadow Warrior.
- **Others**: Fallout 1 and 2, Descent, Commander Keen, Jazz Jackrabbit 1 and 2, Theme Hospital, Catacomb, The Ur-Quan Masters, Sonic Mania, Sonic 3 A.I.R., Sonic 1, 2 and CD, EasyRPG and SMBX games.
- **Laserdisc** games such as Dragon's Lair and Space Ace: the folder, the frame file and the `.zip` get the names and places the emulator wants.
- **PS3** folders and PSN games you installed in RPCS3, **PS4** folders, and **Lindbergh** games.

You need your own copy of each game. Return to Castle Wolfenstein is only done on Batocera 42, and Tomb Raider and Namco 246/256 not at all.

**Windows games: parts and saves.** Choose a game, and it shows which parts of Windows the game's programs use, like Visual C++ or DirectX 9. If the game doesn't start, add one, and Batocera's own `winetricks` command downloads it for that game only. It also finds the folder the game saves in, and keeps those saves in `/userdata/saves/windows`, so they aren't tied to one version of Wine. The game has to be started once first.

**Batocera's right-click menu.** From Batocera 44, its file manager can turn PS3 and PS4 `.pkg` files into games. Omakasera runs that same tool for you, and can keep the packages, which the menu always deletes. Its DOS and Windows actions need a mouse, so Omakasera makes the same launch file itself.

### Controllers

| The usual way | With Omakasera |
|---|---|
| Map every button by hand, find out N64 C buttons can't be mapped, and get stuck in games because the pad has no hotkey | Plug it in, choose it, answer a question or two |

![Controllers](images/controllers.png)

**Original controllers on [raphnet](https://www.raphnet-tech.com) USB adapters.** Batocera has no profile for any of them. This adds one for the adapters for N64, GameCube, SNES, NES, Saturn, Dreamcast, PlayStation, Wii Classic, 3DO, Jaguar and Vectrex controllers. N64 pads can use Batocera's own N64 layout, with the C buttons and Z where they belong. GameCube pads get A, B, X and Y as printed on them. If you set one up with version 2.7.2 or older, those were mixed up: open **Controllers** and choose it again. For pads without Select, you pick which button is the hotkey.

**Steam Controllers**

| | Batocera 42 | 43 | 44 and newer |
|---|---|---|---|
| **2015** (cable or receiver) | Fixes the wrong numbers in Batocera's profile | The same | The same |
| **2026** (cable, puck or Bluetooth) | With a helper *(experimental)* | With a helper *(experimental)* | Works by itself. Adds a profile for the cable, and L1 over Bluetooth |

Batocera 42 and 43 have no driver for the 2026 one. The helper is a small program that turns it into a gamepad. It only runs when you turn it on, and stops being used once Linux has the driver.

**Nintendo's GameCube controller for the Switch 2, wireless** *(experimental)*. Batocera can't use it wirelessly, and pairing it in Batocera's own Bluetooth menu fails. Choose **Pair a Switch 2 GameCube controller**, then hold its Sync button. That sets up its buttons too, with A, B, X, Y, Z and the analog triggers where GameCube games expect them. The Home button is the hotkey, and C is Select.

- After that, press a button on it to connect. It disconnects after 15 minutes without a touch.
- One works at a time, and there's no rumble.
- If another app comes with the same helper, they share the controller: only one helper runs it, and the other takes over when that one is removed.
- You may have to pair it with your Switch 2 again to use it there.
- A small helper runs in the background while one is paired, and looks for the controller for one second in every three. If other Bluetooth controllers stutter, undo the pairing to turn it off.
- With a cable it needs Linux 7.4, which the Batocera in development has. This helper doesn't do the cable.

It was tested in a virtual machine with a pretend controller, not with a real one.

Nobody has tried these on real hardware yet. Some raphnet adapters' buttons are only known from Windows, and the app says so when it sets one up.

### Splash videos

| The usual way | With Omakasera |
|---|---|
| Find a video, look at it on a PC, and copy it to the `splash` folder | Choose **Splash videos**, watch one, press **Use it** |

The video Batocera plays when it starts. There are about 150 to choose from, many of them made by Snakervill, and the list shows who made each one when that's known. **Watch** plays it on the whole screen, straight from the internet. On slow internet it can pause now and then. What came in is deleted again when you close the app, unless you press **Use it**. None come with the app.

- They go to `/userdata/splash`. Videos you copied there yourself show up too. The first screen only lists the ones you have. **Get more splash videos** lists all of them, with the ones you don't have first.
- **Download all** gets every video you don't have yet, over 2 GB when you have none. It shows how much before it starts. Back stops it and keeps the ones that are in, and choosing it again goes on with the rest. One Undo takes out what it added.
- With several in there, Batocera picks a random one each time. To always see the same one, take the others out.
- Batocera's menu opens when the video ends, or after 90 seconds, so a long one makes starting slower. Omakasera says how long each one is after you watched it.
- Batocera doesn't look through links here, so the videos have to be on the main drive.
- Some small boards only show a picture at the start. The choice isn't there on those.

Tried on a real PC with Batocera 44: watching straight from the internet, closing, adding, taking out, Undo, and a video with sound at the start. Not tried: **Download all**, Batocera 42 and 43, other kinds of computers, and a slow or lost connection.

![Splash videos](images/splash.png)

### Hotkey + Start closes everything

| The usual way | With Omakasera |
|---|---|
| When a game or app ignores Hotkey + Start, pull the plug or stop it over SSH | Press Hotkey + Start again |

Choose **Hotkey + Start** on the home screen, then **Make everything close**. It's only there while there's something to fix.

- **The first press** does what it always did. On Batocera 41 it now also closes apps in Ports that have no button file, which nothing did there.
- **The second press**, 3 seconds later or more, makes the game or app close. It gets 10 seconds to save and stop by itself. What you didn't save in the game is lost.
- It works for every system, and for apps in Ports that bring buttons of their own, such as Lutris. Damaged button files, which can keep a game from starting, are put aside.
- On Batocera 41, fixes you already have, such as a `.keys` file or a script for Windows games, aren't changed and go on working.
- An app that puts its own button file back when it's updated shows up here again.
- It needs a controller with a hotkey, and Batocera 41 or newer.

It adds one entry to `system/configs/evmapy/any.keys`, Batocera's own file for buttons in all games, and changes Hotkey + Start in the `.keys` files that have their own. Undo and uninstalling put them back.

**Not tried on a real machine yet**, neither Batocera 41 nor a newer one. On 41, a script of your own that closes games that hang can act on the same game. That does no harm: whichever comes first closes it.

### Undo

Every change is written down before it's made. Undo puts them back one at a time, newest first. Deleting a texture pack is the exception, and it asks first.

## Games on other drives

Keep your games, updates, DLC and texture packs wherever you like and link them into Batocera's folders, or don't: it works the same. You can link a whole folder, like `updates_dlc/wiiu-content/dlc` or `roms/ps4/DLC`, or one game or file at a time.

- What's on another drive stays there. When something belongs in another folder, Omakasera puts a link there instead of filling your main drive. Arcade games are moved to a folder on their own drive, which it links for you.
- An update that becomes part of a linked PS3 or PS4 game goes on the game's own drive, and the link stays.
- What Undo may need is put aside on the drive it was on, in `.omakasera-kept`.
- **Save drive space** leaves out disc games that are links themselves, because it deletes the original. In a linked folder it works as usual.
- Batocera's own package tool and the emulators do the installing, so what they need while they work can still be on the main drive.

## What it touches

- It adds playlists beside your games, and copies (never moves) saves to the new name.
- In `batocera.conf`, only the texture options and the settings of games you set up here.
- For a Windows game, the parts you add to its own Windows, and one line in its `autorun.cmd` for its saves.
- While a DS game with a GBA cartridge runs, `/usr/bin/melonDS` is a small helper, and melonDS is put back afterwards. A symlink in `system/scripts` does that, and it's only there while a game has a cartridge.
- While a PS1 or PS2 game runs from a disc, the same goes for DuckStation or PCSX2. The tick adds one file and one name to that system's list.
- Disc games you shrink or make ready: the new file takes the place of the old one.
- In the N64 emulator's settings, whether HD textures are on.
- In Batocera's game lists, the hidden mark of the versions you hide.
- For Hotkey + Start, `system/configs/evmapy/any.keys`, and the `.keys` files that have a Hotkey + Start of their own.
- Patched copies of games, games you copy from your cartridges and discs, and saves you bring over or copy from one emulator to another.
- Arcade games that Fix renames or moves to the folder they belong in. For games on another drive, that's a new folder there, such as `fbneo`, with a link to it in `roms`. Undo takes both away once they're empty.
- Launch files, and folders and files that were moved or renamed for a PC game or port.
- In Cemu's settings, one extra game folder.
- In EmulationStation's own list of controllers, the profile of a controller you set up here.
- In `system/configs/switch2-gamecube`, which wireless GameCube controllers you paired.
- In `splash`, the videos you choose or take out.
- One entry in Ports and one under F1. Batocera rebuilds that part of the system at every boot, so a small service puts the F1 entry's symlink back and exits. Nothing keeps running except a controller helper you turned on, and no overlay is saved.

It has no games, BIOS files or keys, and doesn't download any. It only goes online for its own updates, to get a texture pack you choose from its maker's page, to list and download splash videos when you open them, to have Batocera's `winetricks` get a part for a Windows game, and to send a report when you press Send. You see all of it first, and names, logins and addresses are hidden. Batocera's own package tool also looks up game names online when you use it.

## Uninstall

```
curl -L https://github.com/rmach89/Omakasera/raw/refs/heads/main/install.sh | bash -s -- --uninstall
```

What it set up keeps working. The undo history is kept unless you add `--all` at the end.

## For developers

`python3 -m pytest tests` runs the tests (they need `pygame` and `pycdlib`; `chdman` and `7z` for two of them). `OMK_ARCADE=` a folder with FBNeo's `arcade.dat` and `mame2003-plus.xml` checks arcade games against the real lists and a real MAME. `BATOCERA_SOURCE=` a copy of batocera.linux checks controllers against Batocera's own list, and `OMK_WORKER=` the relay's `worker.js` checks reports. Raising the number in `app/version.txt` on `main` makes a release.

Unofficial, and not affiliated with the Batocera team. GPL-2.0-or-later; the fonts have [their own license](app/font-licenses.txt), and so do [the programs by others that come with it](app/helpers-licenses.txt), FlashGBX and redumper (GPL-3.0).

**With thanks to** Lesserkuma for FlashGBX, superg for redumper, the [SDL controller database](https://github.com/mdqinc/SDL_GameControllerDB) (zlib license) for most adapters' buttons, raphnet's published firmware for the N64 and GameCube ones, Linux's `hid-steam` driver and SDL for how the 2026 Steam Controller talks, and Linux's `hid-nintendo` driver, [ndeadly's research](https://github.com/ndeadly/switch2_controller_research) and [switch2-controllers-linux](https://github.com/trevlars/switch2-controllers-linux) (MIT license) for how the Switch 2 one does. Not affiliated with raphnet technologies, Valve or Nintendo. Please don't send questions about this app to raphnet.
