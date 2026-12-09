#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"   # the checkout this script is in
# Puts the made-up kit's usual presence-listener stub (v2) back after the Flock page test.
pkill -f 'flockwatch.py run' 2>/dev/null || true
pkill -f 'digi-presence-listen' 2>/dev/null || true
install -m 755 $REPO/test/motion/stubs/digi-presence-listen-v2 /usr/local/sbin/digi-presence-listen
if [ -e /sys/class/net/wlan0mon ]; then ip link del wlan0mon; fi
echo "presence listener stub: v2 again"
