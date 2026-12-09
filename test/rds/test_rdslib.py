# SPDX-License-Identifier: GPL-3.0-or-later
"""rdslib on its own (no radio, no GNU Radio): made-up stations as half-bit symbols, in odd-sized pieces, with noise,
flipped polarity, a lost half-bit and one-bit errors; the decoder must find the station's name, text, type and time.
Run: python3.12 test_rdslib.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import random
import sys
import time

import numpy as np

sys.path.insert(0, (REPO + '/share'))
import rdslib  # noqa: E402

rnd = np.random.default_rng(7)


def symbols(groups, reps, start_skip=0, flip=False, noise=0.0, flipbits=0, flipsyms=0):
    bits = rdslib.group_bits(groups) * reps
    bits = list(bits)
    for _ in range(flipbits):                       # one-bit errors in the data (before the differential code)
        i = random.randrange(len(bits))
        bits[i] ^= 1
    e, enc = 0, []
    for b in bits:
        e ^= b
        enc.append(e)
    for _ in range(flipsyms):                       # a wrong half-bit pair on the air (two wrong bits after decoding)
        i = random.randrange(len(enc))
        enc[i] ^= 1
    sym = []
    for e in enc:
        v = 1.0 if e else -1.0
        sym += [v, -v]
    s = np.array(sym[start_skip:]) * (-1 if flip else 1)
    s = s * 0.8 + noise * rnd.standard_normal(len(s))
    return np.clip(np.round(s * rdslib.SOFT), -128, 127).astype(np.int8).tobytes()


def run(raw, dec=None, pieces=(1, 700)):
    dec = dec or rdslib.Decoder()
    dec.skip_until = 0
    i = 0
    while i < len(raw):
        n = random.randint(*pieces)
        dec.feed(raw[i:i + n])
        i += n
    return dec


fails = 0


def ok(cond, what):
    global fails
    print(('  ok   ' if cond else '  FAIL ') + what)
    fails += 0 if cond else 1


pi = 0x1000 + 10 * 676 + 3 * 26 + 6                 # KKDG
G = rdslib.groups_for(pi, 'DIGI FM', 'Made-up station for the receiver tests', pty=5, tp=True, ct=(60000, 14, 7, -12))
print('a station: %d groups a cycle (%.2f s)' % (len(G), len(G) * 104 / rdslib.BITRATE))
for name, kw in (('clean', {}), ('odd start, flipped', {'start_skip': 1, 'flip': True}), ('noisy (soft errors)', {'noise': 0.35}),
                 ('one-bit errors', {'flipbits': 12}), ('wrong pairs on air', {'flipsyms': 12})):
    s = run(symbols(G, 4, **kw)).snapshot()
    ok(s.get('call') == 'KKDG' and s.get('ps') == 'DIGI FM ' and s.get('rt') == 'Made-up station for the receiver tests'
       and s.get('ptyn') == 'Rock' and s.get('tp') is True and s.get('ct') == '2023-02-25 08:07', '%-20s %s' % (name, {k: s.get(k) for k in ('call', 'ps', 'rt', 'ptyn', 'ct', 'q', 'groups')}))
# version B groups (PI in block 3, 32-character text)
GB = rdslib.groups_for(pi, 'DIGI FM', 'Short text B', pty=10, version_b=True)
s = run(symbols(GB, 6)).snapshot()
ok(s.get('ps') == 'DIGI FM ' and s.get('rt') == 'Short text B' and s.get('ptyn') == 'Country', 'version B          %s' % {k: s.get(k) for k in ('ps', 'rt', 'ptyn')})
# a half-bit lost in the middle: the decoder finds the station again
raw = symbols(G, 3)
cut = len(raw) // 2 + 1
dec = run(raw[:cut] + raw[cut + 1:] + symbols(G, 3, start_skip=0))
s = dec.snapshot()
ok(s.get('sync') and s.get('ps') == 'DIGI FM ', 'a half-bit lost      sync again: %s, name %r' % (s.get('sync'), s.get('ps')))
# noise only: no station, no sync that lasts, nothing shown
dec = rdslib.Decoder(); dec.skip_until = 0
t0 = time.time()
for _ in range(60):
    dec.feed(np.clip(np.round(rnd.standard_normal(2375) * 30), -128, 127).astype(np.int8).tobytes())
s = dec.snapshot()
ok(s.get('pi') is None and not s.get('ps'), 'noise only (60 s)   pi %s, name %r, groups %s (%.2f s of CPU here)' % (s.get('pi'), s.get('ps'), s.get('groups'), time.time() - t0))
# a new station (another PI) replaces the old one's name and text
G2 = rdslib.groups_for(0x54A8 + 5, 'OTHER', 'Second station', pty=9)
dec = run(symbols(G, 3))
dec = run(symbols(G2, 3), dec)
s = dec.snapshot()
ok(s.get('call') == 'WAAF' and s.get('ps') == 'OTHER   ' and s.get('rt') == 'Second station', 'another station     %s' % {k: s.get(k) for k in ('call', 'ps', 'rt')})
# the text's A/B flag: a new text clears the old
G3 = rdslib.groups_for(pi, 'DIGI FM', 'New text', pty=5, ab=1)
dec = run(symbols(G, 3))
dec = run(symbols(G3, 3), dec)
ok(dec.snapshot().get('rt') == 'New text', 'A/B flag            rt %r' % dec.snapshot().get('rt'))
# accented letters from the RDS table
G4 = rdslib.groups_for(pi, 'NIÑO FM', 'Canción número 1', pty=25)
s = run(symbols(G4, 3)).snapshot()
ok(s.get('ps') == 'NIÑO FM ' and s.get('rt') == 'Canción número 1' and s.get('ptyn') == 'Spanish music', 'RDS characters      %s' % {k: s.get(k) for k in ('ps', 'rt', 'ptyn')})
# speed: an hour of symbols
raw = symbols(G, 40)
dec = rdslib.Decoder(); dec.skip_until = 0
t0 = time.process_time()
for i in range(0, len(raw), 512):
    dec.feed(raw[i:i + 512])
secs = len(raw) / rdslib.SYMRATE
ok(dec.snapshot().get('ps') == 'DIGI FM ', 'speed               %.0f s of symbols in %.2f s of CPU (%.2f%% of a core here)' % (secs, time.process_time() - t0, 100 * (time.process_time() - t0) / secs))
print('FAILED %d' % fails if fails else 'all passed')
sys.exit(1 if fails else 0)
