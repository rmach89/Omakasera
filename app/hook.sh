#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Batocera calls this before and after every game: event system emulator core rom
APP=/userdata/system/add-ons/omakasera
[ "$2" = nds ] && python3 "$APP/slot2.py" hook "$@"
case "$5" in */"Play current disc.iso") python3 "$APP/playdisc.py" hook "$@" ;; esac
exit 0
