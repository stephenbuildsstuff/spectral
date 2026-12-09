#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The second pager lift: FLEX and 2-Tone receive, and the SAME alert headers (job 412).

FLEX and EAS are multimon-ng's decoders, not ours - what has to be tested here is that we invoke them and
parse what they say. Two-tone IS ours, so it is tested properly: synthesised pairs at known frequencies read
back, and noise and silence reported as nothing.
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..', 'share')))
import signalling as S                                                   # noqa: E402
ok = fail = 0
msgs = []


def check(n, c, i=''):
    global ok, fail
    if c:
        ok += 1
    else:
        fail += 1
        msgs.append('%s%s' % (n, (': ' + str(i)) if i != '' else ''))
    print('  %-62s %s' % (n, 'ok' if c else 'FAILED'))


RATE = S.AUDIO_RATE


def tone(hz, secs, amp=0.5):
    t = np.arange(int(secs * RATE)) / float(RATE)
    return amp * np.sin(2 * np.pi * hz * t)


def quiet(secs, sd=0.002, seed=1):
    return np.random.RandomState(seed).normal(0, sd, int(secs * RATE))


# ------------------------------------------------------------------------------ what is now switched on
print('what the kit now listens for')
check('FLEX and FLEX_NEXT are in the pass list', S.RX_FLEX == ('FLEX', 'FLEX_NEXT'))
check('the SAME alert headers are in it', S.RX_ALERT == ('EAS',))
check('POCSAG is untouched', S.RX_PAGER == ('POCSAG512', 'POCSAG1200', 'POCSAG2400'))
check('the seven selcall families are untouched',
      S.RX_TONE == ('DTMF', 'ZVEI1', 'ZVEI2', 'ZVEI3', 'DZVEI', 'CCIR', 'EEA', 'EIA'))
check('all of them are in RX_DEMODS, so the line splitter knows their prefixes',
      set(S.RX_PAGER + S.RX_FLEX + S.RX_ALERT + S.RX_TONE) == set(S.RX_DEMODS))
check('PZVEI is still refused', 'PZVEI' in S.NOT_SHIPPED and 'PZVEI' not in S.RX_DEMODS)

# ------------------------------------------------------------- the lines multimon-ng actually produces
print('\nparsing what multimon-ng says')
FLEX_LINES = [
    'FLEX: 2026-12-01 22:10:31 1600/2/K/A 11.022 [0009012345] ALN Engine 4 respond 1200 Main St',
    'FLEX: 1600/2/K/A 11.022 [0001234567] ALN hello',
    'FLEX_NEXT: 2026-12-01 22:10:31 3200/4/K/A 20.041 [0012345678] NUM 5551212',
]
got = [S.RE_FLEX.match(l) for l in FLEX_LINES]
check('every FLEX line shape is matched', all(got), [i for i, g in enumerate(got) if not g])
if all(got):
    check('the capcode comes out', [int(g.group(3)) for g in got] == [9012345, 1234567, 12345678],
          [g.group(3) for g in got])
    check('the message text comes out',
          got[0].group(5).startswith('Engine 4 respond'), got[0].group(5)[:40])
    check('the kind comes out', [g.group(4) for g in got] == ['ALN', 'ALN', 'NUM'])
    check('the header in front of the capcode is kept, not dropped',
          '1600/2/K/A' in got[0].group(2) and '11.022' in got[0].group(2), got[0].group(2))
    check('FLEX_NEXT is told apart from FLEX', got[2].group(1) == 'FLEX_NEXT')
check('a SAME header is matched',
      bool(S.RE_EAS.match('EAS: ZCZC-WXR-SVR-048453+0100-3352130-KGRK/NWS-')))
check('a POCSAG line still parses',
      bool(S.RE_POCSAG.match('POCSAG1200: Address:  123456  Function: 3  Alpha:   table ready')))
check('a tone line still parses', bool(S.RE_TONES.match('ZVEI1: 12345')))
check('a FLEX line is not mistaken for a tone line', not S.RE_TONES.match(FLEX_LINES[0]))

# ------------------------------------------------------------------------------ two-tone, which is ours
print('\ntwo-tone sequential paging, measured rather than tabulated')
SENT = ((1067.1, 1757.6), (330.5, 371.5), (2468.2, 2868.0), (569.1, 1153.4))
worst = 0.0
for a_hz, b_hz in SENT:
    a = np.concatenate([quiet(0.5), tone(a_hz, 1.0), tone(b_hz, 3.0), quiet(0.5)])
    g = S.two_tone_in(a, RATE)
    good = len(g) == 1 and g[0]['kind'] == 'pair'
    if good:
        err = max(abs(g[0]['a_hz'] - a_hz) / a_hz, abs(g[0]['b_hz'] - b_hz) / b_hz)
        worst = max(worst, err)
    check('%7.1f then %7.1f Hz is read back as one pair' % (a_hz, b_hz), good, g)
