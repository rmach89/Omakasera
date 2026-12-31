#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Omakasera's service. Batocera rebuilds /usr at every boot, so this puts the F1 entry's symlink back, then exits.
# With a GBA cartridge in a DS game, or playing from a disc switched on, it also puts back the symlink that lets Batocera
# call hook.sh around games. Another symlink has the menu call last.sh after each game, which keeps the log of that game.
# No overlay is saved, and nothing keeps running, with two exceptions the player turns on: the helper for the 2026 Steam
# Controller, on Batocera versions whose Linux has no driver for it, and the one for a wireless Switch 2 GameCube controller.
APP=/userdata/system/add-ons/omakasera
MENU=/usr/share/applications/omakasera.desktop
HOOK=/userdata/system/scripts/omakasera
LAST=/var/run/emulationstation/scripts/game-end/omakasera.sh

stop_helper() {    # name
    local pid="/var/run/omakasera-$1.pid"
    [ -f "$pid" ] && start-stop-daemon -K -q -p "$pid" 2>/dev/null
    rm -f "$pid"
}

start_helper() {    # name, the file that says it's on, program and its options
    local name="$1" on="$2" program="$3"
    shift 3
    stop_helper "$name"
    [ -f "$on" ] || return 0
    modprobe uinput 2>/dev/null
    start-stop-daemon -S -b -q -m -p "/var/run/omakasera-$name.pid" --exec "$(command -v python3)" -- "$APP/$program" "$@"
}

case "$1" in
    start)
        mkdir -p "${MENU%/*}" && ln -sfn "$APP/omakasera.desktop" "$MENU"
        mkdir -p "${LAST%/*}" && ln -sfn "$APP/last.sh" "$LAST"
        if [ -f "$APP/slot2.json" ] || ls /userdata/roms/ps[x2]/"Play current disc.iso" >/dev/null 2>&1; then
            python3 "$APP/playdisc.py" connect
        fi
        start_helper steam "$APP/steam-helper" steamhelper.py
        start_helper switch2gc /userdata/system/configs/switch2-gamecube/omakasera.json switch2gc.py omakasera /userdata/system/logs/omakasera.log
        ;;
    stop)
        stop_helper steam
        stop_helper switch2gc
        rm -f "$MENU" "$HOOK" "$LAST"
        ;;
    status) [ -L "$MENU" ] && echo "started" || echo "stopped" ;;
    *) echo "Usage: $0 {start|stop|status}" ;;
esac
