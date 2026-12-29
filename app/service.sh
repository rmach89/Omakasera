#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Omakasera's service. Batocera rebuilds /usr at every boot, so this puts the F1 entry's symlink back, then exits.
# Nothing keeps running, and no overlay is saved.
APP=/userdata/system/add-ons/omakasera
MENU=/usr/share/applications/omakasera.desktop

case "$1" in
    start) mkdir -p "${MENU%/*}" && ln -sfn "$APP/omakasera.desktop" "$MENU" ;;
    stop) rm -f "$MENU" ;;
    status) [ -L "$MENU" ] && echo "started" || echo "stopped" ;;
    *) echo "Usage: $0 {start|stop|status}" ;;
esac
