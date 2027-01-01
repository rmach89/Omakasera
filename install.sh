#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Omakasera: leave the hard parts of Batocera to it. By rmach89, https://github.com/rmach89/Omakasera
#
# Install or update:
#   curl -L https://github.com/rmach89/Omakasera/raw/refs/heads/main/install.sh | bash
# Uninstall (add --all to delete its undo history too):
#   curl -L https://github.com/rmach89/Omakasera/raw/refs/heads/main/install.sh | bash -s -- --uninstall
#
# The same file works on its own and from BUA or SBUA, and follows their rules: everything stays in /userdata,
# nothing keeps running and no overlay is saved, running it again updates it and keeps the user's data, and it adds
# its own entries to Ports and F1 without touching anyone else's. Batocera rebuilds /usr at every boot, so a small
# service puts the F1 entry's symlink back and exits. From BUA or SBUA, updating is left to their Updater.

OWNER=rmach89
REPO=Omakasera
RELEASE="https://github.com/$OWNER/$REPO/releases/latest/download/omakasera.tar.gz"
VERSION_URL="https://github.com/$OWNER/$REPO/releases/latest/download/version.txt"
NEWEST="https://github.com/$OWNER/$REPO/archive/refs/heads/main.tar.gz"
SYSTEM=/userdata/system
APP=$SYSTEM/add-ons/omakasera
PORTS=/userdata/roms/ports
SERVICE=$SYSTEM/services/omakasera
ENTRY=$PORTS/Omakasera.sh
LOGO=$PORTS/images/omakasera-logo.png
LIST=$PORTS/gamelist.xml

fail() {
    echo "$1" >&2
    echo "Omakasera was not ${DOING:-installed}." >&2
    exit 1
}

need() {
    for tool in "$@"; do
        command -v "$tool" >/dev/null 2>&1 || fail "$tool is missing on this Batocera version."
    done
}

# BUA and SBUA run installers with their own dialog as a function, and with bua_register when their Updater is there
from_bua() { declare -F bua_register >/dev/null 2>&1 || declare -F dialog >/dev/null 2>&1; }

register() {   # tells their Updater which version this is
    declare -F bua_register >/dev/null 2>&1 || return 0
    bua_register "v$1" "github_release" "$OWNER" "$REPO" "custom" "" "" "" "v$1"
}

