#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Batocera calls this before and after every game: event system emulator core rom
[ "$2" = nds ] && python3 /userdata/system/add-ons/omakasera/slot2.py hook "$@"
exit 0
