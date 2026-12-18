#!/bin/bash
# SPDX-License-Identifier: MIT
pkill -f 'digi-presence-listen' 2>/dev/null || true
rm -f /usr/local/sbin/digi-presence-listen /usr/local/bin/gpspipe
