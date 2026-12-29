#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Omakasera's service. Batocera rebuilds /usr at every boot, so this puts the F1 entry's symlink back, then exits.
# With a GBA cartridge in a DS game, or playing from a disc switched on, it also puts back the symlink that lets Batocera
# call hook.sh around games.
# No overlay is saved, and nothing keeps running, with one exception the player turns on: the helper for the 2026 Steam
# Controller, on Batocera versions whose Linux has no driver for it.
APP=/userdata/system/add-ons/omakasera
MENU=/usr/share/applications/omakasera.desktop
HOOK=/userdata/system/scripts/omakasera
PIDFILE=/var/run/omakasera-steam.pid

stop_helper() {
    [ -f "$PIDFILE" ] && start-stop-daemon -K -q -p "$PIDFILE" 2>/dev/null
    rm -f "$PIDFILE"
}

case "$1" in
    start)
        mkdir -p "${MENU%/*}" && ln -sfn "$APP/omakasera.desktop" "$MENU"
        if [ -f "$APP/slot2.json" ] || ls /userdata/roms/ps[x2]/"Play current disc.iso" >/dev/null 2>&1; then
            python3 "$APP/playdisc.py" connect
        fi
        stop_helper
        if [ -f "$APP/steam-helper" ]; then
            modprobe uinput 2>/dev/null
            start-stop-daemon -S -b -q -m -p "$PIDFILE" --exec "$(command -v python3)" -- "$APP/steamhelper.py"
        fi
        ;;
    stop)
        stop_helper
        rm -f "$MENU" "$HOOK"
        ;;
    status) [ -L "$MENU" ] && echo "started" || echo "stopped" ;;
    *) echo "Usage: $0 {start|stop|status}" ;;
esac
