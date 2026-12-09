#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Undo test/wardrive/setup_wd.sh: the stub listener and the stub gpspipe go away.
pkill -f 'digi-presence-listen' 2>/dev/null || true
rm -f /usr/local/sbin/digi-presence-listen /usr/local/bin/gpspipe
