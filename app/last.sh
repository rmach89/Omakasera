#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# The menu calls this after each game. It only keeps the log of the last one, so opening Omakasera from Ports, which counts as
# a game too, doesn't take away the log that "Why won't this game start?" needs.
LOGS=${OMK_LOGS:-/userdata/system/logs}
KEPT=${OMK_KEPT:-/userdata/system/add-ons/omakasera/last-game}
grep -qs "/ports/Omakasera\.sh" "$LOGS/es_launch_stdout.log" && exit 0
mkdir -p "$KEPT" || exit 0
for f in es_launch_stdout.log es_launch_stderr.log batocera-launch.log; do
    rm -f "$KEPT/$f"
    [ -f "$LOGS/$f" ] && tail -c 2000000 "$LOGS/$f" > "$KEPT/$f" && touch -r "$LOGS/$f" "$KEPT/$f"
done
exit 0
