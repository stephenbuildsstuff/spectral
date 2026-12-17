#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""TEST STAND-IN (off the kit): a made-up room. Writes a /proc/net/wireless-like file 10 times a second with a
kit0 level that follows the scene in /tmp/spectral-test/scene: still | walk | far | stand."""
import random, time
F, SCENE = '/tmp/spectral-test/wireless', '/tmp/spectral-test/scene'
level, walk = -61.0, 0.0
while True:
    try:
        scene = open(SCENE).read().strip()
    except OSError:
        scene = 'still'
    if scene == 'walk':
        walk = max(-8, min(8, walk + random.gauss(0, 1.2))); v = level + walk + random.gauss(0, 0.7)
    elif scene == 'stand':
        walk = 0.0; v = level - 6 + random.gauss(0, 0.6)
    else:
        walk = 0.0; v = level + random.gauss(0, 0.6)
    txt = ('Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE\n'
           ' face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22\n'
           '  kit0: 0000   49.  %d.  -256        0      0      0      0      0        0\n' % round(v))
    open(F + '.tmp', 'w').write(txt)
    import os; os.replace(F + '.tmp', F)
    time.sleep(0.1)
