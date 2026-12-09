#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
pkill -f 'digi-presence-listen' 2>/dev/null || true
rm -f /usr/local/sbin/digi-presence-listen /usr/local/bin/gpspipe