reload_games() { curl -s -m 10 http://127.0.0.1:1234/reloadgames >/dev/null 2>&1; }

list_edit() {   # edit the Ports game list through a temporary file
    xmlstarlet ed "$@" "$LIST" > "$LIST.omakasera" 2>/dev/null && [ -s "$LIST.omakasera" ] && mv "$LIST.omakasera" "$LIST"
    local ok=$?
    rm -f "$LIST.omakasera"
    return $ok
}

listed() { [ -f "$LIST" ] && xmlstarlet sel -t -v "/gameList/game[path='./Omakasera.sh']/path" "$LIST" 2>/dev/null | grep -q .; }

close_app() {   # it finishes a change it's in the middle of first
    [ -n "$OMAKASERA_UPDATING" ] && return 0    # the app itself is running this, and opens again after
    pkill -f "$APP/app.py" 2>/dev/null
    for _ in $(seq 600); do
        pgrep -f "$APP/app.py" >/dev/null || return 0
        sleep 1
    done
    fail "Omakasera is still busy. Try again when it's done."
}

install() {
    case "$(uname -m)" in
        x86_64|aarch64) ;;
        *) fail "Omakasera isn't available for $(uname -m)." ;;
    esac
    if [ -n "$BUA_REGISTRATION_ONLY" ]; then    # their Updater only asks for the latest version
        VERSION=$(curl -fsSL --retry 2 "$VERSION_URL" | tr -cd '0-9.')
        [ -n "$VERSION" ] || exit 1
        register "$VERSION"
        return
    fi
    need python3 tar curl xmlstarlet batocera-services
    python3 -c "import sys, pygame; sys.exit(sys.version_info < (3, 11))" >/dev/null 2>&1 || fail "This Batocera version is too old: Python 3.11 with pygame is needed."

    TMP=$(mktemp -d) || fail "There's no room for temporary files."
    trap 'rm -rf "$TMP"' EXIT
    HERE=$(cd "$(dirname "${BASH_SOURCE[0]:-/}")" 2>/dev/null && pwd)
    if [ -f "$HERE/app/core.py" ]; then
        FROM=$HERE/app                          # started from an unpacked release or a copy of the project
    else
        echo "Downloading Omakasera..."
        curl -fsSL --retry 2 -o "$TMP/omakasera.tar.gz" "$RELEASE" || curl -fsSL --retry 2 -o "$TMP/omakasera.tar.gz" "$NEWEST" \
            || fail "The download didn't work. Check the internet connection."
        mkdir "$TMP/new" && tar -xzf "$TMP/omakasera.tar.gz" -C "$TMP/new" || fail "The download is damaged. Try again."
        FROM=$(echo "$TMP"/new/*/app)
    fi
    for f in app.py core.py discs.py gameid.py textures.py update.py wiiu.py helping.py pads.py report.py steamhelper.py switch2gc.py starters.py slot2.py threeds.py patches.py saves.py moves.py versions.py carts.py drive.py playdisc.py packs.py sony.py images.py arcade.py laserdisc.py firmware.py winparts.py splash.py tools.py doctor.py hook.sh last.sh helpers-licenses.txt raphnet.txt run.sh service.sh omakasera.desktop Omakasera.sh.keys icon.png version.txt; do
        [ -s "$FROM/$f" ] || fail "$f is missing from the download."
    done
    python3 - "$FROM" <<'CHECK' || fail "The download is damaged. Try again."
import pathlib, sys
for path in pathlib.Path(sys.argv[1]).glob("*.py"):
    compile(path.read_bytes(), str(path), "exec")
CHECK
    VERSION=$(tr -cd '0-9.' < "$FROM/version.txt")

    close_app
    # Program files only: the undo history in the same folder is kept
    mkdir -p "$APP" "$PORTS/images" "$SYSTEM/logs" "$SYSTEM/services" || fail "The folders couldn't be made."
    for f in "$FROM"/*; do
        [ -f "$f" ] || continue
        n=${f##*/}
        cp "$f" "$APP/$n.new" && mv "$APP/$n.new" "$APP/$n" || fail "$n couldn't be written. Is the drive full?"
    done
    if from_bua; then echo bua; else echo github; fi > "$APP/installed-from"    # who updates it
    cp "$APP/service.sh" "$SERVICE" || fail "The service couldn't be written."
    rm -f "$APP/title.ttf" "$APP/title-font-license.txt"    # from version 1.1
    chmod a+x "$APP/run.sh" "$APP/hook.sh" "$APP/last.sh" "$SERVICE"
    batocera-services enable omakasera
    batocera-services start omakasera
    [ -L /usr/share/applications/omakasera.desktop ] || bash "$SERVICE" start
    python3 -c "import sys; sys.path.insert(0, '$APP'); import core; core.make_folders()" || fail "The folders for your files couldn't be made."

    printf '#!/bin/bash\n# Omakasera, https://github.com/%s/%s\nexec bash "%s/run.sh"\n' "$OWNER" "$REPO" "$APP" > "$TMP/entry" \
        && cp "$TMP/entry" "$ENTRY" && cp "$APP/Omakasera.sh.keys" "$ENTRY.keys" && cp "$APP/icon.png" "$LOGO" \
        || fail "The Ports entry couldn't be written."
    chmod a+x "$ENTRY"
    [ -s "$LIST" ] || printf '<?xml version="1.0"?>\n<gameList/>\n' > "$LIST"
    if ! listed; then
        list_edit -s /gameList -t elem -n game -v "" \
            -s '/gameList/game[last()]' -t elem -n path -v ./Omakasera.sh \
            -s '/gameList/game[last()]' -t elem -n name -v Omakasera \
            -s '/gameList/game[last()]' -t elem -n desc -v "Leave the hard parts to it: multi-disc games, HD texture packs, and Wii U updates and DLC." \
            -s '/gameList/game[last()]' -t elem -n image -v ./images/omakasera-logo.png \
            || echo "The Ports list couldn't be edited, so Omakasera shows there without its picture."
    fi
    reload_games

    register "$VERSION"
    echo "Omakasera $VERSION is installed. Open it from Ports, or press F1 and look under Applications."
}

