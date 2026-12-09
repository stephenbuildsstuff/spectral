#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""tetra.py off the kit: the measured bit mapping, the demodulator, and the whole chain against two
implementations we did not write.

Where osmo-tetra and tetra-kit are available (the build box, /tmp/tetra-work and /tmp/tetra-src) the tests
that use them run: osmo-tetra's burst builder as the signal source, its float_to_bits as a second opinion on
the slicer, and tetra-kit's decoder as the judge. Where they are not, those are skipped and SAID to be
skipped - the whole point of this file is that a wrong receiver cannot survive a build.

The modulator here is test-only on purpose. tetra.py has no transmit path and one of the tests below proves
it, because TETRA transmit is a public-system imitator and is on the not-built list.
"""
import os
import subprocess
import struct
import sys
import tempfile
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..', 'share')))
import tetra                                                             # noqa: E402

WORK = os.environ.get('TETRA_WORK', '/tmp/tetra-work')
KIT = os.environ.get('TETRA_KIT', '/tmp/tetra-src/tetra-kit')
BURSTGEN = os.path.join(WORK, 'burstgen')
F2B = os.path.join(WORK, 'float_to_bits')
DECODER = os.path.join(KIT, 'decoder', 'decoder')
HAVE_GEN = os.path.exists(BURSTGEN)
HAVE_F2B = os.path.exists(F2B)
HAVE_DEC = os.path.exists(DECODER)
ok = fail = skip = 0
msgs = []


def check(n, c, i=''):
    global ok, fail
    if c:
        ok += 1
    else:
        fail += 1
        msgs.append('%s%s' % (n, (': ' + str(i)) if i != '' else ''))
    print('  %-66s %s' % (n, 'ok' if c else 'FAILED'))


def skipped(n, why):
    global skip
    skip += 1
    print('  %-66s skipped (%s)' % (n, why))


# ------------------------------------------------------------------------- the modulator, for testing only
def modulate(bits, rate, rolloff=tetra.ROLLOFF, span=8):
    """Bits to complex baseband. Lives here, never in share/: see this file's docstring."""
    sps = rate / tetra.SYM_RATE
    ph = 0.0
    sym = np.empty(len(bits) // 2, dtype=complex)
    for k in range(len(sym)):
        ph += tetra.STEPS[(int(bits[2 * k]), int(bits[2 * k + 1]))] * np.pi / 4.0
        sym[k] = np.exp(1j * ph)
    up = np.zeros(int(round(len(sym) * sps)) + 1, dtype=complex)
    up[np.round(np.arange(len(sym)) * sps).astype(int)] = sym
    return np.convolve(up, tetra._rrc(rolloff, span, sps), mode='same')


def hits(got, want):
    """Best alignment and the count AT that offset. The matched filter clips a few symbols off the front."""
    best = (-1, 0, 0)
    for o in range(0, 160, 2):
        m = min(len(got), len(want) - o)
        if m < 500:
            break
        a = int(np.sum(got[:m] == want[o:o + m]))
        if a > best[0]:
            best = (a, m, o)
    return best


def bursts(kind='norm', n=200, seed=1):
    out = os.path.join(tempfile.gettempdir(), 'tt-%s-%d-%d.bits' % (kind, n, seed))
    subprocess.run([BURSTGEN, kind, str(n), out, str(seed)], capture_output=True, check=True, cwd=WORK)
    return np.frombuffer(open(out, 'rb').read(), dtype=np.uint8), out


def slots(path):
    r = subprocess.run([DECODER, '-i', path], capture_output=True, text=True, timeout=300)
    return len([l for l in (r.stdout or '').splitlines() if 'TN/FN/MN' in l])


# ------------------------------------------------------------------------------------------ the format
print('the format')
check('18000 symbols a second, two bits each', (tetra.SYM_RATE, tetra.BITS_PER_SYMBOL) == (18000.0, 2))
check('36000 bits a second', tetra.BIT_RATE == 36000.0)
check('a 25 kHz channel', tetra.CHANNEL_HZ == 25000.0)
check('510 bits in a timeslot, four to a frame',
      (tetra.BURST_BITS, tetra.SLOTS_PER_FRAME) == (510, 4))
check('the measured mapping: +pi/4 is 00, +3pi/4 is 01, -pi/4 is 10, -3pi/4 is 11',
      tetra.STEPS == {(0, 0): 1, (0, 1): 3, (1, 0): -1, (1, 1): -3})
check('every step maps back to exactly one pair of bits', len(tetra.BITS_OF_STEP) == 4)
check('the first bit is the sign of the step',
      all(tetra.STEPS[(1, b)] < 0 < tetra.STEPS[(0, b)] for b in (0, 1)))
check('the second bit is whether it is the big step',
      all(abs(tetra.STEPS[(s, 1)]) == 3 and abs(tetra.STEPS[(s, 0)]) == 1 for s in (0, 1)))

# ------------------------------------------------------------------- the mapping against osmo-tetra's own
print('\nthe mapping, against osmo-tetra\'s own converter rather than a table we chose')
if not HAVE_F2B:
    skipped('each of the four phase steps gives the bits osmo-tetra gives', 'float_to_bits is not here')
    skipped('a whole recovered stream matches osmo-tetra bit for bit', 'float_to_bits is not here')
else:
    d = tempfile.mkdtemp(prefix='tt-f2b-')
    bad = []
    for step, want in sorted(tetra.BITS_OF_STEP.items()):
        fin, fout = os.path.join(d, 'in.float'), os.path.join(d, 'out.bits')
        with open(fin, 'wb') as f:
            f.write(struct.pack('<4f', *([float(step)] * 4)))
        subprocess.run([F2B, fin, fout], capture_output=True, check=True)
        got = list(open(fout, 'rb').read())
        if got != list(want) * 4:
            bad.append((step, got[:2], list(want)))
    check('each of the four phase steps gives the bits osmo-tetra gives', not bad, bad)

# ---------------------------------------------------------------------------------- the demodulator
print('\nthe demodulator, against bursts built by osmo-tetra')
if not HAVE_GEN:
    for n in ('every bit of 200 downlink bursts comes back, at four sample rates',
              'the channel is found wherever it sits in the recorded band',
              'a whole recovered stream matches osmo-tetra bit for bit'):
        skipped(n, 'the burst builder is not here')
    bits = None
else:
    bits, bitpath = bursts('norm', 200)
    check('osmo-tetra builds 510-bit timeslots', len(bits) == 200 * 510, len(bits))
    rows = []
    for rate in (72000.0, 144000.0, 250000.0, 1000000.0):
        x = modulate(bits, rate)
        got, steps, info = tetra.demod(x, rate)
        a, m, o = hits(got, bits)
        rows.append((rate, a, m, tetra.quality(steps)))
    check('every bit of 200 downlink bursts comes back, at four sample rates',
          all(a == m for _, a, m, _ in rows), [(r, a, m) for r, a, m, _ in rows])
    check('...and the phase steps land where TETRA symbols land',
          all(q < 0.05 for _, _, _, q in rows), [round(q, 4) for _, _, _, q in rows])
    rate = 1000000.0
    x = modulate(bits, rate)
    t = np.arange(len(x)) / rate
    found = []
    for off in (0.0, 25000.0, -80000.0, 300000.0, -420000.0):
        got, steps, info = tetra.demod(x * np.exp(2j * np.pi * off * t), rate)
        a, m, o = hits(got, bits)
        found.append((off, info['offset_hz'], a == m))
    check('the channel is found wherever it sits in the recorded band',
          all(good and abs(f - off) < 500 for off, f, good in found),
          [(o, round(f, 1), g) for o, f, g in found])
    if HAVE_F2B:
        got, steps, info = tetra.demod(modulate(bits, 250000.0), 250000.0)
        d = tempfile.mkdtemp(prefix='tt-f2b2-')
        fin, fout = os.path.join(d, 'ours.float'), os.path.join(d, 'theirs.bits')
        with open(fin, 'wb') as f:
            f.write(struct.pack('<%df' % len(steps), *steps.tolist()))
        subprocess.run([F2B, fin, fout], capture_output=True, check=True)
        theirs = np.frombuffer(open(fout, 'rb').read(), dtype=np.uint8)
        k = min(len(theirs), len(got))
        check('a whole recovered stream matches osmo-tetra bit for bit',
              k > 1000 and bool(np.all(theirs[:k] == got[:k])),
              '%d of %d' % (int(np.sum(theirs[:k] == got[:k])), k))

# ------------------------------------------------------------------------ what it survives, and what it does not
print('\nwhat it survives')
if bits is None:
    skipped('noise in the 25 kHz channel', 'no bursts to send')
else:
    rate = 250000.0
    clean = modulate(bits, rate)
    pw = float(np.mean(np.abs(clean) ** 2))
    res = {}
    for snr in (12, 8, 6):
        var = pw / (10 ** (snr / 10.0)) * (rate / tetra.CHANNEL_HZ)
        rs = np.random.RandomState(100 + snr)
        n = np.sqrt(var / 2) * (rs.normal(size=len(clean)) + 1j * rs.normal(size=len(clean)))
        got, steps, info = tetra.demod(clean + n, rate)
        a, m, o = hits(got, bits)
        res[snr] = a / float(m)
    check('12 dB in the channel: better than 99.9%% of bits', res[12] > 0.999, round(res[12], 5))
    check('8 dB: better than 97%%', res[8] > 0.97, round(res[8], 5))
    check('6 dB: better than 94%%', res[6] > 0.94, round(res[6], 5))
    for ppm in (100,):
        got, steps, info = tetra.demod(modulate(bits, rate * (1 + ppm * 1e-6)), rate)
        a, m, o = hits(got, bits)
        check('a sample clock out by %d ppm still reads every bit' % ppm, a == m, '%d of %d' % (a, m))
    g, s, i = tetra.demod(np.random.RandomState(4).normal(size=200000)
                          + 1j * np.random.RandomState(5).normal(size=200000), rate)
    check('noise alone is reported as not TETRA', tetra.quality(s) > 0.3, round(tetra.quality(s), 4))
    g, s, i = tetra.demod(np.zeros(100000, dtype=complex), rate)
    check('silence does not crash it', isinstance(g, np.ndarray))

# ---------------------------------------------------------------------- tetra-kit's decoder as the judge
print('\ntetra-kit\'s decoder, on our bits against the originals')
if not (HAVE_GEN and HAVE_DEC):
    skipped('the decoder reads the same timeslots out of ours as out of the originals', 'decoder not here')
else:
    base = slots(bitpath)
    got, steps, info = tetra.demod(modulate(bits, 250000.0), 250000.0)
    p = os.path.join(tempfile.gettempdir(), 'tt-ours.bits')
    open(p, 'wb').write(bytes(got.tolist()))
    mine = slots(p)
    check('the decoder reads the same timeslots out of ours as out of the originals',
          base > 100 and mine >= base - 2, 'original %d, ours %d' % (base, mine))
    r = tetra.frames_in(p, decoder=DECODER)
    check('frames_in reports synchronisation and the channels it saw',
          r['synced'] and r['slots'] >= base - 2 and r['channels'], (r['slots'], r['channels']))
    check('...and every row names a timeslot, frame and multiframe',
          all(set(('channel', 'tn', 'fn', 'mn')) <= set(x) for x in r['rows']) and r['rows'])

# ------------------------------------------------------------------------ a recording, the way the kit reads it
print('\na recording, read the way the kit reads one')
if bits is None:
    skipped('a two-channel I/Q recording is read in chunks', 'no bursts to send')
else:
    rate = 250000
    x = modulate(bits, float(rate))
    d = tempfile.mkdtemp(prefix='tt-rec-')
    p = os.path.join(d, 'baseband_391000000Hz_20261201-120000.wav')
    with wave.open(p, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        i16 = np.empty(len(x) * 2, dtype='<i2')
        i16[0::2] = np.clip(x.real / max(1e-9, np.max(np.abs(x))), -1, 1) * 30000
        i16[1::2] = np.clip(x.imag / max(1e-9, np.max(np.abs(x))), -1, 1) * 30000
        w.writeframes(i16.tobytes())
    info = tetra.bits_in(p, out_path=os.path.join(d, 'rx.bits'), chunk=1 << 18)
    recovered = np.frombuffer(open(info['path'], 'rb').read(), dtype=np.uint8)
    a, m, o = hits(recovered, bits)
    check('a two-channel I/Q recording is read in chunks', info['bits'] > 100000, info)
    check('...and chunking costs almost nothing', a / float(m) > 0.99, '%d of %d (%.3f%%)'
          % (a, m, 100.0 * a / m))
    check('...the quality figure says the symbols are clean', info['quality'] < 0.1, info['quality'])
    check('...and it counts the timeslots it got', info['bursts'] > 150, info['bursts'])
    # force many joins: a chunk of a quarter second means the splice is exercised a dozen times over
    small = tetra.bits_in(p, out_path=os.path.join(d, 'rx-small.bits'), chunk=1 << 16)
    rec2 = np.frombuffer(open(small['path'], 'rb').read(), dtype=np.uint8)
    a2, m2, o2 = hits(rec2, bits)
    check('...a dozen chunk joins still give back nearly every bit',
          small['joins'] >= 8 and small['gaps'] == 0 and a2 / float(m2) > 0.99,
          'joins %d, gaps %d, %d of %d (%.3f%%)' % (small['joins'], small['gaps'], a2, m2,
                                                    100.0 * a2 / m2))
    if HAVE_DEC:
        check('...and the decoder reads the spliced stream as well as the whole one',
              slots(small['path']) >= slots(bitpath) - 4,
              'original %d, spliced %d' % (slots(bitpath), slots(small['path'])))
    got = tetra.read_recording(p, out_dir=d)
    check('read_recording gives the screen a summary', 'channel' in got['summary'], got['summary'][:90])
    check('...and says the decoder is absent rather than pretending',
          ('not on this kit' in got['summary']) or (got['decoder'] and got['decoder'].get('slots')),
          got['summary'][-60:])
    for fn, why in ((lambda: tetra.bits_in('/nope.wav'), 'a recording that is not there'),
                    (lambda: tetra.frames_in('/nope.bits', decoder='/nope'), 'a decoder that is not there')):
        try:
            fn()
            check('refused %s' % why, False, 'it was allowed')
        except tetra.Refused:
            check('refused %s' % why, True)
    mono = os.path.join(d, 'mono.wav')
    with wave.open(mono, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.zeros(1000, dtype='<i2').tobytes())
    try:
        tetra.bits_in(mono)
        check('refused a recording that is not raw I/Q', False, 'it was allowed')
    except tetra.Refused:
        check('refused a recording that is not raw I/Q', True)

# ------------------------------------------------------------------------------------ receive only
print('\nreceive only, and the test that keeps it that way')
src = open(os.path.join(HERE, '..', '..', 'share', 'tetra.py'), encoding='utf-8').read()
check('the module does not import txlib', 'import txlib' not in src)
check('the module has no modulator', 'def modulate' not in src and 'np.exp(1j' not in src)
check('the module has no send path', 'def send' not in src and 'txlib.send' not in src)
check('and it says RECEIVE ONLY at the top', 'RECEIVE ONLY' in src)
check('it says plainly that it has never seen real traffic',
      'never seen a real TETRA signal' in src)
check('voice is out of scope and the module says so', 'recorder' in src and 'not built' in src)

print('\n%d ok, %d failed, %d skipped' % (ok, fail, skip))
for m in msgs:
    print('  - %s' % m)
sys.exit(1 if fail else 0)