check('every tone measured to better than 0.2%%', worst < 0.002, '%.4f%%' % (100 * worst))
a = np.concatenate([quiet(0.5), tone(1067.1, 1.0), tone(1757.6, 3.0), quiet(0.5)])
g = S.two_tone_in(a, RATE)
check('the durations are right too', abs(g[0]['a_secs'] - 1.0) < 0.1 and abs(g[0]['b_secs'] - 3.0) < 0.1,
      (g[0]['a_secs'], g[0]['b_secs']))
check('and it says where in the recording it was', 0.4 < g[0]['at'] < 0.7, g[0]['at'])

a = np.concatenate([quiet(0.5), tone(892.5, 4.0), quiet(0.5)])
g = S.two_tone_in(a, RATE)
check('a single long tone is reported, not discarded',
      len(g) == 1 and g[0]['kind'] == 'long' and abs(g[0]['a_hz'] - 892.5) < 2, g)
check('...and called an all-call rather than a pager number', 'all-call' in S.two_tone_words(g[0]))

for snr in (30, 20, 12):
    a = np.concatenate([quiet(0.5), tone(1067.1, 1.0), tone(1757.6, 3.0), quiet(0.5)])
    rs = np.random.RandomState(snr)
    a = a + rs.normal(0, 0.5 / (10 ** (snr / 20.0)), len(a))
    g = S.two_tone_in(a, RATE)
    check('a pair still reads at %d dB' % snr,
          len(g) >= 1 and g[0]['kind'] == 'pair' and abs(g[0]['a_hz'] - 1067.1) < 5, g[:1])

check('noise alone is not a page', S.two_tone_in(np.random.RandomState(3).normal(0, 0.3, 5 * RATE),
                                                 RATE) == [])
check('silence is not a page', S.two_tone_in(np.zeros(3 * RATE), RATE) == [])
check('a tone too short to be a page is ignored',
      S.two_tone_in(np.concatenate([quiet(0.3), tone(1000.0, 0.08), quiet(0.3)]), RATE) == [])
check('two tones on the SAME frequency are not a pair',
      all(t['kind'] != 'pair' for t in S.two_tone_in(
          np.concatenate([quiet(0.3), tone(1000.0, 1.0), quiet(0.05), tone(1000.0, 3.0)]), RATE)))
check('a pair with too long a gap is not one page',
      all(t['kind'] != 'pair' for t in S.two_tone_in(
          np.concatenate([quiet(0.3), tone(1000.0, 1.0), quiet(1.5), tone(1700.0, 3.0)]), RATE)))
check('it reports no more than twenty', len(S.two_tone_in(
    np.concatenate([np.concatenate([tone(800.0 + 40 * i, 1.0), tone(1600.0 + 40 * i, 3.0), quiet(0.5)])
                    for i in range(25)]), RATE)) <= 20)

# ----------------------------------------------------------------------------------- what it claims
print('\nwhat it claims, and what it refuses to claim')
w = S.two_tone_words({'kind': 'pair', 'a_hz': 1067.1, 'b_hz': 1757.6, 'a_secs': 1.0, 'b_secs': 3.0,
                      'at': 0.5, 'gap': 0.0})
check('the line gives both tones and both durations',
      all(x in w for x in ('1067.1', '1757.6', '1.00', '3.00')), w)
check('it names no pager, group or department',
      not any(x in w.lower() for x in ('pager', 'group', 'station', 'engine', 'medic')), w)
src = open(os.path.join(HERE, '..', '..', 'share', 'signalling.py'), encoding='utf-8').read()
check('there is no two-tone chart in the module',
      'QUIKCALL' not in src.upper() and 'TONE_CHART' not in src.upper())
check('the module records that stephenbuildsstuff was told FLEX decodes text',
      'FLEX carries alphanumeric message TEXT' in src)
check('...and that he chose both knowing it', 'chose both anyway' in src)
check('transmit on FLEX and 2-Tone is still barred in writing',
      'Transmit on both stays barred' in src)
check('SAME transmit is still refused in writing', 'SAME *transmit*' in src and 'always will' in src)

print('\n%d ok, %d failed' % (ok, fail))
for m in msgs:
    print('  - %s' % m)
sys.exit(1 if fail else 0)
