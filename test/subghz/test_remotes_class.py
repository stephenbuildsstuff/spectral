# SPDX-License-Identifier: GPL-3.0-or-later
"""digi-radio's Remotes class: the thing that turns rtl_433's analyzer log into what the screen lists.

The bug this exists to pin down: it originally waited for a LATER package before consuming a block, so a single
button press showed nothing at all until something else came along - which is exactly how the screen looked broken
in the field. A press must appear on its own.

Remotes lives in bin/digi-radio, which is a script rather than an importable module, so the classes are lifted out
of the source and executed in a throwaway module.

Run:  python3 test/subghz/test_remotes_class.py
"""
import os
import re
import sys
import tempfile
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'share'))

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


def load_remotes():
    src = open(os.path.join(ROOT, 'bin', 'digi-radio')).read()
    parts = []
    for name in ('class Follow', 'def _subghz', 'subghz = None', 'class Remotes'):
        i = src.index(name)
        m = re.search(r'\n(?=(?:class |def )\S)', src[i + 10:])
        parts.append(src[i:i + 10 + (m.start() if m else len(src) - i - 10)])
    mod = types.ModuleType('drbits')
    mod.__dict__.update({'os': os, 'sys': sys, 'time': time, 're': re,
                         'SHARE': os.path.abspath(os.path.join(ROOT, 'share'))})
    exec('\n'.join(parts), mod.__dict__)
    return mod


# a real rtl_433 25.12 analyzer block, as captured on the kit
def block(at='@0.040643s', codes='{24}8e1cb4'):
    return """Detected OOK package\t%s
Analyzing pulses...
Total count:   24,  width: 30.40 ms\t\t(30402 S)
Pulse width distribution:
 [ 0] count:   11,  width:  319 us [319;322]\t( 319 S)
 [ 1] count:   13,  width:  959 us [959;960]\t( 959 S)
Gap width distribution:
 [ 0] count:   11,  width:  961 us [961;961]\t( 961 S)
 [ 1] count:   12,  width:  320 us [320;321]\t( 320 S)
Level estimates [high, low]:  12959,    857
RSSI: -1.0 dB SNR: 11.8 dB Noise: -12.8 dB
Guessing modulation: Pulse Width Modulation with fixed period
Use a flex decoder with -X 'n=name,m=OOK_PWM,s=319,l=959,r=962,g=0,t=256,y=0'
codes     : %s
""" % (at, codes)


mod = load_remotes()
log = tempfile.mktemp(prefix='remotes-log-')

try:
    R = mod.Remotes()

    # --- ONE press, with nothing following it
    open(log, 'w').write(block())
    R.update(log)
    s = R.snapshot()
    check('a single press is listed on its own, with nothing following it',
          len(s['found']) == 1 and s['packets'] == 1, (s['packets'], len(s['found'])))
    f = s['found'][0]
    check('...named and judged', f['bits'] == 24 and f['family_key'] == 'ev1527' and f['repeats'] == 'fixed',
          (f['bits'], f['family_key'], f['repeats']))
    check('...with its code', f['code_hex'] == '8e 1c b4', f['code_hex'])
    check('...counted once', f['count'] == 1, f['count'])

    # --- the same code again bumps the count rather than adding a row
    open(log, 'a').write(block(at='@0.5s'))
    R.update(log)
    s = R.snapshot()
    check('the same code again bumps the count, not the list',
          len(s['found']) == 1 and s['found'][0]['count'] == 2, (len(s['found']), s['found'][0]['count']))
    check('...and the packets total still counts both', s['packets'] == 2, s['packets'])

    # --- a DIFFERENT code at the same length is the empirical rolling test
    open(log, 'a').write(block(at='@1.0s', codes='{24}8e1cb5'))
    R.update(log)
    s = R.snapshot()
    check('a different code at the same bit length is listed separately', len(s['found']) == 2, len(s['found']))
    check('...and proves the code rolls', s['found'][0].get('proved') == 'rolling',
          s['found'][0].get('proved'))

    # --- noise is counted but not listed
    before = len(R.snapshot()['found'])
    open(log, 'a').write(block(at='@2.0s', codes='{2}c0'))
    R.update(log)
    s = R.snapshot()
    check('a 2-bit noise frame is counted but not listed',
          len(s['found']) == before and s['packets'] == 4, (s['packets'], len(s['found'])))

    # --- an unfinished block is held back until rtl_433 finishes with it
    R2 = mod.Remotes()
    partial = block().split('Use a flex decoder')[0]
    open(log, 'w').write(partial)
    R2.update(log)
    check('a block rtl_433 has not finished is held back', len(R2.snapshot()['found']) == 0,
          len(R2.snapshot()['found']))
    open(log, 'w').write(block())
    R2.update(log)
    check('...and appears once it is finished', len(R2.snapshot()['found']) == 1,
          len(R2.snapshot()['found']))

    # --- the log being truncated (a new run) resets the list
    R3 = mod.Remotes()
    open(log, 'w').write(block())
    R3.update(log)
    open(log, 'w').write('')
    R3.update(log)
    check('a fresh run starts from an empty list', R3.snapshot()['found'] == []
          and R3.snapshot()['packets'] == 0, R3.snapshot())

    # --- the stdout/stderr split: a codes line outside its own block still finds it
    R4 = mod.Remotes()
    body = re.sub(r'^\s*codes\s*:.*$\n?', '', block(), flags=re.M)
    open(log, 'w').write('codes     : {24}8e1cb4\n' + body)
    R4.update(log)
    s = R4.snapshot()
    check('a codes line written before its block (the stdout/stderr split) is still matched',
          len(s['found']) == 1 and s['found'][0]['bits'] == 24,
          (len(s['found']), s['found'][0]['bits'] if s['found'] else None))
finally:
    if os.path.exists(log):
        os.unlink(log)

print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
