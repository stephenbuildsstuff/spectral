#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"   # the checkout this script is in
# Cloud page-test setup for the tracker screen: a presence-listener stub with trackers in every state, then
# the base radio setup. Undo with test/fmtag/teardown_tags.sh.
set -e
install -m 644 $REPO/share/fmtag.py /usr/local/share/digi-radio/fmtag.py
install -m 644 $REPO/share/tagwatch.py /usr/local/share/digi-radio/tagwatch.py
install -m 755 $REPO/test/fmtag/stubs/digi-presence-listen-tags /usr/local/sbin/digi-presence-listen
# the walking GPS from the survey tests: with a fix the watch can count PLACES, which is the strong half
# of "is it following me" and the half that cannot be tested sitting still
install -m 755 $REPO/test/wardrive/stubs/gpspipe /usr/local/bin/gpspipe
rm -f /tmp/digi-wd-nofix /home/kali/.local/state/digi-radio/tagwatch.json
rm -rf /home/kali/Recordings/Trackers
pkill -f 'digi-presence-listen' 2>/dev/null || true
bash $REPO/test/rx/setup.sh