uninstall() {
    DOING=removed
    need xmlstarlet
    close_app
    if [ -f "$SERVICE" ]; then
        batocera-services stop omakasera
        batocera-services disable omakasera
        rm -f "$SERVICE"
    fi
    rm -f /usr/share/applications/omakasera.desktop "$SYSTEM/scripts/omakasera" /var/run/emulationstation/scripts/game-end/omakasera.sh
    rm -f "$SYSTEM/configs/switch2-gamecube/omakasera.json"    # another app may have its own list in there
    rmdir "$SYSTEM/configs/switch2-gamecube" 2>/dev/null
    for f in /usr/bin/duckstation-qt /usr/bin/duckstation-nogui /usr/pcsx2/bin/pcsx2-qt; do    # only if a disc game was cut off
        [ -f "$f.batocera" ] && mv -f "$f.batocera" "$f"
    done
    rm -f "/userdata/roms/psx/Play current disc.iso" "/userdata/roms/ps2/Play current disc.iso"    # it can't work without the app
    [ -f /usr/bin/melonDS.batocera ] && mv -f /usr/bin/melonDS.batocera /usr/bin/melonDS    # only if a DS game was cut off
    [ -f "$LIST" ] && listed && list_edit -d "/gameList/game[path='./Omakasera.sh']"
    rm -f "$ENTRY" "$ENTRY.keys" "$LOGO" "$SYSTEM/logs/omakasera.log" "$SYSTEM/logs/omakasera.old"
    # program files only; the undo history may hold the user's older texture packs and playlists
    for f in "$APP"/*; do
        case "${f##*/}" in history|kept|packs.json|wiiu-seen.json|slot2-saves) ;; *) rm -rf "$f" ;; esac
    done
    rm -f "$APP/wiiu-seen.json"                 # settings.json only holds a skipped update, so it goes too
    [ -z "$(ls -A "$APP/history" "$APP/kept" 2>/dev/null | grep -v ':$' | grep .)" ] && rm -rf "$APP/history" "$APP/kept" "$APP/packs.json"
    if [ -d "$APP" ] && [ "$1" != --all ] && declare -F dialog >/dev/null 2>&1; then
        dialog --title Omakasera --yesno "Also delete Omakasera's undo history?\n\nWhat it set up keeps working either way." 9 60 && set -- --all
    fi
    [ "$1" = --all ] && rm -rf "${APP:?}"
    rmdir "$APP" 2>/dev/null
    # folders for the user's files: only the empty ones
    for d in ps2-content/textures gamecube-content/textures wii-content/textures wiiu-content/updates wiiu-content/dlc 3ds-content/updates 3ds-content/dlc ps3-content/updates ps3-content/dlc ps4-content/updates ps4-content/dlc psvita-content/updates psvita-content/dlc psp-content/updates psp-content/dlc; do
        rmdir -p --ignore-fail-on-non-empty "/userdata/updates_dlc/$d" 2>/dev/null
    done
    reload_games
    echo "Omakasera is removed. The games, texture packs and updates it set up keep working."
    [ -d "$APP" ] && echo "Its undo history was kept in $APP. Delete that folder if you don't need it."
    return 0
}

main() {
    [ -d "$SYSTEM" ] || fail "This isn't Batocera."
    case "$1" in
        --uninstall) uninstall "$2" ;;
        "") install ;;
        *) echo "Usage: install.sh [--uninstall [--all]]"; exit 1 ;;
    esac
}

main "$@"
