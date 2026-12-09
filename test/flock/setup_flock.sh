#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"   # the checkout this script is in
# Cloud page-test setup for the radar's Flock option: the Flock files, the real digi-flock wrapper (its monitor mode
# comes from the stub digi-monitor: a veth named wlan0mon) and a presence-listener stub with Flock-like devices; then
# the base radio setup (installs radio_hub.py and index.html and starts the page server). Undo the stub listener with
# test/flock/teardown_flock.sh.
set -e
for f in flocksig.py flockwatch.py; do install -m 644 $REPO/share/$f /usr/local/share/digi-radio/$f; done
install -m 755 $REPO/bin/digi-flock /usr/local/sbin/digi-flock
install -m 755 $REPO/test/flock/stubs/digi-presence-listen-flock /usr/local/sbin/digi-presence-listen
if [ -e /sys/class/net/wlan0mon ]; then ip link del wlan0mon; fi
pkill -f 'flockwatch.py run' 2>/dev/null || true
pkill -f 'digi-presence-listen' 2>/dev/null || true
bash $REPO/test/rx/setup.sh
