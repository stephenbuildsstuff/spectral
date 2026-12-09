#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"   # the checkout this script is in
# Cloud page-test setup for the Wi-Fi Audit (transmit) rows (ungated): installs the root wrapper + stub transmit tools,
# then runs the base radio setup (which installs the patched radio_hub/index + wifiaudit.py, the monitor-stub veth, and
# starts the page server). No keypair/scope: the tools are ungated for hand-use.
set -e
install -m 755 $REPO/bin/digi-wifi-audit /usr/local/sbin/digi-wifi-audit
for t in aireplay-ng airodump-ng wifite mdk4; do install -m 755 $REPO/test/wifiaudit/stubs/$t /usr/local/bin/$t; done
mkdir -p /home/kali/.local/state/digi-radio /run/digi-wifi-audit
rm -f /run/digi-wifi-audit/state.json
rm -f /etc/digitalis/wifi-authorize.pub /etc/digitalis/wifi-lab-allow /home/kali/.config/digi-radio/wifi-scope.json
chown -R kali:kali /home/kali/.local 2>/dev/null || true
chown kali:kali /run/digi-wifi-audit 2>/dev/null || true
bash $REPO/test/rx/setup.sh
