<p align="center"><img src="images/icon.png" width="260" alt="Omakasera"></p>

# Omakasera

**Leave the hard parts of Batocera to it.** *Omakase* (お任せ) is Japanese for "I'll leave it to you".

Some things in Batocera take a wiki page, a text editor and a lot of renaming. Omakasera does them from the couch with a controller, shows you what it's about to do, and can undo it.

![The home screen](images/home.png)

> **New, and not confirmed on real machines yet.** It passes its automatic tests. Back up anything you can't lose, and please say how it went, also when it worked: in the app, open **Help**, then **Send to the developer**. No GitHub account needed.

## Install

On your Batocera machine, over SSH or in a terminal:

```
curl -L https://github.com/rmach89/Omakasera/raw/refs/heads/main/install.sh | bash
```

Then open **Omakasera** in **Ports**, or press **F1** and look under **Applications**. Hotkey + Start closes it.

**Updates:** when it opens, it checks for a newer version and offers **Update**, **Later** or **Skip this one**. Running the install line again updates it too. A copy installed by BUA or SBUA doesn't ask; their Updater does that.

**Batocera 42 and newer.** The settings it uses were checked against the source of Batocera 42, 43, 44 and the one in development, and a weekly check looks for changes in new ones.

## What it does

### Multi-disc games

| The usual way | With Omakasera |
|---|---|
| Write a `.m3u` text file for every game, with the right line endings, or every disc shows up as its own game | Press **Fix** |

PlayStation, Saturn, Mega CD, Dreamcast, PC-FX, GameCube and other systems whose emulators can swap discs. Your disc files aren't changed. The save you played last, the game's settings and its artwork come along to the new entry. It also repairs playlists with wrong line endings or names, and tells you when a disc is missing. PS2 is left out because PCSX2 can't open playlists.

Save **states** stay with the old entries, because they belong to one disc.

![Multi-disc games](images/discs.png)

### HD texture packs

| The usual way | With Omakasera |
|---|---|
| Find your game's ID, make a folder with that name in the emulator's own settings, unpack the pack just right, find the option that turns it on | Copy the zip over and press **Add it** |

Copy packs you downloaded, still zipped, to the matching folder on the network share:

```
updates_dlc/ps2-content/textures
updates_dlc/gamecube-content/textures
updates_dlc/wii-content/textures
```

Omakasera reads the ID from the pack and from your games. You can turn a pack off to compare, or delete it. Packs work with the standalone PCSX2 and Dolphin emulators, not the libretro ones. It doesn't download packs.

![Texture packs](images/textures.png)

### Wii U updates and DLC

| The usual way | With Omakasera |
|---|---|
| Open Cemu's own window and install each one by finding its `meta.xml` | Copy the folders over once |

```
updates_dlc/wiiu-content/updates
updates_dlc/wiiu-content/dlc
```

Cemu uses them right where they are, so nothing takes up space twice. It's the same layout the [Switch add-on](https://github.com/rmach89/switch_bua) uses. Ones that are sitting among your games are moved here for you. After copying new ones in, open this screen once so Cemu notices them.

![Wii U updates and DLC](images/wiiu.png)

### Controllers

| The usual way | With Omakasera |
|---|---|
| Map every button by hand, find out N64 C buttons can't be mapped, and get stuck in games because the pad has no hotkey | Plug it in, choose it, answer a question or two |

![Controllers](images/controllers.png)

**Original controllers on [raphnet](https://www.raphnet-tech.com) USB adapters.** Batocera has no profile for any of them. This adds one for the adapters for N64, GameCube, SNES, NES, Saturn, Dreamcast, PlayStation, Wii Classic, 3DO, Jaguar and Vectrex controllers. N64 pads can use Batocera's own N64 layout, with the C buttons and Z where they belong. For pads without Select, you pick which button is the hotkey.

**Steam Controllers**

| | Batocera 42 | 43 | 44 and newer |
|---|---|---|---|
| **2015** (cable or receiver) | Fixes the wrong numbers in Batocera's profile | The same | The same |
| **2026** (cable, puck or Bluetooth) | With a helper *(experimental)* | With a helper *(experimental)* | Works by itself. Adds a profile for the cable, and L1 over Bluetooth |

Batocera 42 and 43 have no driver for the 2026 one. The helper is a small program that turns it into a gamepad. It only runs when you turn it on, and stops being used once Linux has the driver.

Nobody has tried these on real hardware yet. Some raphnet adapters' buttons are only known from Windows, and the app says so when it sets one up.

### Undo

Every change is written down before it's made. Undo puts them back one at a time, newest first. Deleting a texture pack is the exception, and it asks first.

## What it touches

- It adds playlists beside your games, and copies (never moves) saves to the new name.
- In `batocera.conf`, only the texture options and a multi-disc game's own settings.
- In Cemu's settings, one extra game folder.
- In EmulationStation's own list of controllers, the profile of a controller you set up here.
- One entry in Ports and one under F1. Batocera rebuilds that part of the system at every boot, so a small service puts the F1 entry's symlink back and exits. Nothing keeps running, and no overlay is saved.

It has no games, BIOS files or keys, and doesn't download any. It only goes online for its own updates, and to send a report when you press Send. You see all of it first, and names, logins and addresses are hidden.

## Uninstall

```
curl -L https://github.com/rmach89/Omakasera/raw/refs/heads/main/install.sh | bash -s -- --uninstall
```

What it set up keeps working. The undo history is kept unless you add `--all` at the end.

## For developers

`python3 -m pytest tests` runs the tests (they need `pygame` and `pycdlib`; `chdman` and `7z` for two of them). `BATOCERA_SOURCE=` a copy of batocera.linux checks controllers against Batocera's own list, and `OMK_WORKER=` the relay's `worker.js` checks reports. Raising the number in `app/version.txt` on `main` makes a release.

Unofficial, and not affiliated with the Batocera team. GPL-2.0-or-later; the fonts have [their own license](app/font-licenses.txt).

**With thanks to** the [SDL controller database](https://github.com/mdqinc/SDL_GameControllerDB) (zlib license) for most adapters' buttons, raphnet's published firmware for the N64 and GameCube ones, and Linux's `hid-steam` driver and SDL for how the 2026 Steam Controller talks. Not affiliated with raphnet technologies or Valve. Please don't send questions about this app to raphnet.
