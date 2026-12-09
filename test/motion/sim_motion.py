# SPDX-License-Identifier: GPL-3.0-or-later
"""Simulated room for motion.py: a still room, then someone walks about, then stands in the way, then leaves.
The Wi-Fi level is quantised to 1 dB like the kit's; Bluetooth devices hop between 3 channels (each a few dB apart)."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import random, sys
sys.path.insert(0, (REPO + '/share'))
import motion
random.seed(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
m = motion.Motion()
m.on = True
t0 = 1_000_000.0
m.started = t0
level = -60.0
ch_off = {a: [random.uniform(-3, 3) for _ in range(3)] for a in range(12)}
dist = {a: random.uniform(-80, -55) for a in range(12)}
phases = [(0, 120, 'still'), (120, 135, 'walk'), (135, 180, 'still'), (180, 200, 'far side'), (200, 260, 'still'), (260, 300, 'stand in the way'), (300, 360, 'still')]
def phase(t):
    for a, b, n in phases:
        if a <= t < b:
            return n
    return 'still'
log, last_state = [], None
walk = 0.0
for i in range(3600):                    # 360 s at 10 a second
    t = t0 + i * 0.1
    ph = phase(i * 0.1)
    if ph == 'walk':
        walk = max(-8, min(8, walk + random.gauss(0, 1.2)))
        v = level + walk + random.gauss(0, 0.7)
    elif ph == 'stand in the way':
        v = level - 6 + random.gauss(0, 0.6)
    else:
        walk = 0.0
        v = level + random.gauss(0, 0.6)
    m.wifi.append((t, float(round(v))))
    for a in range(12):                   # each device beacons about 4 times a second
        if random.random() < 0.4:
            r = dist[a] + random.choice(ch_off[a]) + random.gauss(0, 1.0)
            if (ph == 'walk' and a % 3 == 0) or (ph == 'far side' and a % 2 == 0):
                r += random.gauss(0, 5)
            m.ble_beacon('dev%d' % a, round(r), t)
    if i % 5 == 0:
        m.judge(t)
        if m.state != last_state:
            log.append('%6.1f s  %-16s -> %-8s score %.2f  wifi %s  ble %s' % (i * 0.1, ph, m.state, m.score,
                       {k: m.parts['wifi'][k] for k in ('spread', 'base', 'shift', 'score')} if m.parts['wifi'] else None,
                       m.parts['ble']))
            last_state = m.state
print('\n'.join(log))
print('events:', [(round(a - t0, 1), round(b - t0, 1) if b else None, round(p, 2)) for a, b, p, *_ in m.events])
