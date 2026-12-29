<p align="center"><img src="images/icon.png" width="260" alt="Omakasera"></p>

# Omakasera

**Leave the hard parts of Batocera to it.** *Omakase* (お任せ) is Japanese for "I'll leave it to you".

Some things in Batocera take a wiki page, a text editor and a lot of renaming. Omakasera does them from the couch with a controller, shows you what it's about to do, and can undo it.

![The home screen](images/home.png)

> **New:** version 1.0 passes its automatic tests, but hasn't been tried on many real Batocera machines yet. Back up anything you can't lose, and please [report what goes wrong](https://github.com/rmach89/Omakasera/issues).

## Install

On your Batocera machine, over SSH or in a terminal:

```
curl -L https://github.com/rmach89/Omakasera/raw/refs/heads/main/install.sh | bash
```

Then open **Omakasera** in **Ports**, or press **F1** and look under **Applications**. Hotkey + Start closes it.

**Updates:** when it opens, it checks for a newer version and offers **Update**, **Later** or **Skip this one**. Running the install line again updates it too. A copy installed by BUA or SBUA doesn't ask; their Updater does that.

It needs Batocera with Python 3.11 or newer and pygame. Batocera 44 is what it was written against.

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

### Undo

Every change is written down before it's made. Undo puts them back one at a time, newest first. Deleting a texture pack is the exception, and it asks first.

## What it touches

- It adds playlists beside your games, and copies (never moves) saves to the new name.
- In `batocera.conf`, only the texture options and a multi-disc game's own settings.
- In Cemu's settings, one extra game folder.
- One entry in Ports and one under F1. Batocera rebuilds that part of the system at every boot, so a small service puts the F1 entry's symlink back and exits. Nothing keeps running, and no overlay is saved.

It has no games, BIOS files or keys, and doesn't download any. The only thing it goes online for is its own updates.

## Uninstall

```
curl -L https://github.com/rmach89/Omakasera/raw/refs/heads/main/install.sh | bash -s -- --uninstall
```

What it set up keeps working. The undo history is kept unless you add `--all` at the end.

## For developers

`python3 -m pytest tests` runs the tests (they need `pygame` and `pycdlib`; `chdman` and `7z` for two of them). Raising the number in `app/version.txt` on `main` makes a release.

Unofficial, and not affiliated with the Batocera team. GPL-2.0-or-later; the title font has [its own license](app/title-font-license.txt).
