#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Opens the Omakasera window.
if [ -z "$DISPLAY" ] && [ -z "$WAYLAND_DISPLAY" ] && command -v getLocalXDisplay >/dev/null; then
    DISPLAY=$(getLocalXDisplay)
    export DISPLAY
fi
APP=/userdata/system/add-ons/omakasera
LOG=/userdata/system/logs/omakasera.log
mkdir -p "${LOG%/*}"
cd "$APP" && exec python3 "$APP/app.py" 2>>"$LOG"
