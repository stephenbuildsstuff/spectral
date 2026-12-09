#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""mdc.py off the kit: the framing, both block codes, the encoder, the decoder and its error correction.

Where the reference library is available (the build box, in /tmp/mdc-work) the tests that compare against it
run too, in BOTH directions. Where it is not, they are skipped and said to be skipped rather than quietly
passing - the point of this file is that a wrong frame cannot survive a build.
"""
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..', 'share')))
import mdc                                                               # noqa: E402

REF = os.environ.get('MDC_REF', '/tmp/mdc-work')
HAVE_REF = all(os.path.exists(os.path.join(REF, b)) for b in ('mdcgen', 'mdcgen2', 'mdcdec'))
RATE = 16000
ok = fail = skip = 0
msgs = []


def check(name, cond, detail=''):
    global ok, fail
    if cond:
        ok += 1
    else:
        fail += 1
        msgs.append('%s%s' % (name, (': ' + detail) if detail else ''))
    print('  %-62s %s' % (name, 'ok' if cond else 'FAILED'))


def skipped(name, why):
    global skip
    skip += 1
    print('  %-62s skipped (%s)' % (name, why))


def np_():
    import numpy as np
    return np


# ------------------------------------------------------------------------------------------- the framing
print('the format as measured')
check('1200 bits a second', mdc.BAUD == 1200.0)
check('a 0 is the lower tone and a 1 the upper', (mdc.TONE_0, mdc.TONE_1) == (1200.0, 1800.0))
check('the sync word is 40 bits', len(mdc.SYNC) == 40)
check('the sync word is 0xC246DFB32C', int(mdc.SYNC, 2) == 0xC246DFB32C)
check('a block is 112 bits', mdc.BLOCK == 112)
check('the preamble is 55 bit-times, 8 more per extra unit',
      (mdc.PREAMBLE_BITS, mdc.PREAMBLE_STEP) == (55, 8))

f = mdc.frame_bits(0x01, 0x80, 1234)
check('a single frame is preamble + sync + one block', len(f) == 55 + 40 + 112, '%d bits' % len(f))
check('the frame starts with a steady preamble', set(f[:55]) == {'1'})
check('the sync word is where it should be', f[55:95] == mdc.SYNC)
d = mdc.frame_bits(0x01, 0x80, 1234, extra=(1, 2, 3, 4))
check('a double frame is one block longer', len(d) == len(f) + 112)
check('a double frame has no second sync word', mdc.SYNC not in d[95:])
check('a double frame begins with exactly the single frame', d[:len(f)] == f)
check('extra preamble adds 8 bit-times a unit',
      len(mdc.frame_bits(1, 0x80, 1, preamble=5)) - len(f) == 40)
check('a frame is about a sixth of a second', 0.15 < mdc.frame_secs(f) < 0.2)

# ------------------------------------------------------------------------------------------- the code
print('\nthe code itself')
check('32 generator rows, one per input bit', len(mdc.ROWS) == 32)
check('every row fits in 112 bits', all(r < (1 << 112) for r in mdc.ROWS))
check('bit 0 carries no input at all', mdc.COLS[0] == 0)
check('the two baselines differ in exactly one bit',
      bin(mdc.BASE_FIRST ^ mdc.BASE_SECOND).count('1') == 1)
check('that one bit is bit 1, the block marker', (mdc.BASE_FIRST ^ mdc.BASE_SECOND) == mdc.MARKER)
check('the second block feeds the same code different bytes',
      sorted(mdc._ORDER_SECOND) == list(range(32)) and mdc._ORDER_SECOND != mdc._ORDER_FIRST)

b1 = mdc.block(mdc.payload_bytes(0x01, 0x80, 1234), first=True)
check('a block is 112 characters of 0 and 1', len(b1) == 112 and set(b1) <= {'0', '1'})
# bit 1 carries code content AND the block marker, XORed together: so the test is that the same four bytes
# through the two blocks come out identical everywhere EXCEPT bit 1. The last two bytes swap because the
# second block's own byte order is the permutation that was measured.
four = (0x11, 0x22, 0x34, 0x12)
same = mdc.block((four[0], four[1], four[3], four[2]), first=False)
check('the two blocks are one code and differ only in the marker bit',
      [i for i in range(112) if mdc.block(four, first=True)[i] != same[i]] == [1])
b2 = mdc.block((1, 2, 3, 4), first=False, prev_bits=b1)
check('the second block starts with the parity of the first',
      int(b2[0]) == (sum(1 for c in b1 if c == '1') + 1) % 2)

# every input bit must actually change the frame, or a field is being silently ignored
seen = set()
for i in range(32):
    four = [0, 0, 0, 0]
    four[i // 8] = 1 << (i % 8)
    seen.add(mdc.block(tuple(four)))
check('each of the 32 input bits gives a different block', len(seen) == 32)
check('the unit ID low byte comes before the high byte',
      mdc.payload_bytes(0x11, 0x22, 0x1234) == (0x11, 0x22, 0x34, 0x12))

# ------------------------------------------------------------------------------- what it refuses
print('\nwhat it refuses, rather than building something wrong')
for name, call in (
        ('a unit ID above 65535', lambda: mdc.frame_bits(1, 1, 70000)),
        ('a negative unit ID', lambda: mdc.frame_bits(1, 1, -1)),
        ('an op byte above 255', lambda: mdc.frame_bits(300, 1, 1)),
        ('an arg byte above 255', lambda: mdc.frame_bits(1, 999, 1)),
        ('three extra bytes instead of four', lambda: mdc.frame_bits(1, 1, 1, extra=(1, 2, 3))),
        ('an extra byte above 255', lambda: mdc.frame_bits(1, 1, 1, extra=(1, 2, 3, 400))),
        ('more preamble than the cap', lambda: mdc.frame_bits(1, 1, 1, preamble=mdc.MAX_PREAMBLE + 1)),
        ('a block of three bytes', lambda: mdc.block((1, 2, 3))),
):
    try:
        call()
        check(name, False, 'it was allowed')
    except mdc.Refused:
        check(name, True)
    except Exception as exc:
        check(name, False, 'wrong error: %s' % type(exc).__name__)

# ---------------------------------------------------------------------------- round trip through audio
print('\nthrough the actual signal: build, modulate, demodulate, read back')
np = np_()
for rate in (48000, 22050, 16000):
    bits = mdc.frame_bits(0x01, 0x80, 4321, preamble=2)
    a = mdc.audio(bits, rate=rate)
    check('at %d samples a second the audio is the right length' % rate,
          abs(len(a) - len(bits) * rate / mdc.BAUD) <= 2)
    got = mdc.read_frames(a, rate)
    check('at %d samples a second it reads back exactly' % rate,
          len(got) == 1 and (got[0]['op'], got[0]['arg'], got[0]['unit']) == (0x01, 0x80, 4321),
          repr(got))

rnd = random.Random(408)
bad = []
for t in range(25):
    op, arg, uid = rnd.randrange(256), rnd.randrange(256), rnd.randrange(65536)
    ex = tuple(rnd.randrange(256) for _ in range(4)) if t % 2 else None
    a = mdc.audio(mdc.frame_bits(op, arg, uid, extra=ex), rate=22050)
    got = mdc.read_frames(a, 22050)
    want = (op, arg, uid, ex)
    have = ((got[0]['op'], got[0]['arg'], got[0]['unit'],
             (tuple(got[0]['extra']) if got[0]['extra'] else None)) if got else None)
    if have != want:
        bad.append((want, have))
check('25 random frames, half of them double, all read back', not bad, repr(bad[:2]))

a = mdc.audio(mdc.frame_bits(0x01, 0x80, 7, preamble=3), rate=22050)
check('an upside-down recording still reads', (lambda g: len(g) == 1 and g[0]['unit'] == 7)
      (mdc.read_frames(-a, 22050)))
pad = np.concatenate([np.zeros(5000), a, np.zeros(5000)])
check('a burst with silence either side still reads',
      (lambda g: len(g) == 1 and g[0]['unit'] == 7)(mdc.read_frames(pad, 22050)))
two = np.concatenate([a, np.zeros(3000), mdc.audio(mdc.frame_bits(0x01, 0x80, 8), rate=22050)])
got = mdc.read_frames(two, 22050)
check('two bursts in one stretch are both found',
      len(got) == 2 and [g['unit'] for g in got] == [7, 8], repr([g['unit'] for g in got]))
check('nothing is found in silence', mdc.read_frames(np.zeros(40000), 22050) == [])
check('nothing is found in noise',
      mdc.read_frames(np.random.RandomState(3).normal(0, 0.3, 60000), 22050) == [])

# ------------------------------------------------------------------------------- the error correction
print('\nthe error correction, with errors forced into bits the demodulator is sure of')
start = mdc.PREAMBLE_BITS + len(mdc.SYNC)


def with_errors(e, seed, uid):
    r = random.Random(seed)
    bits = list(mdc.frame_bits(0x01, 0x80, uid))
    for p in r.sample(range(start, start + mdc.BLOCK), e):
        bits[p] = '1' if bits[p] == '0' else '0'
    return mdc.read_frames(mdc.audio(''.join(bits), rate=22050), 22050)


for e in (0, 1, 4, 7, 10):
    good = 0
    for t in range(12):
        uid = 1000 + t
        g = with_errors(e, 500 + t, uid)
        good += len(g) == 1 and g[0]['unit'] == uid and g[0]['corrected'] >= 0
    check('%2d wrong bits are corrected (12 frames)' % e, good == 12, '%d of 12' % good)

liars = 0
for e in (12, 14, 18, 25):
    for t in range(10):
        uid = 2000 + t
        g = with_errors(e, 900 + t, uid)
        if g and g[0]['unit'] != uid:
            liars += 1
check('past what the code can carry it never reports the wrong unit', liars == 0, '%d lies' % liars)
check('the correction count is reported', (lambda g: g and g[0]['corrected'] == 4)(with_errors(4, 77, 55)))

print('\nin real noise')
for snr, want in ((12, 20), (6, 20), (3, 20), (0, 17)):
    good = 0
    for t in range(20):
        a = mdc.audio(mdc.frame_bits(0x01, 0x80, 3000 + t, preamble=2), rate=22050)
        n = np.random.RandomState(t).normal(0, (10 ** (-snr / 20.0)) * 0.8 / (2 ** 0.5), len(a))
        g = mdc.read_frames((a + n).astype(np.float32), 22050)
        good += len(g) == 1 and g[0]['unit'] == 3000 + t
    check('%2d dB signal to noise: at least %d of 20' % (snr, want), good >= want, '%d of 20' % good)

print('\nwhat the screen is given')
g = mdc.read_frames(mdc.audio(mdc.frame_bits(0x55, 0xAA, 1234, extra=(1, 2, 3, 4)), rate=22050), 22050)
line = mdc.describe(g[0])
check('the line names the unit', 'unit 1234' in line, line)
check('the line gives op and arg as hex', 'op 55' in line and 'arg AA' in line, line)
check('the line shows the extra bytes of a double packet', '01 02 03 04' in line, line)
check('the line makes no claim about what the op means',
      not any(w in line.lower() for w in ('emergency', 'ptt', 'radio check', 'status')), line)
rows = mdc.self_check()
check('the on-kit self-check has cases and they all pass',
      len(rows) >= 6 and all(k for _, k, _ in rows),
      repr([n for n, k, _ in rows if not k]))

# ------------------------------------------------------------- against the implementation we did not write
print('\nagainst the reference library, both directions')
if not HAVE_REF:
    for name in ('our frames are bit for bit theirs (single)', 'our frames are bit for bit theirs (double)',
                 'their audio reads back through our decoder', 'our audio reads back through theirs'):
        skipped(name, 'the reference is not on this machine')
else:
    def ref1(op, arg, uid, pre=0):
        out = os.path.join(tempfile.gettempdir(), 'mdct1.s16')
        subprocess.run([os.path.join(REF, 'mdcgen'), str(RATE), hex(op), hex(arg), hex(uid), out, str(pre)],
                       capture_output=True, check=True, cwd=REF)
        return np.fromfile(out, dtype='<i2').astype(float) / 32768.0

    def ref2(op, arg, uid, ex, pre=0):
        out = os.path.join(tempfile.gettempdir(), 'mdct2.s16')
        subprocess.run([os.path.join(REF, 'mdcgen2'), str(RATE), hex(op), hex(arg), hex(uid)]
                       + [hex(x) for x in ex] + [out, str(pre)],
                       capture_output=True, check=True, cwd=REF)
        return np.fromfile(out, dtype='<i2').astype(float) / 32768.0

    def theirs_reads(samples):
        out = os.path.join(tempfile.gettempdir(), 'mdct3.s16')
        (np.clip(samples, -1, 1) * 32767).astype('<i2').tofile(out)
        r = subprocess.run([os.path.join(REF, 'mdcdec'), str(RATE), out],
                           capture_output=True, text=True, cwd=REF)
        return r.stdout.strip()

    r = random.Random(1200)
    miss = []
    for t in range(12):
        op, arg, uid = r.randrange(256), r.randrange(256), r.randrange(65536)
        pre = r.choice([0, 1, 3, 10])
        air = mdc.demod(ref1(op, arg, uid, pre), RATE)
        mine = mdc.frame_bits(op, arg, uid, preamble=pre)
        if ''.join(map(str, air['bits'][air['sync_at']:air['sync_at'] + 152].tolist())) != mine[-152:]:
            miss.append((op, arg, uid, pre))
    check('our frames are bit for bit theirs (single)', not miss, repr(miss[:2]))
    miss = []
    for t in range(8):
        op, arg, uid = r.randrange(256), r.randrange(256), r.randrange(65536)
        ex = [r.randrange(256) for _ in range(4)]
        air = mdc.demod(ref2(op, arg, uid, ex), RATE)
        mine = mdc.frame_bits(op, arg, uid, extra=ex)
        if ''.join(map(str, air['bits'][air['sync_at']:air['sync_at'] + 264].tolist())) != mine[-264:]:
            miss.append((op, arg, uid, tuple(ex)))
    check('our frames are bit for bit theirs (double)', not miss, repr(miss[:2]))
    miss = []
    for t in range(8):
        op, arg, uid = r.randrange(256), r.randrange(256), r.randrange(65536)
        ex = tuple(r.randrange(256) for _ in range(4)) if t % 2 else None
        samples = ref2(op, arg, uid, list(ex)) if ex else ref1(op, arg, uid, r.choice([0, 5]))
        g = mdc.read_frames(samples, RATE)
        have = ((g[0]['op'], g[0]['arg'], g[0]['unit'],
                 (tuple(g[0]['extra']) if g[0]['extra'] else None)) if g else None)
        if have != (op, arg, uid, ex):
            miss.append(((op, arg, uid, ex), have))
    check('their audio reads back through our decoder', not miss, repr(miss[:2]))
    said = []
    for uid, op, arg, ex in ((1234, 0x01, 0x80, None), (65535, 0x55, 0xAA, (1, 2, 3, 4))):
        a = mdc.audio(mdc.frame_bits(op, arg, uid, extra=ex, preamble=4), rate=RATE)
        lead = np.zeros(int(0.1 * RATE))
        said.append(theirs_reads(np.concatenate([lead, a, lead])))
    check('our audio reads back through theirs',
          '(1234)' in said[0] and 'FFFF' in said[1] and '01 02 03 04' in said[1], repr(said))

print('\n%d ok, %d failed, %d skipped' % (ok, fail, skip))
for m in msgs:
    print('  - %s' % m)
sys.exit(1 if fail else 0)
