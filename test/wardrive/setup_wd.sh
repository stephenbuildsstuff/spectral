#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"   # the checkout this script is in
# Cloud page-test setup for the survey (WardriveMap): a presence-listener stub with a made-up street, a gpspipe
# stub for a kit that is walking, and then the base radio setup. DIGI_WD_NOFIX=1 for the no-fix case.
# Undo with test/wardrive/teardown_wd.sh.
set -e
install -m 644 $REPO/share/wardrive.py /usr/local/share/digi-radio/wardrive.py
install -m 755 $REPO/test/wardrive/stubs/digi-presence-listen-wd /usr/local/sbin/digi-presence-listen
install -m 755 $REPO/test/wardrive/stubs/gpspipe /usr/local/bin/gpspipe
pkill -f 'digi-presence-listen' 2>/dev/null || true
rm -rf /home/kali/Recordings/Wardrive
bash $REPO/test/rx/setup.sh
